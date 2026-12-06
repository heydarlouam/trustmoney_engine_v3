from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any, Protocol

from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore

logger = logging.getLogger(__name__)


class OutboxSyncClient(Protocol):
    async def bootstrap_account(self, user_id: str) -> dict[str, Any]: ...

    async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def sync_pending_fill(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def sync_liquidation(self, payload: dict[str, Any]) -> dict[str, Any]: ...


def _is_account_version_conflict(error: Exception) -> bool:
    """Match only the explicit Postgres invariant raised by the sync RPC."""
    response = getattr(error, "response", None)
    if response is None or getattr(response, "status_code", None) != 400:
        return False
    try:
        body = response.json()
    except (ValueError, TypeError):
        return False
    return (
        isinstance(body, dict)
        and body.get("code") == "P0001"
        and isinstance(body.get("message"), str)
        and body["message"].startswith("Account version conflict:")
    )


class OutboxDispatcher:
    """Delivers durable SQLite events and retries ambiguous RPC outcomes idempotently."""

    def __init__(
        self, store: SQLiteStore, supabase: OutboxSyncClient,
        runtimes: RuntimeManager | None = None,
        *,
        max_concurrency: int = 16,
    ) -> None:
        if max_concurrency < 1 or max_concurrency > 256:
            raise ValueError("outbox_max_concurrency_invalid")
        self.max_concurrency = max_concurrency
        self.store = store
        self.supabase = supabase
        self.runtimes = runtimes
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._last_error: str | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def last_error(self) -> str | None:
        return self._last_error

    async def start(
        self, *, poll_interval_seconds: float = 0.5, batch_size: int = 50
    ) -> None:
        if poll_interval_seconds <= 0:
            raise ValueError("outbox_poll_interval_must_be_positive")
        if self.is_running:
            raise RuntimeError("outbox_dispatcher_already_started")
        self._stopping = False
        self._task = asyncio.create_task(
            self.run(poll_interval_seconds=poll_interval_seconds, batch_size=batch_size),
            name="trustmoney-supabase-outbox",
        )

    async def stop(self) -> None:
        self._stopping = True
        task = self._task
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def run(
        self, *, poll_interval_seconds: float = 0.5, batch_size: int = 10
    ) -> None:
        while not self._stopping:
            result = await self.process_batch(batch_size=batch_size)
            if result["claimed"] == 0:
                await asyncio.sleep(poll_interval_seconds)

    async def process_batch(self, batch_size: int = 10) -> dict[str, int]:
        if batch_size < 1 or batch_size > 50:
            raise ValueError("outbox_batch_size_invalid")
        claimed = self.store.claim_outbox(
            batch_size=min(batch_size, self.max_concurrency),
        )
        results = await asyncio.gather(*(self._process_item(item) for item in claimed))
        return {
            "claimed": len(claimed),
            "delivered": sum(1 for outcome in results if outcome == "delivered"),
            "failed": sum(1 for outcome in results if outcome == "failed"),
        }

    async def _process_item(self, item: dict[str, Any]) -> str:
        request_id = str(item["request_id"])
        user_id = str(item["user_id"])
        try:
            result = await self._dispatch(str(item["event_type"]), item["payload"])
            self._validate_ack(str(item["event_type"]), item["payload"], result)
            if self.runtimes is None:
                self.store.acknowledge_outbox(
                    request_id, datetime.now(UTC).isoformat(), result
                )
            else:
                async with self.runtimes.account_lock(user_id):
                    # The durable ACK is the commit point. Cache maintenance must never
                    # turn an already-acknowledged event back into a retry.
                    self.store.acknowledge_outbox(
                        request_id, datetime.now(UTC).isoformat(), result
                    )
                    try:
                        self.runtimes.refresh(user_id)
                        self.runtimes.evict_if_idle(user_id)
                    except Exception:
                        self.runtimes.invalidate(user_id)
                        logger.exception(
                            "supabase_outbox_runtime_refresh_failed_after_ack",
                            extra={"request_id": request_id, "user_id": user_id},
                        )
            self._last_error = None
            return "delivered"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - classify only explicit invariant conflicts
            if _is_account_version_conflict(exc):
                try:
                    if self.runtimes is None:
                        await self._recover_account_version_conflict(user_id, request_id)
                    else:
                        async with self.runtimes.account_lock(user_id):
                            await self._recover_account_version_conflict(user_id, request_id)
                    self._last_error = None
                    logger.warning(
                        "supabase_outbox_account_version_conflict_rebased",
                        extra={"request_id": request_id, "user_id": user_id},
                    )
                    return "failed"
                except Exception as recovery_error:  # noqa: BLE001 - unsafe recovery stays blocked
                    error = (
                        "AccountVersionConflictRecoveryError: "
                        f"{type(recovery_error).__name__}: {recovery_error}"
                    )
                    self._last_error = error
                    self.store.fail_outbox(request_id, error, retry_delay_seconds=30)
                    logger.error(
                        "supabase_outbox_account_version_recovery_blocked",
                        extra={"request_id": request_id, "error_type": type(recovery_error).__name__},
                    )
                    return "failed"

            error = f"{type(exc).__name__}: {exc}"
            self._last_error = error
            self.store.fail_outbox(request_id, error, retry_delay_seconds=5)
            logger.warning(
                "supabase_outbox_delivery_failed",
                extra={"request_id": request_id, "error_type": type(exc).__name__},
            )
            return "failed"

    async def _recover_account_version_conflict(
        self, user_id: str, request_id: str
    ) -> None:
        bootstrap = await self.supabase.bootstrap_account(user_id)
        if not isinstance(bootstrap, dict):
            raise ValueError("outbox_recovery_bootstrap_response_invalid")
        rebased_count = self.store.rebase_outbox_account_version(
            user_id=user_id,
            request_id=request_id,
            bootstrap=bootstrap,
            now=datetime.now(UTC).isoformat(),
        )
        if rebased_count < 1:
            raise ValueError("outbox_recovery_no_events_rebased")
        if self.runtimes is not None:
            try:
                self.runtimes.refresh(user_id)
            except Exception:
                self.runtimes.invalidate(user_id)
                logger.exception(
                    "supabase_outbox_runtime_refresh_failed_after_rebase",
                    extra={"request_id": request_id, "user_id": user_id},
                )

    async def _dispatch(
        self, event_type: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        if event_type == "sync_order":
            return await self.supabase.sync_order(payload)
        if event_type == "sync_pending_fill":
            return await self.supabase.sync_pending_fill(payload)
        if event_type == "sync_liquidation":
            return await self.supabase.sync_liquidation(payload)
        raise ValueError(f"unsupported_outbox_event_type:{event_type}")

    @staticmethod
    def _validate_ack(
        event_type: str, payload: dict[str, Any], result: dict[str, Any]
    ) -> None:
        if not isinstance(result, dict):
            raise TypeError("supabase_ack_must_be_object")
        if result.get("request_id") != payload.get("request_id"):
            raise ValueError("supabase_ack_request_id_mismatch")
        version = result.get("account_version")
        expected = payload.get("expected_account_version")
        if (
            isinstance(version, bool)
            or not isinstance(version, int)
            or isinstance(expected, bool)
            or not isinstance(expected, int)
            or version != expected + 1
        ):
            raise ValueError("supabase_ack_account_version_mismatch")

        if event_type == "sync_order":
            order = payload.get("order")
            if not isinstance(order, dict):
                raise ValueError("outbox_order_payload_missing")
            if (
                result.get("order_id") != order.get("id")
                or result.get("order_status") != order.get("status")
                or result.get("event_type") != payload.get("event_type")
            ):
                raise ValueError("supabase_order_ack_mismatch")
        elif event_type == "sync_pending_fill":
            order = payload.get("order")
            if (
                not isinstance(order, dict)
                or result.get("order_id") != order.get("id")
                or result.get("order_status") != "open"
                or result.get("event_type") != "pending_fill"
            ):
                raise ValueError("supabase_pending_fill_ack_mismatch")
        elif event_type == "sync_liquidation" and (
            result.get("account_id") != payload.get("account_id")
            or result.get("liquidation_id") != payload.get("liquidation_id")
            or result.get("event_type") != "liquidation"
            or result.get("account_status") != "liquidated"
        ):
            raise ValueError("supabase_liquidation_ack_mismatch")

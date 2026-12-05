from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any, Protocol

from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore

logger = logging.getLogger(__name__)


class OutboxSyncClient(Protocol):
    async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def sync_pending_fill(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def sync_liquidation(self, payload: dict[str, Any]) -> dict[str, Any]: ...


class OutboxDispatcher:
    """Delivers durable SQLite events and retries ambiguous RPC outcomes idempotently."""

    def __init__(
        self, store: SQLiteStore, supabase: OutboxSyncClient,
        runtimes: RuntimeManager | None = None,
    ) -> None:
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
        self, *, poll_interval_seconds: float = 0.5, batch_size: int = 10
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
        claimed = self.store.claim_outbox(batch_size=batch_size)
        delivered = 0
        failed = 0
        for item in claimed:
            request_id = str(item["request_id"])
            try:
                result = await self._dispatch(str(item["event_type"]), item["payload"])
                self._validate_ack(str(item["event_type"]), item["payload"], result)
                self.store.acknowledge_outbox(
                    request_id, datetime.now(UTC).isoformat(), result
                )
                if self.runtimes is not None:
                    self.runtimes.refresh(str(item["user_id"]))
                    self.runtimes.evict_if_idle(str(item["user_id"]))
                self._last_error = None
                delivered += 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - retry exact payload after ambiguous outcomes
                self._last_error = f"{type(exc).__name__}: {exc}"
                self.store.fail_outbox(request_id, self._last_error, retry_delay_seconds=5)
                logger.warning(
                    "supabase_outbox_delivery_failed",
                    extra={"request_id": request_id, "error_type": type(exc).__name__},
                )
                failed += 1
        return {"claimed": len(claimed), "delivered": delivered, "failed": failed}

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
            or result.get("account_status") != "liquidated"
        ):
            raise ValueError("supabase_liquidation_ack_mismatch")

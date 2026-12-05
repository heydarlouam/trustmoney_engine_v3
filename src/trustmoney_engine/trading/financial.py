from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import uuid4

from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.calculations import account_metrics, money, validate_quote_freshness
from trustmoney_engine.trading.intake import _order_from_dict, _order_to_dict
from trustmoney_engine.trading.processor import OrderProcessor

logger = logging.getLogger(__name__)
ZERO = Decimal(0)
SNAPSHOT_FIELDS = (
    "balance", "equity", "floating_pnl", "used_margin",
    "free_margin", "pending_margin", "margin_level",
)
WITHDRAWAL_EVENTS = {"withdrawal_request", "withdrawal_approval", "withdrawal_rejection"}
WITHDRAWAL_REQUEST_EVENT = "withdrawal_request"


class FinancialClient(Protocol):
    async def claim_financial_events(
        self, worker_id: str, batch_size: int = 10, lease_seconds: int = 60,
    ) -> list[dict[str, Any]]: ...
    async def renew_financial_event(
        self, request_id: str, worker_id: str, lease_seconds: int = 60,
    ) -> dict[str, Any]: ...
    async def fail_financial_event(
        self, request_id: str, worker_id: str, error: str, retry_delay_seconds: int = 5,
    ) -> dict[str, Any]: ...
    async def complete_financial_event(self, payload: dict[str, Any]) -> dict[str, Any]: ...
    async def bootstrap_account(self, user_id: str) -> dict[str, Any]: ...


class FinancialEventWorker:
    """Consumes Supabase financial events and applies them through durable Engine state."""

    def __init__(
        self,
        store: SQLiteStore,
        runtimes: RuntimeManager,
        supabase: FinancialClient,
        market_state: MarketState,
        processor: OrderProcessor,
        *,
        worker_id: str | None = None,
        poll_interval_seconds: float = 1.0,
        lease_seconds: int = 60,
        max_concurrency: int = 8,
    ) -> None:
        if poll_interval_seconds <= 0 or lease_seconds < 10 or lease_seconds > 300:
            raise ValueError("financial_worker_timing_invalid")
        if max_concurrency < 1 or max_concurrency > 256:
            raise ValueError("financial_worker_max_concurrency_invalid")
        self.max_concurrency = max_concurrency
        self.store = store
        self.runtimes = runtimes
        self.supabase = supabase
        self.market_state = market_state
        self.processor = processor
        self.worker_id = worker_id or f"engine-financial-{uuid4()}"
        self.poll_interval_seconds = poll_interval_seconds
        self.lease_seconds = lease_seconds
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.is_running:
            raise RuntimeError("financial_event_worker_already_started")
        self._stopping = False
        self._task = asyncio.create_task(
            self._run(), name="trustmoney-financial-event-worker"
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

    async def _run(self) -> None:
        while not self._stopping:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("financial_event_worker_iteration_failed")
            await asyncio.sleep(self.poll_interval_seconds)

    async def run_once(self) -> int:
        recovered = await self._recover_prepared()
        # The Supabase claim RPC enforces one FIFO head per user. A batch therefore
        # represents independent accounts, not multiple events for one account.
        events = await self.supabase.claim_financial_events(
            self.worker_id,
            batch_size=self.max_concurrency,
            lease_seconds=self.lease_seconds,
        )
        outcomes = await asyncio.gather(
            *(self._process_claimed_safely(event) for event in events)
        )
        return recovered + outcomes.count(True)

    async def _process_claimed_safely(self, event: dict[str, Any]) -> bool:
        if self._stopping:
            return False
        request_id = str(event.get("request_id", ""))
        try:
            await self._process_claimed(event)
            return True
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception(
                "financial_event_processing_failed",
                extra={"request_id": request_id, "error_type": type(exc).__name__},
            )
            if request_id:
                try:
                    await self.supabase.fail_financial_event(
                        request_id, self.worker_id,
                        f"{type(exc).__name__}:{exc}", retry_delay_seconds=5,
                    )
                except Exception:
                    logger.exception(
                        "financial_event_failure_ack_failed",
                        extra={"request_id": request_id},
                    )
            return False

    async def _recover_prepared(self) -> int:
        receipts = self.store.list_prepared_financial_events(limit=self.max_concurrency)
        outcomes = await asyncio.gather(
            *(self._recover_prepared_item(receipt) for receipt in receipts)
        )
        return sum(outcomes)

    async def _recover_prepared_item(self, receipt: dict[str, Any]) -> int:
        completion = receipt["completion"]
        try:
            async with self.runtimes.account_lock(receipt["user_id"]):
                result = await self.supabase.complete_financial_event(completion)
                self._validate_ack(
                    result,
                    request_id=receipt["request_id"],
                    event_type=receipt["event_type"],
                    outcome=str(completion["p_outcome"]),
                    expected_version=int(completion["p_expected_account_version"]),
                    expected_snapshot=completion["p_account_snapshot"],
                )
                self.store.acknowledge_financial_event(
                    receipt["request_id"], receipt["user_id"],
                    int(completion["p_expected_account_version"]),
                    completion["p_account_snapshot"], result,
                    datetime.now(UTC).isoformat(),
                )
                self.runtimes.invalidate(receipt["user_id"])
            return 1
        except asyncio.CancelledError:
            raise
        except Exception:
            # The event may still be leased to the previous worker. The claim RPC
            # will make it available again after expiry; an already-completed RPC
            # is safely replayed here because its result is idempotent.
            logger.info(
                "prepared_financial_event_recovery_deferred",
                extra={"request_id": receipt["request_id"]},
                exc_info=True,
            )
            return 0

    async def _process_claimed(self, event: dict[str, Any]) -> None:
        request_id = self._required_text(event, "request_id")
        user_id = self._required_text(event, "user_id")
        event_type = self._required_text(event, "event_type")
        payload = event.get("payload")
        if not isinstance(payload, dict):
            raise TypeError("financial_event_payload_invalid")
        self.store.record_financial_event(
            request_id, user_id, event_type, payload, datetime.now(UTC).isoformat(),
        )

        async with self.runtimes.account_lock(user_id):
            await self._ensure_account(user_id)
            receipt = self.store.get_financial_event_receipt(request_id)
            if receipt is None:
                raise ValueError("financial_event_receipt_missing")
            if receipt["state"] == "completed":
                return
            if receipt["completion"] is not None:
                completion = dict(receipt["completion"])
                completion["p_worker_id"] = self.worker_id
                self.store.prepare_financial_event_completion(
                    request_id, user_id, event_type, payload, completion,
                    datetime.now(UTC).isoformat(),
                )
                await self._complete_and_ack(
                    request_id, user_id, event_type, completion,
                )
                return
            # Withdrawal requests never close or cancel user orders. The decision
            # is made from the durable local account state while holding the same
            # per-account lock used by order intake.
        
        # The Outbox dispatcher needs the same per-account lock to persist ACKs.
        # Never hold that lock while waiting for remote order synchronization.
        while True:
            await self._wait_for_outbox(request_id)
            async with self.runtimes.account_lock(user_id):
                if self.store.has_unresolved_outbox(user_id):
                    continue
                runtime = self.runtimes.get_or_load(user_id)
                outcome: str
                reason: str | None
                snapshot: dict[str, Any]
                if event_type == WITHDRAWAL_REQUEST_EVENT and runtime.active_orders:
                    # An open OR pending order makes the request ineligible. Keep
                    # the exact current account/order state; never auto-close it.
                    outcome, reason, snapshot = (
                        "rejected", "withdrawal_active_orders",
                        dict(runtime.account_snapshot),
                    )
                elif event_type == WITHDRAWAL_REQUEST_EVENT and any(
                    self._decimal(runtime.account_snapshot, field) != ZERO
                    for field in ("floating_pnl", "used_margin", "pending_margin")
                ):
                    outcome, reason, snapshot = (
                        "rejected", "withdrawal_account_not_flat",
                        dict(runtime.account_snapshot),
                    )
                else:
                    outcome, reason, snapshot = self._apply_event(
                        event_type, payload, runtime.account_snapshot,
                    )
                account_version, _ = self.store.account_versions(user_id)
                completion = {
                    "p_request_id": request_id,
                    "p_worker_id": self.worker_id,
                    "p_outcome": outcome,
                    "p_reason": reason,
                    "p_expected_account_version": account_version,
                    "p_account_snapshot": self._numeric_snapshot(
                        snapshot, include_local_flags=True,
                    ),
                }
                self.store.prepare_financial_event_completion(
                    request_id, user_id, event_type, payload, completion,
                    datetime.now(UTC).isoformat(),
                )
                await self._complete_and_ack(
                    request_id, user_id, event_type, completion,
                )
                return

    async def _ensure_account(self, user_id: str) -> None:
        if self.store.load_account(user_id) is not None:
            self.runtimes.get_or_load(user_id)
            return
        bootstrap = await self.supabase.bootstrap_account(user_id)
        if not bootstrap.get("profile_exists") or not bootstrap.get("account_exists"):
            raise ValueError("financial_event_account_missing")
        profile = bootstrap.get("profile") or {}
        account = bootstrap.get("account") or {}
        if not isinstance(profile, dict) or not isinstance(account, dict):
            raise TypeError("financial_event_bootstrap_invalid")
        snapshot = dict(account)
        snapshot["profile_active"] = bool(profile.get("is_active", False))
        snapshot["profile_role"] = profile.get("role")
        snapshot["can_trade"] = bool(bootstrap.get("can_trade", False))
        snapshot["withdrawal_review_pending"] = bool(
            bootstrap.get("withdrawal_review_pending", False)
        )
        self.store.save_bootstrap_state(
            user_id=user_id,
            account_id=str(account["id"]),
            snapshot=snapshot,
            account_version=int(account["account_version"]),
            active_orders=list(bootstrap.get("active_orders", [])),
            financial_events=list(bootstrap.get("unresolved_financial_events", [])),
            now=datetime.now(UTC).isoformat(),
        )
        self.runtimes.refresh(user_id)

    async def _close_orders_for_withdrawal(
        self, request_id: str, user_id: str, event_type: str,
    ) -> None:
        while True:
            runtime = self.runtimes.get_or_load(user_id)
            raw_orders = runtime.active_orders
            if not raw_orders:
                break
            orders = [_order_from_dict(item) for item in raw_orders]
            now = datetime.now(UTC)
            quotes = self.market_state.snapshot()
            required = {order.symbol for order in orders if order.status == "open"}
            quotes_ready = True
            for symbol in required:
                quote = quotes.get(symbol)
                if quote is None:
                    quotes_ready = False
                    break
                try:
                    validate_quote_freshness(
                        quote, self.processor.quote_staleness_seconds, now,
                    )
                except ValueError:
                    quotes_ready = False
                    break
            if not quotes_ready:
                await self._renew_and_wait(request_id)
                continue

            working_snapshot = dict(runtime.account_snapshot)
            changed: list[dict[str, Any]] = []
            sync_events: list[dict[str, Any]] = []
            account_version, local_version = self.store.account_versions(user_id)
            pending_count = self.store.pending_outbox_count(user_id)
            for order in orders:
                if order.status == "open":
                    decision = self.processor.close_order(
                        snapshot=working_snapshot, order=order,
                        quote=quotes[order.symbol], now=now,
                    )
                    rpc_event_type = "close_order"
                    reason = "withdrawal_close"
                elif order.status == "pending":
                    decision = self.processor.cancel_order(
                        snapshot=working_snapshot, order=order,
                    )
                    rpc_event_type = "cancel_order"
                    reason = "withdrawal_cancel"
                else:
                    continue
                working_snapshot = decision.account_snapshot
                changed_order = _order_to_dict(decision.orders[0])
                changed.append(changed_order)
                sync_request_id = str(uuid4())
                sync_payload = {
                    "request_id": sync_request_id,
                    "event_type": rpc_event_type,
                    "user_id": user_id,
                    "account_id": str(runtime.account_snapshot["id"]),
                    "expected_account_version": account_version + pending_count + len(sync_events),
                    "local_version": local_version + len(sync_events) + 1,
                    "account_snapshot": self._numeric_snapshot(working_snapshot),
                    "order": changed_order,
                    "reason": reason,
                }
                sync_events.append({
                    "request_id": sync_request_id,
                    "event_type": "sync_order",
                    "payload": sync_payload,
                })
            if not changed:
                raise ValueError("withdrawal_active_order_state_invalid")
            self.store.commit_market_tick(
                user_id=user_id,
                account_id=str(runtime.account_snapshot["id"]),
                account_snapshot=working_snapshot,
                expected_account_version=account_version,
                expected_local_version=local_version,
                new_local_version=local_version + len(sync_events),
                changed_orders=changed,
                sync_events=sync_events,
                now=now.isoformat(),
            )
            self.runtimes.refresh(user_id)

        runtime = self.runtimes.refresh(user_id)
        if runtime.active_orders:
            raise ValueError("withdrawal_active_orders_remain")
        if any(
            self._decimal(runtime.account_snapshot, field) != ZERO
            for field in ("floating_pnl", "used_margin", "pending_margin")
        ):
            raise ValueError("withdrawal_account_margins_not_cleared")

    async def _wait_for_outbox(self, request_id: str) -> None:
        while self.store.has_unresolved_outbox(
            self._receipt_user_id(request_id),
        ):
            await self._renew_and_wait(request_id)

    def _receipt_user_id(self, request_id: str) -> str:
        receipt = self.store.get_financial_event_receipt(request_id)
        if receipt is None:
            raise ValueError("financial_event_receipt_missing")
        return str(receipt["user_id"])

    async def _renew_and_wait(self, request_id: str) -> None:
        renewal = await self.supabase.renew_financial_event(
            request_id, self.worker_id, lease_seconds=self.lease_seconds,
        )
        if (
            renewal.get("request_id") != request_id
            or renewal.get("worker_id") != self.worker_id
            or not isinstance(renewal.get("lease_expires_at"), str)
        ):
            raise ValueError("financial_event_lease_renewal_ack_mismatch")
        await asyncio.sleep(min(1.0, self.poll_interval_seconds))

    async def _complete_and_ack(
        self, request_id: str, user_id: str, event_type: str,
        completion: dict[str, Any],
    ) -> None:
        result = await self.supabase.complete_financial_event(completion)
        self._validate_ack(
            result,
            request_id=request_id,
            event_type=event_type,
            outcome=str(completion["p_outcome"]),
            expected_version=int(completion["p_expected_account_version"]),
            expected_snapshot=completion["p_account_snapshot"],
        )
        self.store.acknowledge_financial_event(
            request_id, user_id,
            int(completion["p_expected_account_version"]),
            completion["p_account_snapshot"], result,
            datetime.now(UTC).isoformat(),
        )
        try:
            self.runtimes.refresh(user_id)
        except Exception:
            self.runtimes.invalidate(user_id)
            logger.exception(
                "financial_event_runtime_refresh_failed_after_ack",
                extra={"request_id": request_id},
            )

    @staticmethod
    def _apply_event(
        event_type: str, payload: dict[str, Any], original: dict[str, Any],
    ) -> tuple[str, str | None, dict[str, Any]]:
        snapshot = dict(original)
        balance = FinancialEventWorker._decimal(snapshot, "balance")
        floating = FinancialEventWorker._decimal(snapshot, "floating_pnl")
        used_margin = FinancialEventWorker._decimal(snapshot, "used_margin")
        pending_margin = FinancialEventWorker._decimal(snapshot, "pending_margin")
        amount = FinancialEventWorker._payload_decimal(payload, "amount", default=ZERO)
        delta = FinancialEventWorker._payload_decimal(payload, "delta", default=ZERO)
        outcome = "applied"
        reason: str | None = None

        if event_type == "deposit_approval":
            if amount <= ZERO:
                raise ValueError("financial_event_amount_invalid")
            balance += amount
        elif event_type == "deposit_rejection":
            pass
        elif event_type == "withdrawal_request":
            if amount <= ZERO:
                raise ValueError("financial_event_amount_invalid")
            if amount > balance:
                outcome = "rejected"
                reason = "insufficient_balance"
            else:
                balance -= amount
        elif event_type == "withdrawal_approval":
            if amount <= ZERO:
                raise ValueError("financial_event_amount_invalid")
        elif event_type == "withdrawal_rejection":
            if amount <= ZERO:
                raise ValueError("financial_event_amount_invalid")
            balance += amount
        elif event_type == "balance_adjustment":
            if delta == ZERO:
                raise ValueError("financial_event_delta_invalid")
            balance += delta
        else:
            raise ValueError("unsupported_financial_event_type")

        if balance < ZERO:
            raise ValueError("financial_event_would_make_balance_negative")
        # Withdrawal review does not freeze trading. Approval is status-only;
        # rejection refunds the already-debited amount without touching any
        # positions that may have been opened after the admin's decision.
        snapshot["withdrawal_review_pending"] = False
        equity, free_margin, margin_level = account_metrics(
            money(balance), money(floating), money(used_margin), money(pending_margin),
        )
        snapshot.update({
            "balance": money(balance),
            "equity": equity,
            "floating_pnl": money(floating),
            "used_margin": money(used_margin),
            "free_margin": free_margin,
            "pending_margin": money(pending_margin),
            "margin_level": margin_level,
        })
        return outcome, reason, snapshot

    @staticmethod
    def _decimal(snapshot: dict[str, Any], field: str) -> Decimal:
        value = snapshot.get(field)
        if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
            raise TypeError(f"financial_account_{field}_invalid")
        result = Decimal(str(value))
        if not result.is_finite():
            raise ValueError(f"financial_account_{field}_invalid")
        return result

    @staticmethod
    def _payload_decimal(
        payload: dict[str, Any], field: str, *, default: Decimal,
    ) -> Decimal:
        value = payload.get(field, default)
        if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
            raise TypeError(f"financial_event_{field}_invalid")
        result = Decimal(str(value))
        if not result.is_finite():
            raise ValueError(f"financial_event_{field}_invalid")
        return result

    @staticmethod
    def _numeric_snapshot(
        snapshot: dict[str, Any], *, include_local_flags: bool = False,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for field in SNAPSHOT_FIELDS:
            value = snapshot.get(field)
            if field == "margin_level" and value is None:
                result[field] = None
                continue
            if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
                raise TypeError(f"financial_snapshot_{field}_invalid")
            number = Decimal(str(value))
            if not number.is_finite():
                raise ValueError(f"financial_snapshot_{field}_invalid")
            result[field] = money(number)
        if include_local_flags:
            marker = snapshot.get("withdrawal_review_pending", False)
            if not isinstance(marker, bool):
                raise TypeError("financial_snapshot_withdrawal_review_pending_invalid")
            result["withdrawal_review_pending"] = marker
        return result

    @staticmethod
    def _validate_ack(
        result: dict[str, Any], *, request_id: str, event_type: str,
        outcome: str, expected_version: int, expected_snapshot: dict[str, Any],
    ) -> None:
        if (
            result.get("request_id") != request_id
            or result.get("event_type") != event_type
            or result.get("outcome") != outcome
            or result.get("account_version") != expected_version + 1
            or result.get("account_snapshot") != expected_snapshot
        ):
            raise ValueError("financial_event_ack_mismatch")

    @staticmethod
    def _required_text(event: dict[str, Any], field: str) -> str:
        value = event.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"financial_event_{field}_invalid")
        return value

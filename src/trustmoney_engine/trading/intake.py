from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from trustmoney_engine.domain import Instrument, MarketQuote, Order
from trustmoney_engine.runtime.bootstrap import AccountBootstrapService
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.processor import OrderProcessor

logger = logging.getLogger(__name__)


class QuoteSource(Protocol):
    def get_fresh(self, symbol: str, now: datetime | None = None) -> MarketQuote: ...

    def market_status(self, symbol: str) -> str: ...


class MarketNotTradableDeferred(RuntimeError):
    """An accepted order mutation must wait until its symbol is tradable."""


class OrderIntentClient(Protocol):
    async def register_order_intent(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    async def reject_order_intent(
        self, request_id: str, user_id: str, error: str
    ) -> dict[str, Any]: ...


def _decimal(value: Any, field: str, *, optional: bool = False) -> Decimal | None:
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise TypeError(f"{field}_invalid")
    try:
        result = Decimal(str(value))
    except Exception as exc:
        raise ValueError(f"{field}_invalid") from exc
    if not result.is_finite():
        raise ValueError(f"{field}_invalid")
    return result


def _order_from_dict(raw: dict[str, Any]) -> Order:
    return Order(
        id=str(raw["id"]),
        user_id=str(raw["user_id"]),
        account_id=str(raw["account_id"]),
        symbol=str(raw["symbol"]),
        side=raw["side"],
        order_type=raw["order_type"],
        size=_decimal(raw["size"], "size"),  # type: ignore[arg-type]
        status=raw["status"],
        leverage=int(raw["leverage"]),
        margin=_decimal(raw["margin"], "margin"),  # type: ignore[arg-type]
        commission=_decimal(raw.get("commission", "0"), "commission"),  # type: ignore[arg-type]
        pnl=_decimal(raw.get("pnl", "0"), "pnl"),  # type: ignore[arg-type]
        pending_price=_decimal(raw.get("pending_price"), "pending_price", optional=True),
        entry_price=_decimal(raw.get("entry_price"), "entry_price", optional=True),
        exit_price=_decimal(raw.get("exit_price"), "exit_price", optional=True),
        stop_loss=_decimal(raw.get("stop_loss"), "stop_loss", optional=True),
        take_profit=_decimal(raw.get("take_profit"), "take_profit", optional=True),
        version=int(raw.get("version", 1)),
        liquidation_id=raw.get("liquidation_id"),
        close_reason=raw.get("close_reason"),
        cancel_reason=raw.get("cancel_reason"),
        reject_reason=raw.get("reject_reason"),
        closed_at=raw.get("closed_at"),
        filled_at=raw.get("filled_at"),
        execution_request_id=raw.get("execution_request_id"),
        client_request_id=raw.get("client_request_id"),
    )


def _order_to_dict(order: Order) -> dict[str, Any]:
    return {
        "id": order.id,
        "user_id": order.user_id,
        "account_id": order.account_id,
        "symbol": order.symbol,
        "side": order.side,
        "order_type": order.order_type,
        "size": format(order.size, "f"),
        "status": order.status,
        "leverage": order.leverage,
        "margin": format(order.margin, "f"),
        "commission": format(order.commission, "f"),
        "pnl": format(order.pnl, "f"),
        "pending_price": None if order.pending_price is None else format(order.pending_price, "f"),
        "entry_price": None if order.entry_price is None else format(order.entry_price, "f"),
        "exit_price": None if order.exit_price is None else format(order.exit_price, "f"),
        "stop_loss": None if order.stop_loss is None else format(order.stop_loss, "f"),
        "take_profit": None if order.take_profit is None else format(order.take_profit, "f"),
        "version": order.version,
        "liquidation_id": order.liquidation_id,
        "close_reason": order.close_reason,
        "cancel_reason": order.cancel_reason,
        "reject_reason": order.reject_reason,
        "closed_at": order.closed_at,
        "filled_at": order.filled_at,
        "execution_request_id": order.execution_request_id,
        "client_request_id": order.client_request_id,
    }


class OrderIntakeWorker:
    """Applies durable order intents and commits each decision before returning."""

    def __init__(
        self,
        store: SQLiteStore,
        runtimes: RuntimeManager,
        bootstrap: AccountBootstrapService,
        processor: OrderProcessor,
        quotes: QuoteSource,
        instruments: dict[str, Instrument],
        readiness: Callable[[], bool] | None = None,
        max_concurrency: int = 16,
        order_intent_client: OrderIntentClient | None = None,
        symbol_processing_state: Callable[[str], str] | None = None,
        symbol_pending_ticks: Callable[[str], int] | None = None,
    ) -> None:
        self.store = store
        self.runtimes = runtimes
        self.bootstrap = bootstrap
        self.processor = processor
        self.quotes = quotes
        self.instruments = dict(instruments)
        if max_concurrency < 1 or max_concurrency > 256:
            raise ValueError("intake_max_concurrency_invalid")
        self.readiness = readiness
        self.symbol_processing_state = symbol_processing_state
        self.symbol_pending_ticks = symbol_pending_ticks
        self.max_concurrency = max_concurrency
        self.order_intent_client = order_intent_client or getattr(bootstrap, "supabase", None)
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._wake_event = asyncio.Event()

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self, poll_interval_seconds: float = 0.25) -> None:
        if poll_interval_seconds <= 0:
            raise ValueError("intake_poll_interval_must_be_positive")
        if self.is_running:
            raise RuntimeError("order_intake_worker_already_started")
        self._stopping = False
        self._task = asyncio.create_task(
            self.run(poll_interval_seconds), name="trustmoney-order-intake"
        )

    def notify_new_work(self) -> None:
        """Wake the intake loop after an API request is durably accepted."""
        self._wake_event.set()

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

    async def run(self, poll_interval_seconds: float = 0.25) -> None:
        while not self._stopping:
            if self.readiness is not None and not self.readiness():
                await asyncio.sleep(poll_interval_seconds)
                continue
            self._wake_event.clear()
            result = await self.process_batch(batch_size=self.max_concurrency)
            if result["claimed"] == 0:
                try:
                    await asyncio.wait_for(
                        self._wake_event.wait(),
                        timeout=poll_interval_seconds,
                    )
                except TimeoutError:
                    pass

    async def process_batch(self, batch_size: int = 10) -> dict[str, int]:
        if batch_size < 1 or batch_size > 50:
            raise ValueError("intake_batch_size_invalid")
        await self._synchronize_order_intents()
        # claim_intake selects at most the FIFO head for each user. Never lease
        # more work than this process can execute concurrently.
        claimed = self.store.claim_intake(
            batch_size=min(batch_size, self.max_concurrency),
        )
        outcomes = await asyncio.gather(
            *(self._process_claimed(item) for item in claimed)
        )
        return {
            "claimed": len(claimed),
            "completed": outcomes.count("completed"),
            "retried": outcomes.count("retried"),
        }

    async def _synchronize_order_intents(self) -> None:
        client = self.order_intent_client
        if client is None:
            return

        for item in self.store.list_unregistered_order_intents(limit=50):
            try:
                result = await client.register_order_intent(item["payload"])
            except Exception as exc:  # noqa: BLE001 - retry transient Supabase failures
                logger.warning(
                    "order_intent_registration_failed request_id=%s error=%s",
                    item["request_id"],
                    type(exc).__name__,
                )
                continue
            if result.get("status") in {"pending", "completed"}:
                self.store.mark_order_intent_registered(item["request_id"])

        for item in self.store.list_failed_order_intents(limit=50):
            try:
                result = await client.reject_order_intent(
                    item["request_id"], item["user_id"], item["error"]
                )
            except Exception as exc:  # noqa: BLE001 - retry transient Supabase failures
                logger.warning(
                    "order_intent_rejection_failed request_id=%s error=%s",
                    item["request_id"],
                    type(exc).__name__,
                )
                continue
            if result.get("status") in {"rejected", "completed"}:
                self.store.mark_order_intent_rejected(item["request_id"])

    async def _process_claimed(self, item: dict[str, Any]) -> str:
        try:
            await self._process_item(item)
            return "completed"
        except asyncio.CancelledError:
            raise
        except MarketNotTradableDeferred as exc:
            self.store.defer_intake(item["request_id"], str(exc))
            return "retried"
        except Exception as exc:  # noqa: BLE001 - retry transient Supabase failures  # noqa: BLE001 - preserve durable work on every failure
            self.store.fail_intake(
                item["request_id"], f"{type(exc).__name__}: {exc}",
            )
            return "retried"

    async def _process_item(self, item: dict[str, Any]) -> None:
        async with self.runtimes.account_lock(item["user_id"]):
            await self._process_item_locked(item)

    async def _ensure_symbol_tick_queue_drained(self, symbol: str) -> None:
        if self.symbol_pending_ticks is None:
            return
        try:
            pending = await asyncio.to_thread(self.symbol_pending_ticks, symbol)
        except Exception as exc:
            raise MarketNotTradableDeferred(
                "market_tick_queue_state_unavailable"
            ) from exc
        if pending > 0:
            raise MarketNotTradableDeferred("market_tick_processing_pending")

    async def _ensure_market_open_for_mutation(self, order: Order) -> None:
        if (
            self.symbol_processing_state is not None
            and self.symbol_processing_state(order.symbol) != "LIVE"
        ):
            raise MarketNotTradableDeferred(
                "market_tick_processing_unavailable_order_mutation_deferred"
            )
        await self._ensure_symbol_tick_queue_drained(order.symbol)
        status = self.quotes.market_status(order.symbol)
        if status == "closed":
            raise MarketNotTradableDeferred("market_closed_order_mutation_deferred")
        if status != "open":
            raise MarketNotTradableDeferred("market_state_unavailable_order_mutation_deferred")

    def _ensure_market_allows_placement(self, symbol: str, order_type: str) -> None:
        status = self.quotes.market_status(symbol)
        if order_type == "market":
            if status == "closed":
                raise MarketNotTradableDeferred("market_closed_order_placement_deferred")
            if status != "open":
                raise MarketNotTradableDeferred(
                    "market_state_unavailable_order_placement_deferred"
                )
            return

        # Pending orders reserve margin at their requested entry price and do not
        # execute against a market quote. A known closed market is therefore a
        # valid registration state; UNKNOWN remains fail-closed.
        if status not in {"open", "closed"}:
            raise MarketNotTradableDeferred(
                "market_state_unavailable_order_placement_deferred"
            )

    async def _process_item_locked(self, item: dict[str, Any]) -> None:
        payload = item["payload"]
        operation = item["operation"]
        user_id = item["user_id"]
        request_id = item["request_id"]
        now = datetime.now(UTC)
        if self.store.has_unresolved_outbox(user_id, request_id):
            raise RuntimeError("previous_supabase_sync_pending")
        if str(payload.get("user_id")) != user_id:
            raise ValueError("request_user_identity_mismatch")

        mutation_order: Order | None = None
        if operation == "place_order":
            runtime = await self.bootstrap.prepare_new_order(user_id, request_id)
            account_id = str(payload.get("account_id"))
            if account_id != str(runtime.account_snapshot.get("id")):
                raise ValueError("request_account_identity_mismatch")
            symbol = str(payload["symbol"])
            if (
                self.symbol_processing_state is not None
                and self.symbol_processing_state(symbol) != "LIVE"
            ):
                raise MarketNotTradableDeferred(
                    "market_tick_processing_unavailable"
                )
            await self._ensure_symbol_tick_queue_drained(symbol)
            self._ensure_market_allows_placement(symbol, str(payload["order_type"]))
            instrument = self.instruments.get(symbol)
            if instrument is None or not instrument.enabled:
                raise ValueError("instrument_unavailable")
            quote = (
                self.quotes.get_fresh(symbol, now)
                if payload["order_type"] == "market" else None
            )
            decision = self.processor.place_order(
                request_id=request_id,
                user_id=user_id,
                account_id=account_id,
                snapshot=runtime.account_snapshot,
                symbol=symbol,
                side=payload["side"],
                order_type=payload["order_type"],
                size=_decimal(payload["size"], "size"),  # type: ignore[arg-type]
                quote=quote,
                now=now,
                pending_price=_decimal(payload.get("pending_price"), "pending_price", optional=True),
                stop_loss=_decimal(payload.get("stop_loss"), "stop_loss", optional=True),
                take_profit=_decimal(payload.get("take_profit"), "take_profit", optional=True),
            )
        else:
            runtime = self.runtimes.get_or_load(user_id)
            account_id = str(payload.get("account_id"))
            if account_id != str(runtime.account_snapshot.get("id")):
                raise ValueError("request_account_identity_mismatch")
            order_id = str(payload["order_id"])
            raw_order = next(
                (value for value in runtime.active_orders if str(value.get("id")) == order_id),
                None,
            )
            if raw_order is None:
                raise ValueError("active_order_not_found")
            order = _order_from_dict(raw_order)
            if order.user_id != user_id or order.account_id != account_id:
                raise ValueError("order_identity_mismatch")
            mutation_order = order
            await self._ensure_market_open_for_mutation(order)
            if operation == "cancel_order":
                decision = self.processor.cancel_order(snapshot=runtime.account_snapshot, order=order)
            elif operation == "close_order":
                quote = self.quotes.get_fresh(order.symbol, now)
                decision = self.processor.close_order(
                    snapshot=runtime.account_snapshot, order=order, quote=quote, now=now
                )
            elif operation == "modify_order":
                stop_loss = (
                    _decimal(payload.get("stop_loss"), "stop_loss", optional=True)
                    if "stop_loss" in payload else order.stop_loss
                )
                take_profit = (
                    _decimal(payload.get("take_profit"), "take_profit", optional=True)
                    if "take_profit" in payload else order.take_profit
                )
                if "size" in payload or "pending_price" in payload:
                    decision = self.processor.modify_pending_order(
                        snapshot=runtime.account_snapshot,
                        order=order,
                        size=_decimal(payload.get("size"), "size", optional=True),
                        pending_price=_decimal(
                            payload.get("pending_price"), "pending_price", optional=True
                        ),
                        stop_loss=stop_loss,
                        take_profit=take_profit,
                    )
                else:
                    decision = self.processor.modify_protection(
                        snapshot=runtime.account_snapshot,
                        order=order,
                        stop_loss=stop_loss,
                        take_profit=take_profit,
                    )
            else:
                raise ValueError("unsupported_order_operation")

        changed_order = decision.orders[0]
        if mutation_order is not None:
            await self._ensure_market_open_for_mutation(mutation_order)
        else:
            # Close the race with a Tick that arrived while account bootstrap or
            # order calculation was awaiting another task.
            symbol = str(payload["symbol"])
            if (
                self.symbol_processing_state is not None
                and self.symbol_processing_state(symbol) != "LIVE"
            ):
                raise MarketNotTradableDeferred("market_tick_processing_unavailable")
            await self._ensure_symbol_tick_queue_drained(symbol)
            self._ensure_market_allows_placement(symbol, str(payload["order_type"]))
        account_version, previous_local_version = self.store.account_versions(user_id)
        next_local_version = previous_local_version + 1
        order_data = _order_to_dict(changed_order)
        numeric_snapshot = {
            key: (None if value is None else Decimal(str(value)))
            for key, value in decision.account_snapshot.items()
            if key in {
                "balance", "equity", "floating_pnl", "used_margin",
                "free_margin", "pending_margin", "margin_level",
            }
        }
        sync_payload = {
            "request_id": request_id,
            "event_type": operation,
            "user_id": user_id,
            "account_id": account_id,
            "expected_account_version": account_version,
            "local_version": next_local_version,
            "account_snapshot": numeric_snapshot,
            "order": order_data,
            "reason": decision.transitions[0].reason,
        }
        self.store.commit_local_result(
            request_id=request_id,
            user_id=user_id,
            operation=operation,
            event_type="sync_order",
            account_id=account_id,
            account_snapshot=decision.account_snapshot,
            supabase_version=account_version,
            local_version=next_local_version,
            order=order_data,
            sync_payload=sync_payload,
            now=now.isoformat(),
        )
        self.runtimes.refresh(user_id)

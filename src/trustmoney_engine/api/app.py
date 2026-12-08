from __future__ import annotations

import asyncio
import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from trustmoney_engine.integrations.supabase import SupabaseEngineClient
from trustmoney_engine.marketdata.price_feed import PriceFeedClient
from trustmoney_engine.marketdata.readiness import market_readiness
from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.bootstrap import AccountBootstrapService, AccountSnapshotReconciler
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.process_lock import SQLiteProcessLock
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.instruments import INSTRUMENTS
from trustmoney_engine.trading.intake import OrderIntakeWorker
from trustmoney_engine.trading.market_loop import AccountMarketProcessor
from trustmoney_engine.trading.outbox import OutboxDispatcher
from trustmoney_engine.trading.processor import OrderProcessor


class OrderIntent(BaseModel):
    request_id: UUID
    user_id: UUID
    account_id: UUID
    operation: str = Field(pattern="^(place_order|modify_order|cancel_order|close_order)$")
    order_id: UUID | None = None
    symbol: str | None = None
    side: str | None = Field(default=None, pattern="^(buy|sell)$")
    order_type: str | None = Field(default=None, pattern="^(market|limit|stop)$")
    size: str | None = None
    pending_price: str | None = None
    stop_loss: str | None = None
    take_profit: str | None = None

    @model_validator(mode="after")
    def validate_operation_shape(self) -> OrderIntent:
        if self.operation == "place_order":
            if not all((self.symbol, self.side, self.order_type, self.size)):
                raise ValueError("place_order_requires_symbol_side_type_and_size")
        elif self.order_id is None:
            raise ValueError("order_id_required_for_order_mutation")
        elif self.operation == "modify_order":
            modifiable_fields = {"size", "pending_price", "stop_loss", "take_profit"}
            if not (self.model_fields_set & modifiable_fields):
                raise ValueError("modify_order_requires_modifiable_fields")
            if (
                ("size" in self.model_fields_set and self.size is None)
                or ("pending_price" in self.model_fields_set and self.pending_price is None)
            ):
                raise ValueError("pending_order_terms_cannot_be_null")
        return self


class _RequestLockRegistry:
    """Serialize retries of one request ID without blocking unrelated orders."""

    def __init__(self) -> None:
        self._guard = asyncio.Lock()
        self._entries: dict[str, tuple[asyncio.Lock, int]] = {}

    @asynccontextmanager
    async def hold(self, request_id: str) -> AsyncIterator[None]:
        async with self._guard:
            current = self._entries.get(request_id)
            lock = current[0] if current is not None else asyncio.Lock()
            users = current[1] + 1 if current is not None else 1
            self._entries[request_id] = (lock, users)
        try:
            async with lock:
                yield
        finally:
            async with self._guard:
                current = self._entries.get(request_id)
                if current is not None:
                    if current[1] <= 1:
                        self._entries.pop(request_id, None)
                    else:
                        self._entries[request_id] = (lock, current[1] - 1)


def create_app(
    database_path: Path,
    worker_token: str,
    *,
    price_feed_url: str = "",
    price_feed_token: str = "",
    price_staleness_seconds: float = 5.0,
    price_startup_timeout_seconds: float = 15.0,
    max_concurrent_accounts: int = 16,
    supabase_url: str = "",
    supabase_service_role_key: str = "",
) -> FastAPI:
    if max_concurrent_accounts < 1 or max_concurrent_accounts > 32:
        raise ValueError("max_concurrent_accounts_invalid")
    store = SQLiteStore(database_path)
    request_locks = _RequestLockRegistry()
    market_state = MarketState(price_staleness_seconds)
    runtimes = RuntimeManager(store)
    order_processor = OrderProcessor(INSTRUMENTS, price_staleness_seconds)
    market_processor = AccountMarketProcessor(
        store, runtimes, market_state, order_processor,
        max_concurrency=max_concurrent_accounts,
    )
    supabase_client = (
        SupabaseEngineClient(supabase_url, supabase_service_role_key)
        if supabase_url.strip() and supabase_service_role_key.strip()
        else None
    )
    bootstrap = (
        AccountBootstrapService(store, runtimes, supabase_client)
        if supabase_client is not None
        else None
    )
    price_client = (
        PriceFeedClient(
            price_feed_url,
            market_state,
            on_quote=market_processor.notify_quote,
            on_market_state=market_processor.notify_market_state,
            price_feed_token=price_feed_token,
            source_cursors=store.market_source_cursors,
            on_tick_event=lambda quote, event_id, sequence, stream_epoch: (
                market_processor.notify_quote(
                    quote,
                    source_event_id=event_id,
                    source_sequence=sequence,
                    source_stream_epoch=stream_epoch,
                )
            ),
            on_recovery_required=market_processor.mark_external_recovery_required,
            on_recovery_pending=market_processor.mark_external_recovery_pending,
            on_replay_complete=market_processor.complete_symbol_recovery_after_replay,
        )
        if price_feed_url.strip()
        else None
    )
    intake_worker = (
        OrderIntakeWorker(
            store,
            runtimes,
            bootstrap,
            order_processor,
            market_state,
            INSTRUMENTS,
            order_intent_client=supabase_client,
            readiness=lambda: (
                price_client is not None
                and price_client.is_connected
                and price_client.is_handshaken
                and price_client.is_protocol_ready
            ),
            max_concurrency=max_concurrent_accounts,
            symbol_processing_state=lambda symbol: market_processor.symbol_states.get(
                symbol, "RECOVERY_REQUIRED"
            ),
            symbol_pending_ticks=store.pending_market_tick_count,
        )
        if bootstrap is not None
        else None
    )
    outbox_dispatcher = (
        OutboxDispatcher(
            store, supabase_client, runtimes,
            max_concurrency=max_concurrent_accounts,
        )
        if supabase_client is not None
        else None
    )
    account_reconciler = (
        AccountSnapshotReconciler(bootstrap, interval_seconds=2.0)
        if bootstrap is not None
        else None
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.market_state = market_state
        app.state.price_feed_client = price_client
        app.state.market_tick_processor = market_processor
        app.state.order_intake_worker = intake_worker
        app.state.outbox_dispatcher = outbox_dispatcher
        app.state.account_snapshot_reconciler = account_reconciler
        process_lock = SQLiteProcessLock(database_path)
        process_lock.acquire()
        app.state.process_lock = process_lock
        try:
            runtimes.restore_required_runtimes()
            if outbox_dispatcher is not None:
                await outbox_dispatcher.start()
            if price_client is not None:
                await market_processor.start()
                await price_client.start()
                deadline = asyncio.get_running_loop().time() + price_startup_timeout_seconds
                while asyncio.get_running_loop().time() < deadline:
                    report = market_readiness(
                        market_state,
                        price_client,
                        symbol_processing_states=market_processor.symbol_states,
                    )
                    if report["ready"] is True:
                        break
                    await asyncio.sleep(0.1)
            if account_reconciler is not None:
                await account_reconciler.start()
            if intake_worker is not None:
                await intake_worker.start()
            yield
        finally:
            try:
                if intake_worker is not None:
                    await intake_worker.stop()
            finally:
                try:
                    if account_reconciler is not None:
                        await account_reconciler.stop()
                finally:
                    try:
                        if outbox_dispatcher is not None:
                            await outbox_dispatcher.stop()
                    finally:
                        try:
                            if price_client is not None:
                                await price_client.stop()
                                await market_processor.stop()
                        finally:
                            process_lock.release()

    app = FastAPI(title="TrustMoney Engine V3", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "trustmoney-engine-v3"}

    @app.get("/ready")
    def readiness(response: Response) -> dict[str, object]:
        report = market_readiness(
            market_state,
            price_client,
            symbol_processing_states=market_processor.symbol_states,
        )
        report["tick_processing"] = market_processor.metrics
        report["symbol_processing_states"] = market_processor.symbol_states
        report["symbol_tick_metrics"] = market_processor.symbol_metrics
        if market_processor.fatal_error is not None:
            report["ready"] = False
            report["status"] = "processing_degraded"
            report["processing_error"] = market_processor.fatal_error
        if report["ready"] is not True:
            response.status_code = 503
        return report

    @app.post("/internal/v1/order-intents", status_code=202)
    async def accept_order_intent(
        intent: OrderIntent,
        x_worker_token: str | None = Header(default=None),
    ) -> dict[str, str]:
        if x_worker_token is None or not hmac.compare_digest(x_worker_token, worker_token):
            raise HTTPException(status_code=401, detail="unauthorized_worker")

        request_id = str(intent.request_id)
        user_id = str(intent.user_id)
        payload = intent.model_dump(mode="json", exclude_unset=True)

        # The lock is scoped to one idempotency key. It covers receipt creation
        # and the remote reservation so concurrent retries cannot race, while
        # unrelated users/orders continue independently.
        async with request_locks.hold(request_id):
            is_replay = store.has_request_receipt(request_id)

            # A replay returns the original acceptance even if market/readiness
            # changed after the first delivery. Payload/identity are still checked
            # transactionally by accept_request below.
            if not is_replay:
                if intake_worker is None or not intake_worker.is_running:
                    raise HTTPException(status_code=503, detail="order_intake_unavailable")
                if intent.operation == "place_order":
                    symbol_state = market_processor.symbol_states.get(
                        intent.symbol or "", "RECOVERY_REQUIRED"
                    )
                    if symbol_state in {"RECOVERY_REQUIRED", "RECOVERY_PENDING"}:
                        raise HTTPException(
                            status_code=409, detail="market_tick_recovery_required"
                        )
                if intent.operation == "place_order":
                    status = market_state.market_status(intent.symbol or "")
                    if intent.order_type == "market":
                        if status == "closed":
                            raise HTTPException(status_code=409, detail="market_closed")
                        if status != "open":
                            raise HTTPException(
                                status_code=409, detail="market_state_unavailable"
                            )
                    elif status not in {"open", "closed"}:
                        raise HTTPException(
                            status_code=409, detail="market_state_unavailable"
                        )
                if intent.operation in {"close_order", "modify_order", "cancel_order"}:
                    try:
                        runtime = runtimes.get_or_load(user_id)
                        raw_order = next(
                            (item for item in runtime.active_orders
                             if str(item.get("id")) == str(intent.order_id)),
                            None,
                        )
                    except KeyError:
                        raw_order = None
                    if raw_order is not None:
                        order_symbol = str(raw_order.get("symbol", ""))
                        if market_processor.symbol_states.get(
                            order_symbol, "RECOVERY_REQUIRED"
                        ) in {"RECOVERY_REQUIRED", "RECOVERY_PENDING"}:
                            raise HTTPException(
                                status_code=409,
                                detail="market_tick_processing_unavailable_order_mutation_not_allowed",
                            )
                        status = market_state.market_status(order_symbol)
                        if status == "closed":
                            detail = (
                                "market_closed_manual_close_not_allowed"
                                if intent.operation == "close_order"
                                else "market_closed_order_mutation_not_allowed"
                            )
                            raise HTTPException(status_code=409, detail=detail)
                        if status != "open":
                            raise HTTPException(
                                status_code=409, detail="market_state_unavailable"
                            )

            try:
                result = store.accept_request(
                    request_id=request_id,
                    user_id=user_id,
                    operation=intent.operation,
                    payload=payload,
                    now=datetime.now(UTC).isoformat(),
                    order_intent_registered=intent.operation != "place_order",
                )
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

            if intent.operation == "place_order":
                registration_state = store.order_intent_registration_state(request_id)
                if registration_state == 0:
                    if supabase_client is None:
                        raise HTTPException(
                            status_code=503, detail="order_intent_registration_unavailable"
                        )
                    try:
                        reservation = await supabase_client.register_order_intent(payload)
                    except Exception as registration_error:
                        # Keep state=0. The next exact retry or startup reconciliation
                        # can safely retry the same Supabase idempotency key.
                        raise HTTPException(
                            status_code=503, detail="order_intent_registration_unavailable"
                        ) from registration_error
                    if reservation.get("status") not in {"pending", "completed"}:
                        raise HTTPException(
                            status_code=503, detail="order_intent_registration_unavailable"
                        )
                    store.mark_order_intent_registered(request_id)
                elif registration_state not in {1, 2}:
                    raise HTTPException(
                        status_code=409, detail="order_intent_receipt_state_invalid"
                    )

            if intake_worker is not None and intake_worker.is_running:
                intake_worker.notify_new_work()
            return result

    return app

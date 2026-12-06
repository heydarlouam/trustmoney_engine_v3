from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.marketdata.state import MarketState, MarketStatus
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.calculations import validate_quote_freshness
from trustmoney_engine.trading.intake import _order_from_dict, _order_to_dict
from trustmoney_engine.trading.processor import OrderProcessor

logger = logging.getLogger(__name__)


class AccountMarketProcessor:
    """Processes immutable quote/status snapshots with closed-market exceptions."""

    def __init__(
        self,
        store: SQLiteStore,
        runtimes: RuntimeManager,
        market_state: MarketState,
        processor: OrderProcessor,
        *,
        max_queue_size: int = 10_000,
        max_concurrency: int = 16,
    ) -> None:
        if max_queue_size < 1:
            raise ValueError("market_tick_queue_size_must_be_positive")
        if max_concurrency < 1 or max_concurrency > 32:
            raise ValueError("market_account_concurrency_invalid")
        self.max_concurrency = max_concurrency
        self.store = store
        self.runtimes = runtimes
        self.market_state = market_state
        self.processor = processor
        self._queue_capacity_warning = max_queue_size
        self._queue: asyncio.Queue[
            tuple[dict[str, MarketQuote], dict[str, MarketStatus]]
        ] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._fatal_error: str | None = None
        self._last_error: str | None = None
        self._committed_accounts = 0
        self._skipped_accounts = 0
        self._committed_transitions = 0

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def fatal_error(self) -> str | None:
        return self._fatal_error

    @property
    def last_error(self) -> str | None:
        return self._last_error

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    @property
    def metrics(self) -> dict[str, int]:
        return {
            "committed_accounts": self._committed_accounts,
            "skipped_accounts": self._skipped_accounts,
            "committed_transitions": self._committed_transitions,
        }

    def notify_quote(self, quote: MarketQuote) -> None:
        """Capture an immutable quote-set snapshot for ordered tick processing."""
        if self._stopping:
            return
        self.store.save_market_valuation(
            quote,
            (quote.engine_received_at or datetime.now(UTC)).isoformat(),
        )
        snapshot = (
            self.market_state.snapshot(),
            self.market_state.market_states_snapshot(),
        )
        # The queue is intentionally lossless/unbounded: dropping a tick can
        # miss a transient SL/TP or pending trigger. max_queue_size is a
        # pressure threshold for observability, never a fail-stop condition.
        self._queue.put_nowait(snapshot)
        if self._queue.qsize() >= self._queue_capacity_warning:
            logger.warning(
                "market_tick_queue_backlog",
                extra={
                    "queue_depth": self._queue.qsize(),
                    "warning_threshold": self._queue_capacity_warning,
                    "symbol": quote.symbol,
                },
            )

    async def start(self) -> None:
        if self.is_running:
            raise RuntimeError("market_tick_processor_already_started")
        self._stopping = False
        self._task = asyncio.create_task(self._run(), name="trustmoney-market-tick-processor")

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
            snapshot = await self._queue.get()
            try:
                quotes, market_states = snapshot
                await self.process_snapshot(quotes, market_states=market_states)
                self._last_error = None
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # A bad snapshot must not terminate the long-lived market loop.
                # The next immutable snapshot gets an independent attempt.
                self._last_error = f"{type(exc).__name__}:{exc}"
                logger.exception(
                    "market_tick_processing_failed_continuing",
                    extra={"error_type": type(exc).__name__},
                )
            finally:
                self._queue.task_done()

    async def process_snapshot(
        self,
        quotes: dict[str, MarketQuote],
        *,
        now: datetime | None = None,
        market_states: dict[str, MarketStatus] | None = None,
    ) -> dict[str, int]:
        current_time = now or datetime.now(UTC)
        status_snapshot = market_states or self.market_state.market_states_snapshot()
        user_ids = self.store.list_users_with_active_orders()
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def process_account(user_id: str) -> dict[str, int]:
            # The per-account async lock protects the complete snapshot lifecycle.
            # CPU-bound valuation and synchronous SQLite work run in bounded
            # worker threads; SQLite still serializes write transactions safely.
            async with semaphore, self.runtimes.account_lock(user_id):
                thread_work = asyncio.create_task(
                    asyncio.to_thread(
                        self._process_account_snapshot_locked,
                        user_id,
                        quotes,
                        status_snapshot,
                        current_time,
                    )
                )
                try:
                    return await asyncio.shield(thread_work)
                except asyncio.CancelledError:
                    # Cancelling an asyncio wrapper cannot stop an executing
                    # OS thread. Wait for its SQLite transaction to finish before
                    # releasing the account lock or allowing Engine shutdown.
                    await thread_work
                    raise

        results = await asyncio.gather(
            *(process_account(user_id) for user_id in user_ids),
            return_exceptions=True,
        )
        committed = 0
        skipped = 0
        transitions_count = 0
        for user_id, result in zip(user_ids, results, strict=True):
            if isinstance(result, asyncio.CancelledError):
                raise result
            if isinstance(result, BaseException):
                skipped += 1
                self._last_error = f"{type(result).__name__}:{result}"
                logger.error(
                    "market_account_processing_failed_continuing",
                    exc_info=(type(result), result, result.__traceback__),
                    extra={"user_id": user_id, "error_type": type(result).__name__},
                )
                continue
            committed += result["committed_accounts"]
            skipped += result["skipped_accounts"]
            transitions_count += result["committed_transitions"]
        self._committed_accounts += committed
        self._skipped_accounts += skipped
        self._committed_transitions += transitions_count
        return {
            "committed_accounts": committed,
            "skipped_accounts": skipped,
            "committed_transitions": transitions_count,
        }

    def _process_account_snapshot_locked(
        self,
        user_id: str,
        quotes: dict[str, MarketQuote],
        market_states: dict[str, MarketStatus],
        current_time: datetime,
    ) -> dict[str, int]:
        committed = 0
        skipped = 0
        transitions_count = 0
        runtime = self.runtimes.get_or_load(user_id)
        raw_orders = runtime.active_orders
        if not raw_orders:
            return {
                "committed_accounts": 0,
                "skipped_accounts": 0,
                "committed_transitions": 0,
            }

        orders = tuple(_order_from_dict(item) for item in raw_orders)
        open_symbols = {order.symbol for order in orders if order.status == "open"}
        pending_symbols = {order.symbol for order in orders if order.status == "pending"}
        stored_quotes = self.store.load_market_valuations()
        account_quotes: dict[str, MarketQuote] = {}
        closed_symbols: set[str] = set()
        blocked_symbols: set[str] = set()
        liquidation_blocked_symbols: set[str] = set()
        quotes_ready = True

        # Open positions always need a complete mark for account valuation.
        # A persisted last-known quote can provide that mark, but never execution.
        for symbol in open_symbols:
            status = market_states.get(symbol, "unknown")
            live_quote = quotes.get(symbol)
            stored_quote = stored_quotes.get(symbol)
            same_persisted_mark = (
                live_quote is not None
                and stored_quote is not None
                and live_quote.received_at == stored_quote.received_at
                and live_quote.timestamp == stored_quote.timestamp
                and live_quote.bid == stored_quote.bid
                and live_quote.ask == stored_quote.ask
                and live_quote.source == stored_quote.source
            )
            live_quote_is_latest = (
                live_quote is not None
                and (
                    stored_quote is None
                    or live_quote.received_at > stored_quote.received_at
                    or same_persisted_mark
                )
            )
            latest_known_quote = (
                live_quote if live_quote_is_latest else stored_quote
            )
            valuation_quote: MarketQuote | None = None
            if status == "closed":
                closed_symbols.add(symbol)
                blocked_symbols.add(symbol)
                valuation_quote = latest_known_quote
            elif status == "open" and live_quote is not None and live_quote_is_latest:
                try:
                    validate_quote_freshness(
                        live_quote, self.processor.quote_staleness_seconds, current_time
                    )
                    valuation_quote = live_quote
                except ValueError:
                    blocked_symbols.add(symbol)
                    liquidation_blocked_symbols.add(symbol)
                    valuation_quote = latest_known_quote
            else:
                blocked_symbols.add(symbol)
                liquidation_blocked_symbols.add(symbol)
                valuation_quote = latest_known_quote

            if valuation_quote is None:
                quotes_ready = False
                break
            account_quotes[symbol] = valuation_quote

        if not quotes_ready:
            skipped += 1
            return {
                "committed_accounts": committed,
                "skipped_accounts": skipped,
                "committed_transitions": transitions_count,
            }

        # Pending orders do not contribute floating PnL. They need a quote only
        # when their own symbol is currently tradable and the quote is fresh.
        for symbol in pending_symbols:
            if symbol in open_symbols:
                continue
            status = market_states.get(symbol, "unknown")
            live_quote = quotes.get(symbol)
            if status == "closed":
                closed_symbols.add(symbol)
                blocked_symbols.add(symbol)
                continue
            if status != "open" or live_quote is None:
                blocked_symbols.add(symbol)
                continue
            try:
                validate_quote_freshness(
                    live_quote, self.processor.quote_staleness_seconds, current_time
                )
            except ValueError:
                blocked_symbols.add(symbol)
                continue
            account_quotes[symbol] = live_quote

        # Equity <= 0 takes precedence over SL/TP and pending fills.
        provisional_equity = self.processor.current_equity(
            snapshot=runtime.account_snapshot,
            orders=orders,
            quotes=account_quotes,
            now=current_time,
            closed_symbols=closed_symbols | liquidation_blocked_symbols,
        )
        if provisional_equity <= 0:
            if liquidation_blocked_symbols:
                skipped += 1
                return {
                    "committed_accounts": committed,
                    "skipped_accounts": skipped,
                    "committed_transitions": transitions_count,
                }
            liquidation_quotes = {
                symbol: account_quotes[symbol] for symbol in open_symbols
            }
            liquidation_closed_symbols = closed_symbols & open_symbols
            liquidation_id = str(uuid4())
            liquidation_request_id = str(uuid4())
            liquidation = self.processor.liquidate_account(
                snapshot=runtime.account_snapshot,
                orders=orders,
                quotes=liquidation_quotes,
                liquidation_id=liquidation_id,
                now=current_time,
                closed_symbols=liquidation_closed_symbols,
            )
            if liquidation is None:
                raise RuntimeError("liquidation_equity_decision_changed")
            account_version, local_version = self.store.account_versions(user_id)
            changed_orders = [_order_to_dict(order) for order in liquidation.orders]
            numeric_snapshot = {
                key: (None if value is None else Decimal(str(value)))
                for key, value in liquidation.account_snapshot.items()
                if key in {
                    "balance", "equity", "floating_pnl", "used_margin",
                    "free_margin", "pending_margin", "margin_level",
                }
            }
            price_provenance = {
                symbol: {
                    "market_state": "closed" if symbol in liquidation_closed_symbols else "open",
                    "price_basis": (
                        "last_known_closed_market"
                        if symbol in liquidation_closed_symbols else "live_market"
                    ),
                    "bid": quote.bid,
                    "ask": quote.ask,
                    "quote_timestamp": quote.timestamp.isoformat(),
                    "worker_received_at": quote.received_at.isoformat(),
                    "engine_received_at": (
                        quote.engine_received_at.isoformat()
                        if quote.engine_received_at is not None else None
                    ),
                    "source": quote.source,
                }
                for symbol, quote in liquidation_quotes.items()
            }
            sync_payload = {
                "request_id": liquidation_request_id,
                "user_id": user_id,
                "account_id": str(runtime.account_snapshot["id"]),
                "expected_account_version": account_version
                + self.store.pending_outbox_count(user_id),
                "liquidation_id": liquidation_id,
                "orders": changed_orders,
                "account_snapshot": numeric_snapshot,
                "price_provenance": price_provenance,
            }
            did_commit = self.store.commit_liquidation(
                user_id=user_id,
                account_id=str(runtime.account_snapshot["id"]),
                account_snapshot=liquidation.account_snapshot,
                expected_account_version=account_version,
                expected_local_version=local_version,
                new_local_version=local_version + 1,
                changed_orders=changed_orders,
                request_id=liquidation_request_id,
                liquidation_id=liquidation_id,
                sync_payload=sync_payload,
                now=current_time.isoformat(),
            )
            if did_commit:
                self.runtimes.refresh(user_id)
                committed += 1
                transitions_count += 1
            return {
                "committed_accounts": committed,
                "skipped_accounts": skipped,
                "committed_transitions": transitions_count,
            }

        decision = self.processor.evaluate_quotes(
            snapshot=runtime.account_snapshot,
            orders=orders,
            quotes=account_quotes,
            now=current_time,
            closed_symbols=closed_symbols,
            blocked_symbols=blocked_symbols,
        )
        old_by_id = {order.id: order for order in orders}
        changed_orders = [
            _order_to_dict(order)
            for order in decision.orders
            if old_by_id[order.id] != order
        ]
        if decision.account_snapshot == runtime.account_snapshot and not changed_orders:
            return {
                "committed_accounts": committed,
                "skipped_accounts": skipped,
                "committed_transitions": transitions_count,
            }

        account_version, local_version = self.store.account_versions(user_id)
        pending_sync_count = self.store.pending_outbox_count(user_id)
        sync_events: list[dict[str, Any]] = []
        for index, transition in enumerate(decision.transitions):
            request_id = str(uuid4())
            is_pending_fill = transition.reason == "pending_filled"
            rpc_event_type = {
                "pending_filled": "pending_fill",
                "pending_fill_insufficient_margin": "reject_pending_order",
                "stop_loss": "close_order",
                "take_profit": "close_order",
                "manual_close": "close_order",
                "manual_cancel": "cancel_order",
                "protection_modified": "modify_order",
                "market_opened": "place_order",
                "pending_accepted": "place_order",
            }.get(transition.reason)
            if rpc_event_type is None:
                raise ValueError("unsupported_market_transition_sync")
            event_type = "sync_pending_fill" if is_pending_fill else "sync_order"
            order_payload = _order_to_dict(transition.order)
            transition_snapshot = transition.account_snapshot or decision.account_snapshot
            numeric_snapshot = {
                key: (None if value is None else Decimal(str(value)))
                for key, value in transition_snapshot.items()
                if key in {
                    "balance", "equity", "floating_pnl", "used_margin",
                    "free_margin", "pending_margin", "margin_level",
                }
            }
            sync_payload = {
                "request_id": request_id,
                "event_type": rpc_event_type,
                "user_id": user_id,
                "account_id": transition.order.account_id,
                "expected_account_version": account_version + pending_sync_count + index,
                "local_version": local_version + index + 1,
                "account_snapshot": numeric_snapshot,
                "order": order_payload,
                "reason": transition.reason,
            }
            sync_events.append({
                "request_id": request_id,
                "event_type": event_type,
                "payload": sync_payload,
            })

        new_local_version = local_version + max(1, len(sync_events))
        did_commit = self.store.commit_market_tick(
            user_id=user_id,
            account_id=str(runtime.account_snapshot["id"]),
            account_snapshot=decision.account_snapshot,
            expected_account_version=account_version,
            expected_local_version=local_version,
            new_local_version=new_local_version,
            changed_orders=changed_orders,
            sync_events=sync_events,
            now=current_time.isoformat(),
        )
        if did_commit:
            self.runtimes.refresh(user_id)
            committed += 1
            transitions_count += len(sync_events)

        return {
            "committed_accounts": committed,
            "skipped_accounts": skipped,
            "committed_transitions": transitions_count,
        }

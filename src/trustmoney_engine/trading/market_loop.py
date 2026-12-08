from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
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
        backlog_warning_threshold: int = 10_000,
        max_concurrency: int = 16,
    ) -> None:
        if backlog_warning_threshold < 1:
            raise ValueError("market_tick_backlog_warning_threshold_invalid")
        if max_concurrency < 1 or max_concurrency > 32:
            raise ValueError("market_account_concurrency_invalid")
        self.max_concurrency = max_concurrency
        self.store = store
        self.runtimes = runtimes
        self.market_state = market_state
        self.processor = processor
        self._backlog_warning_threshold = backlog_warning_threshold
        self._symbols = ("XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30")
        self._wakeups = {symbol: asyncio.Event() for symbol in self._symbols}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._coherent_wakeup = asyncio.Event()
        self._coherent_task: asyncio.Task[None] | None = None
        self._stopping = False
        self._fatal_error: str | None = None
        self._last_error: str | None = None
        self._processing_failures_by_task: dict[asyncio.Task[Any], int] = {}
        self._pending_ticks = 0
        self._symbol_states = {symbol: "LIVE" for symbol in self._symbols}
        self._pending_recovery_reasons: dict[str, str] = {}
        self._recovery_finalization_requested: set[str] = set()
        self._symbol_metrics = {
            symbol: {
                "processed_ticks": 0,
                "failed_attempts": 0,
                "last_processing_ms": 0.0,
                "max_processing_ms": 0.0,
            }
            for symbol in self._symbols
        }
        self._coherent_snapshot_pending = False
        self._coherent_snapshot_lock = asyncio.Lock()
        self._committed_accounts = 0
        self._skipped_accounts = 0
        self._committed_transitions = 0

    @property
    def is_running(self) -> bool:
        symbol_running = any(not task.done() for task in self._tasks.values())
        coherent_running = (
            self._coherent_task is not None and not self._coherent_task.done()
        )
        return symbol_running or coherent_running

    @property
    def fatal_error(self) -> str | None:
        return self._fatal_error

    @property
    def last_error(self) -> str | None:
        return self._last_error

    @property
    def queue_depth(self) -> int:
        try:
            return self.store.pending_market_tick_count()
        except (sqlite3.Error, OSError):
            return self._pending_ticks

    @property
    def symbol_states(self) -> dict[str, str]:
        # Keep API/readiness inspection in-memory; journal gaps are detected by
        # the owning symbol consumer and durably promoted to recovery-required.
        return dict(self._symbol_states)

    @property
    def symbol_metrics(self) -> dict[str, dict[str, int | float | str]]:
        try:
            backlog = self.store.market_tick_backlog()
        except (sqlite3.Error, OSError, ValueError):
            backlog = {}
        result: dict[str, dict[str, int | float | str]] = {}
        states = self.symbol_states
        for symbol in self._symbols:
            values = self._symbol_metrics[symbol]
            queue = backlog.get(symbol, {})
            result[symbol] = {
                "state": states[symbol],
                "pending_ticks": int(queue.get("pending_ticks", 0)),
                "oldest_age_seconds": float(queue.get("oldest_age_seconds", 0.0)),
                "journal_gap": int(queue.get("journal_gap", 0)),
                **values,
            }
        return result

    @property
    def metrics(self) -> dict[str, int]:
        return {
            "committed_accounts": self._committed_accounts,
            "skipped_accounts": self._skipped_accounts,
            "committed_transitions": self._committed_transitions,
            "pending_ticks": self.queue_depth,
            "backpressured_symbols": sum(
                state == "BACKPRESSURED" for state in self.symbol_states.values()
            ),
            "recovery_required_symbols": sum(
                state == "RECOVERY_REQUIRED" for state in self.symbol_states.values()
            ),
            "recovery_pending_symbols": sum(
                state == "RECOVERY_PENDING" for state in self.symbol_states.values()
            ),
        }

    async def _mark_symbol_recovery_required(
        self, symbol: str, reason: str, occurred_at: str
    ) -> None:
        try:
            await asyncio.to_thread(
                self.store.mark_market_tick_recovery_required,
                symbol,
                reason,
                occurred_at,
            )
        except (sqlite3.Error, OSError, ValueError):
            # Keep the symbol fail-closed even if its durable marker cannot be
            # committed; emit a critical alert so operators can repair storage.
            self._symbol_states[symbol] = "RECOVERY_REQUIRED"
            self._last_error = "market_tick_recovery_marker_persist_failed"
            self._coherent_snapshot_pending = True
            self._coherent_wakeup.set()
            wakeup = self._wakeups.get(symbol)
            if wakeup is not None:
                wakeup.set()
            logger.critical(
                "market_tick_recovery_marker_persist_failed",
                extra={"symbol": symbol},
                exc_info=True,
            )
            return
        self._pending_recovery_reasons.pop(symbol, None)
        self._recovery_finalization_requested.discard(symbol)
        self._symbol_states[symbol] = "RECOVERY_REQUIRED"
        self._last_error = reason
        self._coherent_snapshot_pending = True
        self._coherent_wakeup.set()
        wakeup = self._wakeups.get(symbol)
        if wakeup is not None:
            wakeup.set()

    async def notify_quote(
        self,
        quote: MarketQuote,
        *,
        source_event_id: str | None = None,
        source_sequence: int | None = None,
        source_stream_epoch: int | None = None,
    ) -> bool:
        """Persist a quote before waking its independent per-symbol consumer.

        Worker protocol-v1 events carry source identity. The source cursor and
        local Tick journal are committed together before the caller may ACK.
        An exact durable source duplicate returns True so the caller may ACK it
        again without appending a second local Tick.
        """
        is_source_event = source_event_id is not None
        if self._stopping:
            if is_source_event:
                raise RuntimeError("market_tick_processor_stopping")
            return False
        now = (quote.engine_received_at or datetime.now(UTC)).isoformat()
        if quote.engine_received_at is None:
            try:
                await asyncio.to_thread(self.store.save_market_valuation, quote, now)
            except Exception as exc:
                reason = f"{type(exc).__name__}:{exc}"
                await self._mark_symbol_recovery_required(
                    quote.symbol, reason, now
                )
                logger.exception(
                    "closed_market_valuation_persist_failed",
                    extra={"symbol": quote.symbol, "error_type": type(exc).__name__},
                )
                return False
            self._coherent_snapshot_pending = True
            self._coherent_wakeup.set()
            return True
        if (
            self._symbol_states.get(quote.symbol)
            in {"RECOVERY_REQUIRED", "RECOVERY_PENDING"}
            and not is_source_event
        ):
            return False
        wakeup = self._wakeups.get(quote.symbol)
        if wakeup is None:
            raise ValueError("unsupported_market_tick_symbol")
        previous_symbol_state = self._symbol_states.get(quote.symbol, "LIVE")
        if previous_symbol_state not in {
            "RECOVERY_REQUIRED", "RECOVERY_PENDING"
        }:
            self._symbol_states[quote.symbol] = "INGESTING"
        try:
            # The Worker event's marketState=open is its arrival-time fact.
            # A later local close/disconnect must not rewrite a retained
            # pre-close event as a closed-market execution event.
            market_status = (
                "open" if is_source_event
                else self.market_state.market_status(quote.symbol)
            )
            sequence = await asyncio.to_thread(
                self.store.append_market_tick,
                quote,
                now,
                market_status,
                source_event_id,
                source_sequence,
                source_stream_epoch,
            )
        except Exception as exc:
            reason = f"{type(exc).__name__}:{exc}"
            await self._mark_symbol_recovery_required(
                quote.symbol, reason, now
            )
            logger.exception(
                "market_tick_durable_ingest_failed",
                extra={"symbol": quote.symbol, "error_type": type(exc).__name__},
            )
            if is_source_event:
                raise RuntimeError("market_tick_durable_ingest_failed") from exc
            return False
        if sequence is None:
            # Exact source replay: the durable source cursor proves that this
            # event was already appended. Do not create a second local Tick.
            if self._symbol_states.get(quote.symbol) == "INGESTING":
                self._symbol_states[quote.symbol] = (
                    previous_symbol_state
                    if previous_symbol_state in {
                        "BACKPRESSURED", "REPLAYING", "RECOVERY_PENDING"
                    }
                    else "LIVE"
                )
            # The exact source identity/payload is already durable. Returning
            # True lets the protocol client ACK this at-least-once duplicate.
            return is_source_event
        if self._symbol_states.get(quote.symbol) == "INGESTING":
            self._symbol_states[quote.symbol] = (
                previous_symbol_state
                if previous_symbol_state in {
                    "BACKPRESSURED", "REPLAYING", "RECOVERY_PENDING"
                }
                else "LIVE"
            )
        self._pending_ticks += 1
        self._coherent_snapshot_pending = True
        self._coherent_wakeup.set()
        wakeup.set()
        if self._pending_ticks >= self._backlog_warning_threshold:
            logger.warning(
                "market_tick_durable_backlog",
                extra={
                    "pending_ticks": self._pending_ticks,
                    "warning_threshold": self._backlog_warning_threshold,
                    "symbol": quote.symbol,
                },
            )
        return True

    async def mark_external_recovery_pending(
        self, symbol: str, reason: str
    ) -> None:
        """Block new work while allowing the retained, accepted Tick prefix to drain."""
        if symbol not in self._wakeups:
            raise ValueError("unsupported_market_tick_symbol")
        current_state = self._symbol_states.get(symbol, "LIVE")
        if current_state == "RECOVERY_REQUIRED":
            try:
                persisted = await asyncio.to_thread(
                    self.store.market_tick_recovery_required_symbols
                )
            except (sqlite3.Error, OSError, ValueError):
                return
            existing_reason = persisted.get(symbol)
            replayable_reasons = {
                "upstream_feed_disconnected",
                "worker_restart_during_active_feed",
                "unacknowledged_retention_limit_reached",
                "durable_tick_append_failed",
                "tick_journal_state_unavailable",
                "upstream_feed_disconnected_without_replay",
            }
            if existing_reason not in replayable_reasons:
                return
            await asyncio.to_thread(
                self.store.clear_market_tick_recovery, symbol
            )
            self._recovery_finalization_requested.discard(symbol)
        self._pending_recovery_reasons[symbol] = reason
        self._symbol_states[symbol] = "RECOVERY_PENDING"
        self._wakeups[symbol].set()
        self._coherent_snapshot_pending = True
        self._coherent_wakeup.set()

    async def mark_external_recovery_required(
        self, symbol: str, reason: str
    ) -> None:
        """Promote a symbol to terminal recovery after its durable Tick prefix drains."""
        if symbol not in self._wakeups:
            raise ValueError("unsupported_market_tick_symbol")
        current_state = self._symbol_states.get(symbol, "LIVE")
        if current_state == "RECOVERY_REQUIRED":
            return
        self._pending_recovery_reasons[symbol] = reason
        self._recovery_finalization_requested.add(symbol)
        pending = await asyncio.to_thread(
            self.store.pending_market_tick_count, symbol
        )
        if pending > 0:
            self._symbol_states[symbol] = "RECOVERY_PENDING"
            self._wakeups[symbol].set()
            self._coherent_snapshot_pending = True
            self._coherent_wakeup.set()
            return
        await self._mark_symbol_recovery_required(
            symbol, reason, datetime.now(UTC).isoformat()
        )

    async def notify_market_state(self, symbol: str, status: MarketStatus) -> None:
        """Wake only the affected symbol lane and reconsider coherent valuation."""
        wakeup = self._wakeups.get(symbol)
        if wakeup is None:
            return
        current_state = self._symbol_states.get(symbol, "LIVE")
        if status == "unknown" and current_state != "RECOVERY_REQUIRED":
            try:
                requires_replay = await asyncio.to_thread(
                    self.store.market_symbol_requires_replay, symbol
                )
            except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
                await self._mark_symbol_recovery_required(
                    symbol,
                    f"feed_continuity_state_unavailable:{type(exc).__name__}",
                    datetime.now(UTC).isoformat(),
                )
            else:
                if requires_replay:
                    await self.mark_external_recovery_pending(
                        symbol, "upstream_feed_disconnected_without_replay"
                    )
                elif current_state not in {
                    "BACKPRESSURED", "REPLAYING", "INGESTING", "RECOVERY_PENDING"
                }:
                    self._symbol_states[symbol] = "FEED_UNAVAILABLE"
        elif status == "closed" and current_state == "FEED_UNAVAILABLE":
            # A confirmed closed market is a known state only when there is no
            # existing Tick/order history that requires continuity replay.
            self._symbol_states[symbol] = "LIVE"
        # An open status alone never clears RECOVERY_REQUIRED. A durable live
        # Tick may establish a first baseline only when no prior work can be lost.
        self._coherent_snapshot_pending = True
        self._coherent_wakeup.set()
        wakeup.set()

    async def complete_symbol_recovery_after_replay(self, symbol: str) -> None:
        """Resume a symbol only after its upstream continuity replay is verified."""
        wakeup = self._wakeups.get(symbol)
        if wakeup is None:
            raise ValueError("unsupported_market_tick_symbol")
        await asyncio.to_thread(self.store.clear_market_tick_recovery, symbol)
        self._pending_recovery_reasons.pop(symbol, None)
        self._recovery_finalization_requested.discard(symbol)
        pending = await asyncio.to_thread(
            self.store.pending_market_tick_count, symbol
        )
        self._symbol_states[symbol] = "REPLAYING" if pending else "LIVE"
        wakeup.set()

    async def start(self) -> None:
        if self.is_running:
            raise RuntimeError("market_tick_processor_already_started")
        self._stopping = False
        self._pending_ticks = await asyncio.to_thread(
            self.store.pending_market_tick_count
        )
        recovery_symbols = await asyncio.to_thread(
            self.store.market_tick_recovery_required_symbols
        )
        for symbol, reason in recovery_symbols.items():
            if symbol in self._symbol_states:
                self._symbol_states[symbol] = "RECOVERY_REQUIRED"
                self._last_error = f"recovery_required:{reason}"
        for symbol in self._symbols:
            if await asyncio.to_thread(self.store.pending_market_tick_count, symbol):
                self._wakeups[symbol].set()
                if self._symbol_states[symbol] != "RECOVERY_REQUIRED":
                    self._symbol_states[symbol] = "REPLAYING"
            self._tasks[symbol] = asyncio.create_task(
                self._run_symbol(symbol),
                name=f"trustmoney-market-tick-{symbol.lower()}",
            )
        self._coherent_snapshot_pending = True
        self._coherent_task = asyncio.create_task(
            self._run_coherent(), name="trustmoney-market-coherent-snapshot"
        )
        self._coherent_wakeup.set()
        for wakeup in self._wakeups.values():
            wakeup.set()

    async def stop(self) -> None:
        self._stopping = True
        for wakeup in self._wakeups.values():
            wakeup.set()
        tasks = list(self._tasks.values())
        if self._coherent_task is not None:
            tasks.append(self._coherent_task)
        self._coherent_wakeup.set()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._coherent_task = None

    async def _run_symbol(self, symbol: str) -> None:
        wakeup = self._wakeups[symbol]
        retry_delay = 0.1
        while not self._stopping:
            if self._stopping:
                break
            if self._symbol_states[symbol] == "RECOVERY_REQUIRED":
                wakeup.clear()
                if self._stopping:
                    break
                if self._symbol_states[symbol] != "RECOVERY_REQUIRED":
                    continue
                await wakeup.wait()
                continue
            try:
                event = await asyncio.to_thread(self.store.next_market_tick_event, symbol)
            except (sqlite3.Error, OSError, ValueError, ArithmeticError) as exc:
                self._symbol_metrics[symbol]["failed_attempts"] += 1
                if isinstance(exc, (ValueError, ArithmeticError)):
                    await self._mark_symbol_recovery_required(
                        symbol, f"{type(exc).__name__}:{exc}", datetime.now(UTC).isoformat()
                    )
                else:
                    self._symbol_states[symbol] = "BACKPRESSURED"
                    self._last_error = f"{type(exc).__name__}:{exc}"
                logger.exception(
                    "market_tick_journal_read_failed",
                    extra={"symbol": symbol, "error_type": type(exc).__name__},
                )
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 2.0)
                continue
            if event is None:
                wakeup.clear()
                # Recheck after clearing to close the producer/consumer wakeup race.
                try:
                    event = await asyncio.to_thread(
                        self.store.next_market_tick_event, symbol
                    )
                except (sqlite3.Error, OSError, ValueError, ArithmeticError) as exc:
                    self._symbol_metrics[symbol]["failed_attempts"] += 1
                    if isinstance(exc, (ValueError, ArithmeticError)):
                        await self._mark_symbol_recovery_required(
                            symbol, f"{type(exc).__name__}:{exc}", datetime.now(UTC).isoformat()
                        )
                    else:
                        self._symbol_states[symbol] = "BACKPRESSURED"
                        self._last_error = f"{type(exc).__name__}:{exc}"
                    logger.exception(
                        "market_tick_journal_read_failed",
                        extra={"symbol": symbol, "error_type": type(exc).__name__},
                    )
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2, 2.0)
                    continue
                if event is None:
                    pending_count = await asyncio.to_thread(
                        self.store.pending_market_tick_count, symbol
                    )
                    if (
                        self._symbol_states[symbol] == "RECOVERY_PENDING"
                        and symbol in self._recovery_finalization_requested
                    ):
                        reason = self._pending_recovery_reasons.get(symbol)
                        if pending_count == 0 and reason is not None:
                            await self._mark_symbol_recovery_required(
                                symbol, reason, datetime.now(UTC).isoformat()
                            )
                            continue
                        if pending_count > 0:
                            # A Tick may be appended after the second journal read
                            # but before this count. Re-read the authoritative journal
                            # before declaring a sequence gap.
                            wakeup.set()
                            await asyncio.sleep(0)
                            continue
                    elif (
                        self._symbol_states[symbol] in {"BACKPRESSURED", "REPLAYING"}
                        and pending_count == 0
                    ):
                        self._symbol_states[symbol] = "LIVE"
                    if self._stopping:
                        break
                    await wakeup.wait()
                    continue
            sequence, quote, event_market_state = event
            processing_started = time.perf_counter()
            try:
                if event_market_state != "open":
                    await self._mark_symbol_recovery_required(
                        symbol,
                        "market_tick_event_market_state_invalid",
                        datetime.now(UTC).isoformat(),
                    )
                    continue
                status_snapshot = self.market_state.market_states_snapshot()
                # Preserve the market state captured when this tick entered the
                # durable journal. A later close/disconnect must not erase a
                # valid pre-close event that is still waiting in this lane.
                status_snapshot[symbol] = "open"
                quotes = await asyncio.to_thread(self.store.load_market_valuations)
                quotes[symbol] = quote
                snapshot_result = await self.process_snapshot(
                    quotes,
                    now=datetime.now(UTC),
                    market_states=status_snapshot,
                    processing_symbol=symbol,
                )
                current_task = asyncio.current_task()
                failures = (
                    self._processing_failures_by_task.pop(current_task, 0)
                    if current_task is not None else 0
                )
                if failures:
                    raise RuntimeError("market_tick_account_processing_incomplete")
                if snapshot_result["skipped_accounts"]:
                    raise RuntimeError("market_tick_account_valuation_incomplete")
                await asyncio.to_thread(
                    self.store.mark_market_tick_processed, symbol, sequence
                )
                elapsed_ms = (time.perf_counter() - processing_started) * 1000
                symbol_metrics = self._symbol_metrics[symbol]
                symbol_metrics["processed_ticks"] += 1
                symbol_metrics["last_processing_ms"] = elapsed_ms
                symbol_metrics["max_processing_ms"] = max(
                    float(symbol_metrics["max_processing_ms"]), elapsed_ms
                )
                self._pending_ticks = max(0, self._pending_ticks - 1)
                remaining_symbol_ticks = await asyncio.to_thread(
                    self.store.pending_market_tick_count, symbol
                )
                if remaining_symbol_ticks == 0:
                    if (
                        self._symbol_states[symbol] == "RECOVERY_PENDING"
                        and symbol in self._recovery_finalization_requested
                    ):
                        wakeup.set()
                    elif self._symbol_states[symbol] != "RECOVERY_PENDING":
                        self._symbol_states[symbol] = "LIVE"
                elif self._symbol_states[symbol] not in {
                    "REPLAYING", "RECOVERY_PENDING"
                }:
                    # A normal durable backlog is not itself a capacity failure.
                    self._symbol_states[symbol] = "LIVE"
                if not any(
                    state in {
                        "BACKPRESSURED", "RECOVERY_PENDING", "RECOVERY_REQUIRED"
                    }
                    for state in self._symbol_states.values()
                ):
                    self._last_error = None
                retry_delay = 0.1
                # Re-evaluate accounts using an atomic quote cut. Accounts
                # exposed to another backlogged symbol are blocked individually.
                self._coherent_snapshot_pending = True
                self._coherent_wakeup.set()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if self._symbol_states[symbol] == "RECOVERY_REQUIRED":
                    continue
                elapsed_ms = (time.perf_counter() - processing_started) * 1000
                symbol_metrics = self._symbol_metrics[symbol]
                symbol_metrics["failed_attempts"] += 1
                symbol_metrics["last_processing_ms"] = elapsed_ms
                symbol_metrics["max_processing_ms"] = max(
                    float(symbol_metrics["max_processing_ms"]), elapsed_ms
                )
                self._symbol_states[symbol] = "BACKPRESSURED"
                self._last_error = f"{type(exc).__name__}:{exc}"
                logger.exception(
                    "market_tick_processing_failed_retrying",
                    extra={
                        "symbol": symbol,
                        "sequence": sequence,
                        "error_type": type(exc).__name__,
                    },
                )
                if self._stopping:
                    return
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 2.0)

    async def _run_coherent(self) -> None:
        while not self._stopping:
            await self._coherent_wakeup.wait()
            self._coherent_wakeup.clear()
            if self._stopping:
                return
            await self._process_coherent_snapshot()
            if self._coherent_snapshot_pending and not self._stopping:
                await asyncio.sleep(0.25)
                self._coherent_wakeup.set()

    async def _process_coherent_snapshot(self) -> None:
        async with self._coherent_snapshot_lock:
            if self._stopping or not self._coherent_snapshot_pending:
                return
            try:
                quotes, backlogged_symbols = await asyncio.to_thread(
                    self.store.load_coherent_market_valuations
                )
                snapshot_result = await self.process_snapshot(
                    quotes,
                    market_states=self.market_state.market_states_snapshot(),
                    now=datetime.now(UTC),
                    backlogged_symbols=backlogged_symbols,
                )
                current_task = asyncio.current_task()
                failures = (
                    self._processing_failures_by_task.pop(current_task, 0)
                    if current_task is not None else 0
                )
                self._coherent_snapshot_pending = (
                    failures > 0 or snapshot_result["skipped_accounts"] > 0
                )
                if self._coherent_snapshot_pending:
                    logger.warning(
                        "market_tick_coherent_snapshot_incomplete",
                        extra={
                            "failed_accounts": failures,
                            "skipped_accounts": snapshot_result["skipped_accounts"],
                        },
                    )
                elif not any(
                    state in {"BACKPRESSURED", "RECOVERY_REQUIRED"}
                    for state in self._symbol_states.values()
                ):
                    self._last_error = None
            except Exception as exc:
                self._coherent_snapshot_pending = True
                self._last_error = f"{type(exc).__name__}:{exc}"
                logger.exception(
                    "market_tick_coherent_snapshot_failed",
                    extra={"error_type": type(exc).__name__},
                )


    async def process_snapshot(
        self,
        quotes: dict[str, MarketQuote],
        *,
        now: datetime | None = None,
        market_states: dict[str, MarketStatus] | None = None,
        processing_symbol: str | None = None,
        backlogged_symbols: set[str] | frozenset[str] | None = None,
    ) -> dict[str, int]:
        current_time = now or datetime.now(UTC)
        status_snapshot = market_states or self.market_state.market_states_snapshot()
        backlog_snapshot = (
            set(backlogged_symbols)
            if backlogged_symbols is not None
            else set(await asyncio.to_thread(self.store.pending_market_tick_symbols))
        )
        current_task = asyncio.current_task()
        if current_task is not None:
            self._processing_failures_by_task[current_task] = 0
        failed_accounts = 0
        user_ids = await asyncio.to_thread(self.store.list_users_with_active_orders)
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def process_account(user_id: str) -> dict[str, int]:
            # The per-account async lock protects the complete snapshot lifecycle.
            # CPU-bound valuation and synchronous SQLite work run in bounded
            # worker threads; SQLite still serializes write transactions safely.
            async with semaphore, self.runtimes.account_lock(user_id):
                worker_call = asyncio.to_thread(
                    self._process_account_snapshot_locked,
                    user_id,
                    quotes,
                    status_snapshot,
                    current_time,
                    processing_symbol,
                    backlog_snapshot,
                )
                thread_work = asyncio.create_task(worker_call)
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
                failed_accounts += 1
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
        if current_task is not None:
            self._processing_failures_by_task[current_task] = failed_accounts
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
        processing_symbol: str | None = None,
        backlogged_symbols: set[str] | frozenset[str] = frozenset(),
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
        if processing_symbol is not None and not any(
            order.symbol == processing_symbol and order.status in {"open", "pending"}
            for order in orders
        ):
            return {
                "committed_accounts": 0,
                "skipped_accounts": 0,
                "committed_transitions": 0,
            }
        open_symbols = {order.symbol for order in orders if order.status == "open"}
        pending_symbols = {order.symbol for order in orders if order.status == "pending"}
        stored_quotes = self.store.load_market_valuations()
        account_quotes: dict[str, MarketQuote] = {}
        closed_symbols: set[str] = set()
        blocked_symbols: set[str] = set()
        liquidation_blocked_symbols: set[str] = set()
        quotes_ready = True

        effective_backlogged_symbols = set(backlogged_symbols)
        effective_backlogged_symbols.update(
            symbol
            for symbol, state in self._symbol_states.items()
            if state in {
                "BACKPRESSURED", "REPLAYING", "RECOVERY_PENDING", "RECOVERY_REQUIRED"
            }
        )

        # Affected symbols use their last persisted mark for valuation only.
        # Healthy symbols remain executable while another symbol is behind.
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
            if (
                processing_symbol == symbol
                and status == "open"
                and live_quote is not None
            ):
                # Replay this symbol's exact event, even when newer events are
                # already durable behind it in the same symbol lane.
                latest_known_quote = live_quote
                live_quote_is_latest = True
            valuation_quote: MarketQuote | None = None
            if (
                self._symbol_states.get(symbol) == "RECOVERY_REQUIRED"
                or (
                    symbol in effective_backlogged_symbols
                    and symbol != processing_symbol
                )
            ):
                blocked_symbols.add(symbol)
                liquidation_blocked_symbols.add(symbol)
                valuation_quote = latest_known_quote
            elif status == "closed":
                closed_symbols.add(symbol)
                blocked_symbols.add(symbol)
                valuation_quote = latest_known_quote
            elif status == "open" and live_quote is not None and live_quote_is_latest:
                try:
                    if symbol != processing_symbol:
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
            if (
                self._symbol_states.get(symbol) == "RECOVERY_REQUIRED"
                or processing_symbol is None
                or symbol != processing_symbol
            ):
                blocked_symbols.add(symbol)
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
            closed_symbols=(
                closed_symbols
                | liquidation_blocked_symbols
                | ({processing_symbol} if processing_symbol is not None else set())
            ),
        )
        # Account-wide liquidation has strict priority over every symbol-local
        # SL/TP or pending transition. A symbol lane cannot safely liquidate an
        # account because it does not own a coherent snapshot of all symbols.
        if provisional_equity <= 0 and processing_symbol is not None:
            self._coherent_snapshot_pending = True
            self._coherent_wakeup.set()
            return {
                "committed_accounts": committed,
                "skipped_accounts": skipped,
                "committed_transitions": transitions_count,
            }
        if provisional_equity <= 0 and liquidation_blocked_symbols:
            skipped += 1
            return {
                "committed_accounts": committed,
                "skipped_accounts": skipped,
                "committed_transitions": transitions_count,
            }
        if (
            provisional_equity <= 0
            and processing_symbol is None
            and not liquidation_blocked_symbols
        ):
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

        defer_pending_fills = (
            bool(liquidation_blocked_symbols)
            or processing_symbol is None
            or provisional_equity <= 0
        )
        decision = self.processor.evaluate_quotes(
            snapshot=runtime.account_snapshot,
            orders=orders,
            quotes=account_quotes,
            now=current_time,
            closed_symbols=closed_symbols,
            blocked_symbols=blocked_symbols,
            blocked_pending_symbols=(
                pending_symbols
                if defer_pending_fills
                else pending_symbols - {processing_symbol}
            ),
            replay_symbols=(
                {processing_symbol} if processing_symbol is not None else frozenset()
            ),
            execution_symbols=(
                {processing_symbol} if processing_symbol is not None else frozenset()
            ),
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

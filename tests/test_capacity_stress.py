from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.instruments import INSTRUMENTS
from trustmoney_engine.trading.market_loop import AccountMarketProcessor
from trustmoney_engine.trading.processor import OrderProcessor


def _account(user_number: int) -> tuple[str, str, dict[str, Any]]:
    user_id = f"stress-user-{user_number:02d}"
    account_id = f"stress-account-{user_number:02d}"
    snapshot = {
        "id": account_id,
        "balance": "1000.00000000",
        "equity": "1000.00000000",
        "floating_pnl": "0.00000000",
        "used_margin": "200.00000001",
        "free_margin": "799.99999999",
        "pending_margin": "0.00000000",
        "margin_level": "499.99999998",
        "leverage": 300,
        "account_version": 1,
        "liquidation_status": "active",
        "is_active": True,
        "profile_active": True,
    }
    return user_id, account_id, snapshot


def _order(user_id: str, account_id: str, order_number: int) -> dict[str, Any]:
    return {
        "id": f"{user_id}-order-{order_number}",
        "user_id": user_id,
        "account_id": account_id,
        "symbol": "XAUUSD",
        "side": "buy",
        "order_type": "market",
        "size": "0.10",
        "status": "open",
        "leverage": 300,
        "margin": "66.66666667",
        "commission": "4.00000000",
        "pnl": "0.00000000",
        "pending_price": None,
        "entry_price": "2000.00000000",
        "exit_price": None,
        "stop_loss": None,
        "take_profit": None,
        "version": 1,
    }


def test_capacity_stress_32_accounts_three_orders_bounded_parallelism(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    account_count = 32
    orders_per_account = 3
    concurrency_limit = 8
    store = SQLiteStore(tmp_path / "capacity-stress.sqlite3")
    runtimes = RuntimeManager(store)
    now = datetime.now(UTC)

    for number in range(account_count):
        user_id, account_id, snapshot = _account(number)
        store.save_account(user_id, account_id, snapshot, 1, now.isoformat())
        for order_number in range(orders_per_account):
            order = _order(user_id, account_id, order_number)
            store.save_order(
                order["id"], user_id, account_id, "open", 1, order, now.isoformat()
            )
        runtimes.get_or_load(user_id)

    market = MarketState(5)
    quote = MarketQuote(
        "XAUUSD",
        Decimal("2009.00"),
        Decimal("2009.50"),
        now,
        now,
        mid=Decimal("2009.25"),
    )
    assert market.update(quote, local_received_at=now)

    processor = AccountMarketProcessor(
        store,
        runtimes,
        market,
        OrderProcessor(INSTRUMENTS, 5),
        max_concurrency=concurrency_limit,
    )
    original = processor._process_account_snapshot_locked
    cohort = threading.Barrier(concurrency_limit, timeout=10)
    active_lock = threading.Lock()
    active = 0
    peak_active = 0
    completed_threads: set[int] = set()

    def measured_account_processing(
        user_id: str,
        quotes: dict[str, MarketQuote],
        market_states: dict[str, str],
        current_time: datetime,
        processing_symbol: str | None = None,
        backlogged_symbols: set[str] | frozenset[str] = frozenset(),
    ) -> dict[str, int]:
        nonlocal active, peak_active
        thread_id = threading.get_ident()
        with active_lock:
            active += 1
            peak_active = max(peak_active, active)
            completed_threads.add(thread_id)
        try:
            # Four deterministic cohorts prove that the configured capacity is
            # reached without relying on wall-clock throughput measurements.
            cohort.wait()
            return original(
                user_id,
                quotes,
                market_states,
                current_time,
                processing_symbol,
                backlogged_symbols,
            )
        finally:
            with active_lock:
                active -= 1

    monkeypatch.setattr(
        processor, "_process_account_snapshot_locked", measured_account_processing
    )

    async def process_with_test_executor() -> dict[str, int]:
        # The default asyncio executor size depends on the CI runner CPU count.
        # Pin it to the processor's configured capacity so the barrier test is deterministic.
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=concurrency_limit))
        return await processor.process_snapshot(market.snapshot(), now=now)

    result = asyncio.run(process_with_test_executor())

    assert result == {
        "committed_accounts": account_count,
        "skipped_accounts": 0,
        "committed_transitions": 0,
    }
    assert peak_active == concurrency_limit
    assert len(completed_threads) >= concurrency_limit
    assert active == 0

    for number in range(account_count):
        user_id, _, _ = _account(number)
        snapshot = store.load_account(user_id)
        assert snapshot is not None
        assert snapshot["floating_pnl"] == "270.00000000"
        assert snapshot["equity"] == "1270.00000000"
        assert store.account_versions(user_id) == (1, 2)
        assert len(store.list_active_orders(user_id)) == orders_per_account

    with store.reader() as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM account_snapshots").fetchone()[0] == account_count
        assert db.execute("SELECT count(*) FROM orders WHERE status='open'").fetchone()[0] == (
            account_count * orders_per_account
        )
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0

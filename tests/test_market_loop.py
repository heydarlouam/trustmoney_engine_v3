from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from typing import Any

from trustmoney_engine.domain import Instrument, MarketQuote
from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.market_loop import AccountMarketProcessor
from trustmoney_engine.trading.processor import OrderProcessor


def _snapshot() -> dict[str, object]:
    return {
        "id": "a1",
        "balance": "1000",
        "equity": "1000",
        "floating_pnl": "0",
        "used_margin": "66.66666667",
        "free_margin": "933.33333333",
        "pending_margin": "0",
        "margin_level": "1500",
        "leverage": 300,
        "account_version": 1,
        "liquidation_status": "active",
        "is_active": True,
        "profile_active": True,
    }


def _open_order(**changes: object) -> dict[str, object]:
    order: dict[str, object] = {
        "id": "o1",
        "user_id": "u1",
        "account_id": "a1",
        "symbol": "XAUUSD",
        "side": "buy",
        "order_type": "market",
        "size": "0.10",
        "status": "open",
        "leverage": 300,
        "margin": "66.66666667",
        "commission": "4.00000000",
        "pnl": "0",
        "pending_price": None,
        "entry_price": "2000",
        "exit_price": None,
        "stop_loss": None,
        "take_profit": None,
        "version": 1,
    }
    order.update(changes)
    return order


def _quote(now: datetime, bid: str = "2009", ask: str = "2009.5") -> MarketQuote:
    return MarketQuote(
        "XAUUSD",
        D(bid),
        D(ask),
        now,
        now,
        mid=(D(bid) + D(ask)) / D(2),
    )


def _setup(
    tmp_path: Path,
    order: dict[str, object] | None = None,
    snapshot: dict[str, object] | None = None,
) -> tuple[SQLiteStore, RuntimeManager, MarketState, AccountMarketProcessor]:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    account = snapshot or _snapshot()
    store.save_account("u1", "a1", account, 1, datetime.now(UTC).isoformat())
    active_order = order or _open_order()
    store.save_order(
        str(active_order["id"]),
        "u1",
        "a1",
        str(active_order["status"]),
        int(active_order["version"]),
        active_order,
        datetime.now(UTC).isoformat(),
    )
    runtimes = RuntimeManager(store)
    runtimes.get_or_load("u1")
    instrument = Instrument("XAUUSD", D(100), D("0.01"), D("1.00"), D("0.01"), 2)
    state = MarketState(5)
    market_processor = AccountMarketProcessor(
        store, runtimes, state, OrderProcessor({"XAUUSD": instrument}, 5)
    )
    return store, runtimes, state, market_processor


def test_live_tick_updates_account_metrics_in_one_local_commit(tmp_path: Path) -> None:
    store, runtimes, state, market_processor = _setup(tmp_path)
    now = datetime.now(UTC)
    quote = _quote(now)
    assert state.update(quote, local_received_at=now)

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

    assert result == {
        "committed_accounts": 1,
        "skipped_accounts": 0,
        "committed_transitions": 0,
    }
    account = store.load_account("u1")
    assert account is not None
    assert account["floating_pnl"] == "90.00000000"
    assert account["equity"] == "1090.00000000"
    assert account["free_margin"] == "1023.33333333"
    assert store.account_versions("u1") == (1, 2)
    assert runtimes.get_or_load("u1").account_snapshot == account
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_missing_quote_without_any_last_known_mark_defers_account(tmp_path: Path) -> None:
    store, runtimes, state, market_processor = _setup(tmp_path)
    btc = _open_order(
        id="o2", symbol="BTCUSD", entry_price="44000", margin="14.66666667"
    )
    store.save_order("o2", "u1", "a1", "open", 1, btc, datetime.now(UTC).isoformat())
    runtimes.refresh("u1")
    now = datetime.now(UTC)
    state.update(_quote(now), local_received_at=now)

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

    assert result["committed_accounts"] == 0
    assert result["skipped_accounts"] == 1
    assert store.load_account("u1") == _snapshot()
    assert store.account_versions("u1") == (1, 1)


def test_stale_quote_is_valuation_only_and_never_executes_protection(tmp_path: Path) -> None:
    order = _open_order(stop_loss="2010")
    store, _, state, market_processor = _setup(tmp_path, order=order)
    now = datetime.now(UTC)
    old_local = now - timedelta(seconds=10)
    state.update(_quote(now), local_received_at=old_local)

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

    assert result["committed_transitions"] == 0
    assert store.list_active_orders("u1")[0]["status"] == "open"
    assert store.account_versions("u1") == (1, 2)


def test_stop_loss_transition_and_snapshot_are_committed_with_outbox_atomically(
    tmp_path: Path,
) -> None:
    order = _open_order(stop_loss="1990", take_profit="2010")
    store, runtimes, state, market_processor = _setup(tmp_path, order=order)
    now = datetime.now(UTC)
    quote = _quote(now, "1989", "1989.5")
    state.update(quote, local_received_at=now)

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now, processing_symbol="XAUUSD"
        )
    )

    assert result == {
        "committed_accounts": 1,
        "skipped_accounts": 0,
        "committed_transitions": 1,
    }
    account = store.load_account("u1")
    assert account is not None
    assert account["balance"] == "890.00000000"
    assert account["used_margin"] == "0.00000000"
    assert account["floating_pnl"] == "0.00000000"
    assert store.account_versions("u1") == (1, 2)
    assert runtimes.get_or_load("u1").active_orders == []
    with store.reader() as db:
        saved_order = db.execute(
            "SELECT status,version FROM orders WHERE order_id='o1'"
        ).fetchone()
        outbox = db.execute(
            "SELECT event_type,status,payload_json FROM outbox"
        ).fetchone()
    assert tuple(saved_order) == ("closed", 2)
    assert tuple(outbox[:2]) == ("sync_order", "pending")
    assert '"reason":"stop_loss"' in outbox["payload_json"]


def test_pending_fill_transition_uses_pending_fill_sync_receipt(tmp_path: Path) -> None:
    pending = _open_order(
        status="pending",
        order_type="limit",
        margin="66.66666667",
        commission="0",
        pending_price="2001",
        entry_price=None,
    )
    account = _snapshot()
    account["used_margin"] = "0"
    account["pending_margin"] = "66.66666667"
    account["free_margin"] = "933.33333333"
    store, _, state, market_processor = _setup(tmp_path, order=pending, snapshot=account)
    now = datetime.now(UTC)
    state.update(_quote(now, "2000", "2000.5"), local_received_at=now)

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now, processing_symbol="XAUUSD"
        )
    )

    assert result["committed_transitions"] == 1
    saved = store.list_active_orders("u1")
    assert saved[0]["status"] == "open"
    assert saved[0]["entry_price"] == "2000.5"
    updated = store.load_account("u1")
    assert updated is not None
    assert updated["pending_margin"] == "0.00000000"
    assert updated["used_margin"] == "66.68333333"
    with store.reader() as db:
        event = db.execute("SELECT event_type,payload_json FROM outbox").fetchone()
    assert event["event_type"] == "sync_pending_fill"
    assert '"reason":"pending_filled"' in event["payload_json"]


def test_market_tick_backlog_is_durable_and_does_not_latch_a_fatal_stop(
    tmp_path: Path,
) -> None:
    store, runtimes, state, _ = _setup(tmp_path)
    instrument = Instrument("XAUUSD", D(100), D("0.01"), D("1.00"), D("0.01"), 2)
    processor = AccountMarketProcessor(
        store, runtimes, state, OrderProcessor({"XAUUSD": instrument}), backlog_warning_threshold=1
    )
    now = datetime.now(UTC)
    quote = _quote(now)
    assert state.update(quote, local_received_at=now)
    stored_quote = state.snapshot()["XAUUSD"]

    async def run() -> None:
        await processor.notify_quote(stored_quote)
        await processor.notify_quote(stored_quote)

    asyncio.run(run())

    assert processor.queue_depth == 2
    assert store.pending_market_tick_count("XAUUSD") == 2
    assert processor.symbol_states["XAUUSD"] == "LIVE"
    assert processor.symbol_states["BTCUSD"] == "LIVE"
    assert processor.fatal_error is None
    assert processor.last_error is None


def test_market_loop_retries_the_same_durable_tick_after_processing_failure(
    tmp_path: Path, monkeypatch: Any
) -> None:
    store, _runtimes, state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    quote = _quote(now)
    stored_quote = replace(quote, engine_received_at=now)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    store.append_market_tick(stored_quote, now.isoformat())
    calls = 0
    recovered = asyncio.Event()

    async def process_snapshot(*args: Any, **kwargs: Any) -> dict[str, int]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("single_snapshot_failure")
        processor._stopping = True
        recovered.set()
        return {"committed_accounts": 0, "skipped_accounts": 0, "committed_transitions": 0}

    async def coherent_snapshot() -> None:
        return None

    monkeypatch.setattr(processor, "process_snapshot", process_snapshot)
    monkeypatch.setattr(processor, "_process_coherent_snapshot", coherent_snapshot)

    async def run() -> None:
        processor._pending_ticks = 1
        await processor._run_symbol("XAUUSD")
        await asyncio.wait_for(recovered.wait(), timeout=1)

    asyncio.run(run())
    assert calls == 2
    assert store.pending_market_tick_count("XAUUSD") == 0
    assert store.market_tick_cursors()["XAUUSD"] == (1, 1)
    assert processor.last_error is None
    assert processor.fatal_error is None
    metrics = processor.symbol_metrics["XAUUSD"]
    assert metrics["processed_ticks"] == 1
    assert metrics["failed_attempts"] == 1
    assert metrics["pending_ticks"] == 0


def test_one_account_failure_does_not_cancel_other_accounts(
    tmp_path: Path, monkeypatch: Any
) -> None:
    store, _runtimes, _state, processor = _setup(tmp_path)
    monkeypatch.setattr(store, "list_users_with_active_orders", lambda: ["bad", "good"])

    def process_account(
        user_id: str,
        quotes: dict[str, MarketQuote],
        market_states: dict[str, str],
        current_time: datetime,
        _processing_symbol: str | None = None,
        _backlogged_symbols: set[str] | frozenset[str] = frozenset(),
    ) -> dict[str, int]:
        if user_id == "bad":
            raise RuntimeError("isolated_account_failure")
        return {
            "committed_accounts": 1,
            "skipped_accounts": 0,
            "committed_transitions": 0,
        }

    monkeypatch.setattr(processor, "_process_account_snapshot_locked", process_account)
    result = asyncio.run(processor.process_snapshot({}, now=datetime.now(UTC)))

    assert result == {
        "committed_accounts": 1,
        "skipped_accounts": 1,
        "committed_transitions": 0,
    }


def test_multiple_order_transitions_share_one_atomic_tick_and_chain_sync_versions(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account["used_margin"] = "133.33333334"
    account["free_margin"] = "866.66666666"
    first = _open_order(stop_loss="1990", take_profit="2010")
    second = _open_order(id="o2", stop_loss="1990", take_profit="2010")
    store, runtimes, state, market_processor = _setup(tmp_path, order=first, snapshot=account)
    store.save_order("o2", "u1", "a1", "open", 1, second, datetime.now(UTC).isoformat())
    runtimes.refresh("u1")
    now = datetime.now(UTC)
    state.update(_quote(now, "1989", "1989.5"), local_received_at=now)

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now, processing_symbol="XAUUSD"
        )
    )

    assert result["committed_transitions"] == 2
    assert store.account_versions("u1") == (1, 3)
    with store.reader() as db:
        events = db.execute(
            "SELECT payload_json FROM outbox ORDER BY outbox_id"
        ).fetchall()
    payloads = [json.loads(row["payload_json"]) for row in events]
    assert [item["expected_account_version"] for item in payloads] == [1, 2]
    assert [item["local_version"] for item in payloads] == [2, 3]


def test_tick_sync_version_follows_existing_unresolved_outbox(tmp_path: Path) -> None:
    order = _open_order(stop_loss="1990", take_profit="2010")
    store, _, state, market_processor = _setup(tmp_path, order=order)
    now = datetime.now(UTC).isoformat()
    with store.transaction() as db:
        db.execute(
            """INSERT INTO outbox(
                   request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
               ) VALUES('prior-sync','u1','sync_order','{}','pending',?,?)""",
            (now, now),
        )
    current = datetime.now(UTC)
    state.update(_quote(current, "1989", "1989.5"), local_received_at=current)

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=current, processing_symbol="XAUUSD"
        )
    )

    assert result["committed_transitions"] == 1
    with store.reader() as db:
        event = db.execute(
            "SELECT payload_json FROM outbox WHERE request_id<>'prior-sync'"
        ).fetchone()
    assert json.loads(event["payload_json"])["expected_account_version"] == 2


def test_equity_non_positive_liquidates_entire_account_in_one_outbox_event(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account.update({
        "balance": "100.00000000",
        "equity": "100.00000000",
        "used_margin": "66.66666667",
        "pending_margin": "6.66666667",
        "free_margin": "26.66666666",
        "margin_level": "150.00000000",
    })
    opened = _open_order()
    pending = _open_order(
        id="p1", status="pending", order_type="limit", margin="6.66666667",
        commission="0", pending_price="2000", entry_price=None,
    )
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=opened, snapshot=account
    )
    store.save_order(
        "p1", "u1", "a1", "pending", 1, pending, datetime.now(UTC).isoformat()
    )
    runtimes.refresh("u1")
    now = datetime.now(UTC)
    for symbol in (
        "XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"
    ):
        bid = D(1989) if symbol == "XAUUSD" else D(100)
        ask = bid + D("0.5")
        state.update(
            MarketQuote(symbol, bid, ask, now, now, mid=(bid + ask) / D(2)),
            local_received_at=now,
        )

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

    assert result["committed_accounts"] == 1
    assert result["committed_transitions"] == 1
    saved = store.load_account("u1")
    assert saved is not None
    assert saved["balance"] == "-10.00000000"
    assert saved["equity"] == "-10.00000000"
    assert saved["floating_pnl"] == "0.00000000"
    assert saved["used_margin"] == "0.00000000"
    assert saved["pending_margin"] == "0.00000000"
    assert saved["liquidation_status"] == "liquidated"
    with store.reader() as db:
        rows = db.execute(
            "SELECT event_type,payload_json FROM outbox ORDER BY outbox_id"
        ).fetchall()
        terminal = db.execute(
            "SELECT order_id,status,order_json FROM orders ORDER BY order_id"
        ).fetchall()
    assert len(rows) == 1
    assert rows[0]["event_type"] == "sync_liquidation"
    payload = json.loads(rows[0]["payload_json"])
    assert isinstance(payload["account_snapshot"]["balance"], (int, float))
    assert {item["status"] for item in payload["orders"]} == {"closed", "cancelled"}
    assert {item["close_reason"] for item in payload["orders"] if item["status"] == "closed"} == {"liquidation"}
    assert {item["cancel_reason"] for item in payload["orders"] if item["status"] == "cancelled"} == {"liquidation"}
    assert len(terminal) == 2

    store.acknowledge_outbox(
        payload["request_id"],
        now.isoformat(),
        {
            "request_id": payload["request_id"],
            "account_status": "liquidated",
            "liquidation_id": payload["liquidation_id"],
            "account_version": 2,
        },
    )
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id=?",
            (payload["request_id"],),
        ).fetchone()["status"] == "delivered"


def test_stale_open_symbol_defers_account_liquidation_and_symbol_execution(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account.update({
        "balance": "100.00000000",
        "equity": "100.00000000",
        "used_margin": "81.33333334",
        "free_margin": "18.66666666",
        "margin_level": "122.95081967",
    })
    xau = _open_order(stop_loss="1990")
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=xau, snapshot=account
    )
    btc = _open_order(
        id="o2", symbol="BTCUSD", entry_price="44000", margin="14.66666667"
    )
    store.save_order("o2", "u1", "a1", "open", 1, btc, datetime.now(UTC).isoformat())
    market_processor.processor.instruments["BTCUSD"] = Instrument(
        "BTCUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2
    )
    runtimes.refresh("u1")
    now = datetime.now(UTC)
    previous = now - timedelta(seconds=30)
    stale_btc_mark = MarketQuote(
        "BTCUSD", D(44000), D(44001), previous, previous,
        mid=D("44000.5"), source="BiQuote",
    )
    assert store.save_market_valuation(stale_btc_mark, previous.isoformat())
    state.update(_quote(now, "1989", "1989.5"), local_received_at=now)
    market_processor._symbol_states["BTCUSD"] = "BACKPRESSURED"

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now, processing_symbol="XAUUSD"
        )
    )

    assert result["committed_accounts"] == 0
    assert result["skipped_accounts"] == 0
    assert store.load_account("u1")["balance"] == "100.00000000"
    active = {item["id"]: item for item in store.list_active_orders("u1")}
    assert set(active) == {"o1", "o2"}
    assert all(item["status"] == "open" for item in active.values())
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_pending_fill_insufficient_margin_syncs_rejection_without_rewriting_order_terms(
    tmp_path: Path,
) -> None:
    pending = _open_order(
        status="pending", order_type="limit", margin="66.66666667",
        commission="0", pending_price="2001", entry_price=None,
    )
    account = _snapshot()
    account.update({
        "balance": "10.00000000",
        "equity": "10.00000000",
        "used_margin": "0.00000000",
        "pending_margin": "66.66666667",
        "free_margin": "-56.66666667",
        "margin_level": None,
    })
    store, _, state, market_processor = _setup(
        tmp_path, order=pending, snapshot=account
    )
    now = datetime.now(UTC)
    state.update(_quote(now, "2000", "2000.5"), local_received_at=now)

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now, processing_symbol="XAUUSD"
        )
    )

    assert result["committed_transitions"] == 1
    saved = store.list_active_orders("u1")
    assert saved == []
    with store.reader() as db:
        order = db.execute(
            "SELECT status,order_json FROM orders WHERE order_id='o1'"
        ).fetchone()
        event = db.execute(
            "SELECT event_type,payload_json FROM outbox"
        ).fetchone()
    order_data = json.loads(order["order_json"])
    payload = json.loads(event["payload_json"])
    assert order["status"] == "rejected"
    assert order_data["reject_reason"] == "insufficient_margin"
    assert order_data["margin"] == "66.66666667"
    assert order_data["pending_price"] == "2001"
    assert payload["event_type"] == "reject_pending_order"
    assert payload["account_snapshot"]["pending_margin"] == 0


def test_market_tick_processes_independent_accounts_in_parallel_threads(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    store, _, _, processor = _setup(tmp_path)
    processor.max_concurrency = 2
    monkeypatch.setattr(store, "list_users_with_active_orders", lambda: ["u1", "u2"])
    barrier = threading.Barrier(2)
    thread_ids: set[int] = set()

    def process_account(
        user_id: str,
        quotes: dict[str, MarketQuote],
        market_states: dict[str, str],
        current_time: datetime,
        _processing_symbol: str | None = None,
        _backlogged_symbols: set[str] | frozenset[str] = frozenset(),
    ) -> dict[str, int]:
        thread_ids.add(threading.get_ident())
        barrier.wait(timeout=2)
        return {
            "committed_accounts": 1,
            "skipped_accounts": 0,
            "committed_transitions": 0,
        }

    monkeypatch.setattr(processor, "_process_account_snapshot_locked", process_account)
    result = asyncio.run(processor.process_snapshot({}, now=datetime.now(UTC)))

    assert result == {
        "committed_accounts": 2,
        "skipped_accounts": 0,
        "committed_transitions": 0,
    }
    assert len(thread_ids) == 2


def test_market_shutdown_waits_for_inflight_account_thread(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    store, _, _, processor = _setup(tmp_path)
    processor.max_concurrency = 1
    monkeypatch.setattr(store, "list_users_with_active_orders", lambda: ["u1"])
    started = threading.Event()
    release = threading.Event()

    def process_account(
        user_id: str,
        quotes: dict[str, MarketQuote],
        market_states: dict[str, str],
        current_time: datetime,
        _processing_symbol: str | None = None,
        _backlogged_symbols: set[str] | frozenset[str] = frozenset(),
    ) -> dict[str, int]:
        started.set()
        if not release.wait(timeout=2):
            raise TimeoutError("test_thread_release_timeout")
        return {
            "committed_accounts": 1,
            "skipped_accounts": 0,
            "committed_transitions": 0,
        }

    monkeypatch.setattr(processor, "_process_account_snapshot_locked", process_account)

    async def run() -> None:
        task = asyncio.create_task(processor.process_snapshot({}, now=datetime.now(UTC)))
        assert await asyncio.to_thread(started.wait, 1)
        task.cancel()
        await asyncio.sleep(0.02)
        assert not task.done()
        release.set()
        try:
            await task
        except asyncio.CancelledError:
            pass
        else:
            raise AssertionError("market_snapshot_cancellation_expected")

    asyncio.run(run())


def test_liquidation_uses_closed_last_quote_and_persists_price_provenance(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account.update({
        "balance": "100.00000000",
        "equity": "100.00000000",
        "used_margin": "66.66666667",
        "free_margin": "33.33333333",
    })
    store, _, state, market_processor = _setup(tmp_path, snapshot=account)
    now = datetime.now(UTC)
    old = now - timedelta(seconds=120)
    closed_quote = MarketQuote(
        "XAUUSD", D(1990), D("1990.5"), old, old,
        mid=D("1990.25"), source="BiQuote",
    )
    assert state.update(closed_quote, local_received_at=old)
    assert state.set_market_state("XAUUSD", "closed", checked_at=now)
    for symbol in ("XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"):
        bid = D(100)
        ask = D("100.5")
        quote = MarketQuote(
            symbol, bid, ask, now, now, mid=(bid + ask) / D(2), source="BiQuote",
        )
        assert state.update(quote, local_received_at=now)

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

    assert result["committed_accounts"] == 1
    with store.reader() as db:
        event = db.execute(
            "SELECT payload_json FROM outbox WHERE event_type='sync_liquidation'"
        ).fetchone()
    assert event is not None
    payload = json.loads(event["payload_json"])
    provenance = payload["price_provenance"]["XAUUSD"]
    assert provenance["market_state"] == "closed"
    assert provenance["price_basis"] == "last_known_closed_market"
    assert provenance["bid"] == 1990
    assert provenance["ask"] == 1990.5
    assert provenance["quote_timestamp"] == old.isoformat()
    assert provenance["engine_received_at"] == old.isoformat()
    assert provenance["source"] == "BiQuote"



def test_closed_market_defers_pending_fill_and_sl_tp_until_reopened(tmp_path: Path) -> None:
    pending = _open_order(
        id="p1",
        status="pending",
        order_type="limit",
        margin="66.66666667",
        commission="0",
        pending_price="2010",
        entry_price=None,
    )
    account = _snapshot()
    account["used_margin"] = "0"
    account["pending_margin"] = "66.66666667"
    account["free_margin"] = "933.33333333"
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=pending, snapshot=account
    )
    sl_order = _open_order(
        id="o2",
        stop_loss="2010",
        margin="66.66666667",
    )
    store.save_order(
        "o2", "u1", "a1", "open", 1, sl_order, datetime.now(UTC).isoformat()
    )
    runtimes.refresh("u1")

    now = datetime.now(UTC)
    quote = _quote(now, "2009", "2009.5")
    assert state.update(quote, local_received_at=now)
    assert state.set_market_state(
        "XAUUSD", "closed", checked_at=now + timedelta(milliseconds=1)
    )

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now + timedelta(seconds=2)
        )
    )

    assert result == {
        "committed_accounts": 1,
        "skipped_accounts": 0,
        "committed_transitions": 0,
    }
    active = {item["id"]: item for item in store.list_active_orders("u1")}
    assert active["p1"]["status"] == "pending"
    assert active["o2"]["status"] == "open"
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_unknown_market_state_allows_valuation_but_blocks_execution(tmp_path: Path) -> None:
    order = _open_order(stop_loss="2010")
    store, _, state, market_processor = _setup(tmp_path, order=order)
    now = datetime.now(UTC)
    quote = _quote(now)
    assert state.update(quote, local_received_at=now)
    assert state.set_market_state(
        "XAUUSD", "unknown", checked_at=now + timedelta(milliseconds=1)
    )

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now + timedelta(seconds=1)
        )
    )

    assert result["committed_accounts"] == 1
    assert result["skipped_accounts"] == 0
    assert result["committed_transitions"] == 0
    assert store.list_active_orders("u1")[0]["status"] == "open"
    assert store.load_account("u1")["floating_pnl"] == "90.00000000"
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_market_reopen_executes_pending_and_sl_tp_on_first_fresh_quote(tmp_path: Path) -> None:
    pending = _open_order(
        id="p1",
        status="pending",
        order_type="limit",
        margin="66.66666667",
        commission="0",
        pending_price="2010",
        entry_price=None,
    )
    account = _snapshot()
    account["used_margin"] = "66.66666667"
    account["pending_margin"] = "66.66666667"
    account["free_margin"] = "866.66666666"
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=pending, snapshot=account
    )
    sl_order = _open_order(id="o2", stop_loss="2010")
    store.save_order(
        "o2", "u1", "a1", "open", 1, sl_order, datetime.now(UTC).isoformat()
    )
    runtimes.refresh("u1")

    now = datetime.now(UTC)
    closed_quote = _quote(now, "2009", "2009.5")
    assert state.update(closed_quote, local_received_at=now)
    assert state.set_market_state(
        "XAUUSD", "closed", checked_at=now + timedelta(milliseconds=1)
    )
    assert not state.update(
        _quote(now + timedelta(seconds=1), "2009", "2009.5"),
        local_received_at=now + timedelta(seconds=1),
    )

    reopened_at = now + timedelta(seconds=2)
    assert state.set_market_state("XAUUSD", "open", checked_at=reopened_at)
    live_at = reopened_at + timedelta(milliseconds=1)
    assert state.update(
        _quote(live_at, "2009", "2009.5"), local_received_at=live_at
    )

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(),
            now=live_at + timedelta(milliseconds=1),
            processing_symbol="XAUUSD",
        )
    )

    assert result["committed_transitions"] == 2
    with store.reader() as db:
        statuses = {
            row["order_id"]: row["status"]
            for row in db.execute("SELECT order_id,status FROM orders").fetchall()
        }
        event_count = db.execute("SELECT count(*) FROM outbox").fetchone()[0]
    assert statuses == {"p1": "open", "o2": "closed"}
    assert event_count == 2


def test_fresh_symbol_transition_continues_using_persisted_mark_for_missing_symbol(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account["used_margin"] = "81.33333334"
    account["free_margin"] = "918.66666666"
    xau = _open_order(stop_loss="1990")
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=xau, snapshot=account
    )
    btc = _open_order(
        id="o2", symbol="BTCUSD", entry_price="44000", margin="14.66666667"
    )
    store.save_order("o2", "u1", "a1", "open", 1, btc, datetime.now(UTC).isoformat())
    market_processor.processor.instruments["BTCUSD"] = Instrument(
        "BTCUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2
    )
    runtimes.refresh("u1")

    now = datetime.now(UTC)
    previous = now - timedelta(seconds=30)
    stored_btc_quote = MarketQuote(
        "BTCUSD", D(44100), D(44101), previous, previous,
        mid=D("44100.5"), source="BiQuote",
    )
    assert store.save_market_valuation(stored_btc_quote, previous.isoformat())
    live_xau = _quote(now, "1989", "1989.5")
    assert state.update(live_xau, local_received_at=now)

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(), now=now, processing_symbol="XAUUSD"
        )
    )

    assert result["committed_accounts"] == 1
    assert result["skipped_accounts"] == 0
    assert result["committed_transitions"] == 1
    active = {item["id"]: item for item in store.list_active_orders("u1")}
    assert set(active) == {"o2"}
    assert active["o2"]["status"] == "open"
    updated = store.load_account("u1")
    assert updated is not None
    assert updated["balance"] == "890.00000000"
    assert updated["floating_pnl"] == "10.00000000"
    assert updated["equity"] == "900.00000000"
    with store.reader() as db:
        rows = db.execute("SELECT event_type,payload_json FROM outbox").fetchall()
    assert len(rows) == 1
    assert rows[0]["event_type"] == "sync_order"
    payload = json.loads(rows[0]["payload_json"])
    assert payload["account_snapshot"]["floating_pnl"] == 10


def test_stale_symbol_mark_blocks_account_level_liquidation_atomically(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account.update({
        "balance": "100.00000000",
        "equity": "100.00000000",
        "used_margin": "81.33333334",
        "free_margin": "18.66666666",
        "margin_level": "122.95081967",
    })
    xau = _open_order(stop_loss="1990")
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=xau, snapshot=account
    )
    btc = _open_order(
        id="o2", symbol="BTCUSD", entry_price="44000", margin="14.66666667"
    )
    store.save_order("o2", "u1", "a1", "open", 1, btc, datetime.now(UTC).isoformat())
    market_processor.processor.instruments["BTCUSD"] = Instrument(
        "BTCUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2
    )
    runtimes.refresh("u1")
    now = datetime.now(UTC)
    state.update(_quote(now, "1989", "1989.5"), local_received_at=now)

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

    assert result["committed_accounts"] == 0
    assert result["skipped_accounts"] == 1
    assert store.load_account("u1") == account
    assert {item["id"] for item in store.list_active_orders("u1")} == {"o1", "o2"}
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_market_valuation_quotes_survive_sqlite_reopen(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    quote = MarketQuote(
        "BTCUSD", D(44000), D(44001), now, now,
        mid=D("44000.5"), source="BiQuote",
    )
    assert store.save_market_valuation(quote, now.isoformat())
    assert not store.save_market_valuation(quote, now.isoformat())

    reopened = SQLiteStore(tmp_path / "engine.sqlite3")
    restored = reopened.load_market_valuations()["BTCUSD"]

    assert restored.bid == D(44000)
    assert restored.ask == D(44001)
    assert restored.source == "BiQuote"
    assert restored.received_at == now

def test_symbol_lane_executes_its_own_sl_tp_without_processing_other_symbol_orders(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account["used_margin"] = "133.33333334"
    account["free_margin"] = "866.66666666"
    xau = _open_order(stop_loss="1990")
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=xau, snapshot=account
    )
    btc = _open_order(
        id="btc-order",
        symbol="BTCUSD",
        entry_price="44000",
        margin="66.66666667",
    )
    store.save_order(
        "btc-order", "u1", "a1", "open", 1, btc, datetime.now(UTC).isoformat()
    )
    market_processor.processor.instruments["BTCUSD"] = Instrument(
        "BTCUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2
    )
    runtimes.refresh("u1")
    now = datetime.now(UTC)
    xau_quote = _quote(now, "1989", "1989.5")
    btc_quote = MarketQuote(
        "BTCUSD", D(44000), D(44001), now, now,
        mid=D("44000.5"), source="BiQuote",
    )
    assert state.update(xau_quote, local_received_at=now)
    assert state.update(btc_quote, local_received_at=now)
    market_processor._symbol_states["BTCUSD"] = "BACKPRESSURED"

    result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(),
            now=now,
            market_states={"XAUUSD": "open", "BTCUSD": "open"},
            processing_symbol="XAUUSD",
        )
    )

    assert result["committed_transitions"] == 1
    active = {item["id"]: item for item in store.list_active_orders("u1")}
    assert set(active) == {"btc-order"}
    assert active["btc-order"]["status"] == "open"
    with store.reader() as db:
        xau_status = db.execute(
            "SELECT status FROM orders WHERE order_id='o1'"
        ).fetchone()["status"]
    assert xau_status == "closed"


def test_symbol_lane_defers_execution_until_account_wide_liquidation(
    tmp_path: Path,
) -> None:
    account = _snapshot()
    account.update({
        "balance": "100.00000000",
        "equity": "100.00000000",
        "used_margin": "133.33333334",
        "free_margin": "-100.00000001",
        "pending_margin": "66.66666667",
        "margin_level": "75.00000000",
    })
    xau = _open_order(stop_loss="1990")
    store, runtimes, state, market_processor = _setup(
        tmp_path, order=xau, snapshot=account
    )
    btc = _open_order(
        id="btc-order",
        symbol="BTCUSD",
        entry_price="44000",
        margin="66.66666667",
    )
    pending = _open_order(
        id="pending-xau",
        status="pending",
        order_type="limit",
        margin="66.66666667",
        commission="0",
        pending_price="2000",
        entry_price=None,
    )
    store.save_order(
        "btc-order", "u1", "a1", "open", 1, btc, datetime.now(UTC).isoformat()
    )
    store.save_order(
        "pending-xau", "u1", "a1", "pending", 1, pending,
        datetime.now(UTC).isoformat(),
    )
    market_processor.processor.instruments["BTCUSD"] = Instrument(
        "BTCUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2
    )
    runtimes.refresh("u1")
    now = datetime.now(UTC)
    xau_quote = _quote(now, "1989", "1989.5")
    btc_quote = MarketQuote(
        "BTCUSD", D(44000), D(44001), now, now,
        mid=D("44000.5"), source="BiQuote",
    )
    assert state.update(xau_quote, local_received_at=now)
    assert state.update(btc_quote, local_received_at=now)

    symbol_result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(),
            now=now,
            market_states={"XAUUSD": "open", "BTCUSD": "open"},
            processing_symbol="XAUUSD",
        )
    )

    assert symbol_result["committed_transitions"] == 0
    assert {item["id"] for item in store.list_active_orders("u1")} == {
        "o1", "btc-order", "pending-xau"
    }
    assert store.load_account("u1") == account

    coherent_result = asyncio.run(
        market_processor.process_snapshot(
            state.snapshot(),
            now=now,
            market_states={"XAUUSD": "open", "BTCUSD": "open"},
        )
    )

    assert coherent_result["committed_transitions"] == 1
    assert store.list_active_orders("u1") == []
    liquidated = store.load_account("u1")
    assert liquidated is not None
    assert liquidated["liquidation_status"] == "liquidated"
    assert liquidated["equity"] == "-10.00000000"
    with store.reader() as db:
        events = db.execute(
            "SELECT event_type,status FROM outbox"
        ).fetchall()
    assert [(row["event_type"], row["status"]) for row in events] == [
        ("sync_liquidation", "pending")
    ]

def test_symbol_worker_replays_durable_ticks_in_exact_per_symbol_order(
    tmp_path: Path, monkeypatch: Any
) -> None:
    store, _runtimes, state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    first = replace(_quote(now, "2001", "2001.5"), engine_received_at=now)
    second_at = now + timedelta(milliseconds=1)
    second = replace(
        _quote(second_at, "2002", "2002.5"),
        engine_received_at=second_at,
    )
    store.append_market_tick(first, now.isoformat())
    store.append_market_tick(second, second_at.isoformat())
    seen: list[D] = []

    async def process_snapshot(
        quotes: dict[str, MarketQuote], **_kwargs: Any
    ) -> dict[str, int]:
        seen.append(quotes["XAUUSD"].bid)
        if len(seen) == 2:
            processor._stopping = True
        return {
            "committed_accounts": 0,
            "skipped_accounts": 0,
            "committed_transitions": 0,
        }

    async def coherent_snapshot() -> None:
        return None

    monkeypatch.setattr(processor, "process_snapshot", process_snapshot)
    monkeypatch.setattr(processor, "_process_coherent_snapshot", coherent_snapshot)
    processor._pending_ticks = 2

    asyncio.run(processor._run_symbol("XAUUSD"))

    assert seen == [D(2001), D(2002)]
    assert store.market_tick_cursors()["XAUUSD"] == (2, 2)
    assert store.pending_market_tick_count("XAUUSD") == 0


def test_closed_symbol_backlog_does_not_stop_an_open_symbol_lane(
    tmp_path: Path, monkeypatch: Any
) -> None:
    store, _runtimes, state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    state.set_market_state("BTCUSD", "open", checked_at=now)
    btc_quote = MarketQuote(
        "BTCUSD", D(44000), D(44001), now, now,
        mid=D("44000.5"), source="BiQuote", engine_received_at=now,
    )
    xau_quote = replace(_quote(now), engine_received_at=now)
    store.append_market_tick(xau_quote, now.isoformat())
    store.append_market_tick(btc_quote, now.isoformat())
    # The XAU tick arrived while open; the close event follows it in the feed.
    state.set_market_state("XAUUSD", "closed", checked_at=now + timedelta(milliseconds=1))
    btc_processed = asyncio.Event()
    xau_processed = asyncio.Event()

    async def process_snapshot(
        _quotes: dict[str, MarketQuote], **kwargs: Any
    ) -> dict[str, int]:
        if kwargs.get("processing_symbol") == "BTCUSD":
            btc_processed.set()
        if kwargs.get("processing_symbol") == "XAUUSD":
            assert kwargs["market_states"]["XAUUSD"] == "open"
            xau_processed.set()
        return {
            "committed_accounts": 0,
            "skipped_accounts": 0,
            "committed_transitions": 0,
        }

    async def coherent_snapshot() -> None:
        return None

    monkeypatch.setattr(processor, "process_snapshot", process_snapshot)
    monkeypatch.setattr(processor, "_process_coherent_snapshot", coherent_snapshot)
    processor._pending_ticks = 2

    async def run() -> None:
        xau_task = asyncio.create_task(processor._run_symbol("XAUUSD"))
        btc_task = asyncio.create_task(processor._run_symbol("BTCUSD"))
        await asyncio.wait_for(btc_processed.wait(), timeout=1)
        await asyncio.wait_for(xau_processed.wait(), timeout=1)
        for wakeup in processor._wakeups.values():
            wakeup.set()
        processor._stopping = True
        await asyncio.gather(xau_task, btc_task)

    asyncio.run(run())

    assert store.market_tick_cursors()["BTCUSD"] == (1, 1)
    assert store.market_tick_cursors()["XAUUSD"] == (1, 1)
    assert store.pending_market_tick_count("XAUUSD") == 0




def test_feed_unavailable_symbol_resumes_only_after_closed_state_or_durable_tick(
    tmp_path: Path,
) -> None:
    store, _runtimes, state, processor = _setup(
        tmp_path, order=_open_order(status="closed")
    )
    now = datetime.now(UTC)

    async def run() -> None:
        await processor.notify_market_state("XAUUSD", "unknown")
        assert processor.symbol_states["XAUUSD"] == "FEED_UNAVAILABLE"
        await processor.notify_market_state("XAUUSD", "open")
        assert processor.symbol_states["XAUUSD"] == "FEED_UNAVAILABLE"
        await processor.notify_market_state("XAUUSD", "closed")
        assert processor.symbol_states["XAUUSD"] == "LIVE"
        await processor.notify_market_state("XAUUSD", "unknown")
        state.set_market_state("XAUUSD", "open", checked_at=now)
        quote = replace(_quote(now), engine_received_at=now)
        await processor.notify_quote(quote)
        assert processor.symbol_states["XAUUSD"] == "LIVE"

    asyncio.run(run())
    assert store.pending_market_tick_count("XAUUSD") == 1

def test_normal_durable_tick_backlog_does_not_activate_backpressure(
    tmp_path: Path,
) -> None:
    store, _runtimes, state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    quote = replace(_quote(now), engine_received_at=now)

    asyncio.run(processor.notify_quote(quote))

    assert store.pending_market_tick_count("XAUUSD") == 1
    assert processor.symbol_states["XAUUSD"] == "LIVE"
    assert processor.symbol_metrics["XAUUSD"]["state"] == "LIVE"

def test_durable_ingest_failure_requires_recovery_only_for_affected_symbol(
    tmp_path: Path, monkeypatch: Any
) -> None:
    store, _runtimes, state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    state.set_market_state("BTCUSD", "open", checked_at=now)
    xau_quote = replace(_quote(now), engine_received_at=now)
    btc_quote = MarketQuote(
        "BTCUSD", D(44000), D(44001), now, now,
        mid=D("44000.5"), source="BiQuote", engine_received_at=now,
    )
    original_append = store.append_market_tick
    failed_calls = 0

    def fail_xau(
        quote: MarketQuote,
        timestamp: str,
        market_state: str = "open",
        source_event_id: str | None = None,
        source_sequence: int | None = None,
        source_stream_epoch: int | None = None,
    ) -> int:
        nonlocal failed_calls
        if quote.symbol == "XAUUSD":
            failed_calls += 1
            raise OSError("disk_write_failed")
        return original_append(
            quote, timestamp, market_state,
            source_event_id, source_sequence, source_stream_epoch,
        )

    monkeypatch.setattr(store, "append_market_tick", fail_xau)

    async def run() -> None:
        await processor.notify_quote(xau_quote)
        await processor.notify_quote(xau_quote)
        await processor.notify_quote(btc_quote)

    asyncio.run(run())

    assert failed_calls == 1
    assert processor.symbol_states["XAUUSD"] == "RECOVERY_REQUIRED"
    assert processor.symbol_states["BTCUSD"] == "LIVE"
    assert store.market_tick_recovery_required_symbols() == {
        "XAUUSD": "OSError:disk_write_failed"
    }
    assert store.pending_market_tick_count("XAUUSD") == 0
    assert store.pending_market_tick_count("BTCUSD") == 1

def test_market_processor_restores_and_only_explicitly_clears_symbol_recovery(
    tmp_path: Path,
) -> None:
    store, _runtimes, _state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    store.mark_market_tick_recovery_required(
        "XAUUSD", "worker_retention_gap", now.isoformat()
    )

    async def run() -> None:
        await asyncio.wait_for(processor.start(), timeout=3.0)
        assert processor.symbol_states["XAUUSD"] == "RECOVERY_REQUIRED"
        await asyncio.wait_for(
            processor.complete_symbol_recovery_after_replay("XAUUSD"),
            timeout=3.0,
        )
        assert processor.symbol_states["XAUUSD"] == "LIVE"
        assert store.market_tick_recovery_required_symbols() == {}
        await asyncio.wait_for(processor.stop(), timeout=3.0)

    asyncio.run(run())

def test_symbol_worker_marks_journal_gap_as_recovery_required(
    tmp_path: Path, monkeypatch: Any
) -> None:
    store, _runtimes, state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    store.append_market_tick(
        replace(_quote(now), engine_received_at=now), now.isoformat()
    )
    with store.transaction() as db:
        db.execute(
            "DELETE FROM market_tick_events WHERE symbol='XAUUSD' AND sequence=1"
        )
    original_mark = store.mark_market_tick_recovery_required

    def mark_and_stop(symbol: str, reason: str, occurred_at: str) -> None:
        original_mark(symbol, reason, occurred_at)
        processor._stopping = True

    monkeypatch.setattr(store, "mark_market_tick_recovery_required", mark_and_stop)
    processor._pending_ticks = 1

    asyncio.run(processor._run_symbol("XAUUSD"))

    assert processor.symbol_states["XAUUSD"] == "RECOVERY_REQUIRED"
    assert store.market_tick_recovery_required_symbols() == {
        "XAUUSD": "ValueError:market_tick_journal_sequence_gap"
    }
    assert store.pending_market_tick_count("XAUUSD") == 1



def test_feed_disconnect_with_active_order_requires_verified_replay(
    tmp_path: Path,
) -> None:
    store, _runtimes, state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    quote = replace(_quote(now), engine_received_at=now)

    async def run() -> None:
        await processor.notify_market_state("XAUUSD", "unknown")
        assert processor.symbol_states["XAUUSD"] == "RECOVERY_PENDING"
        assert store.market_tick_recovery_required_symbols() == {}
        await processor.notify_market_state("XAUUSD", "open")
        assert processor.symbol_states["XAUUSD"] == "RECOVERY_PENDING"

        # A latest quote after reconnect is not proof of continuity.
        await processor.notify_quote(quote)
        assert store.pending_market_tick_count("XAUUSD") == 0
        assert store.market_tick_recovery_required_symbols() == {}

        # Worker-confirmed recovery boundary promotes the drained lane to terminal.
        await processor.mark_external_recovery_required(
            "XAUUSD", "upstream_feed_disconnected_without_replay"
        )
        assert processor.symbol_states["XAUUSD"] == "RECOVERY_REQUIRED"
        assert store.market_tick_recovery_required_symbols() == {
            "XAUUSD": "upstream_feed_disconnected_without_replay"
        }

        # Only the explicit verified-replay handoff can resume this symbol.
        await processor.complete_symbol_recovery_after_replay("XAUUSD")
        assert processor.symbol_states["XAUUSD"] == "LIVE"
        await processor.notify_quote(quote)
        assert store.pending_market_tick_count("XAUUSD") == 1

    asyncio.run(run())


def test_feed_disconnect_after_processed_tick_history_requires_replay_even_when_flat(
    tmp_path: Path,
) -> None:
    store, _runtimes, _state, processor = _setup(
        tmp_path, order=_open_order(status="closed")
    )
    now = datetime.now(UTC)
    quote = replace(_quote(now), engine_received_at=now)
    store.append_market_tick(quote, now.isoformat())
    store.mark_market_tick_processed("XAUUSD", 1)

    asyncio.run(processor.notify_market_state("XAUUSD", "unknown"))

    assert processor.symbol_states["XAUUSD"] == "RECOVERY_PENDING"
    assert store.market_tick_recovery_required_symbols() == {}


def test_protocol_tick_append_persists_source_cursor_and_duplicate_is_noop(
    tmp_path: Path,
) -> None:
    store, _runtimes, _state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    quote = replace(_quote(now), engine_received_at=now)

    async def run() -> None:
        accepted = await processor.notify_quote(
            quote,
            source_event_id="worker-event-1",
            source_sequence=1,
            source_stream_epoch=1,
        )
        duplicate = await processor.notify_quote(
            quote,
            source_event_id="worker-event-1",
            source_sequence=1,
            source_stream_epoch=1,
        )

        assert accepted is True
        assert duplicate is True
        assert processor.symbol_states["XAUUSD"] == "LIVE"
        assert store.pending_market_tick_count("XAUUSD") == 1
        assert store.market_source_cursors()["XAUUSD"] == {
            "sequence": 1,
            "streamEpoch": 1,
        }

    asyncio.run(run())


def test_protocol_replay_is_durably_accepted_while_symbol_is_recovery_pending(
    tmp_path: Path,
) -> None:
    store, _runtimes, _state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    quote = replace(_quote(now), engine_received_at=now)

    async def run() -> None:
        await processor.notify_market_state("XAUUSD", "unknown")
        assert processor.symbol_states["XAUUSD"] == "RECOVERY_PENDING"

        accepted = await processor.notify_quote(
            quote,
            source_event_id="worker-prefix-event",
            source_sequence=1,
            source_stream_epoch=1,
        )

        assert accepted is True
        assert processor.symbol_states["XAUUSD"] == "RECOVERY_PENDING"
        assert store.pending_market_tick_count("XAUUSD") == 1
        assert store.market_source_cursors()["XAUUSD"] == {
            "sequence": 1,
            "streamEpoch": 1,
        }

    asyncio.run(run())


def test_recovery_pending_drains_accepted_tick_before_terminal_marker(
    tmp_path: Path,
) -> None:
    store, _runtimes, _state, processor = _setup(tmp_path)
    now = datetime.now(UTC)
    quote = replace(_quote(now), engine_received_at=now)

    async def run() -> None:
        await processor.start()
        try:
            await processor.mark_external_recovery_pending(
                "XAUUSD", "upstream_feed_disconnected"
            )
            assert processor.symbol_states["XAUUSD"] == "RECOVERY_PENDING"
            assert await processor.notify_quote(
                quote,
                source_event_id="replay-prefix-1",
                source_sequence=1,
                source_stream_epoch=1,
            )
            await processor.mark_external_recovery_required(
                "XAUUSD", "upstream_feed_disconnected"
            )

            async def wait_for_terminal() -> None:
                while processor.symbol_states["XAUUSD"] != "RECOVERY_REQUIRED":
                    await asyncio.sleep(0.01)

            await asyncio.wait_for(wait_for_terminal(), timeout=3.0)
            assert store.pending_market_tick_count("XAUUSD") == 0
            assert store.market_tick_recovery_required_symbols()["XAUUSD"] == (
                "upstream_feed_disconnected"
            )
            assert processor.symbol_metrics["XAUUSD"]["processed_ticks"] == 1
        finally:
            await processor.stop()

    asyncio.run(run())


def test_recovery_pending_waits_for_worker_replay_boundary_before_terminal(
    tmp_path: Path,
) -> None:
    store, _runtimes, _state, processor = _setup(tmp_path)

    async def run() -> None:
        await processor.start()
        try:
            await processor.mark_external_recovery_pending(
                "XAUUSD", "upstream_feed_disconnected"
            )
            await asyncio.sleep(0.05)
            assert processor.symbol_states["XAUUSD"] == "RECOVERY_PENDING"
            assert store.market_tick_recovery_required_symbols() == {}
        finally:
            await processor.stop()

    asyncio.run(run())

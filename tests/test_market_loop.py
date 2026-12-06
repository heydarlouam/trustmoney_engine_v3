from __future__ import annotations

import asyncio
import json
import threading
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

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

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

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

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


def test_market_tick_backlog_never_latches_a_fatal_stop(tmp_path: Path) -> None:
    store, runtimes, state, _ = _setup(tmp_path)
    instrument = Instrument("XAUUSD", D(100), D("0.01"), D("1.00"), D("0.01"), 2)
    processor = AccountMarketProcessor(
        store, runtimes, state, OrderProcessor({"XAUUSD": instrument}), max_queue_size=1
    )
    now = datetime.now(UTC)
    quote = _quote(now)
    state.update(quote, local_received_at=now)
    processor.notify_quote(quote)
    processor.notify_quote(quote)

    assert processor.queue_depth == 2
    assert processor.fatal_error is None
    assert processor.last_error is None


def test_market_loop_continues_after_one_snapshot_raises(
    tmp_path: Path, monkeypatch: Any
) -> None:
    _store, _runtimes, _state, processor = _setup(tmp_path)
    calls = 0
    recovered = asyncio.Event()

    async def process_snapshot(*args: Any, **kwargs: Any) -> dict[str, int]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("single_snapshot_failure")
        recovered.set()
        return {"committed_accounts": 0, "skipped_accounts": 0, "committed_transitions": 0}

    monkeypatch.setattr(processor, "process_snapshot", process_snapshot)

    async def run() -> None:
        task = asyncio.create_task(processor._run())
        processor._queue.put_nowait(({}, {}))
        processor._queue.put_nowait(({}, {}))
        await asyncio.wait_for(recovered.wait(), timeout=1)
        processor._stopping = True
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(run())
    assert calls == 2
    assert processor.last_error is None
    assert processor.fatal_error is None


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

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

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

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=current))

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


def test_liquidation_waits_for_a_quote_for_every_open_position_symbol(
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
    store, runtimes, state, market_processor = _setup(tmp_path, snapshot=account)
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

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

    assert result["committed_accounts"] == 0
    assert result["skipped_accounts"] == 1
    assert store.load_account("u1") == account
    assert {item["id"] for item in store.list_active_orders("u1")} == {"o1", "o2"}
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

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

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
            state.snapshot(), now=live_at + timedelta(milliseconds=1)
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

    result = asyncio.run(market_processor.process_snapshot(state.snapshot(), now=now))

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

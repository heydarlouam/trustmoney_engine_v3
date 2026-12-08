from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import pytest

from trustmoney_engine.domain import Instrument, MarketQuote
from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.intake import OrderIntakeWorker
from trustmoney_engine.trading.processor import OrderProcessor


class FakeBootstrap:
    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime
        self.calls = 0

    async def prepare_new_order(self, user_id: str, current_request_id: str | None = None) -> Any:
        assert user_id == "u1"
        self.calls += 1
        return self.runtime


def _setup(tmp_path: Path) -> tuple[SQLiteStore, RuntimeManager, MarketState, OrderIntakeWorker]:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    snapshot = {
        "id": "a1", "balance": "1000", "equity": "1000", "floating_pnl": "0",
        "used_margin": "0", "free_margin": "1000", "pending_margin": "0",
        "margin_level": None, "leverage": 300, "account_version": 1,
        "is_active": True, "profile_active": True, "liquidation_status": "active",
    }
    store.save_account("u1", "a1", snapshot, 1, datetime.now(UTC).isoformat())
    runtimes = RuntimeManager(store)
    runtime = runtimes.get_or_load("u1")
    instrument = Instrument("XAUUSD", D(100), D("0.01"), D(1), D("0.01"), 2)
    market = MarketState(5)
    now = datetime.now(UTC)
    market.update(MarketQuote("XAUUSD", D(2000), D("2000.5"), now, now))
    market.set_market_state("XAUUSD", "open", checked_at=now)
    bootstrap = FakeBootstrap(runtime)
    worker = OrderIntakeWorker(
        store=store,
        runtimes=runtimes,
        bootstrap=bootstrap,  # type: ignore[arg-type]
        processor=OrderProcessor({"XAUUSD": instrument}),
        quotes=market,
        instruments={"XAUUSD": instrument},
    )
    return store, runtimes, market, worker


def test_worker_processes_market_intent_and_commits_account_order_receipt_outbox(
    tmp_path: Path,
) -> None:
    import asyncio
    store, runtimes, _, worker = _setup(tmp_path)
    now = datetime.now(UTC).isoformat()
    payload = {
        "request_id": "r1", "user_id": "u1", "account_id": "a1",
        "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
        "order_type": "market", "size": "0.10",
    }
    store.accept_request("r1", "u1", "place_order", payload, now)

    result = asyncio.run(worker.process_batch())

    assert result == {"claimed": 1, "completed": 1, "retried": 0}
    account = store.load_account("u1")
    assert account is not None
    assert account["balance"] == "996.00000000"
    active_orders = store.list_active_orders("u1")
    assert len(active_orders) == 1
    assert active_orders[0]["id"] == "r1"
    assert active_orders[0]["entry_price"] == "2000.5"
    with store.reader() as db:
        assert db.execute(
            "SELECT state FROM request_receipts WHERE request_id='r1'"
        ).fetchone()["state"] == "completed"
        assert db.execute(
            "SELECT status,event_type FROM outbox WHERE request_id='r1'"
        ).fetchone()[:] == ("pending", "sync_order")
        assert db.execute(
            "SELECT status FROM intake_queue WHERE request_id='r1'"
        ).fetchone()["status"] == "completed"
    refreshed = runtimes.get_or_load("u1")
    assert refreshed.account_snapshot["balance"] == "996.00000000"

    # A client retry after the local decision committed must replay the receipt
    # without claiming or executing the same financial/order transition again.
    replay = store.accept_request("r1", "u1", "place_order", payload, "later")
    assert replay == {"request_id": "r1", "state": "accepted_for_processing"}
    replay_result = asyncio.run(worker.process_batch())
    assert replay_result == {"claimed": 0, "completed": 0, "retried": 0}
    replayed_account = store.load_account("u1")
    assert replayed_account is not None
    assert replayed_account["balance"] == "996.00000000"
    assert len(store.list_active_orders("u1")) == 1
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM request_receipts").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 1


def test_worker_retries_when_required_quote_is_missing(tmp_path: Path) -> None:
    import asyncio
    store, _, _, worker = _setup(tmp_path)
    worker.quotes = MarketState(5)
    store.accept_request(
        "r2", "u1", "place_order",
        {
            "request_id": "r2", "user_id": "u1", "account_id": "a1",
            "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
            "order_type": "market", "size": "0.10",
        },
        datetime.now(UTC).isoformat(),
    )
    result = asyncio.run(worker.process_batch())
    assert result == {"claimed": 1, "completed": 0, "retried": 1}
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM intake_queue WHERE request_id='r2'"
        ).fetchone()["status"] == "accepted"
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_worker_retries_wrong_account_identity_without_mutating_account(
    tmp_path: Path,
) -> None:
    import asyncio
    store, _, _, worker = _setup(tmp_path)
    store.accept_request(
        "r3", "u1", "place_order",
        {
            "request_id": "r3", "user_id": "u1", "account_id": "other-account",
            "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
            "order_type": "market", "size": "0.10",
        },
        datetime.now(UTC).isoformat(),
    )
    result = asyncio.run(worker.process_batch())
    assert result == {"claimed": 1, "completed": 0, "retried": 1}
    assert store.load_account("u1")["balance"] == "1000"
    assert store.list_active_orders("u1") == []


def test_intake_worker_has_managed_start_and_stop_lifecycle(tmp_path: Path) -> None:
    import asyncio

    _, _, _, worker = _setup(tmp_path)

    async def run() -> None:
        await worker.start(poll_interval_seconds=0.01)
        await asyncio.sleep(0)
        assert worker.is_running
        await worker.stop()
        assert not worker.is_running

    asyncio.run(run())



def test_worker_waits_for_market_readiness_before_claiming_intents(tmp_path: Path) -> None:
    import asyncio

    store, _, _, worker = _setup(tmp_path)
    ready = [False]
    worker.readiness = lambda: ready[0]
    store.accept_request(
        "r-ready", "u1", "place_order",
        {
            "request_id": "r-ready", "user_id": "u1", "account_id": "a1",
            "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
            "order_type": "market", "size": "0.10",
        },
        datetime.now(UTC).isoformat(),
    )

    async def run() -> None:
        await worker.start(poll_interval_seconds=0.01)
        await asyncio.sleep(0.04)
        with store.reader() as db:
            row = db.execute(
                "SELECT status,attempts FROM intake_queue WHERE request_id='r-ready'"
            ).fetchone()
        assert tuple(row) == ("accepted", 0)

        ready[0] = True
        for _ in range(100):
            with store.reader() as db:
                status = db.execute(
                    "SELECT status FROM intake_queue WHERE request_id='r-ready'"
                ).fetchone()["status"]
            if status == "completed":
                break
            await asyncio.sleep(0.01)
        await worker.stop()
        assert status == "completed"

    asyncio.run(run())


def test_intake_processes_different_users_concurrently(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    import asyncio

    store, _, _, worker = _setup(tmp_path)
    worker.max_concurrency = 2
    now = datetime.now(UTC).isoformat()
    for request_id, user_id in (("r-u1", "u1"), ("r-u2", "u2")):
        store.accept_request(
            request_id, user_id, "place_order",
            {
                "request_id": request_id, "user_id": user_id, "account_id": f"a-{user_id}",
                "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
                "order_type": "market", "size": "0.01",
            },
            now,
        )

    active = 0
    maximum = 0

    async def process_account(item: dict[str, Any]) -> None:
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(0.02)
        active -= 1

    monkeypatch.setattr(worker, "_process_item_locked", process_account)

    result = asyncio.run(worker.process_batch(batch_size=10))

    assert result == {"claimed": 2, "completed": 2, "retried": 0}
    assert maximum == 2


def test_newly_accepted_work_wakes_idle_intake_worker(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    import asyncio

    _, _, _, worker = _setup(tmp_path)
    calls = 0

    async def process_batch(batch_size: int = 10) -> dict[str, int]:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"claimed": 0, "completed": 0, "retried": 0}
        worker._stopping = True
        return {"claimed": 1, "completed": 1, "retried": 0}

    monkeypatch.setattr(worker, "process_batch", process_batch)

    async def run() -> None:
        await worker.start(poll_interval_seconds=10)
        await asyncio.sleep(0)
        worker.notify_new_work()
        assert worker._task is not None
        await worker._task
        await worker.stop()

    asyncio.run(run())
    assert calls == 2


def test_worker_modifies_pending_order_size_price_and_margin_atomically(
    tmp_path: Path,
) -> None:
    import asyncio

    store, runtimes, _, worker = _setup(tmp_path)
    now = datetime.now(UTC).isoformat()
    snapshot = store.load_account("u1")
    assert snapshot is not None
    snapshot.update({
        "pending_margin": "66.66666667",
        "free_margin": "933.33333333",
    })
    store.save_account("u1", "a1", snapshot, 1, now)
    pending = {
        "id": "pending-1", "user_id": "u1", "account_id": "a1",
        "symbol": "XAUUSD", "side": "buy", "order_type": "limit",
        "size": "0.10", "status": "pending", "leverage": 300,
        "margin": "66.66666667", "commission": "0", "pnl": "0",
        "pending_price": "2000", "entry_price": None, "exit_price": None,
        "stop_loss": "1900", "take_profit": "2100", "version": 1,
    }
    store.save_order(
        "pending-1", "u1", "a1", "pending", 1, pending, now,
    )
    runtimes.refresh("u1")
    store.accept_request(
        "modify-pending-1", "u1", "modify_order",
        {
            "request_id": "modify-pending-1", "user_id": "u1",
            "account_id": "a1", "operation": "modify_order",
            "order_id": "pending-1", "size": "0.20",
            "pending_price": "1900",
        },
        now,
    )

    result = asyncio.run(worker.process_batch())

    assert result == {"claimed": 1, "completed": 1, "retried": 0}
    updated_account = store.load_account("u1")
    assert updated_account is not None
    assert updated_account["pending_margin"] == "126.66666667"
    assert updated_account["free_margin"] == "873.33333333"
    updated_order = store.list_active_orders("u1")[0]
    assert updated_order["size"] == "0.20"
    assert updated_order["pending_price"] == "1900"
    assert updated_order["margin"] == "126.66666667"
    assert updated_order["version"] == 2
    assert updated_order["stop_loss"] == "1900"
    assert updated_order["take_profit"] == "2100"
    with store.reader() as db:
        sync = db.execute(
            "SELECT payload_json FROM outbox WHERE request_id='modify-pending-1'"
        ).fetchone()
    assert sync is not None
    assert '"size":"0.20"' in sync["payload_json"]
    assert '"pending_price":"1900"' in sync["payload_json"]


@pytest.mark.parametrize("operation", ["cancel_order", "modify_order"])
def test_order_mutation_waits_without_consuming_attempts_while_market_is_closed(
    tmp_path: Path, operation: str,
) -> None:
    import asyncio

    store, runtimes, market, worker = _setup(tmp_path)
    now = datetime.now(UTC)
    snapshot = store.load_account("u1")
    assert snapshot is not None
    snapshot.update({"pending_margin": "66.66666667", "free_margin": "933.33333333"})
    store.save_account("u1", "a1", snapshot, 1, now.isoformat())
    pending = {
        "id": "closed-pending", "user_id": "u1", "account_id": "a1",
        "symbol": "XAUUSD", "side": "buy", "order_type": "limit",
        "size": "0.10", "status": "pending", "leverage": 300,
        "margin": "66.66666667", "commission": "0", "pnl": "0",
        "pending_price": "2000", "entry_price": None, "exit_price": None,
        "stop_loss": "1900", "take_profit": "2100", "version": 1,
    }
    store.save_order("closed-pending", "u1", "a1", "pending", 1, pending, now.isoformat())
    runtimes.refresh("u1")
    assert market.set_market_state("XAUUSD", "closed", checked_at=now)
    payload = {
        "request_id": f"closed-{operation}", "user_id": "u1", "account_id": "a1",
        "operation": operation, "order_id": "closed-pending",
    }
    if operation == "modify_order":
        payload["stop_loss"] = "1890"
        payload["take_profit"] = "2200"
    store.accept_request(payload["request_id"], "u1", operation, payload, now.isoformat())

    deferred = asyncio.run(worker.process_batch())

    assert deferred == {"claimed": 1, "completed": 0, "retried": 1}
    unchanged = store.list_active_orders("u1")[0]
    assert unchanged["status"] == "pending"
    assert unchanged["version"] == 1
    assert unchanged["margin"] == "66.66666667"
    assert unchanged["stop_loss"] == "1900"
    assert unchanged["take_profit"] == "2100"
    account_after_defer = store.load_account("u1")
    assert account_after_defer is not None
    assert account_after_defer["pending_margin"] == "66.66666667"
    with store.reader() as db:
        queue = db.execute(
            "SELECT status,attempts,lease_expires_at,last_error FROM intake_queue WHERE request_id=?",
            (payload["request_id"],),
        ).fetchone()
        assert tuple(queue[:3]) == ("accepted", 0, None)
        assert queue["last_error"] == "market_closed_order_mutation_deferred"
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0

    reopened_at = now + timedelta(seconds=10)
    assert market.set_market_state("XAUUSD", "open", checked_at=reopened_at)
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET next_attempt_at=? WHERE request_id=?",
            (datetime.now(UTC).isoformat(), payload["request_id"]),
        )
    completed = asyncio.run(worker.process_batch())
    assert completed == {"claimed": 1, "completed": 1, "retried": 0}
    final_orders = store.list_active_orders("u1")
    if operation == "cancel_order":
        assert final_orders == []
        assert store.load_account("u1")["pending_margin"] == "0.00000000"
    else:
        assert final_orders[0]["status"] == "pending"
        assert final_orders[0]["version"] == 2
        assert final_orders[0]["stop_loss"] == "1890"
        assert final_orders[0]["take_profit"] == "2200"
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 1

def test_market_tick_backpressure_isolated_to_affected_symbol(tmp_path: Path) -> None:
    store, runtimes, market, worker = _setup(tmp_path)
    now = datetime.now(UTC)
    worker.symbol_processing_state = lambda symbol: (
        "BACKPRESSURED" if symbol == "XAUUSD" else "LIVE"
    )
    btc_instrument = Instrument("BTCUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2)
    worker.instruments["BTCUSD"] = btc_instrument
    worker.processor.instruments["BTCUSD"] = btc_instrument
    market.update(
        MarketQuote(
            "BTCUSD", D(44000), D(44001), now, now,
            mid=D("44000.5"), source="BiQuote",
        )
    )
    second_snapshot = {
        "id": "a2", "balance": "1000", "equity": "1000", "floating_pnl": "0",
        "used_margin": "0", "free_margin": "1000", "pending_margin": "0",
        "margin_level": None, "leverage": 300, "account_version": 1,
        "is_active": True, "profile_active": True, "liquidation_status": "active",
    }
    store.save_account("u2", "a2", second_snapshot, 1, now.isoformat())
    runtimes.get_or_load("u2")

    class MultiAccountBootstrap:
        async def prepare_new_order(
            self, user_id: str, current_request_id: str | None = None
        ) -> Any:
            return runtimes.get_or_load(user_id)

    worker.bootstrap = MultiAccountBootstrap()  # type: ignore[assignment]
    for request_id, user_id, account_id, symbol in (
        ("blocked-xau", "u1", "a1", "XAUUSD"),
        ("live-btc", "u2", "a2", "BTCUSD"),
    ):
        store.accept_request(
            request_id,
            user_id,
            "place_order",
            {
                "request_id": request_id,
                "user_id": user_id,
                "account_id": account_id,
                "operation": "place_order",
                "symbol": symbol,
                "side": "buy",
                "order_type": "market",
                "size": "0.10",
            },
            now.isoformat(),
        )

    result = asyncio.run(worker.process_batch())

    assert result == {"claimed": 2, "completed": 1, "retried": 1}
    assert store.list_active_orders("u1") == []
    active_btc = store.list_active_orders("u2")
    assert len(active_btc) == 1
    assert active_btc[0]["symbol"] == "BTCUSD"
    with store.reader() as db:
        blocked = db.execute(
            "SELECT status,attempts,last_error FROM intake_queue WHERE request_id='blocked-xau'"
        ).fetchone()
    assert blocked["status"] == "accepted"
    assert blocked["attempts"] == 0
    assert blocked["last_error"] == "market_tick_processing_unavailable"



def test_order_intake_waits_for_durable_tick_backlog_without_consuming_attempts(
    tmp_path: Path,
) -> None:
    store, _runtimes, _market, worker = _setup(tmp_path)
    now = datetime.now(UTC)
    pending_ticks = {"XAUUSD": 1}
    worker.symbol_processing_state = lambda _symbol: "LIVE"
    worker.symbol_pending_ticks = lambda symbol: pending_ticks.get(symbol, 0)
    request_id = "pending-order-waits-for-ticks"
    store.accept_request(
        request_id,
        "u1",
        "place_order",
        {
            "request_id": request_id,
            "user_id": "u1",
            "account_id": "a1",
            "operation": "place_order",
            "symbol": "XAUUSD",
            "side": "buy",
            "order_type": "limit",
            "size": "0.10",
            "pending_price": "1900",
        },
        now.isoformat(),
    )

    deferred = asyncio.run(worker.process_batch())
    assert deferred == {"claimed": 1, "completed": 0, "retried": 1}
    assert store.list_active_orders("u1") == []
    with store.reader() as db:
        row = db.execute(
            "SELECT status,attempts,last_error FROM intake_queue WHERE request_id=?",
            (request_id,),
        ).fetchone()
    assert row["status"] == "accepted"
    assert row["attempts"] == 0
    assert row["last_error"] == "market_tick_processing_pending"

    pending_ticks["XAUUSD"] = 0
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET next_attempt_at=? WHERE request_id=?",
            (datetime.now(UTC).isoformat(), request_id),
        )
    completed = asyncio.run(worker.process_batch())
    assert completed == {"claimed": 1, "completed": 1, "retried": 0}
    active = store.list_active_orders("u1")
    assert len(active) == 1
    assert active[0]["symbol"] == "XAUUSD"
    assert active[0]["status"] == "pending"

def test_order_mutation_defers_while_its_symbol_tick_lane_is_unavailable(
    tmp_path: Path,
) -> None:
    store, runtimes, _market, worker = _setup(tmp_path)
    now = datetime.now(UTC)
    order = {
        "id": "pending-xau",
        "user_id": "u1",
        "account_id": "a1",
        "symbol": "XAUUSD",
        "side": "buy",
        "order_type": "limit",
        "size": "0.10",
        "status": "pending",
        "leverage": 300,
        "margin": "66.66666667",
        "commission": "0",
        "pnl": "0",
        "pending_price": "1900",
        "entry_price": None,
        "exit_price": None,
        "stop_loss": None,
        "take_profit": None,
        "version": 1,
    }
    store.save_order(
        "pending-xau", "u1", "a1", "pending", 1, order, now.isoformat()
    )
    runtimes.refresh("u1")
    worker.symbol_processing_state = lambda _symbol: "RECOVERY_REQUIRED"
    store.accept_request(
        "cancel-during-recovery",
        "u1",
        "cancel_order",
        {
            "request_id": "cancel-during-recovery",
            "user_id": "u1",
            "account_id": "a1",
            "operation": "cancel_order",
            "order_id": "pending-xau",
        },
        now.isoformat(),
    )

    result = asyncio.run(worker.process_batch())

    assert result == {"claimed": 1, "completed": 0, "retried": 1}
    unchanged = store.list_active_orders("u1")[0]
    assert unchanged["status"] == "pending"
    assert unchanged["version"] == 1
    with store.reader() as db:
        row = db.execute(
            "SELECT status,attempts,last_error FROM intake_queue WHERE request_id='cancel-during-recovery'"
        ).fetchone()
    assert row["status"] == "accepted"
    assert row["attempts"] == 0
    assert row["last_error"] == (
        "market_tick_processing_unavailable_order_mutation_deferred"
    )

def test_pending_order_intake_waits_for_backpressured_symbol_without_consuming_attempts(
    tmp_path: Path,
) -> None:
    store, _runtimes, _market, worker = _setup(tmp_path)
    now = datetime.now(UTC)
    worker.symbol_processing_state = lambda _symbol: "BACKPRESSURED"
    store.accept_request(
        "pending-during-backpressure",
        "u1",
        "place_order",
        {
            "request_id": "pending-during-backpressure",
            "user_id": "u1",
            "account_id": "a1",
            "operation": "place_order",
            "symbol": "XAUUSD",
            "side": "buy",
            "order_type": "limit",
            "size": "0.10",
            "pending_price": "1900",
        },
        now.isoformat(),
    )

    result = asyncio.run(worker.process_batch())

    assert result == {"claimed": 1, "completed": 0, "retried": 1}
    assert store.list_active_orders("u1") == []
    with store.reader() as db:
        row = db.execute(
            "SELECT status,attempts,last_error FROM intake_queue "
            "WHERE request_id='pending-during-backpressure'"
        ).fetchone()
    assert row["status"] == "accepted"
    assert row["attempts"] == 0
    assert row["last_error"] == "market_tick_processing_unavailable"



def test_pending_order_accepted_before_market_close_defers_without_attempt_until_reopen(
    tmp_path: Path,
) -> None:
    store, _runtimes, market, worker = _setup(tmp_path)
    now = datetime.now(UTC)
    market.set_market_state("XAUUSD", "open", checked_at=now)
    payload = {
        "request_id": "pending-before-close",
        "user_id": "u1",
        "account_id": "a1",
        "operation": "place_order",
        "symbol": "XAUUSD",
        "side": "buy",
        "order_type": "limit",
        "size": "0.10",
        "pending_price": "1900",
    }
    store.accept_request(
        payload["request_id"], "u1", "place_order", payload, now.isoformat()
    )
    market.set_market_state("XAUUSD", "closed", checked_at=now + timedelta(seconds=1))

    deferred = asyncio.run(worker.process_batch())

    assert deferred == {"claimed": 1, "completed": 0, "retried": 1}
    assert store.list_active_orders("u1") == []
    account = store.load_account("u1")
    assert account is not None
    assert account["pending_margin"] == "0"
    with store.reader() as db:
        row = db.execute(
            "SELECT status,attempts,last_error FROM intake_queue WHERE request_id=?",
            (payload["request_id"],),
        ).fetchone()
        assert tuple(row[:2]) == ("accepted", 0)
        assert row["last_error"] == "market_closed_order_placement_deferred"
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0

    market.set_market_state("XAUUSD", "open", checked_at=now + timedelta(seconds=10))
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET next_attempt_at=? WHERE request_id=?",
            (datetime.now(UTC).isoformat(), payload["request_id"]),
        )

    completed = asyncio.run(worker.process_batch())

    assert completed == {"claimed": 1, "completed": 1, "retried": 0}
    orders = store.list_active_orders("u1")
    assert len(orders) == 1
    assert orders[0]["status"] == "pending"
    account_after = store.load_account("u1")
    assert account_after is not None
    assert account_after["pending_margin"] == "63.33333333"


def test_synced_rejected_order_intent_releases_user_fifo(tmp_path: Path) -> None:
    store, _, _, _ = _setup(tmp_path)
    now = datetime.now(UTC)
    first = {
        "request_id": "rejected-first", "user_id": "u1", "account_id": "a1",
        "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
        "order_type": "market", "size": "0.10",
    }
    second = {
        "request_id": "next-request", "user_id": "u1", "account_id": "a1",
        "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
        "order_type": "market", "size": "0.10",
    }
    store.accept_request(first["request_id"], "u1", "place_order", first, now.isoformat())
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET status='failed',attempts=max_attempts,last_error=? WHERE request_id=?",
            ("ValueError: insufficient_free_margin", first["request_id"]),
        )
    # State 2 is written only after Supabase confirms the rejection.
    store.mark_order_intent_rejected(first["request_id"])
    later = (now + timedelta(seconds=1)).isoformat()
    store.accept_request(second["request_id"], "u1", "place_order", second, later)
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET next_attempt_at=? WHERE request_id=?",
            (now.isoformat(), second["request_id"]),
        )

    claimed = store.claim_intake()

    assert [item["request_id"] for item in claimed] == ["next-request"]


def test_unsynchronized_failed_order_intent_keeps_user_fifo_blocked(tmp_path: Path) -> None:
    store, _, _, _ = _setup(tmp_path)
    now = datetime.now(UTC)
    first = {
        "request_id": "failed-unsynced", "user_id": "u1", "account_id": "a1",
        "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
        "order_type": "market", "size": "0.10",
    }
    second = {
        "request_id": "must-wait", "user_id": "u1", "account_id": "a1",
        "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
        "order_type": "market", "size": "0.10",
    }
    store.accept_request(first["request_id"], "u1", "place_order", first, now.isoformat())
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET status='failed',attempts=max_attempts,last_error=? WHERE request_id=?",
            ("ValueError: insufficient_free_margin", first["request_id"]),
        )
    later = (now + timedelta(seconds=1)).isoformat()
    store.accept_request(second["request_id"], "u1", "place_order", second, later)

    assert store.claim_intake() == []

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import pytest

from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.financial import FinancialEventWorker
from trustmoney_engine.trading.instruments import INSTRUMENTS
from trustmoney_engine.trading.processor import OrderProcessor


def _account() -> dict[str, Any]:
    return {
        "id": "a1", "user_id": "u1",
        "balance": Decimal("1000.00000000"),
        "equity": Decimal("1000.00000000"),
        "floating_pnl": Decimal("0.00000000"),
        "used_margin": Decimal("0.00000000"),
        "free_margin": Decimal("1000.00000000"),
        "pending_margin": Decimal("0.00000000"),
        "margin_level": None,
        "leverage": 300, "account_version": 1,
        "liquidation_status": "active", "is_active": True,
        "profile_active": True,
    }


class FakeFinancialSupabase:
    def __init__(self, events: list[dict[str, Any]] | None = None) -> None:
        self.events = list(events or [])
        self.completed: list[dict[str, Any]] = []
        self.failed: list[dict[str, Any]] = []
        self.renewed: list[str] = []
        self.sync_versions: list[int] = []
        self.claim_batch_sizes: list[int] = []
        self.bootstrap_payload: dict[str, Any] | None = None
        self.store: SQLiteStore | None = None
        self.results: dict[str, dict[str, Any]] = {}

    def bind_store(self, store: SQLiteStore) -> None:
        self.store = store

    async def claim_financial_events(
        self, worker_id: str, batch_size: int = 10, lease_seconds: int = 60,
    ) -> list[dict[str, Any]]:
        self.claim_batch_sizes.append(batch_size)
        claimed, self.events = self.events[:batch_size], self.events[batch_size:]
        return claimed

    async def renew_financial_event(
        self, request_id: str, worker_id: str, lease_seconds: int = 60,
    ) -> dict[str, Any]:
        self.renewed.append(request_id)
        return {
            "request_id": request_id,
            "worker_id": worker_id,
            "lease_expires_at": datetime.now(UTC).isoformat(),
        }

    async def fail_financial_event(
        self, request_id: str, worker_id: str, error: str, retry_delay_seconds: int = 5,
    ) -> dict[str, Any]:
        self.failed.append({"request_id": request_id, "error": error})
        return {"request_id": request_id, "status": "pending"}

    async def apply_financial_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.completed.append(payload)
        request_id = payload["p_request_id"]
        if request_id in self.results:
            return {**self.results[request_id], "idempotent": True}
        if self.store is None:
            raise AssertionError("fake Supabase store was not bound")
        user_id = self.event_users[request_id]
        event_type = self.event_types[request_id]
        event_payload = self.event_payloads[request_id]
        current = self.store.load_account(user_id)
        if current is None:
            raise AssertionError("fake Supabase account snapshot is missing")
        balance = Decimal(str(current["balance"]))
        old_balance = balance
        amount = Decimal(str(event_payload.get("amount", 0)))
        delta = Decimal(str(event_payload.get("delta", 0)))
        outcome = "applied"
        reason = None
        reject_reason = payload.get("p_reject_reason")
        if event_type == "deposit_approval":
            balance += amount
        elif event_type == "deposit_rejection":
            pass
        elif event_type == "withdrawal_request":
            if reject_reason:
                outcome, reason = "rejected", reject_reason
            elif amount > balance:
                outcome, reason = "rejected", "insufficient_balance"
            else:
                balance -= amount
        elif event_type == "withdrawal_approval":
            pass
        elif event_type == "withdrawal_rejection":
            balance += amount
        elif event_type == "balance_adjustment":
            balance += delta
        else:
            raise AssertionError(f"unsupported fake financial event: {event_type}")
        floating = Decimal(str(current["floating_pnl"]))
        used = Decimal(str(current["used_margin"]))
        pending = Decimal(str(current["pending_margin"]))
        equity = balance + floating
        free = equity - used - pending
        margin_level = None if used == 0 else (equity / used * 100).quantize(
            Decimal("0.00000001")
        )
        snapshot = {
            "balance": balance.quantize(Decimal("0.00000001")),
            "equity": equity.quantize(Decimal("0.00000001")),
            "floating_pnl": floating.quantize(Decimal("0.00000001")),
            "used_margin": used.quantize(Decimal("0.00000001")),
            "free_margin": free.quantize(Decimal("0.00000001")),
            "pending_margin": pending.quantize(Decimal("0.00000001")),
            "margin_level": margin_level,
            "withdrawal_review_pending": False,
        }
        version_increment = int(balance != old_balance)
        result = {
            "request_id": request_id,
            "event_type": event_type,
            "outcome": outcome,
            "reason": reason,
            "account_version": payload["p_expected_account_version"] + version_increment,
            "account_snapshot": snapshot,
            "idempotent": False,
        }
        self.results[request_id] = result
        return result

    async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
        if self.bootstrap_payload is None:
            raise AssertionError("local account snapshot should avoid bootstrap")
        return self.bootstrap_payload

    async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        version = int(payload["expected_account_version"]) + 1
        self.sync_versions.append(version)
        order = payload["order"]
        return {
            "request_id": payload["request_id"],
            "event_type": payload["event_type"],
            "account_version": version,
            "order_id": order["id"],
            "order_status": order["status"],
        }

    async def sync_pending_fill(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("not expected")

    async def sync_liquidation(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("not expected")

    event_types: ClassVar[dict[str, str]] = {}
    event_payloads: ClassVar[dict[str, dict[str, Any]]] = {}
    event_users: ClassVar[dict[str, str]] = {}


def _event(
    request_id: str, event_type: str, payload: dict[str, Any],
    user_id: str = "u1",
) -> dict[str, Any]:
    FakeFinancialSupabase.event_types[request_id] = event_type
    FakeFinancialSupabase.event_payloads[request_id] = payload
    FakeFinancialSupabase.event_users[request_id] = user_id
    return {
        "id": f"event-{request_id}",
        "request_id": request_id,
        "user_id": user_id,
        "transaction_id": None,
        "event_type": event_type,
        "payload": payload,
        "status": "processing",
    }


def _worker(
    store: SQLiteStore, runtimes: RuntimeManager, supabase: FakeFinancialSupabase,
    market_state: Any | None = None,
) -> FinancialEventWorker:
    supabase.bind_store(store)
    return FinancialEventWorker(
        store, runtimes, supabase, market_state or MarketState(5),
        OrderProcessor(INSTRUMENTS), worker_id="test-financial-worker",
        poll_interval_seconds=0.01, lease_seconds=60,
    )


def test_financial_cold_bootstrap_does_not_restore_withdrawal_trading_hold(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    runtimes = RuntimeManager(store)
    supabase = FakeFinancialSupabase([
        _event("deposit-after-withdrawal", "deposit_approval", {"amount": Decimal(5)}),
    ])
    supabase.bootstrap_payload = {
        "profile_exists": True,
        "account_exists": True,
        "profile": {"is_active": True, "role": "user"},
        "account": _account(),
        "active_orders": [],
        "unresolved_financial_events": [],
        "can_trade": False,
        "withdrawal_review_pending": True,
    }

    asyncio.run(_worker(store, runtimes, supabase).run_once())

    final = store.load_account("u1")
    assert final is not None
    assert final["balance"] == Decimal("1005.00000000")
    assert final["withdrawal_review_pending"] is False
    assert supabase.completed[0]["p_reject_reason"] is None

def test_deposit_approval_is_applied_once_and_persisted(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", _account(), 1, datetime.now(UTC).isoformat())
    runtimes = RuntimeManager(store)
    supabase = FakeFinancialSupabase([_event("f1", "deposit_approval", {"amount": Decimal("25.50")})])

    processed = asyncio.run(_worker(store, runtimes, supabase).run_once())

    assert processed == 1
    snapshot = store.load_account("u1")
    assert snapshot is not None
    assert snapshot["balance"] == Decimal("1025.50000000")
    assert snapshot["equity"] == Decimal("1025.50000000")
    assert store.account_versions("u1") == (2, 2)
    receipt = store.get_financial_event_receipt("f1")
    assert receipt is not None and receipt["state"] == "completed"
    assert len(supabase.completed) == 1
    assert supabase.claim_batch_sizes == [8]


def test_withdrawal_request_is_rejected_without_negative_balance(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", _account(), 1, datetime.now(UTC).isoformat())
    runtimes = RuntimeManager(store)
    supabase = FakeFinancialSupabase([
        _event("f2", "withdrawal_request", {"amount": Decimal(1001)})
    ])

    asyncio.run(_worker(store, runtimes, supabase).run_once())

    snapshot = store.load_account("u1")
    assert snapshot is not None
    assert snapshot["balance"] == Decimal("1000.00000000")
    assert supabase.results["f2"]["outcome"] == "rejected"
    assert supabase.results["f2"]["reason"] == "insufficient_balance"


def test_prepared_completion_recovers_after_remote_commit_response_loss(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", _account(), 1, now)
    payload = {"amount": Decimal("5.00")}
    store.record_financial_event("f3", "u1", "deposit_approval", payload, now)
    FakeFinancialSupabase.event_types["f3"] = "deposit_approval"
    FakeFinancialSupabase.event_payloads["f3"] = payload
    FakeFinancialSupabase.event_users["f3"] = "u1"
    completion = {
        "p_request_id": "f3",
        "p_worker_id": "previous-worker",
        "p_expected_account_version": 1,
        "p_reject_reason": None,
    }
    store.prepare_financial_event_completion(
        "f3", "u1", "deposit_approval", payload, completion, now,
    )
    supabase = FakeFinancialSupabase()
    supabase.results["f3"] = {
        "request_id": "f3",
        "event_type": "deposit_approval",
        "outcome": "applied",
        "reason": None,
        "account_version": 2,
        "account_snapshot": {
            "balance": Decimal("1005.00000000"),
            "equity": Decimal("1005.00000000"),
            "floating_pnl": Decimal("0E-8"),
            "used_margin": Decimal("0E-8"),
            "free_margin": Decimal("1005.00000000"),
            "pending_margin": Decimal("0E-8"),
            "margin_level": None,
            "withdrawal_review_pending": False,
        },
        "idempotent": False,
    }
    worker = _worker(store, RuntimeManager(store), supabase)

    asyncio.run(worker.run_once())

    snapshot = store.load_account("u1")
    assert snapshot is not None
    assert snapshot["balance"] == Decimal("1005.00000000")
    assert store.get_financial_event_receipt("f3")["state"] == "completed"  # type: ignore[index]
    assert supabase.completed[0]["p_worker_id"] == "previous-worker"


@pytest.mark.parametrize(
    ("status", "used_margin", "pending_margin", "floating_pnl"),
    [
        ("open", Decimal(20), Decimal(0), Decimal(10)),
        ("pending", Decimal(0), Decimal(20), Decimal(0)),
    ],
)
def test_withdrawal_request_rejects_active_orders_without_closing_them(
    tmp_path: Path,
    status: str,
    used_margin: Decimal,
    pending_margin: Decimal,
    floating_pnl: Decimal,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    snapshot = _account()
    snapshot.update({
        "floating_pnl": floating_pnl,
        "used_margin": used_margin,
        "pending_margin": pending_margin,
        "equity": Decimal(1000) + floating_pnl,
        "free_margin": Decimal(1000) + floating_pnl - used_margin - pending_margin,
        "margin_level": (
            None if used_margin == 0 else
            (Decimal(1000) + floating_pnl) / used_margin * 100
        ),
    })
    store.save_account("u1", "a1", snapshot, 1, now.isoformat())
    store.save_order(
        f"{status}-1", "u1", "a1", status, 1,
        {
            "id": f"{status}-1", "user_id": "u1", "account_id": "a1",
            "symbol": "XAUUSD", "side": "buy",
            "order_type": "market" if status == "open" else "limit",
            "size": "0.01", "status": status, "leverage": 300,
            "margin": str(used_margin or pending_margin),
            "commission": "0.04" if status == "open" else "0",
            "pnl": str(floating_pnl), "entry_price": "2000.00" if status == "open" else None,
            "pending_price": "1900.00" if status == "pending" else None,
            "version": 1,
        },
        now.isoformat(),
    )
    runtimes = RuntimeManager(store)
    runtimes.refresh("u1")
    supabase = FakeFinancialSupabase([
        _event("withdrawal-with-orders", "withdrawal_request", {"amount": Decimal(100)}),
    ])

    processed = asyncio.run(_worker(store, runtimes, supabase).run_once())

    assert processed == 1
    assert supabase.completed[0]["p_reject_reason"] == "withdrawal_active_orders"
    assert supabase.sync_versions == []
    active = store.list_active_orders("u1")
    assert len(active) == 1
    assert active[0]["id"] == f"{status}-1"
    assert active[0]["status"] == status
    final = store.load_account("u1")
    assert final is not None
    assert final["balance"] == Decimal("1000.00000000")
    assert final["used_margin"] == used_margin
    assert final["pending_margin"] == pending_margin
    assert final["floating_pnl"] == floating_pnl


def test_withdrawal_request_rejects_order_intent_accepted_before_request(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.save_account("u1", "a1", _account(), 1, now.isoformat())
    store.accept_request(
        "preexisting-order-intent", "u1", "place_order",
        {"request_id": "preexisting-order-intent"}, (now - timedelta(seconds=2)).isoformat(),
    )
    runtimes = RuntimeManager(store)
    event = _event("withdrawal-after-order-intent", "withdrawal_request", {"amount": Decimal(100)})
    event["created_at"] = now.isoformat()
    supabase = FakeFinancialSupabase([event])

    processed = asyncio.run(_worker(store, runtimes, supabase).run_once())

    assert processed == 1
    assert supabase.completed[0]["p_reject_reason"] == "withdrawal_active_orders"
    assert store.load_account("u1")["balance"] == Decimal("1000.00000000")  # type: ignore[index]


def test_withdrawal_request_allows_order_intents_accepted_after_registration(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.save_account("u1", "a1", _account(), 1, now.isoformat())
    store.accept_request(
        "later-order-intent", "u1", "place_order",
        {"request_id": "later-order-intent"}, (now + timedelta(seconds=2)).isoformat(),
    )
    runtimes = RuntimeManager(store)
    event = _event("withdrawal-before-order-intent", "withdrawal_request", {"amount": Decimal(100)})
    event["created_at"] = now.isoformat()
    supabase = FakeFinancialSupabase([event])

    processed = asyncio.run(_worker(store, runtimes, supabase).run_once())

    assert processed == 1
    assert supabase.results["withdrawal-before-order-intent"]["outcome"] == "applied"
    assert store.load_account("u1")["balance"] == Decimal("900.00000000")  # type: ignore[index]


def test_withdrawal_request_debits_before_admin_review_without_trading_hold(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", _account(), 1, datetime.now(UTC).isoformat())
    runtimes = RuntimeManager(store)
    supabase = FakeFinancialSupabase([
        _event("withdrawal-flat", "withdrawal_request", {"amount": Decimal(100)}),
    ])

    processed = asyncio.run(_worker(store, runtimes, supabase).run_once())

    assert processed == 1
    final = store.load_account("u1")
    assert final is not None
    assert final["balance"] == Decimal("900.00000000")
    assert final["withdrawal_review_pending"] is False
    assert supabase.results["withdrawal-flat"]["outcome"] == "applied"


@pytest.mark.parametrize("event_type", ["withdrawal_approval", "withdrawal_rejection"])
def test_withdrawal_review_preserves_positions_and_only_rejection_refunds(
    tmp_path: Path,
    event_type: str,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    snapshot = _account()
    snapshot.update({
        "balance": Decimal("900.00000000"),
        "equity": Decimal("910.00000000"),
        "floating_pnl": Decimal("10.00000000"),
        "used_margin": Decimal("20.00000000"),
        "free_margin": Decimal("890.00000000"),
        "pending_margin": Decimal("0.00000000"),
        "margin_level": Decimal("4550.00000000"),
    })
    store.save_account("u1", "a1", snapshot, 1, now.isoformat())
    review_at = now - timedelta(seconds=1)
    store.accept_request(
        "new-position", "u1", "place_order",
        {"request_id": "new-position"}, now.isoformat(),
    )
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET status='completed' WHERE request_id='new-position'"
        )
    store.save_order(
        "new-position", "u1", "a1", "open", 1,
        {
            "id": "new-position", "user_id": "u1", "account_id": "a1",
            "symbol": "XAUUSD", "side": "buy", "order_type": "market",
            "size": "0.03", "status": "open", "leverage": 300,
            "margin": "20.00000000", "commission": "0.12", "pnl": "10.00",
            "entry_price": "2000.00", "version": 1,
        },
        now.isoformat(),
    )
    runtimes = RuntimeManager(store)
    runtimes.refresh("u1")
    review_event = _event(
        "review-preserves-new-order", event_type, {"amount": Decimal(100)},
    )
    review_event["created_at"] = review_at.isoformat()
    supabase = FakeFinancialSupabase([review_event])

    processed = asyncio.run(_worker(store, runtimes, supabase).run_once())

    assert processed == 1
    assert supabase.results["review-preserves-new-order"]["outcome"] == "applied"
    assert [order["id"] for order in store.list_active_orders("u1")] == ["new-position"]
    final = store.load_account("u1")
    assert final is not None
    expected_balance = Decimal("1000.00000000") if event_type == "withdrawal_rejection" else Decimal("900.00000000")
    assert final["balance"] == expected_balance
    assert final["floating_pnl"] == Decimal("10.00000000")
    assert final["used_margin"] == Decimal("20.00000000")
    expected_free_margin = Decimal("990.00000000") if event_type == "withdrawal_rejection" else Decimal("890.00000000")
    assert final["free_margin"] == expected_free_margin
    expected_remote_version = 1 if event_type == "withdrawal_approval" else 2
    assert store.account_versions("u1") == (expected_remote_version, 2)


@pytest.mark.parametrize(
    ("event_type", "payload", "expected_balance", "version_increment"),
    [
        ("deposit_rejection", {"amount": Decimal(25)}, Decimal(1000), 0),
        ("withdrawal_approval", {"amount": Decimal(100)}, Decimal(1000), 0),
        ("withdrawal_rejection", {"amount": Decimal(100)}, Decimal(1100), 1),
        ("balance_adjustment", {"delta": Decimal(50)}, Decimal(1050), 1),
        ("balance_adjustment", {"delta": Decimal(-25)}, Decimal(975), 1),
    ],
)
def test_supabase_authoritative_financial_transitions(
    tmp_path: Path,
    event_type: str,
    payload: dict[str, Decimal],
    expected_balance: Decimal,
    version_increment: int,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", _account(), 1, datetime.now(UTC).isoformat())
    event = _event(f"server-{event_type}-{expected_balance}", event_type, payload)
    supabase = FakeFinancialSupabase([event])
    worker = _worker(store, RuntimeManager(store), supabase)

    processed = asyncio.run(worker.run_once())

    assert processed == 1
    snapshot = store.load_account("u1")
    assert snapshot is not None
    assert snapshot["balance"] == expected_balance.quantize(Decimal("0.00000001"))
    assert store.account_versions("u1")[0] == 1 + version_increment
    assert supabase.results[event["request_id"]]["account_snapshot"]["balance"] == (
        expected_balance.quantize(Decimal("0.00000001"))
    )


@pytest.mark.parametrize(
    ("event_type", "payload", "expected_version"),
    [
        ("deposit_approval", {"amount": Decimal(0)}, 1),
        ("withdrawal_rejection", {"amount": Decimal(-1)}, 1),
        ("balance_adjustment", {"delta": Decimal(0)}, 1),
    ],
)
def test_server_apply_acknowledgement_rejects_invalid_result_shape(
    event_type: str, payload: dict[str, Decimal], expected_version: int,
) -> None:
    result = {
        "request_id": "bad-ack",
        "event_type": event_type,
        "outcome": "applied",
        "account_version": expected_version + 1,
        "account_snapshot": {"balance": Decimal(1000)},
    }
    with pytest.raises(ValueError, match="financial_event_ack_mismatch"):
        FinancialEventWorker._validate_ack(
            result, request_id="bad-ack", event_type=event_type,
            expected_version=expected_version,
        )


def test_financial_events_for_different_users_are_processed_concurrently(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    supabase = FakeFinancialSupabase([
        _event("f-u1", "deposit_approval", {"amount": Decimal(1)}, "u1"),
        _event("f-u2", "deposit_approval", {"amount": Decimal(1)}, "u2"),
    ])
    worker = _worker(store, RuntimeManager(store), supabase)
    worker.max_concurrency = 2
    active = 0
    maximum = 0

    async def process_account(event: dict[str, Any]) -> None:
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(0.02)
        active -= 1

    monkeypatch.setattr(worker, "_process_claimed", process_account)

    processed = asyncio.run(worker.run_once())

    assert processed == 2
    assert supabase.claim_batch_sizes == [2]
    assert maximum == 2

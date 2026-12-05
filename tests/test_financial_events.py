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

    async def complete_financial_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.completed.append(payload)
        return {
            "request_id": payload["p_request_id"],
            "event_type": self.event_types[payload["p_request_id"]],
            "outcome": payload["p_outcome"],
            "account_version": payload["p_expected_account_version"] + (
                0 if self.event_types[payload["p_request_id"]] == "withdrawal_approval" else 1
            ),
            "account_snapshot": payload["p_account_snapshot"],
            "idempotent": False,
        }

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


def _event(
    request_id: str, event_type: str, payload: dict[str, Any],
    user_id: str = "u1",
) -> dict[str, Any]:
    FakeFinancialSupabase.event_types[request_id] = event_type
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
    assert supabase.completed[0]["p_account_snapshot"]["withdrawal_review_pending"] is False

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
    assert supabase.completed[0]["p_outcome"] == "rejected"
    assert supabase.completed[0]["p_reason"] == "insufficient_balance"


def test_prepared_completion_recovers_after_remote_commit_response_loss(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", _account(), 1, now)
    payload = {"amount": Decimal("5.00")}
    store.record_financial_event("f3", "u1", "deposit_approval", payload, now)
    FakeFinancialSupabase.event_types["f3"] = "deposit_approval"
    completion = {
        "p_request_id": "f3",
        "p_worker_id": "previous-worker",
        "p_outcome": "applied",
        "p_reason": None,
        "p_expected_account_version": 1,
        "p_account_snapshot": {
            "balance": Decimal("1005.00000000"),
            "equity": Decimal("1005.00000000"),
            "floating_pnl": Decimal("0.00000000"),
            "used_margin": Decimal("0.00000000"),
            "free_margin": Decimal("1005.00000000"),
            "pending_margin": Decimal("0.00000000"),
            "margin_level": None,
        },
    }
    store.prepare_financial_event_completion(
        "f3", "u1", "deposit_approval", payload, completion, now,
    )
    supabase = FakeFinancialSupabase()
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
    assert supabase.completed[0]["p_outcome"] == "rejected"
    assert supabase.completed[0]["p_reason"] == "withdrawal_active_orders"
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
    assert supabase.completed[0]["p_outcome"] == "rejected"
    assert supabase.completed[0]["p_reason"] == "withdrawal_active_orders"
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
    assert supabase.completed[0]["p_outcome"] == "applied"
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
    assert supabase.completed[0]["p_outcome"] == "applied"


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
    assert supabase.completed[0]["p_outcome"] == "applied"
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
    ("event_type", "payload", "expected_balance"),
    [
        ("deposit_rejection", {"amount": Decimal(25)}, Decimal(1000)),
        ("withdrawal_approval", {"amount": Decimal(100)}, Decimal(1000)),
        ("withdrawal_rejection", {"amount": Decimal(100)}, Decimal(1100)),
        ("balance_adjustment", {"delta": Decimal(50)}, Decimal(1050)),
        ("balance_adjustment", {"delta": Decimal(-25)}, Decimal(975)),
    ],
)
def test_financial_event_balance_transitions(
    event_type: str, payload: dict[str, Decimal], expected_balance: Decimal,
) -> None:
    outcome, reason, snapshot = FinancialEventWorker._apply_event(
        event_type, payload, _account(),
    )

    assert outcome == "applied"
    assert reason is None
    assert snapshot["balance"] == expected_balance.quantize(Decimal("0.00000001"))
    assert snapshot["equity"] == expected_balance.quantize(Decimal("0.00000001"))
    assert snapshot["free_margin"] == expected_balance.quantize(Decimal("0.00000001"))
    assert snapshot["floating_pnl"] == Decimal("0E-8")
    assert snapshot["used_margin"] == Decimal("0E-8")
    assert snapshot["pending_margin"] == Decimal("0E-8")
    assert snapshot["withdrawal_review_pending"] is False


@pytest.mark.parametrize(
    ("event_type", "payload", "error"),
    [
        ("deposit_approval", {"amount": Decimal(0)}, "financial_event_amount_invalid"),
        ("withdrawal_approval", {"amount": Decimal(0)}, "financial_event_amount_invalid"),
        ("withdrawal_rejection", {"amount": Decimal(-1)}, "financial_event_amount_invalid"),
        ("balance_adjustment", {"delta": Decimal(0)}, "financial_event_delta_invalid"),
        ("balance_adjustment", {"delta": Decimal(-1001)}, "financial_event_would_make_balance_negative"),
    ],
)
def test_invalid_financial_event_amounts_are_rejected(
    event_type: str, payload: dict[str, Decimal], error: str,
) -> None:
    with pytest.raises(ValueError, match=error):
        FinancialEventWorker._apply_event(event_type, payload, _account())

def test_financial_completion_ack_rejects_snapshot_mismatch() -> None:
    expected_snapshot = {
        "balance": Decimal("1005.00000000"),
        "equity": Decimal("1005.00000000"),
        "floating_pnl": Decimal("0E-8"),
        "used_margin": Decimal("0E-8"),
        "free_margin": Decimal("1005.00000000"),
        "pending_margin": Decimal("0E-8"),
        "margin_level": None,
    }
    result = {
        "request_id": "f5",
        "event_type": "deposit_approval",
        "outcome": "applied",
        "account_version": 2,
        "account_snapshot": {**expected_snapshot, "balance": Decimal("1004.00000000")},
    }

    with pytest.raises(ValueError, match="financial_event_ack_mismatch"):
        FinancialEventWorker._validate_ack(
            result,
            request_id="f5",
            event_type="deposit_approval",
            outcome="applied",
            expected_version=1,
            expected_snapshot=expected_snapshot,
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

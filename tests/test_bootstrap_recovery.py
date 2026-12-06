from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from trustmoney_engine.runtime.bootstrap import (
    AccountBootstrapService,
    AccountNotEligible,
    AccountReconciliationPending,
)
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore


def _order(order_id: str = "o1") -> dict[str, Any]:
    return {
        "id": order_id, "user_id": "u1", "account_id": "a1",
        "symbol": "XAUUSD", "side": "buy", "order_type": "market",
        "size": "0.10", "status": "open", "leverage": 300,
        "margin": "66.66666667", "commission": "4.00000000",
        "pnl": "0.00000000", "entry_price": "2000.50", "version": 1,
    }


def _snapshot() -> dict[str, Any]:
    return {
        "id": "a1",
        "balance": Decimal("123456789.12345678"),
        "equity": Decimal("123456789.12345678"),
        "floating_pnl": Decimal("0.00000000"),
        "used_margin": Decimal("66.66666667"),
        "free_margin": Decimal("123456722.45779011"),
        "pending_margin": Decimal("0.00000000"),
        "margin_level": Decimal("185185183.68518516"),
        "leverage": 300, "account_version": 7,
        "liquidation_status": "active", "is_active": True,
    }


def test_bootstrap_snapshot_orders_and_financial_events_commit_atomically(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[_order()],
        financial_events=[{
            "request_id": "f1", "user_id": "u1",
            "event_type": "deposit_approval",
            "payload": {"amount": Decimal("1.23000000")},
        }],
        now=now,
    )

    account = store.load_account("u1")
    assert account is not None
    assert account["balance"] == Decimal("123456789.12345678")
    assert store.list_active_orders("u1")[0]["id"] == "o1"
    with store.reader() as db:
        receipt = db.execute(
            "SELECT state,payload_json FROM financial_event_receipts WHERE request_id='f1'"
        ).fetchone()
    assert receipt["state"] == "received"
    assert json.loads(receipt["payload_json"], parse_float=Decimal)["amount"] == Decimal("1.23000000")


def test_bootstrap_failure_rolls_back_account_and_previously_inserted_orders(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    invalid_second_order = _order("o2")
    invalid_second_order["user_id"] = "another-user"

    with pytest.raises(ValueError, match="bootstrap_active_order_identity_or_state_invalid"):
        store.save_bootstrap_state(
            user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
            active_orders=[_order(), invalid_second_order], financial_events=[], now=now,
        )

    assert store.load_account("u1") is None
    assert store.list_active_orders("u1") == []
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM account_snapshots").fetchone()[0] == 0


def test_current_intake_claim_is_not_blocked_by_later_fifo_requests(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "place_order", {"n": 1}, now)
    store.accept_request("r2", "u1", "place_order", {"n": 2}, now)

    claimed = store.claim_intake(batch_size=1)

    assert [item["request_id"] for item in claimed] == ["r1"]
    assert store.has_unresolved_work("u1", excluding_intake_request_id="r1") is False


def test_expired_intake_lease_is_reclaimed_after_restart(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "place_order", {"n": 1}, now)
    assert store.claim_intake()[0]["request_id"] == "r1"
    with store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET lease_expires_at='2000-01-01T00:00:00+00:00' WHERE request_id='r1'"
        )

    reclaimed = store.claim_intake()

    assert [item["request_id"] for item in reclaimed] == ["r1"]
    with store.reader() as db:
        assert db.execute(
            "SELECT attempts,status FROM intake_queue WHERE request_id='r1'"
        ).fetchone()[:] == (2, "processing")


class BootstrapFake:
    async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
        assert user_id == "u1"
        return {
            "profile_exists": True, "account_exists": True,
            "profile": {"is_active": True, "role": "user"},
            "account": _snapshot(),
            "active_orders": [_order()],
            "unresolved_financial_events": [], "can_trade": True,
        }


class PendingWithdrawalEventBootstrap(BootstrapFake):
    async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
        result = await super().bootstrap_account(user_id)
        result["active_orders"] = []
        result["unresolved_financial_events"] = [{
            "request_id": "withdrawal-request-pending",
            "user_id": user_id,
            "event_type": "withdrawal_request",
            "payload": {"amount": "100"},
        }]
        return result


def test_new_orders_wait_until_withdrawal_debit_is_applied(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    service = AccountBootstrapService(
        store, RuntimeManager(store), PendingWithdrawalEventBootstrap(),
    )

    with pytest.raises(AccountReconciliationPending, match="financial_event_must_be_applied_first"):
        asyncio.run(service.prepare_new_order("u1"))


class PendingWithdrawalBootstrap(BootstrapFake):
    async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
        result = await super().bootstrap_account(user_id)
        result["withdrawal_review_pending"] = True
        result["can_trade"] = True
        return result


def test_durable_withdrawal_review_marker_does_not_block_new_orders(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    snapshot = _snapshot()
    snapshot["withdrawal_review_pending"] = True
    store.save_account(
        "u1", "a1", snapshot, 7, datetime.now(UTC).isoformat(),
    )
    service = AccountBootstrapService(store, RuntimeManager(store), BootstrapFake())

    runtime = asyncio.run(service.prepare_new_order("u1"))
    assert runtime.account_snapshot["is_active"] is True


def test_bootstrap_remote_withdrawal_review_marker_does_not_block_new_orders(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    service = AccountBootstrapService(
        store, RuntimeManager(store), PendingWithdrawalBootstrap(),
    )

    runtime = asyncio.run(service.prepare_new_order("u1"))
    assert runtime.account_snapshot["withdrawal_review_pending"] is True

def test_bootstrap_service_hydrates_atomically_and_ignores_later_queue_items(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "place_order", {"n": 1}, now)
    store.accept_request("r2", "u1", "place_order", {"n": 2}, now)
    claimed = store.claim_intake(batch_size=1)
    assert claimed[0]["request_id"] == "r1"

    runtimes = RuntimeManager(store)
    service = AccountBootstrapService(store, runtimes, BootstrapFake())
    runtime = asyncio.run(service.prepare_new_order("u1", "r1"))

    assert runtime.account_snapshot["balance"] == Decimal("123456789.12345678")
    assert [item["id"] for item in runtime.active_orders] == ["o1"]



def test_deputy_role_is_read_only_even_if_bootstrap_claims_can_trade() -> None:
    snapshot = _snapshot()
    snapshot.update({
        "profile_active": True,
        "profile_role": "deputy",
        "can_trade": True,
    })

    with pytest.raises(AccountNotEligible, match="profile_role_read_only"):
        AccountBootstrapService._assert_trading_eligible(snapshot)

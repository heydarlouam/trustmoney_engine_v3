from __future__ import annotations

import asyncio
from copy import deepcopy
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
from trustmoney_engine.trading.calculations import account_metrics


def _order(order_id: str = "o1") -> dict[str, Any]:
    return {
        "id": order_id, "user_id": "u1", "account_id": "a1",
        "symbol": "XAUUSD", "side": "buy", "order_type": "market",
        "size": "0.10", "status": "open", "leverage": 300,
        "margin": "66.66666667", "commission": "4.00000000",
        "pnl": "0.00000000", "entry_price": "2000.50", "version": 1,
        "pending_price": None, "stop_loss": None, "take_profit": None,
    }


def _snapshot() -> dict[str, Any]:
    return {
        "id": "a1",
        "balance": Decimal("1000.00000000"),
        "equity": Decimal("1000.00000000"),
        "floating_pnl": Decimal("0.00000000"),
        "used_margin": Decimal("66.66666667"),
        "free_margin": Decimal("933.33333333"),
        "pending_margin": Decimal("0.00000000"),
        "margin_level": Decimal("1499.99999993"),
        "leverage": 300, "account_version": 7,
        "liquidation_status": "active", "is_active": True,
    }



def _set_metrics(account: dict[str, Any]) -> None:
    equity, free_margin, margin_level = account_metrics(
        Decimal(str(account["balance"])),
        Decimal(str(account["floating_pnl"])),
        Decimal(str(account["used_margin"])),
        Decimal(str(account["pending_margin"])),
    )
    account["equity"] = equity
    account["free_margin"] = free_margin
    account["margin_level"] = margin_level


def _bootstrap(
    *,
    account: dict[str, Any] | None = None,
    active_orders: list[dict[str, Any]] | None = None,
    role: str = "user",
    can_trade: bool = True,
) -> dict[str, Any]:
    return {
        "profile_exists": True,
        "account_exists": True,
        "profile": {"is_active": True, "role": role},
        "account": deepcopy(account or _snapshot()),
        "active_orders": deepcopy([_order()] if active_orders is None else active_orders),
        "can_trade": can_trade,
        # Legacy field is deliberately ignored by Engine.
        "unresolved_financial_events": [{"request_id": "legacy", "event_type": "deposit_approval"}],
        "withdrawal_review_pending": True,
    }


class BootstrapFake:
    def __init__(self, response: dict[str, Any] | None = None) -> None:
        self.response = response or _bootstrap()
        self.calls = 0

    async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
        assert user_id == "u1"
        self.calls += 1
        return deepcopy(self.response)


def test_bootstrap_snapshot_and_active_orders_commit_atomically(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[_order()], now=now,
    )

    account = store.load_account("u1")
    assert account is not None
    assert account["balance"] == Decimal("1000.00000000")
    assert store.list_active_orders("u1")[0]["id"] == "o1"
    with store.reader() as db:
        legacy_receipts = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='financial_event_receipts'"
        ).fetchone()
    assert legacy_receipts is None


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
            active_orders=[_order(), invalid_second_order], now=now,
        )

    assert store.load_account("u1") is None
    assert store.list_active_orders("u1") == []
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM account_snapshots").fetchone()[0] == 0


def test_place_order_cannot_be_claimed_before_supabase_intent_registration(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request(
        "r1", "u1", "place_order", {"request_id": "r1"}, now,
        order_intent_registered=False,
    )

    assert store.claim_intake(batch_size=1) == []

    store.mark_order_intent_registered("r1")
    claimed = store.claim_intake(batch_size=1)
    assert [item["request_id"] for item in claimed] == ["r1"]


def test_non_place_order_operations_do_not_require_order_intent_reservation(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "cancel_order", {"request_id": "r1"}, now)

    claimed = store.claim_intake(batch_size=1)

    assert [item["request_id"] for item in claimed] == ["r1"]


def test_current_intake_claim_is_not_blocked_by_later_fifo_requests(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "place_order", {"n": 1}, now)
    store.accept_request("r2", "u1", "place_order", {"n": 2}, now)
    store.mark_order_intent_registered("r1")
    store.mark_order_intent_registered("r2")

    claimed = store.claim_intake(batch_size=1)

    assert [item["request_id"] for item in claimed] == ["r1"]
    assert store.has_unresolved_work("u1", excluding_intake_request_id="r1") is False


def test_expired_intake_lease_is_reclaimed_after_restart(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "place_order", {"n": 1}, now)
    store.mark_order_intent_registered("r1")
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


def test_bootstrap_hydrates_snapshot_and_ignores_legacy_financial_fields(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    service = AccountBootstrapService(store, RuntimeManager(store), BootstrapFake())

    runtime = asyncio.run(service.prepare_new_order("u1"))

    assert runtime.account_snapshot["balance"] == Decimal("1000.00000000")
    assert runtime.account_snapshot.get("withdrawal_review_pending") is None
    assert [item["id"] for item in runtime.active_orders] == ["o1"]


def test_active_order_account_reconciliation_uses_remote_balance_and_local_live_pnl(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    initial = _snapshot()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=initial, account_version=7,
        active_orders=[_order()], now=now,
    )

    local = dict(initial)
    local["floating_pnl"] = Decimal("12.50000000")
    local["equity"] = local["balance"] + local["floating_pnl"]
    local["free_margin"] = local["equity"] - local["used_margin"] - local["pending_margin"]
    store.save_account("u1", "a1", local, 7, now, local_version=2)

    remote = _snapshot()
    remote["balance"] = Decimal("1100.00000000")
    remote["account_version"] = 8
    _set_metrics(remote)
    fake = BootstrapFake(_bootstrap(account=remote, active_orders=[_order()]))
    service = AccountBootstrapService(store, RuntimeManager(store), fake)

    runtime = asyncio.run(service.prepare_new_order("u1"))

    assert runtime.account_snapshot["balance"] == Decimal("1100.00000000")
    assert runtime.account_snapshot["floating_pnl"] == Decimal("12.50000000")
    assert runtime.account_snapshot["equity"] == Decimal("1112.50000000")
    assert runtime.account_snapshot["free_margin"] == Decimal("1045.83333333")
    assert runtime.account_snapshot["account_version"] == 8
    assert [item["id"] for item in runtime.active_orders] == ["o1"]


def test_same_account_version_cannot_hide_external_balance_change(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[_order()], now=now,
    )
    remote = _snapshot()
    remote["balance"] = Decimal("1001.00000000")
    _set_metrics(remote)
    fake = BootstrapFake(_bootstrap(account=remote, active_orders=[_order()]))
    service = AccountBootstrapService(store, RuntimeManager(store), fake)

    with pytest.raises(AccountReconciliationPending, match="same_version_balance_conflict"):
        asyncio.run(service.prepare_new_order("u1"))


def test_remote_active_order_mismatch_fails_closed(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[_order()], now=now,
    )
    changed = _order()
    changed["version"] = 2
    remote = _snapshot()
    remote["account_version"] = 8
    service = AccountBootstrapService(
        store,
        RuntimeManager(store),
        BootstrapFake(_bootstrap(account=remote, active_orders=[changed])),
    )

    with pytest.raises(AccountReconciliationPending, match="remote_active_order_state_mismatch"):
        asyncio.run(service.prepare_new_order("u1"))


def test_remote_active_order_account_identity_mismatch_fails_closed(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[_order()], now=now,
    )
    changed = _order()
    changed["account_id"] = "another-account"
    remote = _snapshot()
    remote["account_version"] = 8
    service = AccountBootstrapService(
        store,
        RuntimeManager(store),
        BootstrapFake(_bootstrap(account=remote, active_orders=[changed])),
    )

    with pytest.raises(AccountReconciliationPending, match="remote_active_order_state_mismatch"):
        asyncio.run(service.prepare_new_order("u1"))


def test_periodic_reconciler_updates_active_account_snapshot(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[_order()], now=now,
    )
    local = _snapshot()
    local["floating_pnl"] = Decimal("12.50000000")
    _set_metrics(local)
    store.save_account("u1", "a1", local, 7, now, local_version=2)
    remote = _snapshot()
    remote["balance"] = Decimal("1050.00000000")
    remote["account_version"] = 8
    _set_metrics(remote)
    service = AccountBootstrapService(
        store,
        RuntimeManager(store),
        BootstrapFake(_bootstrap(account=remote, active_orders=[_order()])),
    )

    reconciled = asyncio.run(service.reconcile_active_accounts())

    assert reconciled == 1
    account = store.load_account("u1")
    assert account is not None
    assert account["balance"] == Decimal("1050.00000000")
    assert account["floating_pnl"] == Decimal("12.50000000")
    assert account["equity"] == Decimal("1062.50000000")
    assert account["free_margin"] == Decimal("995.83333333")
    assert account["account_version"] == 8
    assert [item["id"] for item in store.list_active_orders("u1")] == ["o1"]


def test_deputy_role_is_read_only_even_if_bootstrap_claims_can_trade() -> None:
    snapshot = _snapshot()
    snapshot.update({
        "profile_active": True,
        "profile_role": "deputy",
        "can_trade": True,
    })

    with pytest.raises(AccountNotEligible, match="profile_role_read_only"):
        AccountBootstrapService._assert_trading_eligible(snapshot)


def test_periodic_reconciliation_includes_flat_accounts_with_no_active_orders(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    idle = _snapshot()
    idle["used_margin"] = Decimal(0)
    idle["pending_margin"] = Decimal(0)
    idle["free_margin"] = idle["balance"]
    idle["margin_level"] = None
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=idle, account_version=7,
        active_orders=[], now=now,
    )

    remote = deepcopy(idle)
    remote["balance"] = Decimal("1250.00000000")
    remote["account_version"] = 8
    _set_metrics(remote)
    fake = BootstrapFake(_bootstrap(account=remote, active_orders=[]))
    service = AccountBootstrapService(store, RuntimeManager(store), fake)

    reconciled = asyncio.run(service.reconcile_idle_accounts())

    account = store.load_account("u1")
    assert reconciled == 1
    assert fake.calls == 1
    assert account is not None
    assert account["balance"] == Decimal("1250.00000000")
    assert account["account_version"] == 8
    assert store.list_active_orders("u1") == []


def test_periodic_reconciliation_hydrates_remote_active_orders_when_local_is_flat(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[], now=now,
    )
    remote = _snapshot()
    remote["account_version"] = 8
    service = AccountBootstrapService(
        store,
        RuntimeManager(store),
        BootstrapFake(_bootstrap(account=remote, active_orders=[_order()])),
    )

    reconciled = asyncio.run(service.reconcile_idle_accounts())

    assert reconciled == 1
    assert [item["id"] for item in store.list_active_orders("u1")] == ["o1"]
    assert store.account_versions("u1")[0] == 8


def test_periodic_reconciliation_skips_accounts_with_unresolved_intake_work(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    idle = _snapshot()
    idle["used_margin"] = Decimal(0)
    idle["pending_margin"] = Decimal(0)
    idle["free_margin"] = idle["balance"]
    idle["margin_level"] = None
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=idle, account_version=7,
        active_orders=[], now=now,
    )
    store.accept_request(
        "queued-request", "u1", "place_order", {"request_id": "queued-request"},
        now, order_intent_registered=False,
    )
    fake = BootstrapFake(_bootstrap(account=idle, active_orders=[]))
    service = AccountBootstrapService(store, RuntimeManager(store), fake)

    reconciled = asyncio.run(service.reconcile_idle_accounts())

    assert reconciled == 0
    assert fake.calls == 0
    assert store.load_account("u1")["account_version"] == 7


def test_periodic_reconciliation_fetches_bootstrap_after_account_lock_is_acquired(
    tmp_path: Path,
) -> None:
    class LockCheckingBootstrap:
        def __init__(self, runtimes: RuntimeManager) -> None:
            self.runtimes = runtimes
            self.calls = 0

        async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
            assert self.runtimes.account_lock(user_id).locked()
            self.calls += 1
            return _bootstrap()

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_bootstrap_state(
        user_id="u1", account_id="a1", snapshot=_snapshot(), account_version=7,
        active_orders=[_order()], now=now,
    )
    runtimes = RuntimeManager(store)
    fake = LockCheckingBootstrap(runtimes)
    service = AccountBootstrapService(store, runtimes, fake)

    reconciled = asyncio.run(service.reconcile_active_account("u1"))

    assert reconciled is True
    assert fake.calls == 1


def test_bootstrap_rejects_remote_account_formula_mismatch(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    remote = _snapshot()
    remote["equity"] += Decimal("1.00000000")
    service = AccountBootstrapService(
        store,
        RuntimeManager(store),
        BootstrapFake(_bootstrap(account=remote)),
    )

    with pytest.raises(AccountReconciliationPending, match="bootstrap_account_metrics_mismatch"):
        asyncio.run(service.prepare_new_order("u1"))


def test_bootstrap_rejects_remote_margin_not_backed_by_active_orders(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    remote = _snapshot()
    remote["used_margin"] += Decimal("1.00000000")
    _set_metrics(remote)
    service = AccountBootstrapService(
        store,
        RuntimeManager(store),
        BootstrapFake(_bootstrap(account=remote)),
    )

    with pytest.raises(AccountReconciliationPending, match="bootstrap_account_margin_mismatch"):
        asyncio.run(service.prepare_new_order("u1"))

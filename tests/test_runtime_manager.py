from pathlib import Path

from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore


def test_runtime_lazy_load_and_evict_preserves_account(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", {"balance": "50"}, 1, "now")
    manager = RuntimeManager(store)
    runtime = manager.get_or_load("u1")
    assert runtime.account_snapshot["balance"] == "50"
    assert manager.evict_if_idle("u1") is True
    assert manager.cached_user_ids() == set()
    assert store.load_account("u1") == {"balance": "50"}


def test_runtime_not_evicted_with_active_order(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", {"balance": "50"}, 1, "now")
    store.save_order("o1", "u1", "a1", "open", 1, {"id": "o1"}, "now")
    manager = RuntimeManager(store)
    runtime = manager.get_or_load("u1")
    assert manager.evict_if_idle("u1") is False
    assert runtime.user_id == "u1"


import pytest

from trustmoney_engine.runtime.bootstrap import (
    AccountBootstrapService,
    AccountNotEligible,
    AccountReconciliationPending,
)


class FakeSupabase:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    async def bootstrap_account(self, user_id: str):
        self.calls += 1
        return self.result


def test_active_local_order_skips_supabase_bootstrap(tmp_path: Path) -> None:
    import asyncio
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", {"balance": "100", "profile_active": True, "is_active": True, "liquidation_status": "active"}, 1, "now")
    store.save_order("o1", "u1", "a1", "open", 1, {"id": "o1", "status": "open"}, "now")
    fake = FakeSupabase({})
    service = AccountBootstrapService(store, RuntimeManager(store), fake)
    runtime = asyncio.run(service.prepare_new_order("u1"))
    assert runtime.user_id == "u1"
    assert fake.calls == 0


def test_no_local_orders_fetches_supabase_and_rejects_liquidated_account(tmp_path: Path) -> None:
    import asyncio
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    result = {
        "profile_exists": True, "account_exists": True, "can_trade": False,
        "profile": {"is_active": True, "role": "user"},
        "account": {"id": "a1", "account_version": 4, "balance": 0, "is_active": True, "liquidation_status": "liquidated"},
        "active_orders": [], "unresolved_financial_events": [],
    }
    fake = FakeSupabase(result)
    service = AccountBootstrapService(store, RuntimeManager(store), fake)
    with pytest.raises(AccountNotEligible, match="liquidated"):
        asyncio.run(service.prepare_new_order("u1"))
    assert fake.calls == 1
    assert store.load_account("u1")["liquidation_status"] == "liquidated"


def test_supabase_active_orders_are_hydrated_before_new_order(tmp_path: Path) -> None:
    import asyncio
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    result = {
        "profile_exists": True, "account_exists": True, "can_trade": True,
        "profile": {"is_active": True, "role": "user"},
        "account": {"id": "a1", "account_version": 2, "balance": 100, "is_active": True, "liquidation_status": "active"},
        "active_orders": [{"id": "o1", "account_id": "a1", "user_id": "u1", "status": "open", "version": 1}],
        "unresolved_financial_events": [],
    }
    fake = FakeSupabase(result)
    service = AccountBootstrapService(store, RuntimeManager(store), fake)
    runtime = asyncio.run(service.prepare_new_order("u1"))
    assert len(runtime.active_orders) == 1
    assert fake.calls == 1


def test_pending_financial_event_blocks_new_order(tmp_path: Path) -> None:
    import asyncio
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", {"balance": "100", "profile_active": True, "is_active": True, "liquidation_status": "active"}, 1, "now")
    store.save_order("o1", "u1", "a1", "open", 1, {"id": "o1", "status": "open"}, "now")
    store.record_financial_event("f1", "u1", "withdrawal_request", {"amount": "10"}, "now")
    fake = FakeSupabase({})
    service = AccountBootstrapService(store, RuntimeManager(store), fake)
    with pytest.raises(AccountReconciliationPending, match="financial_event"):
        asyncio.run(service.prepare_new_order("u1"))
    assert fake.calls == 0


def test_startup_restore_warms_only_accounts_with_active_or_unresolved_work(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = "2026-12-05T00:00:00+00:00"
    store.save_account("active-user", "a1", {"balance": "10"}, 1, now)
    store.save_order(
        "o1", "active-user", "a1", "open", 1,
        {"id": "o1", "status": "open"}, now,
    )
    store.save_account("queued-user", "a2", {"balance": "20"}, 1, now)
    store.accept_request(
        "r1", "queued-user", "place_order", {"request_id": "r1"}, now
    )
    store.save_account("idle-user", "a3", {"balance": "30"}, 1, now)

    manager = RuntimeManager(store)
    restored = manager.restore_required_runtimes()

    assert restored == 2
    assert manager.cached_user_ids() == {"active-user", "queued-user"}
    assert store.load_account("idle-user") == {"balance": "30"}

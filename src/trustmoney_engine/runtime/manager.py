from __future__ import annotations

import asyncio
from dataclasses import dataclass
from threading import RLock
from typing import Any

from trustmoney_engine.storage.sqlite_store import SQLiteStore


@dataclass(slots=True)
class AccountRuntime:
    user_id: str
    account_snapshot: dict[str, Any]
    active_orders: list[dict[str, Any]]


class RuntimeManager:
    """RAM cache only. Durable account rows are never deleted by eviction."""

    def __init__(self, store: SQLiteStore) -> None:
        self.store = store
        self._runtimes: dict[str, AccountRuntime] = {}
        self._account_locks: dict[str, asyncio.Lock] = {}
        self._lock = RLock()

    def account_lock(self, user_id: str) -> asyncio.Lock:
        with self._lock:
            lock = self._account_locks.get(user_id)
            if lock is None:
                lock = asyncio.Lock()
                self._account_locks[user_id] = lock
            return lock

    def get_or_load(self, user_id: str) -> AccountRuntime:
        with self._lock:
            runtime = self._runtimes.get(user_id)
            if runtime is not None:
                return runtime
            account = self.store.load_account(user_id)
            if account is None:
                raise KeyError("account_snapshot_not_found")
            runtime = AccountRuntime(
                user_id=user_id,
                account_snapshot=account,
                active_orders=self.store.list_active_orders(user_id),
            )
            self._runtimes[user_id] = runtime
            return runtime

    def refresh(self, user_id: str) -> AccountRuntime:
        with self._lock:
            account = self.store.load_account(user_id)
            if account is None:
                raise KeyError("account_snapshot_not_found")
            runtime = AccountRuntime(
                user_id=user_id,
                account_snapshot=account,
                active_orders=self.store.list_active_orders(user_id),
            )
            self._runtimes[user_id] = runtime
            return runtime

    def invalidate(self, user_id: str) -> None:
        """Drop a potentially stale RAM view; the durable SQLite snapshot is untouched."""
        with self._lock:
            self._runtimes.pop(user_id, None)

    def evict_if_idle(self, user_id: str) -> bool:
        with self._lock:
            runtime = self._runtimes.get(user_id)
            if runtime is None:
                return True
            if runtime.active_orders or self.store.list_active_orders(user_id):
                return False
            if self.store.has_unresolved_work(user_id):
                return False
            self._runtimes.pop(user_id, None)
            return True

    def restore_required_runtimes(self) -> int:
        """Warm RAM only for durable accounts with active orders or unresolved work."""
        restored = 0
        for user_id in self.store.list_users_requiring_runtime():
            self.get_or_load(user_id)
            restored += 1
        return restored

    def cached_user_ids(self) -> set[str]:
        with self._lock:
            return set(self._runtimes)

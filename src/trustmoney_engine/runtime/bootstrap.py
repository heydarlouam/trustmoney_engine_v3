from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from trustmoney_engine.runtime.manager import AccountRuntime, RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.calculations import account_metrics

logger = logging.getLogger(__name__)


class BootstrapClient(Protocol):
    async def bootstrap_account(self, user_id: str) -> dict[str, Any]: ...


class AccountNotEligible(RuntimeError):
    """Raised when an account cannot place a new trading order."""


class AccountReconciliationPending(RuntimeError):
    """Raised when local and Supabase account/order state cannot be reconciled safely."""


class AccountBootstrapService:
    """Hydrates and reconciles the durable local account snapshot from Supabase."""

    def __init__(
        self,
        store: SQLiteStore,
        runtimes: RuntimeManager,
        supabase: BootstrapClient,
    ) -> None:
        self.store = store
        self.runtimes = runtimes
        self.supabase = supabase

    async def prepare_new_order(
        self, user_id: str, current_request_id: str | None = None
    ) -> AccountRuntime:
        if self.store.has_unresolved_work(user_id, current_request_id):
            raise AccountReconciliationPending("previous_account_work_pending")

        bootstrap = await self.supabase.bootstrap_account(user_id)
        runtime = self._apply_bootstrap(user_id, bootstrap, datetime.now(UTC))
        self._assert_trading_eligible(runtime.account_snapshot)
        return runtime

    async def reconcile_active_account(self, user_id: str) -> bool:
        """Reconcile one durable account while excluding concurrent local account work."""
        async with self.runtimes.account_lock(user_id):
            # Intake and Outbox work can change the local order/margin state. Let the
            # account's FIFO work finish before comparing it with a remote snapshot.
            if self.store.has_unresolved_work(user_id):
                return False

            # Fetch only after acquiring the account lock; a snapshot fetched before
            # waiting for this lock may already be stale relative to a local commit.
            bootstrap = await self.supabase.bootstrap_account(user_id)
            self._validate_bootstrap(bootstrap)
            account = bootstrap["account"]
            remote_orders = bootstrap.get("active_orders", [])
            if not isinstance(remote_orders, list):
                raise AccountReconciliationPending("bootstrap_active_orders_invalid")
            self._assert_account_matches_orders(self._snapshot(bootstrap), remote_orders)

            local_orders = self.store.list_active_orders(user_id)
            if local_orders:
                self._assert_remote_orders_match(local_orders, remote_orders)
                self.store.reconcile_account_snapshot(
                    user_id=user_id,
                    account_id=str(account["id"]),
                    remote_snapshot=self._snapshot(bootstrap),
                    remote_account_version=int(account["account_version"]),
                    now=datetime.now(UTC).isoformat(),
                )
            else:
                # A durable account snapshot must also be reconciled while flat.
                # If Supabase has active orders absent locally, hydrate them atomically.
                self.store.save_bootstrap_state(
                    user_id=user_id,
                    account_id=str(account["id"]),
                    snapshot=self._snapshot(bootstrap),
                    account_version=int(account["account_version"]),
                    active_orders=remote_orders,
                    now=datetime.now(UTC).isoformat(),
                )

            self.runtimes.refresh(user_id)
            return True

    async def _reconcile_users(self, user_ids: list[str]) -> int:
        reconciled = 0
        for user_id in user_ids:
            try:
                if await self.reconcile_active_account(user_id):
                    reconciled += 1
            except Exception as exc:  # noqa: BLE001 - keep other accounts progressing
                logger.warning(
                    "account_snapshot_reconciliation_failed user_id=%s error=%s",
                    user_id,
                    type(exc).__name__,
                )
        return reconciled

    async def reconcile_active_accounts(self) -> int:
        """Frequently reconcile accounts with active local orders."""
        return await self._reconcile_users(self.store.list_users_with_active_orders())

    async def reconcile_idle_accounts(self) -> int:
        """Less frequently reconcile durable accounts without active local orders."""
        return await self._reconcile_users(
            self.store.list_users_with_idle_account_snapshots()
        )

    def _apply_bootstrap(
        self, user_id: str, bootstrap: dict[str, Any], now: datetime
    ) -> AccountRuntime:
        self._validate_bootstrap(bootstrap)
        account = bootstrap["account"]
        account_id = str(account["id"])
        account_version = int(account["account_version"])
        snapshot = self._snapshot(bootstrap)
        active_orders = bootstrap.get("active_orders", [])
        if not isinstance(active_orders, list):
            raise AccountReconciliationPending("bootstrap_active_orders_invalid")
        self._assert_account_matches_orders(snapshot, active_orders)

        local_orders = self.store.list_active_orders(user_id)
        if local_orders:
            self._assert_remote_orders_match(local_orders, active_orders)
            try:
                self.store.reconcile_account_snapshot(
                    user_id=user_id,
                    account_id=account_id,
                    remote_snapshot=snapshot,
                    remote_account_version=account_version,
                    now=now.isoformat(),
                )
            except (ValueError, KeyError) as exc:
                raise AccountReconciliationPending(str(exc)) from exc
        else:
            try:
                self.store.save_bootstrap_state(
                    user_id=user_id,
                    account_id=account_id,
                    snapshot=snapshot,
                    account_version=account_version,
                    active_orders=active_orders,
                    now=now.isoformat(),
                )
            except (ValueError, KeyError) as exc:
                raise AccountReconciliationPending(str(exc)) from exc

        return self.runtimes.refresh(user_id)

    @staticmethod
    def _validate_bootstrap(bootstrap: dict[str, Any]) -> None:
        if not bootstrap.get("profile_exists") or not bootstrap.get("account_exists"):
            raise AccountNotEligible("account_not_eligible")
        account = bootstrap.get("account")
        if not isinstance(account, dict):
            raise AccountReconciliationPending("bootstrap_account_invalid")
        version = account.get("account_version")
        if (
            not account.get("id")
            or isinstance(version, bool)
            or not isinstance(version, int)
            or version < 1
        ):
            raise AccountReconciliationPending("bootstrap_account_identity_invalid")

    @classmethod
    def _assert_account_matches_orders(
        cls, snapshot: dict[str, Any], active_orders: list[dict[str, Any]]
    ) -> None:
        if not isinstance(active_orders, list) or any(
            not isinstance(order, dict) for order in active_orders
        ):
            raise AccountReconciliationPending("bootstrap_active_orders_invalid")
        try:
            balance = Decimal(str(snapshot["balance"]))
            floating = Decimal(str(snapshot["floating_pnl"]))
            used_margin = Decimal(str(snapshot["used_margin"]))
            pending_margin = Decimal(str(snapshot["pending_margin"]))
            expected_used = Decimal(0)
            expected_pending = Decimal(0)
            for order in active_orders:
                status = order.get("status")
                margin_value = Decimal(str(order["margin"]))
                if not margin_value.is_finite() or margin_value < 0:
                    raise ValueError
                if status == "open":
                    expected_used += margin_value
                elif status == "pending":
                    expected_pending += margin_value
                else:
                    raise ValueError
            equity, free_margin, margin_level = account_metrics(
                balance, floating, used_margin, pending_margin
            )
            remote_equity = Decimal(str(snapshot["equity"]))
            remote_free_margin = Decimal(str(snapshot["free_margin"]))
            remote_margin_level = (
                None
                if snapshot.get("margin_level") is None
                else Decimal(str(snapshot["margin_level"]))
            )
        except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
            raise AccountReconciliationPending(
                "bootstrap_account_snapshot_invalid"
            ) from exc

        if not all(
            value.is_finite()
            for value in (balance, floating, used_margin, pending_margin, remote_equity, remote_free_margin)
        ):
            raise AccountReconciliationPending("bootstrap_account_snapshot_invalid")
        if (
            remote_equity != equity
            or remote_free_margin != free_margin
            or remote_margin_level != margin_level
        ):
            raise AccountReconciliationPending("bootstrap_account_metrics_mismatch")
        if used_margin != expected_used or pending_margin != expected_pending:
            raise AccountReconciliationPending("bootstrap_account_margin_mismatch")
        if not active_orders and floating != 0:
            raise AccountReconciliationPending("bootstrap_floating_pnl_without_active_orders")

    @staticmethod
    def _snapshot(bootstrap: dict[str, Any]) -> dict[str, Any]:
        account = bootstrap["account"]
        profile = bootstrap.get("profile") or {}
        snapshot = dict(account)
        for field in (
            "balance","equity","floating_pnl","used_margin",
            "free_margin","pending_margin","margin_level",
        ):
            if snapshot.get(field) is not None:
                snapshot[field] = Decimal(str(snapshot[field]))
        snapshot["profile_active"] = bool(profile.get("is_active", False))
        snapshot["profile_role"] = str(profile.get("role", ""))
        snapshot["can_trade"] = bool(bootstrap.get("can_trade", False))
        return snapshot

    @staticmethod
    def _numeric_equal(left: Any, right: Any) -> bool:
        if left is None or right is None:
            return left is None and right is None
        try:
            return Decimal(str(left)) == Decimal(str(right))
        except (InvalidOperation, TypeError, ValueError):
            return False

    @classmethod
    def _assert_remote_orders_match(
        cls, local_orders: list[dict[str, Any]], remote_orders: list[dict[str, Any]]
    ) -> None:
        if not isinstance(remote_orders, list):
            raise AccountReconciliationPending("bootstrap_active_orders_invalid")
        local_by_id = {str(order.get("id")): order for order in local_orders}
        remote_by_id = {str(order.get("id")): order for order in remote_orders}
        if set(local_by_id) != set(remote_by_id):
            raise AccountReconciliationPending("remote_active_order_set_mismatch")

        numeric_fields = (
            "size", "margin", "commission", "pending_price",
            "entry_price", "stop_loss", "take_profit",
        )
        stable_fields = (
            "user_id", "account_id", "status", "version",
            "symbol", "side", "order_type", "leverage",
        )
        for order_id, local in local_by_id.items():
            remote = remote_by_id[order_id]
            for field in stable_fields:
                if local.get(field) != remote.get(field):
                    raise AccountReconciliationPending("remote_active_order_state_mismatch")
            for field in numeric_fields:
                if not cls._numeric_equal(local.get(field), remote.get(field)):
                    raise AccountReconciliationPending("remote_active_order_terms_mismatch")

    @staticmethod
    def _assert_trading_eligible(snapshot: dict[str, Any]) -> None:
        if snapshot.get("profile_role") == "deputy":
            raise AccountNotEligible("profile_role_read_only")
        if not snapshot.get("profile_active", False):
            raise AccountNotEligible("profile_inactive")
        if snapshot.get("liquidation_status") == "liquidated":
            raise AccountNotEligible("account_liquidated")
        if snapshot.get("liquidation_status") != "active":
            raise AccountNotEligible("account_not_active")
        if not snapshot.get("is_active", False):
            raise AccountNotEligible("account_inactive")
        if not snapshot.get("can_trade", False):
            raise AccountNotEligible("account_not_eligible")


class AccountSnapshotReconciler:
    """Periodically reconciles every durable local account snapshot with Supabase."""

    def __init__(
        self,
        bootstrap: AccountBootstrapService,
        *,
        interval_seconds: float = 2.0,
        idle_interval_seconds: float = 30.0,
    ) -> None:
        if interval_seconds < 0.5 or interval_seconds > 60:
            raise ValueError("account_reconcile_interval_invalid")
        if idle_interval_seconds < 5 or idle_interval_seconds > 3600:
            raise ValueError("idle_account_reconcile_interval_invalid")
        self.bootstrap = bootstrap
        self.interval_seconds = interval_seconds
        self.idle_interval_seconds = idle_interval_seconds
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.is_running:
            raise RuntimeError("account_snapshot_reconciler_already_started")
        self._stopping = False
        self._task = asyncio.create_task(
            self.run(), name="trustmoney-account-snapshot-reconciler"
        )

    async def stop(self) -> None:
        self._stopping = True
        task = self._task
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        last_idle_reconcile = loop.time() - self.idle_interval_seconds
        while not self._stopping:
            await self.bootstrap.reconcile_active_accounts()
            now = loop.time()
            if now - last_idle_reconcile >= self.idle_interval_seconds:
                await self.bootstrap.reconcile_idle_accounts()
                last_idle_reconcile = loop.time()
            await asyncio.sleep(self.interval_seconds)

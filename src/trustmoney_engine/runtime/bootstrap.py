from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from trustmoney_engine.runtime.manager import AccountRuntime, RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore


class BootstrapClient(Protocol):
    async def bootstrap_account(self, user_id: str) -> dict[str, Any]: ...


class AccountNotEligible(RuntimeError):
    pass


class AccountReconciliationPending(RuntimeError):
    pass


class AccountBootstrapService:
    """Implements the conditional Supabase read policy for new order requests."""

    def __init__(self, store: SQLiteStore, runtimes: RuntimeManager,
                 supabase: BootstrapClient) -> None:
        self.store = store
        self.runtimes = runtimes
        self.supabase = supabase

    async def prepare_new_order(
        self, user_id: str, current_request_id: str | None = None
    ) -> AccountRuntime:
        # A processed withdrawal remains reserved until admin review.
        # The durable marker blocks new exposure across Runtime eviction.
        local_snapshot = self.store.load_account(user_id)
        if local_snapshot is not None and local_snapshot.get("withdrawal_review_pending") is True:
            raise AccountNotEligible("withdrawal_review_pending")

        # Existing local positions are processed from the durable Engine state.
        # Do not fetch the account snapshot from Supabase on every new order.
        local_orders = self.store.list_active_orders(user_id)
        if local_orders:
            if self.store.has_unresolved_outbox(user_id):
                raise AccountReconciliationPending(
                    "local_supabase_sync_must_complete_first"
                )
            if self.store.has_pending_financial_events(user_id):
                raise AccountReconciliationPending("financial_event_must_be_applied_first")
            runtime = self.runtimes.get_or_load(user_id)
            self._assert_trading_eligible(runtime.account_snapshot)
            return runtime

        # With no local open/pending orders, reconcile before accepting another order.
        # A terminal order whose Supabase ACK is unresolved can still appear active remotely.
        if self.store.has_unresolved_work(user_id, current_request_id):
            raise AccountReconciliationPending("local_sync_or_intake_work_is_unresolved")

        bootstrap = await self.supabase.bootstrap_account(user_id)
        if not bootstrap.get("profile_exists") or not bootstrap.get("account_exists"):
            raise AccountNotEligible("profile_or_trading_account_missing")

        profile = bootstrap.get("profile") or {}
        account = bootstrap.get("account") or {}
        snapshot = dict(account)
        snapshot["profile_active"] = bool(profile.get("is_active", False))
        snapshot["profile_role"] = profile.get("role")
        snapshot["can_trade"] = bool(bootstrap.get("can_trade", False))
        snapshot["withdrawal_review_pending"] = bool(
            bootstrap.get("withdrawal_review_pending", False)
        )

        account_id = str(account["id"])
        version = int(account["account_version"])
        now = datetime.now(UTC).isoformat()
        self.store.save_bootstrap_state(
            user_id=user_id,
            account_id=account_id,
            snapshot=snapshot,
            account_version=version,
            active_orders=list(bootstrap.get("active_orders", [])),
            financial_events=list(bootstrap.get("unresolved_financial_events", [])),
            now=now,
        )

        if bootstrap.get("unresolved_financial_events"):
            raise AccountReconciliationPending("financial_event_must_be_applied_first")

        runtime = self.runtimes.get_or_load(user_id)
        self._assert_trading_eligible(runtime.account_snapshot)
        return runtime

    @staticmethod
    def _assert_trading_eligible(snapshot: dict[str, Any]) -> None:
        if snapshot.get("withdrawal_review_pending", False):
            raise AccountNotEligible("withdrawal_review_pending")
        if not snapshot.get("profile_active", False):
            raise AccountNotEligible("profile_inactive")
        if not snapshot.get("is_active", False):
            raise AccountNotEligible("trading_account_inactive")
        if snapshot.get("liquidation_status") != "active":
            raise AccountNotEligible("account_liquidated_or_liquidating")
        if snapshot.get("can_trade") is False:
            raise AccountNotEligible("account_not_tradable")

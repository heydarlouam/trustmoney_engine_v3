from __future__ import annotations

import asyncio
import os
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

from trustmoney_engine.integrations.supabase import SupabaseEngineClient
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.outbox import OutboxDispatcher

from scripts.supabase_postgrest_integration_smoke import (
    INITIAL_BALANCE,
    SmokeError,
    SupabaseHTTP,
    account_snapshot,
    decimal_round,
    order_record,
    register_order_intent,
    require,
)

ZERO = Decimal(0)


def main() -> int:
    base_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base_url or not service_key:
        print("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY secret.", file=sys.stderr)
        return 2

    api = SupabaseHTTP(base_url, service_key)
    engine = SupabaseEngineClient(base_url, service_key, timeout_seconds=20)
    user_id: str | None = None
    test_passed = False
    cleanup_passed = False
    db_path = Path("outbox-recovery-action.sqlite3")
    store = SQLiteStore(db_path)

    try:
        email = f"tm-outbox-action-{uuid.uuid4().hex}@example.invalid"
        created = api.request(
            "POST",
            "/auth/v1/admin/users",
            {
                "email": email,
                "password": uuid.uuid4().hex + "Aa1!",
                "email_confirm": True,
                "user_metadata": {"full_name": "TrustMoney Outbox Recovery Action"},
            },
        )
        require(isinstance(created, dict), "Auth Admin create-user response is invalid")
        user_id = str(created.get("id", ""))
        require(bool(user_id), "Auth Admin did not return a user id")

        rows = api.request(
            "PATCH",
            f"/rest/v1/trading_accounts?user_id=eq.{quote(user_id)}",
            {
                "balance": INITIAL_BALANCE,
                "equity": INITIAL_BALANCE,
                "floating_pnl": ZERO,
                "used_margin": ZERO,
                "free_margin": INITIAL_BALANCE,
                "pending_margin": ZERO,
                "margin_level": None,
            },
            prefer="return=representation",
        )
        require(isinstance(rows, list) and len(rows) == 1, "Could not seed exactly one disposable account")
        account_id = str(rows[0]["id"])

        bootstrap = awaitable = asyncio.run(engine.bootstrap_account(user_id))
        require(bootstrap.get("can_trade") is True, "Bootstrap account is not tradable")
        remote_account = bootstrap.get("account")
        require(isinstance(remote_account, dict), "Bootstrap account payload missing")
        require(str(remote_account.get("id")) == account_id, "Bootstrap account identity mismatch")
        require(int(remote_account.get("account_version", 0)) == 1, "Unexpected initial account version")

        request_id = str(uuid.uuid4())
        order_id = str(uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        margin = decimal_round(Decimal("0.01") * Decimal(100) * Decimal(2000) / Decimal(300))
        commission = Decimal("0.40")
        order = order_record(
            order_id=order_id,
            user_id=user_id,
            account_id=account_id,
            request_id=request_id,
            order_type="market",
            status="open",
            price=Decimal(2000),
            margin=margin,
            commission=commission,
            entry_price=Decimal(2000),
            filled_at=now,
            execution_request_id=request_id,
        )
        register_order_intent(api, request_id=request_id, order=order)

        local_snapshot = account_snapshot(INITIAL_BALANCE - commission, margin, ZERO)
        local_snapshot.update({
            "leverage": 300,
            "is_active": True,
            "liquidation_status": "active",
        })
        store.save_account(user_id, account_id, local_snapshot, 1, now)
        store.save_order(order_id, user_id, account_id, "open", 1, order, now)
        payload = {
            "request_id": request_id,
            "user_id": user_id,
            "account_id": account_id,
            "expected_account_version": 1,
            "event_type": "place_order",
            "order": order,
            "account_snapshot": account_snapshot(INITIAL_BALANCE - commission, margin, ZERO),
            "local_version": 2,
        }
        with store.transaction() as db:
            db.execute(
                """INSERT INTO outbox(
                       request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
                   ) VALUES(?,?,? ,?,'pending',?,?)""",
                (
                    request_id,
                    user_id,
                    "sync_order",
                    __import__("json").dumps(payload, default=str, separators=(",", ":"))
                    .replace('"0.01"', "0.01")
                    .replace('"2000"', "2000")
                    .replace('"6.66666667"', "6.66666667")
                    .replace('"0.40"', "0.40"),
                    now,
                    now,
                ),
            )

        # Simulate an independent, legitimate Supabase balance mutation after the
        # Engine committed its local order and queued its version-1 Outbox event.
        patched = api.request(
            "PATCH",
            f"/rest/v1/trading_accounts?id=eq.{quote(account_id)}",
            {
                "balance": INITIAL_BALANCE + Decimal(100),
                "equity": INITIAL_BALANCE + Decimal(100),
                "free_margin": INITIAL_BALANCE + Decimal(100),
                "account_version": 2,
            },
            prefer="return=representation",
        )
        require(isinstance(patched, list) and len(patched) == 1, "Concurrent balance mutation failed")

        dispatcher = OutboxDispatcher(store, engine)
        first = asyncio.run(dispatcher.process_batch())
        require(first == {"claimed": 1, "delivered": 0, "failed": 1}, "Conflict was not recovered and requeued")
        require(store.account_versions(user_id)[0] == 2, "SQLite account version was not rebased")
        rebased = store.load_account(user_id)
        require(rebased is not None, "Rebased SQLite snapshot is missing")
        require(Decimal(str(rebased["balance"])) == INITIAL_BALANCE + Decimal("99.60"),
                "External balance delta was not preserved in SQLite")
        with store.reader() as db:
            queued = db.execute(
                "SELECT status,payload_json FROM outbox WHERE request_id=?", (request_id,)
            ).fetchone()
        require(queued is not None and queued["status"] == "pending", "Recovered Outbox row was not pending")
        import json
        rebased_payload = json.loads(queued["payload_json"], parse_float=Decimal)
        require(rebased_payload["expected_account_version"] == 2, "Outbox expected version was not rebased")
        require(Decimal(str(rebased_payload["account_snapshot"]["balance"])) == INITIAL_BALANCE + Decimal("99.60"),
                "Outbox payload did not preserve the external balance delta")

        second = asyncio.run(dispatcher.process_batch())
        require(second == {"claimed": 1, "delivered": 1, "failed": 0}, "Rebased Outbox event did not sync")
        require(store.pending_outbox_count(user_id) == 0, "Outbox event remains unresolved")

        remote_orders = api.request(
            "GET",
            f"/rest/v1/orders?user_id=eq.{quote(user_id)}&select=id,status,version",
        )
        require(isinstance(remote_orders, list) and len(remote_orders) == 1,
                "Expected exactly one remotely synchronized order")
        require(str(remote_orders[0]["id"]) == order_id and remote_orders[0]["status"] == "open",
                "Remote order does not match the Engine Outbox event")
        final_bootstrap = asyncio.run(engine.bootstrap_account(user_id))
        final_account = final_bootstrap.get("account")
        require(isinstance(final_account, dict), "Final bootstrap account missing")
        require(int(final_account.get("account_version", 0)) == 3,
                "Final Supabase account version is not 3")
        require(Decimal(str(final_account.get("balance"))) == INITIAL_BALANCE + Decimal("99.60"),
                "Final Supabase balance does not preserve the concurrent mutation")
        test_passed = True
        print("PASS: real Supabase PostgREST returned the explicit account-version conflict.")
        print("PASS: production OutboxDispatcher recovered using a real HTTP bootstrap and SQLite rebase.")
        print("PASS: the concurrent +100 balance mutation was preserved; request ID and order identity remained unchanged.")
        print("PASS: retry synchronized exactly one order and advanced Supabase account version to 3.")
    except Exception as exc:  # noqa: BLE001 - smoke test must always attempt fixture cleanup
        print(f"FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
    finally:
        if user_id is not None:
            cleanup_errors: list[str] = []
            for table, field in (
                ("order_events", "user_id"),
                ("liquidation_events", "user_id"),
                ("balance_history", "user_id"),
                ("orders", "user_id"),
                ("trading_accounts", "user_id"),
                ("profiles", "id"),
            ):
                try:
                    api.request("DELETE", f"/rest/v1/{table}?{field}=eq.{quote(user_id)}",
                                prefer="return=minimal")
                    remaining = api.request("GET",
                        f"/rest/v1/{table}?{field}=eq.{quote(user_id)}&select=*")
                    require(isinstance(remaining, list) and not remaining,
                            f"Cleanup left rows in {table}")
                except Exception as exc:  # noqa: BLE001
                    cleanup_errors.append(f"{table}: {exc}")
            try:
                api.request("DELETE", f"/auth/v1/admin/users/{quote(user_id)}")
            except Exception as exc:  # noqa: BLE001
                cleanup_errors.append(f"Auth user: {exc}")
            if cleanup_errors:
                print("CRITICAL: fixture cleanup failed: " + "; ".join(cleanup_errors), file=sys.stderr)
            else:
                cleanup_passed = True
                print("PASS: disposable Supabase fixture rows and Auth user were deleted and verified.")
        try:
            if db_path.exists():
                db_path.unlink()
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(db_path) + suffix)
                if sidecar.exists():
                    sidecar.unlink()
        except OSError as exc:
            print(f"WARNING: local SQLite fixture cleanup failed: {exc}", file=sys.stderr)

    if not cleanup_passed:
        print("CRITICAL: Supabase fixture cleanup was not confirmed.", file=sys.stderr)
        return 1
    return 0 if test_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

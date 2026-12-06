from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ZERO = Decimal(0)
INITIAL_BALANCE = Decimal("1000.00000000")


class SmokeError(RuntimeError):
    pass


def json_dumps(value: Any) -> str:
    """Serialize Decimal values as exact JSON numbers, never quoted strings."""
    replacements: dict[str, str] = {}

    def normalize(item: Any) -> Any:
        if isinstance(item, Decimal):
            token = f"__trustmoney_decimal_{len(replacements)}__"
            replacements[token] = format(item, "f")
            return token
        if isinstance(item, dict):
            return {key: normalize(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [normalize(child) for child in item]
        return item

    encoded = json.dumps(normalize(value), separators=(",", ":"))
    for token, number in replacements.items():
        encoded = encoded.replace(json.dumps(token), number)
    return encoded


class SupabaseHTTP:
    def __init__(self, base_url: str, service_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.service_key = service_key

    def request(
        self,
        method: str,
        path: str,
        payload: Any | None = None,
        *,
        token: str | None = None,
        prefer: str | None = None,
    ) -> Any:
        key = self.service_key
        headers = {
            "apikey": key,
            "Authorization": f"Bearer {token or key}",
            "Accept": "application/json",
        }
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json_dumps(payload).encode("utf-8")
        if prefer:
            headers["Prefer"] = prefer
        request = Request(
            f"{self.base_url}{path}", data=data, headers=headers, method=method
        )
        try:
            with urlopen(request, timeout=25) as response:
                raw = response.read()
                return json.loads(raw, parse_float=Decimal) if raw else None
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise SmokeError(f"HTTP {exc.code} from {path}: {detail}") from exc
        except (TimeoutError, URLError) as exc:
            raise SmokeError(f"Network failure for {path}: {type(exc).__name__}") from exc

    def rpc(
        self, name: str, payload: dict[str, Any], *, token: str | None = None
    ) -> dict[str, Any]:
        result = self.request(
            "POST", f"/rest/v1/rpc/{name}", payload, token=token
        )
        if not isinstance(result, dict):
            raise SmokeError(f"{name} returned a non-object response")
        return result


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)


def create_user(api: SupabaseHTTP, label: str) -> tuple[str, str, str]:
    email = f"tm-financial-http-{label}-{uuid.uuid4().hex}@example.invalid"
    password = uuid.uuid4().hex + "Aa1!"
    created = api.request(
        "POST",
        "/auth/v1/admin/users",
        {"email": email, "password": password, "email_confirm": True},
    )
    require(isinstance(created, dict), "Auth Admin create-user response is invalid")
    user_id = str(created.get("id", ""))
    require(bool(user_id), "Auth Admin did not return a user id")
    return user_id, email, password


def sign_in(api: SupabaseHTTP, email: str, password: str) -> str:
    result = api.request(
        "POST",
        "/auth/v1/token?grant_type=password",
        {"email": email, "password": password},
    )
    require(isinstance(result, dict), "Password grant response is invalid")
    token = str(result.get("access_token", ""))
    require(bool(token), "Password grant did not return an access token")
    return token


def rows(api: SupabaseHTTP, table: str, query: str) -> list[dict[str, Any]]:
    result = api.request("GET", f"/rest/v1/{table}?{query}")
    require(isinstance(result, list), f"{table} query did not return a list")
    return result


def account(api: SupabaseHTTP, user_id: str) -> dict[str, Any]:
    found = rows(
        api, "trading_accounts",
        f"user_id=eq.{quote(user_id)}&select=*",
    )
    require(len(found) == 1, "Expected exactly one disposable trading account")
    return found[0]


def prepare_event(
    api: SupabaseHTTP, request_id: str, worker_id: str, *, attempts: int = 1
) -> None:
    lease = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    updated = api.request(
        "PATCH",
        f"/rest/v1/financial_events?request_id=eq.{quote(request_id)}",
        {
            "status": "processing",
            "attempts": attempts,
            "worker_id": worker_id,
            "locked_at": datetime.now(UTC).isoformat(),
            "lease_expires_at": lease,
        },
        prefer="return=representation",
    )
    require(isinstance(updated, list) and len(updated) == 1,
            "Could not isolate the disposable financial event for completion")


def finish_event(
    api: SupabaseHTTP,
    *,
    request_id: str,
    user_id: str,
    event_type: str,
    delta: Decimal,
    worker_id: str = "supabase-direct",
    reject_reason: str | None = None,
) -> dict[str, Any]:
    event_rows = rows(
        api, "financial_events",
        f"request_id=eq.{quote(request_id)}&select=*",
    )
    require(len(event_rows) == 1, f"Financial event missing for {event_type}")
    event = event_rows[0]
    require(
        event.get("status") == "completed" and event.get("completed_at") is not None,
        f"{event_type} was not applied synchronously by Supabase",
    )
    result = event.get("result")
    require(isinstance(result, dict), "Completed financial event omitted its result")
    require(result.get("request_id") == request_id, "Financial result request mismatch")
    require(result.get("event_type") == event_type, "Financial result event mismatch")
    require(result.get("idempotent") is False, "First financial apply was marked replay")
    if reject_reason is not None:
        require(
            result.get("outcome") == "rejected" and result.get("reason") == reject_reason,
            f"{event_type} rejection reason mismatch",
        )

    remote_snapshot = result.get("account_snapshot")
    require(isinstance(remote_snapshot, dict), "Financial apply omitted account snapshot")
    expected_balance = Decimal(str(remote_snapshot.get("balance")))
    updated = account(api, user_id)
    require(
        Decimal(str(updated["balance"])) == expected_balance,
        f"Supabase balance was not committed synchronously after {event_type}",
    )
    expected_version = int(result["account_version"])
    replay = api.rpc(
        "engine_apply_financial_event_v1",
        {
            "p_request_id": request_id,
            "p_worker_id": "supabase-direct",
            "p_expected_account_version": expected_version,
            "p_reject_reason": None,
        },
    )
    require(replay.get("idempotent") is True, "Financial apply replay was not idempotent")
    require(
        replay.get("account_version") == expected_version
        and replay.get("account_snapshot") == remote_snapshot,
        "Financial apply replay changed the stored result",
    )
    history = rows(
        api, "balance_history",
        f"request_id=eq.{quote(request_id)}&select=id",
    )
    require(
        len(history) == int(delta != ZERO),
        f"Balance history was not exactly-once for {event_type}",
    )
    return result


def review(
    api: SupabaseHTTP,
    admin_token: str,
    transaction_id: str,
    decision: str,
    request_id: str,
) -> dict[str, Any]:
    return api.rpc(
        "admin_review_transaction_v1",
        {
            "p_transaction_id": transaction_id,
            "p_decision": decision,
            "p_request_id": request_id,
            "p_admin_note": "Automated financial HTTP acceptance test",
        },
        token=admin_token,
    )


def expect_admin_only_denial(
    api: SupabaseHTTP,
    function_name: str,
    payload: dict[str, Any],
    deputy_token: str,
) -> None:
    try:
        api.rpc(function_name, payload, token=deputy_token)
    except SmokeError as exc:
        require(
            "Active admin role is required" in str(exc),
            f"{function_name} returned an unexpected Deputy denial",
        )
        return
    raise SmokeError(f"Deputy unexpectedly executed {function_name}")


def expect_deputy_read_only_denial(
    api: SupabaseHTTP,
    function_name: str,
    payload: dict[str, Any],
    deputy_token: str,
) -> None:
    try:
        api.rpc(function_name, payload, token=deputy_token)
    except SmokeError as exc:
        require(
            "Deputy role is read-only" in str(exc),
            f"{function_name} returned an unexpected Deputy denial",
        )
        return
    raise SmokeError(f"Deputy unexpectedly executed {function_name}")


def expect_no_direct_row_mutation(
    api: SupabaseHTTP,
    method: str,
    path: str,
    payload: dict[str, Any] | None,
    deputy_token: str,
) -> None:
    try:
        result = api.request(
            method, path, payload, token=deputy_token,
            prefer="return=representation",
        )
    except SmokeError as exc:
        require(
            "HTTP 401" in str(exc) or "HTTP 403" in str(exc),
            f"Deputy direct {method} returned an unexpected error",
        )
        return
    require(
        isinstance(result, list) and not result,
        f"Deputy direct {method} unexpectedly changed a row",
    )


def transaction_status(api: SupabaseHTTP, transaction_id: str) -> str:
    found = rows(
        api, "transactions",
        f"id=eq.{quote(transaction_id)}&select=status",
    )
    require(len(found) == 1, "Expected exactly one transaction")
    return str(found[0]["status"])


def cleanup(api: SupabaseHTTP, user_ids: list[str], wallet_id: str | None) -> None:
    errors: list[str] = []
    for user_id in user_ids:
        for table, field in (
            ("financial_events", "user_id"),
            ("transactions", "user_id"),
            ("balance_history", "user_id"),
            ("orders", "user_id"),
            ("order_events", "user_id"),
            ("liquidation_events", "user_id"),
            ("trading_accounts", "user_id"),
            ("profiles", "id"),
        ):
            try:
                api.request(
                    "DELETE",
                    f"/rest/v1/{table}?{field}=eq.{quote(user_id)}",
                    prefer="return=minimal",
                )
                remaining = rows(
                    api, table, f"{field}=eq.{quote(user_id)}&select=*"
                )
                require(not remaining, f"Cleanup left rows in {table}")
            except (SmokeError, TypeError, ValueError) as exc:
                errors.append(f"{table}/{user_id}: {exc}")
    if wallet_id:
        try:
            api.request(
                "DELETE",
                f"/rest/v1/wallets?id=eq.{quote(wallet_id)}",
                prefer="return=minimal",
            )
            require(
                not rows(api, "wallets", f"id=eq.{quote(wallet_id)}&select=*"),
                "Cleanup left the disposable wallet",
            )
        except (SmokeError, TypeError, ValueError) as exc:
            errors.append(f"wallet: {exc}")
    for user_id in user_ids:
        try:
            api.request("DELETE", f"/auth/v1/admin/users/{quote(user_id)}")
        except SmokeError as exc:
            errors.append(f"Auth user {user_id}: {exc}")
    if errors:
        raise SmokeError("Cleanup failed: " + "; ".join(errors))


def main() -> int:
    base_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base_url or not service_key:
        print("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY secret.", file=sys.stderr)
        return 2

    api = SupabaseHTTP(base_url, service_key)
    user_ids: list[str] = []
    wallet_id: str | None = None
    passed = False
    cleanup_passed = False
    try:
        user_id, user_email, user_password = create_user(api, "user")
        user_ids.append(user_id)
        admin_id, admin_email, admin_password = create_user(api, "admin")
        user_ids.append(admin_id)
        deputy_id, deputy_email, deputy_password = create_user(api, "deputy")
        user_ids.append(deputy_id)
        api.request(
            "PATCH", f"/rest/v1/profiles?id=eq.{quote(admin_id)}",
            {"role": "admin", "is_active": True}, prefer="return=minimal",
        )
        api.request(
            "PATCH", f"/rest/v1/profiles?id=eq.{quote(deputy_id)}",
            {"role": "deputy", "is_active": True}, prefer="return=minimal",
        )
        api.request(
            "PATCH", f"/rest/v1/trading_accounts?user_id=eq.{quote(user_id)}",
            {
                "balance": INITIAL_BALANCE, "equity": INITIAL_BALANCE,
                "floating_pnl": ZERO, "used_margin": ZERO,
                "free_margin": INITIAL_BALANCE, "pending_margin": ZERO,
                "margin_level": None,
            },
            prefer="return=minimal",
        )
        user_token = sign_in(api, user_email, user_password)
        admin_token = sign_in(api, admin_email, admin_password)
        deputy_token = sign_in(api, deputy_email, deputy_password)
        deputy_bootstrap = api.rpc(
            "engine_bootstrap_account_v1", {"p_user_id": deputy_id}
        )
        require(
            deputy_bootstrap.get("profile_exists") is True
            and deputy_bootstrap.get("account_exists") is True,
            "Deputy bootstrap fixture is incomplete",
        )
        require(
            deputy_bootstrap.get("can_trade") is False,
            "Engine bootstrap marked a Deputy account as tradable",
        )
        admin_bootstrap = api.rpc(
            "engine_bootstrap_account_v1", {"p_user_id": admin_id}
        )
        require(
            admin_bootstrap.get("can_trade") is True,
            "Engine bootstrap unexpectedly blocked the Admin account",
        )

        # A service-role delivery must reject a financial mutation requested
        # by a Deputy, even if a forged/legacy event reaches the Engine RPC.
        deputy_event_id = str(uuid.uuid4())
        deputy_worker = f"financial-http-{uuid.uuid4()}"
        deputy_lease = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        api.request(
            "POST", "/rest/v1/financial_events",
            {
                "request_id": deputy_event_id,
                "user_id": user_id,
                "event_type": "balance_adjustment",
                "payload": {"delta": Decimal(1), "reason": "deputy authorization test"},
                "status": "processing",
                "attempts": 1,
                "max_attempts": 10,
                "worker_id": deputy_worker,
                "locked_at": datetime.now(UTC).isoformat(),
                "lease_expires_at": deputy_lease,
                "last_attempt_at": datetime.now(UTC).isoformat(),
                "requested_by": deputy_id,
            },
            prefer="return=minimal",
        )
        before_deputy_apply = account(api, user_id)
        try:
            api.rpc(
                "engine_apply_financial_event_v1",
                {
                    "p_request_id": deputy_event_id,
                    "p_worker_id": deputy_worker,
                    "p_expected_account_version": int(before_deputy_apply["account_version"]),
                    "p_reject_reason": None,
                },
            )
            raise SmokeError("Engine applied a Deputy-requested financial mutation")
        except SmokeError as exc:
            require(
                "Active admin role is required" in str(exc),
                "Engine financial apply returned an unexpected Deputy authorization error",
            )
        after_deputy_apply = account(api, user_id)
        require(
            after_deputy_apply["balance"] == before_deputy_apply["balance"]
            and after_deputy_apply["account_version"] == before_deputy_apply["account_version"],
            "Deputy-requested Engine event changed the account",
        )

        expect_admin_only_denial(
            api, "admin_enqueue_balance_adjustment_v1",
            {
                "p_user_id": user_id, "p_delta": Decimal(1),
                "p_reason": "Deputy must be read only",
                "p_request_id": str(uuid.uuid4()),
            },
            deputy_token,
        )
        expect_admin_only_denial(
            api, "admin_retry_failed_financial_event_v1",
            {"p_request_id": str(uuid.uuid4())},
            deputy_token,
        )

        wallet_rows = api.request(
            "POST", "/rest/v1/wallets",
            {
                "name": f"HTTP smoke {uuid.uuid4().hex[:8]}",
                "network": "TRC20",
                "wallet_address": f"TMTEST{uuid.uuid4().hex}",
                "currency": "USDT",
                "is_active": True,
            },
            prefer="return=representation",
        )
        require(isinstance(wallet_rows, list) and len(wallet_rows) == 1,
                "Could not create disposable deposit wallet")
        wallet_id = str(wallet_rows[0]["id"])

        expect_deputy_read_only_denial(
            api, "request_deposit_v1",
            {
                "p_request_id": str(uuid.uuid4()),
                "p_amount": Decimal(1),
                "p_wallet_id": wallet_id,
                "p_transaction_hash": f"deputy-{uuid.uuid4().hex}",
            },
            deputy_token,
        )
        expect_deputy_read_only_denial(
            api, "request_withdrawal_v1",
            {
                "p_request_id": str(uuid.uuid4()),
                "p_amount": Decimal(1),
                "p_network": "TRC20",
                "p_destination_address": "TMDEPUTYREADONLY12345",
            },
            deputy_token,
        )

        # Deposit approval, authenticated idempotent request, and exact replay.
        deposit_request = str(uuid.uuid4())
        deposit = api.rpc(
            "request_deposit_v1",
            {
                "p_request_id": deposit_request, "p_amount": Decimal(10),
                "p_wallet_id": wallet_id, "p_transaction_hash": f"deposit-{uuid.uuid4().hex}",
            },
            token=user_token,
        )
        duplicate = api.rpc(
            "request_deposit_v1",
            {
                "p_request_id": deposit_request, "p_amount": Decimal(10),
                "p_wallet_id": wallet_id, "p_transaction_hash": (
                    rows(api, "transactions",
                         f"id=eq.{quote(str(deposit['transaction_id']))}&select=transaction_hash")[0]
                    ["transaction_hash"]
                ),
            },
            token=user_token,
        )
        require(duplicate.get("idempotent") is True, "Deposit request replay was not idempotent")
        tx_id = str(deposit["transaction_id"])
        deputy_visible = api.request(
            "GET",
            f"/rest/v1/transactions?id=eq.{quote(tx_id)}&select=id",
            token=deputy_token,
        )
        require(
            isinstance(deputy_visible, list) and len(deputy_visible) == 1,
            "Deputy could not read another user's transaction",
        )
        expect_no_direct_row_mutation(
            api, "PATCH",
            f"/rest/v1/transactions?id=eq.{quote(tx_id)}",
            {"status": "completed"},
            deputy_token,
        )
        require(
            transaction_status(api, tx_id) == "pending",
            "Deputy direct UPDATE changed transaction status",
        )
        expect_no_direct_row_mutation(
            api, "DELETE",
            f"/rest/v1/transactions?id=eq.{quote(tx_id)}",
            None,
            deputy_token,
        )
        require(
            transaction_status(api, tx_id) == "pending",
            "Deputy direct DELETE removed the transaction",
        )
        expect_admin_only_denial(
            api, "admin_review_transaction_v1",
            {
                "p_transaction_id": tx_id,
                "p_decision": "approve",
                "p_request_id": str(uuid.uuid4()),
                "p_admin_note": "Deputy must be read only",
            },
            deputy_token,
        )
        review_id = str(uuid.uuid4())
        review(api, admin_token, tx_id, "approve", review_id)
        finish_event(
            api, request_id=review_id, user_id=user_id,
            event_type="deposit_approval", delta=Decimal(10),
            worker_id=f"financial-http-{uuid.uuid4()}",
        )
        require(transaction_status(api, tx_id) == "completed",
                "Approved deposit transaction did not complete")

        # A service-role event payload must not be able to override the
        # amount stored on its linked transaction.
        tamper_deposit = api.rpc(
            "request_deposit_v1",
            {
                "p_request_id": str(uuid.uuid4()), "p_amount": Decimal(4),
                "p_wallet_id": wallet_id, "p_transaction_hash": f"tamper-{uuid.uuid4().hex}",
            },
            token=user_token,
        )
        tamper_request_id = str(uuid.uuid4())
        tamper_worker = f"financial-http-{uuid.uuid4()}"
        tamper_lease = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        api.request(
            "POST",
            "/rest/v1/financial_events",
            {
                "request_id": tamper_request_id,
                "user_id": user_id,
                "transaction_id": tamper_deposit["transaction_id"],
                "event_type": "deposit_approval",
                "payload": {
                    "amount": Decimal(400), "decision": "approve",
                    "transaction_type": "deposit",
                },
                "status": "processing",
                "attempts": 1,
                "max_attempts": 10,
                "worker_id": tamper_worker,
                "locked_at": datetime.now(UTC).isoformat(),
                "lease_expires_at": tamper_lease,
                "last_attempt_at": datetime.now(UTC).isoformat(),
                "requested_by": admin_id,
            },
            prefer="return=minimal",
        )
        before_tamper = account(api, user_id)
        try:
            api.rpc(
                "engine_apply_financial_event_v1",
                {
                    "p_request_id": tamper_request_id,
                    "p_worker_id": tamper_worker,
                    "p_expected_account_version": int(before_tamper["account_version"]),
                    "p_reject_reason": None,
                },
            )
            raise SmokeError("Mismatched transaction amount unexpectedly applied")
        except SmokeError as exc:
            require(
                "Deposit approval state is invalid" in str(exc),
                "Mismatched transaction amount returned an unexpected error",
            )
        after_tamper = account(api, user_id)
        require(
            after_tamper["balance"] == before_tamper["balance"]
            and after_tamper["account_version"] == before_tamper["account_version"]
            and transaction_status(api, str(tamper_deposit["transaction_id"])) == "pending",
            "Mismatched financial payload changed transaction/account state",
        )

        # Deposit rejection is status-only and must not change balance.
        rejected_deposit = api.rpc(
            "request_deposit_v1",
            {
                "p_request_id": str(uuid.uuid4()), "p_amount": Decimal(7),
                "p_wallet_id": wallet_id, "p_transaction_hash": f"reject-{uuid.uuid4().hex}",
            },
            token=user_token,
        )
        rejected_review_id = str(uuid.uuid4())
        review(api, admin_token, str(rejected_deposit["transaction_id"]),
               "reject", rejected_review_id)
        finish_event(
            api, request_id=rejected_review_id, user_id=user_id,
            event_type="deposit_rejection", delta=ZERO,
            worker_id=f"financial-http-{uuid.uuid4()}",
        )
        require(transaction_status(api, str(rejected_deposit["transaction_id"])) == "rejected",
                "Rejected deposit transaction did not reject")

        # Withdrawal request is queued; Engine debit is applied once before review.
        withdrawal_request = str(uuid.uuid4())
        withdrawal = api.rpc(
            "request_withdrawal_v1",
            {
                "p_request_id": withdrawal_request, "p_amount": Decimal(20),
                "p_network": "TRC20", "p_destination_address": "TMWITHDRAWTEST12345",
            },
            token=user_token,
        )
        duplicate_withdrawal = api.rpc(
            "request_withdrawal_v1",
            {
                "p_request_id": withdrawal_request, "p_amount": Decimal(20),
                "p_network": "TRC20", "p_destination_address": "TMWITHDRAWTEST12345",
            },
            token=user_token,
        )
        require(duplicate_withdrawal.get("idempotent") is True,
                "Withdrawal request replay was not idempotent")
        require(
            withdrawal.get("engine_processing_required") is False,
            "Withdrawal still depends on Engine processing",
        )
        finish_event(
            api, request_id=withdrawal_request, user_id=user_id,
            event_type="withdrawal_request", delta=Decimal(-20),
        )
        approval_id = str(uuid.uuid4())
        review(api, admin_token, str(withdrawal["transaction_id"]), "approve", approval_id)
        finish_event(
            api, request_id=approval_id, user_id=user_id,
            event_type="withdrawal_approval", delta=ZERO,
            worker_id=f"financial-http-{uuid.uuid4()}",
        )
        require(transaction_status(api, str(withdrawal["transaction_id"])) == "completed",
                "Approved withdrawal transaction did not complete")

        # A rejected withdrawal is refunded exactly once; completion replay is safe.
        second_withdrawal_id = str(uuid.uuid4())
        second_withdrawal = api.rpc(
            "request_withdrawal_v1",
            {
                "p_request_id": second_withdrawal_id, "p_amount": Decimal(5),
                "p_network": "BEP20", "p_destination_address": "0xTMTESTWITHDRAW12345",
            },
            token=user_token,
        )
        finish_event(
            api, request_id=second_withdrawal_id, user_id=user_id,
            event_type="withdrawal_request", delta=Decimal(-5),
        )
        rejection_id = str(uuid.uuid4())
        rejection_order_id = str(uuid.uuid4())
        rejection_order_intent = {
            "request_id": rejection_order_id,
            "user_id": user_id,
            "account_id": account(api, user_id)["id"],
            "operation": "place_order",
            "symbol": "XAUUSD",
            "side": "buy",
            "order_type": "market",
            "size": "0.01",
        }
        registered_rejection_intent = api.rpc(
            "engine_register_order_intent_v1",
            {"p_intent": rejection_order_intent},
        )
        require(registered_rejection_intent.get("status") == "pending",
                "Engine order intent was not reserved in Supabase")
        try:
            review(api, admin_token, str(second_withdrawal["transaction_id"]), "reject", rejection_id)
            raise SmokeError("Withdrawal rejection ignored a pending local order intent")
        except SmokeError as exc:
            require(
                "pending order request must finish" in str(exc),
                "Withdrawal rejection returned an unexpected pending-order error",
            )
        api.rpc(
            "engine_reject_order_intent_v1",
            {
                "p_request_id": rejection_order_id,
                "p_user_id": user_id,
                "p_error": "HTTP smoke completed the intent guard",
            },
        )
        review(api, admin_token, str(second_withdrawal["transaction_id"]), "reject", rejection_id)
        finish_event(
            api, request_id=rejection_id, user_id=user_id,
            event_type="withdrawal_rejection", delta=Decimal(5),
            worker_id=f"financial-http-{uuid.uuid4()}",
        )
        require(transaction_status(api, str(second_withdrawal["transaction_id"])) == "rejected",
                "Rejected withdrawal transaction did not reject")

        # Admin balance adjustment and failed-event retry use the same public APIs.
        adjustment_id = str(uuid.uuid4())
        api.rpc(
            "admin_enqueue_balance_adjustment_v1",
            {
                "p_user_id": user_id, "p_delta": Decimal("3.25"),
                "p_reason": "HTTP smoke balance adjustment",
                "p_request_id": adjustment_id,
            },
            token=admin_token,
        )
        finish_event(
            api, request_id=adjustment_id, user_id=user_id,
            event_type="balance_adjustment", delta=Decimal("3.25"),
            worker_id=f"financial-http-{uuid.uuid4()}",
        )

        retry_id = str(uuid.uuid4())
        api.rpc(
            "admin_enqueue_balance_adjustment_v1",
            {
                "p_user_id": user_id, "p_delta": Decimal(-1),
                "p_reason": "HTTP smoke retry path", "p_request_id": retry_id,
            },
            token=admin_token,
        )
        retry_worker = f"financial-http-{uuid.uuid4()}"
        prepare_event(api, retry_id, retry_worker, attempts=10)
        failed = api.rpc(
            "engine_fail_financial_event_v1",
            {
                "p_request_id": retry_id, "p_worker_id": retry_worker,
                "p_error": "intentional_http_smoke_retry", "p_retry_delay_seconds": 5,
            },
        )
        require(failed.get("status") == "failed", "Exhausted event did not enter failed state")
        retried = api.rpc(
            "admin_retry_failed_financial_event_v1",
            {"p_request_id": retry_id},
            token=admin_token,
        )
        require(retried.get("status") == "completed", "Admin retry did not apply failed event in Supabase")
        finish_event(
            api, request_id=retry_id, user_id=user_id,
            event_type="balance_adjustment", delta=Decimal(-1),
            worker_id=f"financial-http-{uuid.uuid4()}",
        )

        # A registered local-first order intent must block a withdrawal
        # before any transaction or financial event is created.
        blocked_order_id = str(uuid.uuid4())
        blocked_order_intent = {
            "request_id": blocked_order_id,
            "user_id": user_id,
            "account_id": account(api, user_id)["id"],
            "operation": "place_order",
            "symbol": "XAUUSD",
            "side": "buy",
            "order_type": "market",
            "size": "0.01",
        }
        registered = api.rpc(
            "engine_register_order_intent_v1", {"p_intent": blocked_order_intent}
        )
        require(registered.get("status") == "pending",
                "Local-first order intent was not registered")
        blocked_request_id = str(uuid.uuid4())
        try:
            api.rpc(
                "request_withdrawal_v1",
                {
                    "p_request_id": blocked_request_id, "p_amount": Decimal(1),
                    "p_network": "TRC20", "p_destination_address": "TMBLOCKEDTEST12345",
                },
                token=user_token,
            )
            raise SmokeError("Withdrawal passed a pending local order intent")
        except SmokeError as exc:
            require(
                "pending order request must finish" in str(exc),
                "Withdrawal returned an unexpected pending-order error",
            )
        require(
            len(rows(api, "transactions",
                     f"balance_request_id=eq.{quote(blocked_request_id)}&select=id")) == 0,
            "Blocked withdrawal created a transaction",
        )
        api.rpc(
            "engine_reject_order_intent_v1",
            {
                "p_request_id": blocked_order_id,
                "p_user_id": user_id,
                "p_error": "HTTP smoke completed the intent guard",
            },
        )

        # A queued earlier debit can make a later accepted withdrawal
        # insufficient by processing time; Supabase decides this atomically.
        pre_debit_id = str(uuid.uuid4())
        api.rpc(
            "admin_enqueue_balance_adjustment_v1",
            {
                "p_user_id": user_id, "p_delta": Decimal(-990),
                "p_reason": "HTTP smoke queued debit before withdrawal",
                "p_request_id": pre_debit_id,
            },
            token=admin_token,
        )
        finish_event(
            api, request_id=pre_debit_id, user_id=user_id,
            event_type="balance_adjustment", delta=Decimal(-990),
        )
        queued_withdrawal_id = str(uuid.uuid4())
        try:
            api.rpc(
                "request_withdrawal_v1",
                {
                    "p_request_id": queued_withdrawal_id, "p_amount": Decimal(10),
                    "p_network": "BEP20", "p_destination_address": "TMQUEUEDTEST12345",
                },
                token=user_token,
            )
            raise SmokeError("Insufficient withdrawal balance was accepted")
        except SmokeError as exc:
            require(
                "Withdrawal amount exceeds current account balance" in str(exc),
                "Insufficient withdrawal balance returned an unexpected error",
            )
        require(
            len(rows(api, "transactions",
                     f"balance_request_id=eq.{quote(queued_withdrawal_id)}&select=id")) == 0,
            "Insufficient withdrawal created a transaction",
        )
        restore_id = str(uuid.uuid4())
        api.rpc(
            "admin_enqueue_balance_adjustment_v1",
            {
                "p_user_id": user_id, "p_delta": Decimal(990),
                "p_reason": "HTTP smoke restore after insufficient withdrawal",
                "p_request_id": restore_id,
            },
            token=admin_token,
        )
        finish_event(
            api, request_id=restore_id, user_id=user_id,
            event_type="balance_adjustment", delta=Decimal(990),
            worker_id=f"financial-http-{uuid.uuid4()}",
        )

        # Invalid transaction linkage must fail closed and must not mutate
        # the account. This protects status-only deposit events from orphaning.
        invalid_request_id = str(uuid.uuid4())
        invalid_worker = f"financial-http-{uuid.uuid4()}"
        lease_until = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        api.request(
            "POST",
            "/rest/v1/financial_events",
            {
                "request_id": invalid_request_id,
                "user_id": user_id,
                "transaction_id": None,
                "event_type": "deposit_rejection",
                "payload": {"amount": Decimal(1)},
                "status": "processing",
                "attempts": 1,
                "max_attempts": 10,
                "worker_id": invalid_worker,
                "locked_at": datetime.now(UTC).isoformat(),
                "lease_expires_at": lease_until,
                "last_attempt_at": datetime.now(UTC).isoformat(),
                "requested_by": admin_id,
            },
            prefer="return=minimal",
        )
        before_invalid = account(api, user_id)
        try:
            api.rpc(
                "engine_apply_financial_event_v1",
                {
                    "p_request_id": invalid_request_id,
                    "p_worker_id": invalid_worker,
                    "p_expected_account_version": int(before_invalid["account_version"]),
                    "p_reject_reason": None,
                },
            )
            raise SmokeError("Orphan deposit rejection unexpectedly applied")
        except SmokeError as exc:
            require(
                "Deposit rejection state is invalid" in str(exc),
                "Orphan transaction guard returned an unexpected error",
            )
        after_invalid = account(api, user_id)
        require(
            after_invalid["balance"] == before_invalid["balance"]
            and after_invalid["account_version"] == before_invalid["account_version"],
            "Invalid financial event mutated account state",
        )

        final = account(api, user_id)
        require(Decimal(str(final["balance"])) == Decimal("992.25000000"),
                "Final disposable account balance mismatch")
        passed = True
        print("PASS: Deputy can read transactions but cannot review, adjust, retry, deposit, or withdraw.")
        print("PASS: Engine bootstrap and local eligibility both deny Deputy trading.")
        print("PASS: Engine financial apply rejects events requested by Deputy without changing balances.")
        print("PASS: authenticated deposit request and duplicate-request idempotency.")
        print("PASS: deposit approval and rejection over PostgREST HTTP.")
        print("PASS: withdrawal request/debit, approval, rejection, and exact-once refund.")
        print("PASS: admin balance adjustment, exhausted-event retry, and completion replay.")
        print("PASS: local-first and insufficient-balance withdrawals rejected atomically.")
        print("PASS: mismatched transaction payload and orphan transaction links rejected.")
        print("PASS: account balance and transaction states match expected financial deltas.")
    except (SmokeError, KeyError, TypeError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
    finally:
        if user_ids:
            try:
                cleanup(api, user_ids, wallet_id)
                cleanup_passed = True
                print("PASS: all disposable financial rows, wallet, profiles, and Auth users were deleted.")
            except SmokeError as exc:
                print(f"CRITICAL: {exc}", file=sys.stderr)

    if not cleanup_passed:
        print("CRITICAL: financial smoke cleanup was not confirmed.", file=sys.stderr)
        return 1
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

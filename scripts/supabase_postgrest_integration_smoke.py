from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ZERO = Decimal(0)
EIGHT = Decimal("0.00000001")
INITIAL_BALANCE = Decimal(10000)


class SmokeError(RuntimeError):
    pass


def decimal_round(value: Decimal) -> Decimal:
    return value.quantize(EIGHT, rounding=ROUND_HALF_UP)


def json_dumps(value: Any) -> str:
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
    def __init__(self, base_url: str, key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.key = key

    def request(
        self, method: str, path: str, payload: Any | None = None, *,
        prefer: str | None = None,
    ) -> Any:
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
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
                if not raw:
                    return None
                try:
                    return json.loads(raw, parse_float=Decimal, parse_int=int)
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise SmokeError(f"Non-JSON response from {path}") from exc
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise SmokeError(f"HTTP {exc.code} from {path}: {detail}") from exc
        except (TimeoutError, URLError) as exc:
            raise SmokeError(f"Network failure for {path}: {type(exc).__name__}") from exc

    def rpc(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        result = self.request("POST", f"/rest/v1/rpc/{name}", payload)
        if not isinstance(result, dict):
            raise SmokeError(f"{name} returned a non-object response")
        return result


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)


def account_snapshot(
    balance: Decimal, used: Decimal, pending: Decimal
) -> dict[str, Decimal | None]:
    equity = balance
    return {
        "balance": balance,
        "equity": equity,
        "floating_pnl": ZERO,
        "used_margin": used,
        "free_margin": equity - used - pending,
        "pending_margin": pending,
        "margin_level": None if used == ZERO else decimal_round(equity / used * 100),
    }


def order_record(
    *, order_id: str, user_id: str, account_id: str, request_id: str,
    order_type: str, status: str, price: Decimal, margin: Decimal,
    commission: Decimal = ZERO, version: int = 1,
    entry_price: Decimal | None = None, pending_price: Decimal | None = None,
    filled_at: str | None = None, execution_request_id: str | None = None,
) -> dict[str, Any]:
    return {
        "id": order_id,
        "account_id": account_id,
        "user_id": user_id,
        "symbol": "XAUUSD",
        "side": "buy",
        "order_type": order_type,
        "size": Decimal("0.01"),
        "status": status,
        "pending_price": pending_price,
        "entry_price": entry_price,
        "exit_price": None,
        "take_profit": None,
        "stop_loss": None,
        "leverage": 300,
        "margin": margin,
        "commission": commission,
        "pnl": ZERO,
        "close_reason": None,
        "cancel_reason": None,
        "reject_reason": None,
        "client_request_id": request_id,
        "version": version,
        "liquidation_id": None,
        "filled_at": filled_at,
        "closed_at": None,
        "execution_request_id": execution_request_id,
    }



def register_order_intent(
    api: SupabaseHTTP,
    *,
    request_id: str,
    order: dict[str, Any],
) -> dict[str, Any]:
    intent = {
        "request_id": request_id,
        "user_id": order["user_id"],
        "account_id": order["account_id"],
        "operation": "place_order",
        "symbol": order["symbol"],
        "side": order["side"],
        "order_type": order["order_type"],
        "size": str(order["size"]),
        "pending_price": None if order["pending_price"] is None else str(order["pending_price"]),
        "stop_loss": None if order["stop_loss"] is None else str(order["stop_loss"]),
        "take_profit": None if order["take_profit"] is None else str(order["take_profit"]),
    }
    result = api.rpc("engine_register_order_intent_v1", {"p_intent": intent})
    require(result.get("status") == "pending", "Order intent was not reserved in Supabase")
    replay = api.rpc("engine_register_order_intent_v1", {"p_intent": intent})
    require(
        replay.get("status") == "pending" and replay.get("idempotent") is True,
        "Order intent registration replay was not idempotent",
    )
    return result


def assert_ack(
    result: dict[str, Any], *, request_id: str, event_type: str,
    version: int, idempotent: bool, order_id: str | None = None,
    order_status: str | None = None,
) -> None:
    require(result.get("request_id") == request_id, "ACK request_id mismatch")
    require(result.get("event_type") == event_type, "ACK event_type mismatch")
    require(result.get("account_version") == version, "ACK account_version mismatch")
    require(result.get("idempotent") is idempotent, "ACK idempotency flag mismatch")
    if order_id is not None:
        require(result.get("order_id") == order_id, "ACK order_id mismatch")
    if order_status is not None:
        require(result.get("order_status") == order_status, "ACK order_status mismatch")


def main() -> int:
    base_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base_url or not service_key:
        print("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY secret.", file=sys.stderr)
        return 2

    api = SupabaseHTTP(base_url, service_key)
    user_id: str | None = None
    test_email = f"tm-http-smoke-{uuid.uuid4().hex}@example.invalid"
    password = uuid.uuid4().hex + "Aa1!"
    test_passed = False
    cleanup_passed = False

    try:
        created = api.request(
            "POST",
            "/auth/v1/admin/users",
            {
                "email": test_email,
                "password": password,
                "email_confirm": True,
                "user_metadata": {"full_name": "TrustMoney HTTP Integration Smoke"},
            },
        )
        require(isinstance(created, dict), "Auth Admin create-user response is invalid")
        user_id = str(created.get("id", ""))
        require(bool(user_id), "Auth Admin did not return a user id")
        account_rows = api.request(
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
        require(
            isinstance(account_rows, list) and len(account_rows) == 1,
            "Could not seed exactly one disposable trading account",
        )
        account_id = str(account_rows[0]["id"])

        bootstrap = api.rpc("engine_bootstrap_account_v1", {"p_user_id": user_id})
        require(bootstrap.get("profile_exists") is True, "Bootstrap profile missing")
        require(bootstrap.get("account_exists") is True, "Bootstrap account missing")
        require(bootstrap.get("can_trade") is True, "Disposable account is not tradable")
        account = bootstrap.get("account")
        require(isinstance(account, dict), "Bootstrap account payload missing")
        require(str(account.get("id")) == account_id, "Bootstrap account identity mismatch")
        require(int(account.get("account_version", 0)) == 1, "Unexpected initial account version")

        now = datetime.now(UTC).isoformat()
        market_request = str(uuid.uuid4())
        market_id = str(uuid.uuid4())
        market_margin = decimal_round(Decimal("0.01") * 100 * Decimal(2000) / 300)
        market_commission = Decimal("0.40")
        market_order = order_record(
            order_id=market_id, user_id=user_id, account_id=account_id,
            request_id=market_request, order_type="market", status="open",
            price=Decimal(2000), margin=market_margin,
            commission=market_commission, entry_price=Decimal(2000),
            filled_at=now, execution_request_id=market_request,
        )
        market_snapshot = account_snapshot(
            INITIAL_BALANCE - market_commission, market_margin, ZERO
        )
        market_payload = {
            "request_id": market_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 1,
            "event_type": "place_order", "order": market_order,
            "account_snapshot": market_snapshot, "local_version": 2,
        }
        register_order_intent(api, request_id=market_request, order=market_order)
        market_ack = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": market_payload}
        )
        assert_ack(
            market_ack, request_id=market_request, event_type="place_order",
            version=2, idempotent=False, order_id=market_id, order_status="open",
        )
        market_replay = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": market_payload}
        )
        assert_ack(
            market_replay, request_id=market_request, event_type="place_order",
            version=2, idempotent=True, order_id=market_id, order_status="open",
        )

        pending_request = str(uuid.uuid4())
        pending_id = str(uuid.uuid4())
        pending_margin = decimal_round(Decimal("0.01") * 100 * Decimal(1900) / 300)
        pending_order = order_record(
            order_id=pending_id, user_id=user_id, account_id=account_id,
            request_id=pending_request, order_type="limit", status="pending",
            price=Decimal(1900), margin=pending_margin,
            pending_price=Decimal(1900),
        )
        pending_snapshot = account_snapshot(
            INITIAL_BALANCE - market_commission, market_margin, pending_margin
        )
        pending_payload = {
            "request_id": pending_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 2,
            "event_type": "place_order", "order": pending_order,
            "account_snapshot": pending_snapshot, "local_version": 3,
        }
        register_order_intent(api, request_id=pending_request, order=pending_order)
        pending_ack = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": pending_payload}
        )
        assert_ack(
            pending_ack, request_id=pending_request, event_type="place_order",
            version=3, idempotent=False, order_id=pending_id, order_status="pending",
        )

        fill_request = str(uuid.uuid4())
        fill_time = datetime.now(UTC).isoformat()
        filled_order = dict(pending_order)
        filled_order.update({
            "status": "open",
            "entry_price": Decimal(1900),
            "margin": pending_margin,
            "commission": market_commission,
            "version": 2,
            "filled_at": fill_time,
            "execution_request_id": fill_request,
        })
        fill_snapshot = account_snapshot(
            INITIAL_BALANCE - market_commission * 2,
            market_margin + pending_margin,
            ZERO,
        )
        fill_payload = {
            "request_id": fill_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 3,
            "order": filled_order, "account_snapshot": fill_snapshot,
        }
        fill_ack = api.rpc(
            "sync_engine_pending_fill_v1", {"p_sync_payload": fill_payload}
        )
        assert_ack(
            fill_ack, request_id=fill_request, event_type="pending_fill",
            version=4, idempotent=False, order_id=pending_id, order_status="open",
        )
        fill_replay = api.rpc(
            "sync_engine_pending_fill_v1", {"p_sync_payload": fill_payload}
        )
        assert_ack(
            fill_replay, request_id=fill_request, event_type="pending_fill",
            version=4, idempotent=True, order_id=pending_id, order_status="open",
        )

        pending2_request = str(uuid.uuid4())
        pending2_id = str(uuid.uuid4())
        pending2_margin = Decimal("6.00000000")
        pending2_order = order_record(
            order_id=pending2_id, user_id=user_id, account_id=account_id,
            request_id=pending2_request, order_type="limit", status="pending",
            price=Decimal(1800), margin=pending2_margin,
            pending_price=Decimal(1800),
        )
        active_snapshot = account_snapshot(
            INITIAL_BALANCE - market_commission * 2,
            market_margin + pending_margin,
            pending2_margin,
        )
        pending2_payload = {
            "request_id": pending2_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 4,
            "event_type": "place_order", "order": pending2_order,
            "account_snapshot": active_snapshot, "local_version": 5,
        }
        register_order_intent(api, request_id=pending2_request, order=pending2_order)
        pending2_ack = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": pending2_payload}
        )
        assert_ack(
            pending2_ack, request_id=pending2_request, event_type="place_order",
            version=5, idempotent=False, order_id=pending2_id, order_status="pending",
        )

        # A pending order may change both its entry price and size. Margin
        # reservation must be recalculated and persisted with the new terms.
        modified_request = str(uuid.uuid4())
        modified_margin = decimal_round(Decimal("0.02") * 100 * Decimal(1700) / 300)
        modified_pending_order = dict(pending2_order)
        modified_pending_order.update({
            "size": Decimal("0.02"),
            "pending_price": Decimal(1700),
            "margin": modified_margin,
            "version": 2,
        })
        modified_snapshot = account_snapshot(
            INITIAL_BALANCE - market_commission * 2,
            market_margin + pending_margin,
            modified_margin,
        )
        modified_payload = {
            "request_id": modified_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 5,
            "event_type": "modify_order", "order": modified_pending_order,
            "account_snapshot": modified_snapshot, "local_version": 6,
        }
        modified_ack = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": modified_payload}
        )
        assert_ack(
            modified_ack, request_id=modified_request, event_type="modify_order",
            version=6, idempotent=False, order_id=pending2_id, order_status="pending",
        )
        modified_replay = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": modified_payload}
        )
        assert_ack(
            modified_replay, request_id=modified_request, event_type="modify_order",
            version=6, idempotent=True, order_id=pending2_id, order_status="pending",
        )

        # Open-order protection changes are synchronized without altering
        # execution or margin fields.
        protection_request = str(uuid.uuid4())
        protected_market_order = dict(market_order)
        protected_market_order.update({
            "take_profit": Decimal(2100),
            "stop_loss": Decimal(1900),
            "version": 2,
        })
        protection_payload = {
            "request_id": protection_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 6,
            "event_type": "modify_order", "order": protected_market_order,
            "account_snapshot": modified_snapshot, "local_version": 7,
        }
        protection_ack = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": protection_payload}
        )
        assert_ack(
            protection_ack, request_id=protection_request, event_type="modify_order",
            version=7, idempotent=False, order_id=market_id, order_status="open",
        )
        protection_replay = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": protection_payload}
        )
        assert_ack(
            protection_replay, request_id=protection_request, event_type="modify_order",
            version=7, idempotent=True, order_id=market_id, order_status="open",
        )

        # A late SL/TP update with a stale order version must lose the race.
        stale_protection_request = str(uuid.uuid4())
        stale_order = dict(protected_market_order)
        stale_order.update({"take_profit": Decimal(2200), "version": 2})
        stale_payload = {
            "request_id": stale_protection_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 7,
            "event_type": "modify_order", "order": stale_order,
            "account_snapshot": modified_snapshot, "local_version": 8,
        }
        try:
            api.rpc("sync_engine_order_result_v1", {"p_sync_payload": stale_payload})
            raise SmokeError("Stale protection update unexpectedly applied")
        except SmokeError as exc:
            require("Order version conflict" in str(exc), "Stale protection returned an unexpected error")

        # Manual close is distinct from account-wide liquidation and must release
        # only this order's used margin.
        manual_close_request = str(uuid.uuid4())
        manual_close_time = datetime.now(UTC).isoformat()
        manually_closed_market = dict(protected_market_order)
        manually_closed_market.update({
            "status": "closed",
            "exit_price": Decimal(2001),
            "pnl": Decimal("1.00000000"),
            "close_reason": "manual",
            "version": 3,
            "closed_at": manual_close_time,
        })
        manual_balance = INITIAL_BALANCE - market_commission * 2 + Decimal(1)
        used_after_manual_close = pending_margin
        manual_close_snapshot = account_snapshot(
            manual_balance, used_after_manual_close, modified_margin
        )
        manual_close_payload = {
            "request_id": manual_close_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 7,
            "event_type": "close_order", "order": manually_closed_market,
            "account_snapshot": manual_close_snapshot, "local_version": 8,
        }
        manual_close_ack = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": manual_close_payload}
        )
        assert_ack(
            manual_close_ack, request_id=manual_close_request, event_type="close_order",
            version=8, idempotent=False, order_id=market_id, order_status="closed",
        )
        manual_close_replay = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": manual_close_payload}
        )
        assert_ack(
            manual_close_replay, request_id=manual_close_request, event_type="close_order",
            version=8, idempotent=True, order_id=market_id, order_status="closed",
        )

        # Cancel the modified pending order and release its reservation.
        cancel_request = str(uuid.uuid4())
        cancelled_pending = dict(modified_pending_order)
        cancelled_pending.update({
            "status": "cancelled",
            "cancel_reason": "user",
            "version": 3,
        })
        cancel_snapshot = account_snapshot(
            manual_balance, used_after_manual_close, ZERO
        )
        cancel_payload = {
            "request_id": cancel_request, "user_id": user_id,
            "account_id": account_id, "expected_account_version": 8,
            "event_type": "cancel_order", "order": cancelled_pending,
            "account_snapshot": cancel_snapshot, "local_version": 9,
        }
        cancel_ack = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": cancel_payload}
        )
        assert_ack(
            cancel_ack, request_id=cancel_request, event_type="cancel_order",
            version=9, idempotent=False, order_id=pending2_id, order_status="cancelled",
        )
        cancel_replay = api.rpc(
            "sync_engine_order_result_v1", {"p_sync_payload": cancel_payload}
        )
        assert_ack(
            cancel_replay, request_id=cancel_request, event_type="cancel_order",
            version=9, idempotent=True, order_id=pending2_id, order_status="cancelled",
        )

        # The remaining open position is liquidated account-wide.
        liquidation_id = str(uuid.uuid4())
        liquidation_request = str(uuid.uuid4())
        liquidation_time = datetime.now(UTC).isoformat()
        exit_price = Decimal(1999)
        liquidated_filled_order = dict(filled_order)
        liquidated_filled_order.update({
            "status": "closed",
            "exit_price": exit_price,
            "pnl": Decimal("99.00000000"),
            "close_reason": "liquidation",
            "version": 3,
            "liquidation_id": liquidation_id,
            "closed_at": liquidation_time,
        })
        liquidation_orders = [liquidated_filled_order]
        final_balance = manual_balance + Decimal("99.00000000")
        liquidation_snapshot = {
            "balance": final_balance,
            "equity": final_balance,
            "floating_pnl": ZERO,
            "used_margin": ZERO,
            "free_margin": final_balance,
            "pending_margin": ZERO,
            "margin_level": None,
        }
        liquidation_payload = {
            "request_id": liquidation_request,
            "user_id": user_id,
            "account_id": account_id,
            "expected_account_version": 9,
            "liquidation_id": liquidation_id,
            "orders": liquidation_orders,
            "account_snapshot": liquidation_snapshot,
        }
        liquidation_ack = api.rpc(
            "sync_engine_liquidation_result_v1",
            {"p_sync_payload": liquidation_payload},
        )
        require(liquidation_ack.get("request_id") == liquidation_request, "Liquidation ACK request mismatch")
        require(liquidation_ack.get("account_id") == account_id, "Liquidation ACK account mismatch")
        require(liquidation_ack.get("liquidation_id") == liquidation_id, "Liquidation ACK id mismatch")
        require(liquidation_ack.get("event_type") == "liquidation", "Liquidation ACK event mismatch")
        require(liquidation_ack.get("account_status") == "liquidated", "Liquidation status mismatch")
        require(liquidation_ack.get("account_version") == 10, "Liquidation account version mismatch")
        require(liquidation_ack.get("idempotent") is False, "Unexpected first liquidation replay flag")
        liquidation_replay = api.rpc(
            "sync_engine_liquidation_result_v1",
            {"p_sync_payload": liquidation_payload},
        )
        require(liquidation_replay.get("idempotent") is True, "Liquidation replay was not idempotent")
        require(liquidation_replay.get("account_version") == 10, "Liquidation replay changed version")

        # Closed/cancelled orders remain queryable as durable order history.
        history_rows = api.request(
            "GET",
            f"/rest/v1/orders?account_id=eq.{quote(account_id)}"
            "&select=id,status,close_reason,cancel_reason,take_profit,stop_loss",
        )
        require(isinstance(history_rows, list) and len(history_rows) == 3, "Order history query did not return three terminal orders")
        history_by_id = {str(row["id"]): row for row in history_rows}
        require(
            history_by_id[market_id]["status"] == "closed"
            and history_by_id[market_id]["close_reason"] == "manual"
            and history_by_id[market_id]["take_profit"] == Decimal(2100)
            and history_by_id[market_id]["stop_loss"] == Decimal(1900),
            "Manual close/protection history was not preserved",
        )
        require(
            history_by_id[pending2_id]["status"] == "cancelled"
            and history_by_id[pending2_id]["cancel_reason"] == "user",
            "Pending cancellation history was not preserved",
        )
        require(
            history_by_id[pending_id]["status"] == "closed"
            and history_by_id[pending_id]["close_reason"] == "liquidation",
            "Liquidation order history was not preserved",
        )
        order_event_rows = api.request(
            "GET",
            f"/rest/v1/order_events?user_id=eq.{quote(user_id)}&select=event_type",
        )
        require(
            isinstance(order_event_rows, list) and len(order_event_rows) == 8,
            "Order event history is incomplete",
        )

        test_passed = True
        print("PASS: disposable Auth user and account created through real Supabase HTTP APIs.")
        print("PASS: engine_bootstrap_account_v1 returned a valid tradable account.")
        print("PASS: sync_engine_order_result_v1 accepted market and pending orders; exact replay was idempotent.")
        print("PASS: sync_engine_pending_fill_v1 accepted pending fill; exact replay was idempotent.")
        print("PASS: pending order size/price modification recalculated margin and exact replay was idempotent.")
        print("PASS: open-order protection modification and stale-version rejection.")
        print("PASS: manual close, pending cancellation, exact replay, and margin release.")
        print("PASS: order history query retained manual close, cancellation, and liquidation.")
        print("PASS: account-wide liquidation exact replay preserved account version 10.")
    except (SmokeError, KeyError, TypeError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
    finally:
        if user_id is not None:
            cleanup_errors: list[str] = []
            # The current schema intentionally has no public-table foreign keys;
            # delete each disposable user's rows explicitly before deleting Auth.
            for table, filter_name in (
                ("order_events", "user_id"),
                ("liquidation_events", "user_id"),
                ("balance_history", "user_id"),
                ("orders", "user_id"),
                ("trading_accounts", "user_id"),
                ("profiles", "id"),
            ):
                try:
                    api.request(
                        "DELETE",
                        f"/rest/v1/{table}?{filter_name}=eq.{quote(user_id)}",
                        prefer="return=minimal",
                    )
                    remaining = api.request(
                        "GET",
                        f"/rest/v1/{table}?{filter_name}=eq.{quote(user_id)}&select=*",
                    )
                    require(
                        isinstance(remaining, list) and not remaining,
                        f"Cleanup left rows in {table}",
                    )
                except (SmokeError, TypeError, ValueError) as exc:
                    cleanup_errors.append(f"{table}: {exc}")
            try:
                api.request("DELETE", f"/auth/v1/admin/users/{quote(user_id)}")
            except SmokeError as exc:
                cleanup_errors.append(f"Auth user: {exc}")
            if cleanup_errors:
                print(
                    "CRITICAL: disposable fixture cleanup failed: " + "; ".join(cleanup_errors),
                    file=sys.stderr,
                )
            else:
                cleanup_passed = True
                print("PASS: temporary Auth user and all associated test rows were deleted and verified.")

    if not cleanup_passed:
        print("CRITICAL: cleanup was not confirmed; inspect Supabase Auth and test rows.", file=sys.stderr)
        return 1
    return 0 if test_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

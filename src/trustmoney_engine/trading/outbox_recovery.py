from __future__ import annotations
# ruff: noqa: I001

import copy
import decimal
import typing


_ACCOUNT_FIELDS = (
    "balance", "equity", "floating_pnl", "used_margin",
    "free_margin", "pending_margin",
)
_ORDER_FIELDS = (
    "id", "account_id", "user_id", "symbol", "side", "order_type",
    "size", "status", "pending_price", "entry_price", "exit_price",
    "take_profit", "stop_loss", "leverage", "margin", "commission",
    "pnl", "version", "liquidation_id", "close_reason", "cancel_reason",
    "reject_reason", "closed_at", "filled_at", "execution_request_id",
    "client_request_id",
)


def _decimal(value: typing.Any, field: str) -> decimal.Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"outbox_recovery_invalid_{field}")
    try:
        result = decimal.Decimal(str(value))
    except (decimal.InvalidOperation, ValueError) as exc:
        raise ValueError(f"outbox_recovery_invalid_{field}") from exc
    if not result.is_finite():
        raise ValueError(f"outbox_recovery_invalid_{field}")
    return result


def _order_map(items: list[dict[str, typing.Any]], source: str) -> dict[str, dict[str, typing.Any]]:
    result: dict[str, dict[str, typing.Any]] = {}
    for item in items:
        if not isinstance(item, dict) or not item.get("id"):
            raise ValueError(f"outbox_recovery_{source}_order_invalid")
        order_id = str(item["id"])
        if order_id in result:
            raise ValueError("outbox_recovery_duplicate_order")
        result[order_id] = dict(item)
    return result


def _same_order(left: dict[str, typing.Any], right: dict[str, typing.Any]) -> bool:
    for field in _ORDER_FIELDS:
        if field not in left and field not in right:
            continue
        a, b = left.get(field), right.get(field)
        if field in {
            "size", "pending_price", "entry_price", "exit_price",
            "take_profit", "stop_loss", "margin", "commission", "pnl",
        }:
            if a is None or b is None:
                if a is not b:
                    return False
            elif _decimal(a, field) != _decimal(b, field):
                return False
        elif field == "version":
            if a is None or b is None or int(a) != int(b):
                return False
        elif (str(a) if a is not None else None) != (str(b) if b is not None else None):
            return False
    return True


def rebase_account_outbox(
    *,
    local_snapshot: dict[str, typing.Any],
    remote_account: dict[str, typing.Any],
    remote_orders: list[dict[str, typing.Any]],
    local_orders: list[dict[str, typing.Any]],
    events: list[dict[str, typing.Any]],
) -> tuple[dict[str, typing.Any], list[dict[str, typing.Any]]]:
    """Rebase an ordered, uncommitted local order ledger over a direct Supabase balance mutation.

    Only account-version conflicts are eligible. Every order transition is replayed
    against the remote active-order snapshot before any payload is rewritten.
    """
    if not events:
        raise ValueError("outbox_recovery_events_missing")
    account_id = str(local_snapshot.get("id") or local_snapshot.get("account_id") or "")
    if not account_id or str(remote_account.get("id")) != account_id:
        raise ValueError("outbox_recovery_account_identity_mismatch")
    local_version = int(local_snapshot.get("account_version", 0))
    remote_version = int(remote_account.get("account_version", 0))
    if local_version < 1 or remote_version <= local_version:
        raise ValueError("outbox_recovery_remote_version_not_ahead")
    if remote_account.get("is_active") is not True:
        raise ValueError("outbox_recovery_account_inactive")
    if remote_account.get("liquidation_status") != "active":
        raise ValueError("outbox_recovery_account_not_tradable")
    if int(remote_account.get("leverage", 0)) != int(local_snapshot.get("leverage", 0)):
        raise ValueError("outbox_recovery_leverage_mismatch")

    state = _order_map(remote_orders, "remote")
    expected_local = _order_map(local_orders, "local")
    user_id = str(events[0].get("payload", {}).get("user_id") or "")
    if not user_id:
        raise ValueError("outbox_recovery_user_identity_missing")
    for item in [*remote_orders, *local_orders]:
        if str(item.get("account_id")) != account_id or str(item.get("user_id")) != user_id:
            raise ValueError("outbox_recovery_order_identity_mismatch")
    balance_delta = decimal.Decimal(0)
    used_delta = decimal.Decimal(0)
    pending_delta = decimal.Decimal(0)
    event_deltas: list[tuple[decimal.Decimal, decimal.Decimal, decimal.Decimal]] = []
    previous_expected_version = local_version

    for event in events:
        payload = event.get("payload")
        if not isinstance(payload, dict):
            raise TypeError("outbox_recovery_payload_invalid")
        if str(payload.get("user_id")) != user_id or str(payload.get("account_id")) != account_id:
            raise ValueError("outbox_recovery_payload_identity_mismatch")
        expected = payload.get("expected_account_version")
        if isinstance(expected, bool) or not isinstance(expected, int):
            raise TypeError("outbox_recovery_expected_version_invalid")
        if expected != previous_expected_version:
            raise ValueError("outbox_recovery_version_sequence_invalid")
        previous_expected_version += 1
        rpc_type = (
            "liquidation"
            if event.get("event_type") == "sync_liquidation"
            else payload.get("event_type")
        )
        account_snapshot = payload.get("account_snapshot")
        if not isinstance(account_snapshot, dict) or any(
            key not in account_snapshot for key in _ACCOUNT_FIELDS
        ):
            raise ValueError("outbox_recovery_snapshot_invalid")

        order = payload.get("order")
        event_balance = decimal.Decimal(0)
        event_used = decimal.Decimal(0)
        event_pending = decimal.Decimal(0)

        if rpc_type == "place_order":
            if not isinstance(order, dict) or not order.get("id"):
                raise ValueError("outbox_recovery_place_order_invalid")
            if str(order.get("user_id")) != user_id or str(order.get("account_id")) != account_id:
                raise ValueError("outbox_recovery_order_identity_mismatch")
            order_id = str(order["id"])
            if order_id in state or str(order.get("account_id")) != account_id:
                raise ValueError("outbox_recovery_place_order_conflict")
            if order.get("status") not in {"open", "pending"}:
                raise ValueError("outbox_recovery_place_order_status_invalid")
            margin = _decimal(order.get("margin"), "order_margin")
            if order["status"] == "open":
                event_used += margin
                event_balance -= _decimal(order.get("commission"), "commission")
            else:
                event_pending += margin
            state[order_id] = dict(order)

        elif rpc_type == "pending_fill":
            if not isinstance(order, dict):
                raise ValueError("outbox_recovery_pending_fill_order_invalid")
            if str(order.get("user_id")) != user_id or str(order.get("account_id")) != account_id:
                raise ValueError("outbox_recovery_order_identity_mismatch")
            order_id = str(order.get("id") or "")
            old = state.get(order_id)
            if old is None or old.get("status") != "pending":
                raise ValueError("outbox_recovery_pending_fill_source_mismatch")
            if int(order.get("version", 0)) != int(old.get("version", 0)) + 1:
                raise ValueError("outbox_recovery_order_version_sequence_invalid")
            event_used += _decimal(order.get("margin"), "order_margin")
            event_pending -= _decimal(old.get("margin"), "previous_order_margin")
            event_balance -= _decimal(order.get("commission"), "commission")
            state[order_id] = dict(order)

        elif rpc_type in {"close_order", "cancel_order", "modify_order", "reject_pending_order"}:
            if not isinstance(order, dict):
                raise ValueError("outbox_recovery_order_payload_invalid")
            if str(order.get("user_id")) != user_id or str(order.get("account_id")) != account_id:
                raise ValueError("outbox_recovery_order_identity_mismatch")
            order_id = str(order.get("id") or "")
            old = state.get(order_id)
            if old is None:
                raise ValueError("outbox_recovery_order_missing")
            if int(order.get("version", 0)) != int(old.get("version", 0)) + 1:
                raise ValueError("outbox_recovery_order_version_sequence_invalid")
            old_status = old.get("status")
            new_status = order.get("status")
            old_margin = _decimal(old.get("margin"), "previous_order_margin")
            new_margin = _decimal(order.get("margin"), "order_margin")
            if rpc_type == "close_order":
                if old_status != "open" or new_status != "closed":
                    raise ValueError("outbox_recovery_close_transition_invalid")
                event_balance += _decimal(order.get("pnl"), "realized_pnl")
                event_used -= old_margin
            elif rpc_type in {"cancel_order", "reject_pending_order"}:
                expected_status = "cancelled" if rpc_type == "cancel_order" else "rejected"
                if old_status != "pending" or new_status != expected_status:
                    raise ValueError("outbox_recovery_pending_terminal_transition_invalid")
                event_pending -= old_margin
            else:
                if old_status not in {"open", "pending"} or new_status != old_status:
                    raise ValueError("outbox_recovery_modify_transition_invalid")
                if old_status == "open":
                    event_used += new_margin - old_margin
                else:
                    event_pending += new_margin - old_margin
            if new_status in {"closed", "cancelled", "rejected"}:
                state.pop(order_id)
            else:
                state[order_id] = dict(order)

        elif rpc_type == "liquidation":
            items = payload.get("orders")
            if not isinstance(items, list):
                raise ValueError("outbox_recovery_liquidation_orders_invalid")
            supplied = _order_map(items, "liquidation")
            for item in supplied.values():
                if str(item.get("user_id")) != user_id or str(item.get("account_id")) != account_id:
                    raise ValueError("outbox_recovery_order_identity_mismatch")
            if set(supplied) != set(state):
                raise ValueError("outbox_recovery_liquidation_order_set_mismatch")
            for order_id, terminal in supplied.items():
                old = state[order_id]
                if int(terminal.get("version", 0)) != int(old.get("version", 0)) + 1:
                    raise ValueError("outbox_recovery_order_version_sequence_invalid")
                if old.get("status") == "open" and terminal.get("status") == "closed":
                    event_balance += _decimal(terminal.get("pnl"), "realized_pnl")
                    event_used -= _decimal(old.get("margin"), "previous_order_margin")
                elif old.get("status") == "pending" and terminal.get("status") == "cancelled":
                    event_pending -= _decimal(old.get("margin"), "previous_order_margin")
                else:
                    raise ValueError("outbox_recovery_liquidation_transition_invalid")
            state.clear()
        else:
            raise ValueError("outbox_recovery_unsupported_event_type")

        balance_delta += event_balance
        used_delta += event_used
        pending_delta += event_pending
        event_deltas.append((event_balance, event_used, event_pending))

    if set(state) != set(expected_local):
        raise ValueError("outbox_recovery_final_order_set_mismatch")
    for order_id, expected in expected_local.items():
        if not _same_order(state[order_id], expected):
            raise ValueError("outbox_recovery_final_order_state_mismatch")

    local_balance = _decimal(local_snapshot.get("balance"), "local_balance")
    remote_balance = _decimal(remote_account.get("balance"), "remote_balance")
    baseline_balance = local_balance - balance_delta
    external_delta = remote_balance - baseline_balance
    has_liquidation = any(
        event.get("event_type") == "sync_liquidation" for event in events
    )
    if has_liquidation and external_delta != 0:
        raise ValueError("outbox_recovery_liquidation_balance_changed")

    baseline_used = _decimal(local_snapshot.get("used_margin"), "local_used_margin") - used_delta
    baseline_pending = (
        _decimal(local_snapshot.get("pending_margin"), "local_pending_margin") - pending_delta
    )
    if _decimal(remote_account.get("used_margin"), "remote_used_margin") != baseline_used:
        raise ValueError("outbox_recovery_remote_used_margin_mismatch")
    if _decimal(remote_account.get("pending_margin"), "remote_pending_margin") != baseline_pending:
        raise ValueError("outbox_recovery_remote_pending_margin_mismatch")

    cumulative_balance = decimal.Decimal(0)
    cumulative_used = decimal.Decimal(0)
    cumulative_pending = decimal.Decimal(0)
    for event, deltas in zip(events, event_deltas, strict=True):
        cumulative_balance += deltas[0]
        cumulative_used += deltas[1]
        cumulative_pending += deltas[2]
        snapshot = event["payload"]["account_snapshot"]
        expected_balance = baseline_balance + cumulative_balance
        expected_used = baseline_used + cumulative_used
        expected_pending = baseline_pending + cumulative_pending
        if _decimal(snapshot["balance"], "event_balance") != expected_balance:
            raise ValueError("outbox_recovery_event_balance_mismatch")
        if _decimal(snapshot["used_margin"], "event_used_margin") != expected_used:
            raise ValueError("outbox_recovery_event_used_margin_mismatch")
        if _decimal(snapshot["pending_margin"], "event_pending_margin") != expected_pending:
            raise ValueError("outbox_recovery_event_pending_margin_mismatch")
        floating = _decimal(snapshot["floating_pnl"], "event_floating_pnl")
        equity = expected_balance + floating
        free_margin = equity - expected_used - expected_pending
        if _decimal(snapshot["equity"], "event_equity") != equity:
            raise ValueError("outbox_recovery_event_equity_mismatch")
        if _decimal(snapshot["free_margin"], "event_free_margin") != free_margin:
            raise ValueError("outbox_recovery_event_free_margin_mismatch")
        expected_level = (
            None
            if expected_used == 0
            else (equity / expected_used * decimal.Decimal(100)).quantize(
                decimal.Decimal("0.00000001"), rounding=decimal.ROUND_HALF_UP
            )
        )
        actual_level = snapshot.get("margin_level")
        if expected_level is None:
            if actual_level is not None:
                raise ValueError("outbox_recovery_event_margin_level_mismatch")
        elif actual_level is None or _decimal(actual_level, "event_margin_level") != expected_level:
            raise ValueError("outbox_recovery_event_margin_level_mismatch")

    rebased_events: list[dict[str, typing.Any]] = []
    for index, event in enumerate(events):
        updated = copy.deepcopy(event)
        payload = updated["payload"]
        payload["expected_account_version"] = remote_version + index
        snapshot = payload["account_snapshot"]
        snapshot["balance"] = _decimal(snapshot["balance"], "event_balance") + external_delta
        if (
            snapshot["balance"] < 0
            and event.get("event_type") != "sync_liquidation"
        ):
            raise ValueError("outbox_recovery_negative_balance_requires_liquidation")
        snapshot["equity"] = _decimal(snapshot["equity"], "event_equity") + external_delta
        snapshot["free_margin"] = (
            _decimal(snapshot["free_margin"], "event_free_margin") + external_delta
        )
        used = _decimal(snapshot["used_margin"], "event_used_margin")
        floating = _decimal(snapshot["floating_pnl"], "event_floating_pnl")
        snapshot["margin_level"] = (
            None
            if used == 0
            else (
                _decimal(snapshot["equity"], "event_equity")
                / used * decimal.Decimal(100)
            ).quantize(
                decimal.Decimal("0.00000001"), rounding=decimal.ROUND_HALF_UP
            )
        )
        rebased_events.append(updated)

    merged = dict(local_snapshot)
    merged["balance"] = remote_balance + balance_delta
    floating = _decimal(local_snapshot.get("floating_pnl"), "floating_pnl")
    merged["equity"] = merged["balance"] + floating
    merged["used_margin"] = baseline_used + used_delta
    merged["pending_margin"] = baseline_pending + pending_delta
    merged["free_margin"] = merged["equity"] - merged["used_margin"] - merged["pending_margin"]
    merged["margin_level"] = (
        None if merged["used_margin"] == 0
        else (merged["equity"] / merged["used_margin"] * decimal.Decimal(100)).quantize(
            decimal.Decimal("0.00000001"), rounding=decimal.ROUND_HALF_UP
        )
    )
    merged["account_version"] = remote_version
    for key in ("is_active", "leverage", "profile_active", "profile_role", "can_trade"):
        if key in remote_account:
            merged[key] = remote_account[key]
    if (
        not has_liquidation
        and "liquidation_status" in remote_account
    ):
        merged["liquidation_status"] = remote_account["liquidation_status"]

    if _decimal(merged["balance"], "merged_balance") != local_balance + external_delta:
        raise ValueError("outbox_recovery_balance_reconciliation_failed")
    return merged, rebased_events

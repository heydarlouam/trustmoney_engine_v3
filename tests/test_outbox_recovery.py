from __future__ import annotations

from copy import deepcopy
from decimal import Decimal

import pytest

from trustmoney_engine.trading.outbox_recovery import rebase_account_outbox


def _order() -> dict[str, object]:
    return {
        "id": "o1", "account_id": "a1", "user_id": "u1",
        "symbol": "XAUUSD", "side": "buy", "order_type": "market",
        "size": Decimal("0.10"), "status": "open", "leverage": 300,
        "margin": Decimal("66.66666667"), "commission": Decimal("4.00000000"),
        "pnl": Decimal(0), "entry_price": Decimal("2000.50"), "version": 1,
        "pending_price": None, "stop_loss": None, "take_profit": None,
        "liquidation_id": None, "execution_request_id": "r-order",
    }


def _snapshot() -> dict[str, object]:
    return {
        "id": "a1", "account_version": 7, "leverage": 300,
        "balance": Decimal("996.00000000"),
        "equity": Decimal("1008.50000000"),
        "floating_pnl": Decimal("12.50000000"),
        "used_margin": Decimal("66.66666667"),
        "free_margin": Decimal("941.83333333"),
        "pending_margin": Decimal(0),
        "margin_level": Decimal("1512.74999992"),
        "is_active": True, "liquidation_status": "active",
    }


def _event() -> dict[str, object]:
    order = _order()
    return {
        "request_id": "r-order",
        "event_type": "sync_order",
        "status": "processing",
        "payload": {
            "request_id": "r-order", "event_type": "place_order",
            "user_id": "u1", "account_id": "a1",
            "expected_account_version": 7,
            "order": order,
            "account_snapshot": {
                "balance": Decimal("996.00000000"),
                "equity": Decimal("1008.50000000"),
                "floating_pnl": Decimal("12.50000000"),
                "used_margin": Decimal("66.66666667"),
                "free_margin": Decimal("941.83333333"),
                "pending_margin": Decimal(0),
                "margin_level": Decimal("1512.74999992"),
            },
        },
    }


def _remote_account() -> dict[str, object]:
    return {
        "id": "a1", "account_version": 8, "leverage": 300,
        "balance": Decimal("1100.00000000"),
        "equity": Decimal("1100.00000000"),
        "floating_pnl": Decimal(0),
        "used_margin": Decimal(0), "free_margin": Decimal(1100),
        "pending_margin": Decimal(0), "margin_level": None,
        "is_active": True, "liquidation_status": "active",
    }


def test_rebase_preserves_order_and_applies_external_balance_delta_once() -> None:
    event = _event()
    merged, rebased = rebase_account_outbox(
        local_snapshot=_snapshot(),
        remote_account=_remote_account(),
        remote_orders=[],
        local_orders=[_order()],
        events=[event],
    )

    assert merged["account_version"] == 8
    assert merged["balance"] == Decimal("1096.00000000")
    assert merged["equity"] == Decimal("1108.50000000")
    assert merged["used_margin"] == Decimal("66.66666667")
    assert merged["free_margin"] == Decimal("1041.83333333")
    assert rebased[0]["payload"]["expected_account_version"] == 8
    assert rebased[0]["payload"]["account_snapshot"]["balance"] == Decimal("1096.00000000")
    assert rebased[0]["payload"]["order"] == event["payload"]["order"]


def test_rebase_fails_closed_when_remote_margin_does_not_match_baseline() -> None:
    remote = _remote_account()
    remote["used_margin"] = Decimal(1)

    with pytest.raises(ValueError, match="remote_used_margin_mismatch"):
        rebase_account_outbox(
            local_snapshot=_snapshot(),
            remote_account=remote,
            remote_orders=[],
            local_orders=[_order()],
            events=[_event()],
        )


def test_rebase_fails_closed_when_remote_order_replay_does_not_match_local_state() -> None:
    changed = deepcopy(_order())
    changed["version"] = 2

    with pytest.raises(ValueError, match="final_order_state_mismatch"):
        rebase_account_outbox(
            local_snapshot=_snapshot(),
            remote_account=_remote_account(),
            remote_orders=[],
            local_orders=[changed],
            events=[_event()],
        )


@pytest.mark.parametrize(
    ("field", "changed_value"),
    [
        ("pnl", Decimal("0.01")),
        ("exit_price", Decimal("2001.00")),
        ("close_reason", "manual"),
        ("cancel_reason", "user"),
        ("reject_reason", "insufficient_margin"),
        ("closed_at", "2026-12-07T10:00:00+00:00"),
        ("filled_at", "2026-12-07T10:00:00+00:00"),
    ],
)
def test_rebase_fails_closed_when_any_persisted_order_result_field_differs(
    field: str, changed_value: object,
) -> None:
    changed = deepcopy(_order())
    changed[field] = changed_value

    with pytest.raises(ValueError, match="final_order_state_mismatch"):
        rebase_account_outbox(
            local_snapshot=_snapshot(),
            remote_account=_remote_account(),
            remote_orders=[],
            local_orders=[changed],
            events=[_event()],
        )


def test_rebase_requires_contiguous_expected_account_versions() -> None:
    first = _event()
    second = deepcopy(first)
    second["request_id"] = "r-second"
    second["payload"]["request_id"] = "r-second"
    second["payload"]["expected_account_version"] = 9

    with pytest.raises(ValueError, match="version_sequence_invalid"):
        rebase_account_outbox(
            local_snapshot=_snapshot(),
            remote_account=_remote_account(),
            remote_orders=[],
            local_orders=[_order()],
            events=[first, second],
        )


def test_rebase_supports_pending_fill_with_reserved_margin() -> None:
    pending = _order()
    pending.update({
        "id": "o-pending", "status": "pending", "version": 1,
        "margin": Decimal(60), "commission": Decimal(0),
        "entry_price": None, "pending_price": Decimal(2000),
        "execution_request_id": None, "client_request_id": "r-pending",
    })
    filled = deepcopy(pending)
    filled.update({
        "status": "open", "version": 2, "margin": Decimal(70),
        "commission": Decimal(4), "entry_price": Decimal(2001),
        "execution_request_id": "r-fill",
    })
    snapshot = {
        "id": "a1", "account_version": 7, "leverage": 300,
        "balance": Decimal(996), "equity": Decimal("1008.5"),
        "floating_pnl": Decimal("12.5"), "used_margin": Decimal(70),
        "free_margin": Decimal("938.5"), "pending_margin": Decimal(0),
        "margin_level": Decimal("1440.71428571"),
        "is_active": True, "liquidation_status": "active",
    }
    event = {
        "request_id": "r-fill", "event_type": "sync_pending_fill",
        "status": "processing",
        "payload": {
            "request_id": "r-fill", "event_type": "pending_fill",
            "user_id": "u1", "account_id": "a1",
            "expected_account_version": 7, "order": filled,
            "account_snapshot": {
                key: snapshot[key] for key in (
                    "balance", "equity", "floating_pnl", "used_margin",
                    "free_margin", "pending_margin", "margin_level",
                )
            },
        },
    }
    remote = _remote_account()
    remote.update({
        "pending_margin": Decimal(60), "free_margin": Decimal(1040),
    })

    merged, rebased = rebase_account_outbox(
        local_snapshot=snapshot,
        remote_account=remote,
        remote_orders=[pending],
        local_orders=[filled],
        events=[event],
    )

    assert merged["balance"] == Decimal(1096)
    assert merged["used_margin"] == Decimal(70)
    assert merged["pending_margin"] == Decimal(0)
    assert rebased[0]["payload"]["account_snapshot"]["margin_level"] == Decimal(
        "1583.57142857"
    )


def test_rebase_supports_close_order_and_preserves_terminal_balance_delta() -> None:
    opened = _order()
    closed = deepcopy(opened)
    closed.update({
        "status": "closed", "version": 2, "pnl": Decimal(5),
        "exit_price": Decimal(2001), "close_reason": "manual",
        "closed_at": "2026-12-07T10:00:00+00:00",
    })
    snapshot = {
        "id": "a1", "account_version": 7, "leverage": 300,
        "balance": Decimal(1005), "equity": Decimal(1005),
        "floating_pnl": Decimal(0), "used_margin": Decimal(0),
        "free_margin": Decimal(1005), "pending_margin": Decimal(0),
        "margin_level": None, "is_active": True,
        "liquidation_status": "active",
    }
    event = {
        "request_id": "r-close", "event_type": "sync_order",
        "status": "processing",
        "payload": {
            "request_id": "r-close", "event_type": "close_order",
            "user_id": "u1", "account_id": "a1",
            "expected_account_version": 7, "order": closed,
            "account_snapshot": {
                key: snapshot[key] for key in (
                    "balance", "equity", "floating_pnl", "used_margin",
                    "free_margin", "pending_margin", "margin_level",
                )
            },
        },
    }
    remote = _remote_account()
    remote.update({
        "used_margin": Decimal("66.66666667"),
        "free_margin": Decimal("1033.33333333"),
    })

    merged, rebased = rebase_account_outbox(
        local_snapshot=snapshot,
        remote_account=remote,
        remote_orders=[opened],
        local_orders=[],
        events=[event],
    )

    assert merged["balance"] == Decimal(1105)
    assert merged["used_margin"] == Decimal(0)
    assert rebased[0]["payload"]["account_snapshot"]["balance"] == Decimal(1105)


def test_rebase_preserves_liquidated_state_until_liquidation_receipt_is_synced() -> None:
    opened = _order()
    pending = _order()
    pending.update({
        "id": "o-pending", "status": "pending", "version": 1,
        "margin": Decimal(60), "commission": Decimal(0),
        "entry_price": None, "pending_price": Decimal(2000),
        "execution_request_id": None, "client_request_id": "r-pending",
    })
    closed = deepcopy(opened)
    closed.update({
        "status": "closed", "version": 2, "pnl": Decimal(5),
        "exit_price": Decimal(2001), "close_reason": "liquidation",
        "closed_at": "2026-12-07T10:00:00+00:00", "liquidation_id": "liq-1",
    })
    cancelled = deepcopy(pending)
    cancelled.update({
        "status": "cancelled", "version": 2, "cancel_reason": "liquidation",
        "liquidation_id": "liq-1",
    })
    snapshot = {
        "id": "a1", "account_version": 7, "leverage": 300,
        "balance": Decimal(1005), "equity": Decimal(1005),
        "floating_pnl": Decimal(0), "used_margin": Decimal(0),
        "free_margin": Decimal(1005), "pending_margin": Decimal(0),
        "margin_level": None, "is_active": True,
        "liquidation_status": "liquidated",
    }
    event = {
        "request_id": "r-liquidation", "event_type": "sync_liquidation",
        "status": "processing",
        "payload": {
            "request_id": "r-liquidation",
            "user_id": "u1", "account_id": "a1", "liquidation_id": "liq-1",
            "expected_account_version": 7, "orders": [closed, cancelled],
            "account_snapshot": {
                key: snapshot[key] for key in (
                    "balance", "equity", "floating_pnl", "used_margin",
                    "free_margin", "pending_margin", "margin_level",
                )
            },
        },
    }
    remote = _remote_account()
    remote["balance"] = Decimal(1000)
    remote.update({
        "used_margin": Decimal("66.66666667"),
        "pending_margin": Decimal(60),
        "free_margin": Decimal("973.33333333"),
    })

    merged, rebased = rebase_account_outbox(
        local_snapshot=snapshot,
        remote_account=remote,
        remote_orders=[opened, pending],
        local_orders=[],
        events=[event],
    )

    assert merged["balance"] == Decimal(1005)
    assert merged["liquidation_status"] == "liquidated"
    assert merged["used_margin"] == Decimal(0)
    assert merged["pending_margin"] == Decimal(0)
    assert rebased[0]["payload"]["account_snapshot"]["balance"] == Decimal(1005)


def test_rebase_fails_closed_if_external_balance_change_races_liquidation() -> None:
    event = {
        "request_id": "r-liquidation", "event_type": "sync_liquidation",
        "status": "processing",
        "payload": {
            "request_id": "r-liquidation",
            "user_id": "u1", "account_id": "a1", "liquidation_id": "liq-1",
            "expected_account_version": 7, "orders": [],
            "account_snapshot": {
                "balance": Decimal(-10), "equity": Decimal(-10),
                "floating_pnl": Decimal(0), "used_margin": Decimal(0),
                "free_margin": Decimal(-10), "pending_margin": Decimal(0),
                "margin_level": None,
            },
        },
    }
    local = {
        "id": "a1", "account_version": 7, "leverage": 300,
        "balance": Decimal(-10), "equity": Decimal(-10),
        "floating_pnl": Decimal(0), "used_margin": Decimal(0),
        "free_margin": Decimal(-10), "pending_margin": Decimal(0),
        "margin_level": None, "is_active": True,
        "liquidation_status": "liquidated",
    }
    remote = _remote_account()
    remote["balance"] = Decimal(1101)

    with pytest.raises(ValueError, match="liquidation_balance_changed"):
        rebase_account_outbox(
            local_snapshot=local,
            remote_account=remote,
            remote_orders=[],
            local_orders=[],
            events=[event],
        )

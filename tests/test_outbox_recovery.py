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
        "pnl": Decimal("0"), "entry_price": Decimal("2000.50"), "version": 1,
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
        "pending_margin": Decimal("0"),
        "margin_level": Decimal("1512.75000000"),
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
                "pending_margin": Decimal("0"),
                "margin_level": Decimal("1512.75000000"),
            },
        },
    }


def _remote_account() -> dict[str, object]:
    return {
        "id": "a1", "account_version": 8, "leverage": 300,
        "balance": Decimal("1100.00000000"),
        "equity": Decimal("1100.00000000"),
        "floating_pnl": Decimal("0"),
        "used_margin": Decimal("0"), "free_margin": Decimal("1100"),
        "pending_margin": Decimal("0"), "margin_level": None,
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
    remote["used_margin"] = Decimal("1")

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

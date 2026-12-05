from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from trustmoney_engine.domain import Instrument, MarketQuote, Order, Side
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.processor import OrderProcessor


def _processor() -> OrderProcessor:
    instrument = Instrument(
        "XAUUSD", Decimal("100"), Decimal("0.01"), Decimal("1.00"),
        Decimal("0.01"), 2,
    )
    return OrderProcessor({"XAUUSD": instrument}, quote_staleness_seconds=5)


@pytest.mark.parametrize(
    ("side", "balance", "bid", "ask", "expected_exit"),
    [
        ("buy", "100", "1990", "1990.5", "1990"),
        ("sell", "105", "2010", "2010.5", "2010.5"),
    ],
)
def test_exact_zero_equity_liquidates_with_correct_close_side(
    side: Side,
    balance: str,
    bid: str,
    ask: str,
    expected_exit: str,
) -> None:
    now = datetime.now(UTC)
    order = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side=side, order_type="market", size=Decimal("0.10"), status="open",
        leverage=300, margin=Decimal("66.66666667"), commission=Decimal("4"),
        entry_price=Decimal("2000"), version=1,
    )
    quote = MarketQuote(
        "XAUUSD", Decimal(bid), Decimal(ask), now, now,
        mid=(Decimal(bid) + Decimal(ask)) / Decimal(2),
    )
    snapshot = {
        "id": "a1", "balance": balance, "equity": balance,
        "floating_pnl": "0", "used_margin": "66.66666667",
        "free_margin": "33.33333333", "pending_margin": "0",
        "margin_level": "150", "leverage": 300,
        "liquidation_status": "active",
    }

    result = _processor().liquidate_account(
        snapshot=snapshot, orders=[order], quotes={"XAUUSD": quote},
        liquidation_id="liq-1", now=now,
    )

    assert result is not None
    assert result.orders[0].status == "closed"
    assert result.orders[0].exit_price == Decimal(expected_exit)
    assert result.orders[0].close_reason == "liquidation"
    assert result.account_snapshot["balance"] == "0.00000000"
    assert result.account_snapshot["equity"] == "0.00000000"
    assert result.account_snapshot["liquidation_status"] == "liquidated"


def test_liquidation_commit_rolls_back_all_order_changes_on_late_invalid_order(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    account = {
        "id": "a1", "balance": "100", "equity": "100",
        "floating_pnl": "0", "used_margin": "66.66666667",
        "free_margin": "33.33333333", "pending_margin": "6.66666667",
        "margin_level": "150", "liquidation_status": "active",
    }
    store.save_account("u1", "a1", account, 1, now)
    open_order = {
        "id": "o1", "user_id": "u1", "account_id": "a1",
        "status": "open", "version": 1, "liquidation_id": None,
    }
    pending_order = {
        "id": "p1", "user_id": "u1", "account_id": "a1",
        "status": "pending", "version": 1, "liquidation_id": None,
    }
    store.save_order("o1", "u1", "a1", "open", 1, open_order, now)
    store.save_order("p1", "u1", "a1", "pending", 1, pending_order, now)
    valid_closed = {
        **open_order, "status": "closed", "version": 2,
        "liquidation_id": "liq-1", "close_reason": "liquidation",
    }
    invalid_closed_pending = {
        **pending_order, "status": "closed", "version": 2,
        "liquidation_id": "liq-1", "close_reason": "liquidation",
    }
    changed = [valid_closed, invalid_closed_pending]
    final_snapshot = {
        "id": "a1", "balance": "-10", "equity": "-10",
        "floating_pnl": "0", "used_margin": "0", "free_margin": "-10",
        "pending_margin": "0", "margin_level": None,
        "liquidation_status": "liquidated",
    }
    payload = {
        "request_id": "r-liq", "liquidation_id": "liq-1", "orders": changed,
    }

    with pytest.raises(ValueError, match="liquidation_order_terminal_state_invalid"):
        store.commit_liquidation(
            user_id="u1", account_id="a1", account_snapshot=final_snapshot,
            expected_account_version=1, expected_local_version=1,
            new_local_version=2, changed_orders=changed,
            request_id="r-liq", liquidation_id="liq-1",
            sync_payload=payload, now=now,
        )

    assert store.load_account("u1") == account
    assert [item["status"] for item in store.list_active_orders("u1")] == ["open", "pending"]
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal as D

from trustmoney_engine.domain import Instrument, MarketQuote, Order
from trustmoney_engine.trading.processor import OrderProcessor


def _processor() -> OrderProcessor:
    instrument = Instrument(
        "XAUUSD", D(100), D("0.01"), D("1.00"), D("0.01"), 2,
    )
    return OrderProcessor({"XAUUSD": instrument}, quote_staleness_seconds=5)


def _snapshot(
    *,
    used_margin: str = "0",
    pending_margin: str = "0",
    free_margin: str = "1000",
) -> dict[str, object]:
    return {
        "id": "account-1",
        "balance": "1000",
        "equity": "1000",
        "floating_pnl": "0",
        "used_margin": used_margin,
        "free_margin": free_margin,
        "pending_margin": pending_margin,
        "margin_level": None,
        "leverage": 300,
        "account_version": 1,
    }


def _live_quote(now: datetime, *, bid: str, ask: str) -> MarketQuote:
    return MarketQuote(
        symbol="XAUUSD",
        bid=D(bid),
        ask=D(ask),
        mid=(D(bid) + D(ask)) / D(2),
        timestamp=now,
        received_at=now,
        engine_received_at=now,
    )


def test_reopened_market_sl_executes_at_first_live_price_not_historical_target() -> None:
    now = datetime.now(UTC)
    opened = Order(
        id="open-1", user_id="user-1", account_id="account-1",
        symbol="XAUUSD", side="buy", order_type="market",
        size=D("0.10"), status="open", leverage=300,
        margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), stop_loss=D(1995), version=1,
    )

    result = _processor().evaluate_quotes(
        snapshot=_snapshot(used_margin="66.66666667", free_margin="933.33333333"),
        orders=[opened],
        quotes={"XAUUSD": _live_quote(now, bid="1980", ask="1980.5")},
        now=now,
    )

    closed = result.orders[0]
    assert closed.status == "closed"
    assert result.transitions[0].reason == "stop_loss"
    assert closed.exit_price == D(1980)
    assert closed.exit_price != opened.stop_loss


def test_reopened_market_pending_limit_fills_at_first_live_ask_not_limit_price() -> None:
    now = datetime.now(UTC)
    pending = Order(
        id="pending-1", user_id="user-1", account_id="account-1",
        symbol="XAUUSD", side="buy", order_type="limit",
        size=D("0.10"), status="pending", leverage=300,
        margin=D("66.66666667"), commission=D(0),
        pending_price=D(2000), version=1,
    )

    result = _processor().evaluate_quotes(
        snapshot=_snapshot(
            used_margin="0", pending_margin="66.66666667",
            free_margin="933.33333333",
        ),
        orders=[pending],
        quotes={"XAUUSD": _live_quote(now, bid="1989.5", ask="1990")},
        now=now,
    )

    filled = result.orders[0]
    assert filled.status == "open"
    assert filled.entry_price == D(1990)
    assert filled.entry_price != pending.pending_price
    assert result.account_snapshot["pending_margin"] == "0.00000000"



def test_reopened_market_tp_executes_at_first_live_bid_not_historical_target() -> None:
    now = datetime.now(UTC)
    opened = Order(
        id="open-tp", user_id="user-1", account_id="account-1",
        symbol="XAUUSD", side="buy", order_type="market",
        size=D("0.10"), status="open", leverage=300,
        margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), take_profit=D(2010), version=1,
    )

    result = _processor().evaluate_quotes(
        snapshot=_snapshot(used_margin="66.66666667", free_margin="933.33333333"),
        orders=[opened],
        quotes={"XAUUSD": _live_quote(now, bid="2020", ask="2020.5")},
        now=now,
    )

    closed = result.orders[0]
    assert closed.status == "closed"
    assert result.transitions[0].reason == "take_profit"
    assert closed.exit_price == D(2020)
    assert closed.exit_price != opened.take_profit


def test_reopened_market_sell_sl_executes_at_first_live_ask_not_historical_target() -> None:
    now = datetime.now(UTC)
    opened = Order(
        id="open-sell", user_id="user-1", account_id="account-1",
        symbol="XAUUSD", side="sell", order_type="market",
        size=D("0.10"), status="open", leverage=300,
        margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), stop_loss=D(2005), version=1,
    )

    result = _processor().evaluate_quotes(
        snapshot=_snapshot(used_margin="66.66666667", free_margin="933.33333333"),
        orders=[opened],
        quotes={"XAUUSD": _live_quote(now, bid="2010", ask="2010.5")},
        now=now,
    )

    closed = result.orders[0]
    assert closed.status == "closed"
    assert result.transitions[0].reason == "stop_loss"
    assert closed.exit_price == D("2010.5")
    assert closed.exit_price != opened.stop_loss

from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from trustmoney_engine.domain import Instrument, MarketQuote
from trustmoney_engine.trading.calculations import (
    account_metrics, close_execution_price, commission, margin,
    market_execution_price, realized_pnl, unrealized_pnl, validate_quote_freshness,
)


@pytest.fixture
def instrument() -> Instrument:
    return Instrument("XAUUSD", D("100"), D("0.01"), D("1.00"), D("0.01"), 2)


def test_market_execution_uses_ask_for_buy_and_bid_for_sell() -> None:
    now = datetime.now(timezone.utc)
    quote = MarketQuote("XAUUSD", D("2000"), D("2000.5"), now, now)
    assert market_execution_price("buy", quote) == D("2000.5")
    assert market_execution_price("sell", quote) == D("2000")
    assert close_execution_price("buy", quote) == D("2000")
    assert close_execution_price("sell", quote) == D("2000.5")


def test_commission_and_margin(instrument: Instrument) -> None:
    assert commission(D("0.10"), instrument) == D("4.00000000")
    assert margin(D("0.10"), D("2000"), instrument, 300) == D("66.66666667")


def test_buy_and_sell_pnl(instrument: Instrument) -> None:
    now = datetime.now(timezone.utc)
    quote = MarketQuote("XAUUSD", D("2010"), D("2010.5"), now, now)
    assert unrealized_pnl("buy", D("0.10"), D("2000"), quote, instrument) == D("100.00000000")
    assert unrealized_pnl("sell", D("0.10"), D("2020"), quote, instrument) == D("95.00000000")
    assert realized_pnl("buy", D("0.10"), D("2000"), D("2010"), instrument) == D("100.00000000")


def test_account_metrics(instrument: Instrument) -> None:
    equity, free_margin, level = account_metrics(D("1000"), D("50"), D("200"), D("100"))
    assert equity == D("1050.00000000")
    assert free_margin == D("750.00000000")
    assert level == D("525.00000000")
    assert account_metrics(D("100"), D("0"), D("0"), D("0"))[2] is None


def test_stale_quote_rejected() -> None:
    now = datetime.now(timezone.utc)
    quote = MarketQuote("XAUUSD", D("1"), D("1.1"), now, now)
    with pytest.raises(ValueError, match="quote_stale"):
        validate_quote_freshness(quote, 5, now.replace(year=now.year + 1))

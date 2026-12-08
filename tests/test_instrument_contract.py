"""Instrument contract: boundaries, precision and quote sides.

The values asserted here are the live `public.instruments` rows of the Supabase
project `trustmoney_tm`, read on 2026-12-08. If the dashboard rows and this table
disagree, one of the two is wrong: the Engine either accepts a size the platform
cannot represent or rejects one it promises to accept.

    symbol    contract_size  min_size  max_size  step_size  price_precision
    BTCUSD    1              0.01      1.00      0.01       2
    ETHUSD    1              0.01      1.00      0.01       2
    UKOIL     1000           0.01      1.00      0.01       3
    US30      1              0.01      1.00      0.01       2
    USOIL     1000           0.01      1.00      0.01       3
    XAGUSD    100            0.01      1.00      0.01       3
    XAUUSD    100            0.01      1.00      0.01       2
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.trading.calculations import (
    close_execution_price,
    market_execution_price,
    validate_size,
)
from trustmoney_engine.trading.instruments import INSTRUMENTS
from trustmoney_engine.trading.processor import OrderProcessor

LIVE_SUPABASE_INSTRUMENTS: dict[str, tuple[str, str, str, str, int]] = {
    # symbol: (contract_size, min_size, max_size, step_size, price_precision)
    "BTCUSD": ("1", "0.01", "1.00", "0.01", 2),
    "ETHUSD": ("1", "0.01", "1.00", "0.01", 2),
    "UKOIL": ("1000", "0.01", "1.00", "0.01", 3),
    "US30": ("1", "0.01", "1.00", "0.01", 2),
    "USOIL": ("1000", "0.01", "1.00", "0.01", 3),
    "XAGUSD": ("100", "0.01", "1.00", "0.01", 3),
    "XAUUSD": ("100", "0.01", "1.00", "0.01", 2),
}


def _quote(symbol: str, bid: str, now: datetime | None = None) -> MarketQuote:
    moment = now or datetime.now(UTC)
    bid_value = Decimal(bid)
    ask_value = bid_value + INSTRUMENTS[symbol].step_size
    return MarketQuote(
        symbol=symbol,
        bid=bid_value,
        ask=ask_value,
        timestamp=moment,
        received_at=moment,
        mid=(bid_value + ask_value) / Decimal(2),
        source="BiQuote",
        engine_received_at=moment - timedelta(milliseconds=1),
    )


def _snapshot(
    *,
    balance: str = "10000",
    used_margin: str = "0",
    pending_margin: str = "0",
    floating_pnl: str = "0",
    free_margin: str = "10000",
    leverage: int = 100,
) -> dict[str, Any]:
    return {
        "balance": balance,
        "used_margin": used_margin,
        "pending_margin": pending_margin,
        "floating_pnl": floating_pnl,
        "free_margin": free_margin,
        "leverage": leverage,
    }


def test_engine_instrument_table_matches_the_live_supabase_rows() -> None:
    assert set(INSTRUMENTS) == set(LIVE_SUPABASE_INSTRUMENTS)
    for symbol, (contract, minimum, maximum, step, precision) in (
        LIVE_SUPABASE_INSTRUMENTS.items()
    ):
        instrument = INSTRUMENTS[symbol]
        assert instrument.contract_size == Decimal(contract), symbol
        assert instrument.min_size == Decimal(minimum), symbol
        assert instrument.max_size == Decimal(maximum), symbol
        assert instrument.step_size == Decimal(step), symbol
        assert instrument.price_precision == precision, symbol
        assert instrument.enabled is True, symbol


@pytest.mark.parametrize("symbol", sorted(LIVE_SUPABASE_INSTRUMENTS))
def test_size_boundaries_are_inclusive_and_step_aligned(symbol: str) -> None:
    instrument = INSTRUMENTS[symbol]

    validate_size(instrument.min_size, instrument)
    validate_size(instrument.max_size, instrument)
    validate_size(instrument.min_size + instrument.step_size, instrument)

    with pytest.raises(ValueError, match="size_out_of_range"):
        validate_size(instrument.min_size - instrument.step_size, instrument)
    with pytest.raises(ValueError, match="size_out_of_range"):
        validate_size(instrument.max_size + instrument.step_size, instrument)
    with pytest.raises(ValueError, match="size_step_invalid"):
        validate_size(
            instrument.min_size + instrument.step_size / Decimal(2), instrument
        )


def test_disabled_instrument_is_refused_before_any_other_check() -> None:
    from dataclasses import replace

    disabled = replace(INSTRUMENTS["XAUUSD"], enabled=False)
    with pytest.raises(ValueError, match="instrument_disabled"):
        validate_size(Decimal("0.10"), disabled)


def test_pending_price_precision_follows_the_instrument() -> None:
    processor = OrderProcessor(INSTRUMENTS)
    now = datetime.now(UTC)

    # XAGUSD keeps three decimals: 2000.125 is a legal pending price.
    processor.place_order(
        request_id="xag-3dp",
        user_id="u1",
        account_id="a1",
        snapshot=_snapshot(),
        symbol="XAGUSD",
        side="buy",
        order_type="limit",
        size=Decimal("0.10"),
        quote=None,
        now=now,
        pending_price=Decimal("2000.125"),
    )

    # XAUUSD keeps two: the same price must be refused, not rounded.
    with pytest.raises(ValueError, match="pending_price_precision_invalid"):
        processor.place_order(
            request_id="xau-3dp",
            user_id="u1",
            account_id="a1",
            snapshot=_snapshot(),
            symbol="XAUUSD",
            side="buy",
            order_type="limit",
            size=Decimal("0.10"),
            quote=None,
            now=now,
            pending_price=Decimal("2000.125"),
        )


def test_protection_prices_must_match_instrument_precision() -> None:
    processor = OrderProcessor(INSTRUMENTS)
    now = datetime.now(UTC)

    with pytest.raises(ValueError, match="protection_price_invalid"):
        processor.place_order(
            request_id="xau-sl-3dp",
            user_id="u1",
            account_id="a1",
            snapshot=_snapshot(),
            symbol="XAUUSD",
            side="buy",
            order_type="market",
            size=Decimal("0.10"),
            quote=_quote("XAUUSD", "2000", now),
            now=now,
            stop_loss=Decimal("1999.999"),
        )


def test_market_entry_price_uses_the_side_that_pays_the_spread() -> None:
    processor = OrderProcessor(INSTRUMENTS)
    now = datetime.now(UTC)
    quote = _quote("XAUUSD", "2000", now)

    buy = processor.place_order(
        request_id="buy-1",
        user_id="u1",
        account_id="a1",
        snapshot=_snapshot(),
        symbol="XAUUSD",
        side="buy",
        order_type="market",
        size=Decimal("0.10"),
        quote=quote,
        now=now,
    )
    sell = processor.place_order(
        request_id="sell-1",
        user_id="u1",
        account_id="a1",
        snapshot=_snapshot(),
        symbol="XAUUSD",
        side="sell",
        order_type="market",
        size=Decimal("0.10"),
        quote=quote,
        now=now,
    )

    assert buy.orders[0].entry_price == market_execution_price("buy", quote) == quote.ask
    assert sell.orders[0].entry_price == market_execution_price("sell", quote) == quote.bid
    assert buy.orders[0].entry_price != sell.orders[0].entry_price
    assert close_execution_price("buy", quote) == quote.bid
    assert close_execution_price("sell", quote) == quote.ask


@pytest.mark.parametrize("symbol", sorted(LIVE_SUPABASE_INSTRUMENTS))
def test_margin_uses_each_symbol_contract_size_and_execution_price(symbol: str) -> None:
    processor = OrderProcessor(INSTRUMENTS)
    now = datetime.now(UTC)
    quote = _quote(symbol, "2000", now)
    size = Decimal("0.10")
    leverage = 100

    order = processor.place_order(
        request_id=f"margin-{symbol}",
        user_id="u1",
        account_id="a1",
        snapshot=_snapshot(leverage=leverage),
        symbol=symbol,
        side="buy",
        order_type="market",
        size=size,
        quote=quote,
        now=now,
    ).orders[0]

    expected = (
        size * INSTRUMENTS[symbol].contract_size * quote.ask / Decimal(leverage)
    )
    assert order.margin == expected, symbol

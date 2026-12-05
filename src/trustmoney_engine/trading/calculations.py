from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone

from trustmoney_engine.domain import AccountSnapshot, Instrument, MarketQuote, Side

SCALE = Decimal("0.00000001")
ZERO = Decimal("0")


def money(value: Decimal) -> Decimal:
    return value.quantize(SCALE, rounding=ROUND_HALF_UP)


def commission(size: Decimal, instrument: Instrument) -> Decimal:
    if instrument.step_size <= ZERO:
        raise ValueError("instrument step_size must be positive")
    return money((size / instrument.step_size) * Decimal("0.40"))


def margin(size: Decimal, price: Decimal, instrument: Instrument, leverage: int) -> Decimal:
    if leverage <= 0 or price <= ZERO or size <= ZERO:
        raise ValueError("margin inputs must be positive")
    return money((size * instrument.contract_size * price) / Decimal(leverage))


def unrealized_pnl(side: Side, size: Decimal, entry: Decimal, quote: MarketQuote, instrument: Instrument) -> Decimal:
    exit_price = quote.bid if side == "buy" else quote.ask
    delta = exit_price - entry if side == "buy" else entry - exit_price
    return money(delta * size * instrument.contract_size)


def realized_pnl(side: Side, size: Decimal, entry: Decimal, exit_price: Decimal, instrument: Instrument) -> Decimal:
    delta = exit_price - entry if side == "buy" else entry - exit_price
    return money(delta * size * instrument.contract_size)


def market_execution_price(side: Side, quote: MarketQuote) -> Decimal:
    return quote.ask if side == "buy" else quote.bid


def close_execution_price(side: Side, quote: MarketQuote) -> Decimal:
    return quote.bid if side == "buy" else quote.ask


def account_metrics(
    balance: Decimal,
    floating_pnl: Decimal,
    used_margin: Decimal,
    pending_margin: Decimal,
) -> tuple[Decimal, Decimal, Decimal | None]:
    equity = money(balance + floating_pnl)
    free_margin = money(equity - used_margin - pending_margin)
    margin_level = None if used_margin == ZERO else money((equity / used_margin) * Decimal("100"))
    return equity, free_margin, margin_level


def validate_size(size: Decimal, instrument: Instrument) -> None:
    if not instrument.enabled:
        raise ValueError("instrument_disabled")
    if size < instrument.min_size or size > instrument.max_size:
        raise ValueError("size_out_of_range")
    steps = (size - instrument.min_size) / instrument.step_size
    if steps != steps.to_integral_value():
        raise ValueError("size_step_invalid")


def validate_quote_freshness(quote: MarketQuote, max_age_seconds: float, now: datetime | None = None) -> None:
    current = now or datetime.now(timezone.utc)
    received = quote.received_at
    if received.tzinfo is None or current.tzinfo is None:
        raise ValueError("quote timestamps must be timezone-aware")
    age = (current - received).total_seconds()
    if age < 0 or age > max_age_seconds:
        raise ValueError("quote_stale")
    if quote.bid <= ZERO or quote.ask <= ZERO or quote.ask < quote.bid:
        raise ValueError("quote_invalid")

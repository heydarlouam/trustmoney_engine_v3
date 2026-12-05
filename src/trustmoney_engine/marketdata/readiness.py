from __future__ import annotations

from typing import Final

from trustmoney_engine.marketdata.price_feed import SUPPORTED_SYMBOLS, PriceFeedClient
from trustmoney_engine.marketdata.state import MarketState

REQUIRED_SYMBOLS: Final[frozenset[str]] = SUPPORTED_SYMBOLS


def market_readiness(state: MarketState, client: PriceFeedClient | None) -> dict[str, object]:
    """Report transport, handshake, quote freshness, and market-session readiness."""
    empty: dict[str, list[str]] = {
        "missing_symbols": [],
        "stale_symbols": [],
        "closed_symbols": [],
        "unknown_market_state_symbols": [],
    }
    if client is None or not client.is_connected:
        return {"ready": False, "status": "disconnected", **empty}
    if not client.is_handshaken:
        return {"ready": False, "status": "awaiting_handshake", **empty}

    available = state.snapshot()
    missing = sorted(REQUIRED_SYMBOLS.difference(available))
    closed = sorted(
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "closed"
    )
    unknown = sorted(
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "unknown"
    )
    stale: list[str] = []
    for symbol in sorted(REQUIRED_SYMBOLS.intersection(available)):
        if symbol in closed or symbol in unknown:
            continue
        try:
            state.get_fresh(symbol)
        except (KeyError, ValueError):
            stale.append(symbol)

    ready = not missing and not stale and not closed and not unknown
    if ready:
        status = "ready"
    elif closed:
        status = "closed_markets"
    elif missing:
        status = "missing_symbols"
    elif unknown:
        status = "unknown_market_states"
    else:
        status = "stale_symbols"
    return {
        "ready": ready,
        "status": status,
        "missing_symbols": missing,
        "stale_symbols": stale,
        "closed_symbols": closed,
        "unknown_market_state_symbols": unknown,
    }

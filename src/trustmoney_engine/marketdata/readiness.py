from __future__ import annotations

from typing import Final

from trustmoney_engine.marketdata.price_feed import SUPPORTED_SYMBOLS, PriceFeedClient
from trustmoney_engine.marketdata.state import MarketState

REQUIRED_SYMBOLS: Final[frozenset[str]] = SUPPORTED_SYMBOLS


def market_readiness(state: MarketState, client: PriceFeedClient | None) -> dict[str, object]:
    """Report transport readiness and per-symbol tradability.

    Known open markets require fresh quotes. Closed or unknown symbols do not
    prevent unrelated live symbols from operating; orders and accounts touching
    those symbols are independently gated by the market processor.
    """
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
    open_symbols = {
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "open"
    }
    closed = sorted(
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "closed"
    )
    unknown = sorted(
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "unknown"
    )
    missing = sorted(open_symbols.difference(available))
    stale: list[str] = []
    fresh_open_symbols = 0
    for symbol in sorted(open_symbols.intersection(available)):
        try:
            state.get_fresh(symbol)
            fresh_open_symbols += 1
        except (KeyError, ValueError):
            stale.append(symbol)

    all_markets_known_closed = len(closed) == len(REQUIRED_SYMBOLS)
    ready = fresh_open_symbols > 0 or all_markets_known_closed
    status = "ready" if ready else (
        "missing_symbols" if missing
        else "stale_symbols" if stale
        else "unknown_market_states"
    )
    return {
        "ready": ready,
        "status": status,
        "missing_symbols": missing,
        "stale_symbols": stale,
        "closed_symbols": closed,
        "unknown_market_state_symbols": unknown,
    }

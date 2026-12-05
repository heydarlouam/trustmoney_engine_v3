from __future__ import annotations

from typing import Final

from trustmoney_engine.marketdata.price_feed import SUPPORTED_SYMBOLS, PriceFeedClient
from trustmoney_engine.marketdata.state import MarketState

REQUIRED_SYMBOLS: Final[frozenset[str]] = SUPPORTED_SYMBOLS


def market_readiness(state: MarketState, client: PriceFeedClient | None) -> dict[str, object]:
    """Return a stable readiness report; socket-open is not price readiness."""
    if client is None or not client.is_connected:
        return {"ready": False, "status": "disconnected", "missing_symbols": [], "stale_symbols": []}
    if not client.is_handshaken:
        return {"ready": False, "status": "awaiting_handshake", "missing_symbols": [], "stale_symbols": []}

    available = state.snapshot()
    missing = sorted(REQUIRED_SYMBOLS.difference(available))
    stale: list[str] = []
    for symbol in sorted(REQUIRED_SYMBOLS.intersection(available)):
        try:
            state.get_fresh(symbol)
        except (KeyError, ValueError):
            stale.append(symbol)
    ready = not missing and not stale
    status = "ready" if ready else "missing_symbols" if missing else "stale_symbols"
    return {
        "ready": ready,
        "status": status,
        "missing_symbols": missing,
        "stale_symbols": stale,
    }

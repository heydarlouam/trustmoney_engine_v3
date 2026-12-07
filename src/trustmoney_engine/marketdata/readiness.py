from __future__ import annotations

from typing import Final

from trustmoney_engine.marketdata.price_feed import SUPPORTED_SYMBOLS, PriceFeedClient
from trustmoney_engine.marketdata.state import MarketState

REQUIRED_SYMBOLS: Final[frozenset[str]] = SUPPORTED_SYMBOLS


def market_readiness(
    state: MarketState,
    client: PriceFeedClient | None,
    *,
    symbol_processing_states: dict[str, str] | None = None,
) -> dict[str, object]:
    """Report transport readiness and per-symbol tradability.

    Known closed or unavailable symbols do not prevent unrelated fresh open
    symbols from operating. Orders and accounts touching unavailable symbols
    remain independently gated by the market processor.
    """
    processing_states = symbol_processing_states or {}
    local_recovery = {
        symbol for symbol, status in processing_states.items()
        if status in {"RECOVERY_PENDING", "RECOVERY_REQUIRED"}
    }
    empty: dict[str, list[str]] = {
        "missing_symbols": [],
        "stale_symbols": [],
        "closed_symbols": [],
        "unknown_market_state_symbols": [],
        "recovery_required_symbols": sorted(local_recovery),
    }
    if client is None or not client.is_connected:
        return {"ready": False, "status": "disconnected", **empty}
    if not client.is_handshaken:
        return {"ready": False, "status": "awaiting_handshake", **empty}

    recovery_required = set(client.recovery_required_symbols) | local_recovery
    if not client.is_protocol_ready:
        return {
            "ready": False,
            "status": "awaiting_replay",
            **empty,
            "recovery_required_symbols": sorted(recovery_required),
        }

    available = state.snapshot()
    processing_blocked = {
        symbol for symbol, status in processing_states.items()
        if status != "LIVE"
    }
    open_symbols = {
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "open"
    }
    tradable_open_symbols = open_symbols.difference(
        recovery_required | processing_blocked
    )
    closed = sorted(
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "closed"
    )
    unknown = sorted(
        symbol for symbol in REQUIRED_SYMBOLS
        if state.market_status(symbol) == "unknown"
    )
    missing = sorted(tradable_open_symbols.difference(available))
    stale: list[str] = []
    fresh_open_symbols = 0
    for symbol in sorted(tradable_open_symbols.intersection(available)):
        try:
            state.get_fresh(symbol)
            fresh_open_symbols += 1
        except (KeyError, ValueError):
            stale.append(symbol)

    all_markets_known_closed = len(closed) == len(REQUIRED_SYMBOLS)
    ready = fresh_open_symbols > 0 or all_markets_known_closed
    status = "ready" if ready else (
        "recovery_required"
        if open_symbols and not tradable_open_symbols and recovery_required
        else "symbol_processing_blocked"
        if open_symbols and not tradable_open_symbols
        else "missing_symbols"
        if missing
        else "stale_symbols"
        if stale
        else "unknown_market_states"
    )
    return {
        "ready": ready,
        "status": status,
        "missing_symbols": missing,
        "stale_symbols": stale,
        "closed_symbols": closed,
        "unknown_market_state_symbols": unknown,
        "recovery_required_symbols": sorted(recovery_required),
    }

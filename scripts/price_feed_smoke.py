from __future__ import annotations

import asyncio
import json
from collections import Counter

import httpx

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.marketdata.price_feed import SUPPORTED_SYMBOLS, PriceFeedClient
from trustmoney_engine.marketdata.readiness import market_readiness
from trustmoney_engine.marketdata.state import MarketState

BASE_URL = "https://trustmoney-price-feed.amintrade2777.workers.dev"
WS_URL = "wss://trustmoney-price-feed.amintrade2777.workers.dev/ws"
OBSERVATION_SECONDS = 180.0
REQUIRED_CONTINUOUS_READINESS_SECONDS = 30.0
QUOTE_MAX_AGE_SECONDS = 5.0


async def main() -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(f"{BASE_URL}/health")
        response.raise_for_status()
        health = response.json()

    if not isinstance(health, dict):
        raise TypeError("worker_health_payload_must_be_object")
    health_states = health.get("marketStates")
    if not isinstance(health_states, dict):
        raise TypeError("worker_health_market_states_missing")
    normalized_states = {
        symbol: health_states.get(symbol, "unknown")
        for symbol in sorted(SUPPORTED_SYMBOLS)
    }
    invalid_states = sorted(
        symbol for symbol, status in normalized_states.items()
        if status not in {"open", "closed", "unknown"}
    )
    if invalid_states:
        raise RuntimeError(
            "worker_health_market_state_invalid:" + ",".join(invalid_states)
        )

    print(f"worker_health={json.dumps(health, sort_keys=True)}", flush=True)
    print(
        "worker_market_sessions="
        + json.dumps(normalized_states, sort_keys=True),
        flush=True,
    )

    state = MarketState(max_age_seconds=QUOTE_MAX_AGE_SECONDS)
    counts: Counter[str] = Counter()

    def on_quote(quote: MarketQuote) -> None:
        counts[quote.symbol] += 1

    price_client = PriceFeedClient(WS_URL, state, on_quote=on_quote)
    await price_client.start()
    connected_seen = False
    handshake_seen = False
    readiness_started: float | None = None
    longest_ready_window = 0.0
    connected_at_end = False
    handshake_at_end = False
    loop = asyncio.get_running_loop()
    started = loop.time()
    deadline = started + OBSERVATION_SECONDS
    final_report: dict[str, object] = {}
    try:
        while loop.time() < deadline:
            now = loop.time()
            connected_seen = connected_seen or price_client.is_connected
            handshake_seen = handshake_seen or price_client.is_handshaken
            report = market_readiness(state, price_client)
            if report["ready"] is True:
                if readiness_started is None:
                    readiness_started = now
                longest_ready_window = max(longest_ready_window, now - readiness_started)
            else:
                readiness_started = None
            await asyncio.sleep(0.1)
    finally:
        connected_seen = connected_seen or price_client.is_connected
        handshake_seen = handshake_seen or price_client.is_handshaken
        connected_at_end = price_client.is_connected
        handshake_at_end = price_client.is_handshaken
        final_report = market_readiness(state, price_client)
        final_states = state.market_states_snapshot()
        await price_client.stop()
    if readiness_started is not None:
        longest_ready_window = max(
            longest_ready_window, loop.time() - readiness_started,
        )
    open_symbols_at_end = {
        symbol for symbol in SUPPORTED_SYMBOLS
        if final_states.get(symbol) == "open"
    }
    initial_closed_without_live_ticks = {
        symbol for symbol, status in normalized_states.items()
        if status == "closed" and counts[symbol] == 0
    }
    closed_state_mismatches = sorted(
        symbol for symbol in initial_closed_without_live_ticks
        if final_states.get(symbol) != "closed"
    )
    closed_symbols_at_end = sorted(
        symbol for symbol in SUPPORTED_SYMBOLS
        if final_states.get(symbol) == "closed"
    )
    unknown_symbols_at_end = sorted(
        symbol for symbol in SUPPORTED_SYMBOLS
        if final_states.get(symbol, "unknown") == "unknown"
    )
    live_tick_symbols = sorted(
        symbol for symbol in open_symbols_at_end if counts[symbol] > 0
    )
    missing_live_ticks = sorted(open_symbols_at_end.difference(live_tick_symbols))
    print(
        "ENGINE_PRICE_CLIENT_SMOKE_RESULT "
        f"connected={connected_seen} handshake={handshake_seen} "
        f"connected_at_end={connected_at_end} handshake_at_end={handshake_at_end} "
        f"observed_seconds={loop.time() - started:.1f} "
        f"longest_ready_window={longest_ready_window:.1f} "
        f"ready_at_end={final_report.get('ready')} "
        f"readiness_status={final_report.get('status')} "
        f"open_symbols_at_end={sorted(open_symbols_at_end)} "
        f"closed_symbols_at_end={closed_symbols_at_end} "
        f"closed_state_mismatches={closed_state_mismatches} "
        f"unknown_symbols_at_end={unknown_symbols_at_end} "
        f"missing_live_tick_symbols={missing_live_ticks} "
        f"tick_counts={dict(sorted(counts.items()))}",
        flush=True,
    )

    if not connected_seen:
        raise RuntimeError("engine_price_client_never_opened_websocket")
    if not handshake_seen:
        raise RuntimeError("engine_price_client_never_completed_worker_handshake")
    if not connected_at_end or not handshake_at_end:
        raise RuntimeError("engine_price_client_not_connected_and_handshaken_at_end")
    if missing_live_ticks:
        raise RuntimeError(
            "engine_price_client_missing_open_market_ticks:"
            + ",".join(missing_live_ticks)
        )
    if closed_state_mismatches:
        raise RuntimeError(
            "engine_price_client_closed_state_mismatch:"
            + ",".join(closed_state_mismatches)
        )
    if final_report.get("ready") is not True:
        raise RuntimeError(
            "engine_price_client_market_readiness_failed:"
            + str(final_report.get("status"))
        )
    if longest_ready_window < REQUIRED_CONTINUOUS_READINESS_SECONDS:
        raise RuntimeError(
            "engine_price_client_market_readiness_not_sustained:"
            f"{longest_ready_window:.1f}s"
        )
    if not open_symbols_at_end:
        print(
            "LIVE_TICK_VERIFICATION=skipped_no_open_symbols_at_end; "
            "deterministic open/reopen behavior is covered by automated tests",
            flush=True,
        )


if __name__ == "__main__":
    asyncio.run(main())

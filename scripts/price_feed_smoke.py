from __future__ import annotations

import asyncio
import json
from collections import Counter

import httpx

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.marketdata.price_feed import SUPPORTED_SYMBOLS, PriceFeedClient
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
        market_responses = await asyncio.gather(*(
            client.get(f"https://biquote.io/api/{symbol}")
            for symbol in sorted(SUPPORTED_SYMBOLS)
        ))
        market_states: dict[str, dict[str, object]] = {}
        for market_response in market_responses:
            market_response.raise_for_status()
            tick = market_response.json()
            symbol = str(tick.get("symbol", ""))
            market_states[symbol] = {
                "marketState": tick.get("marketState"),
                "stale": tick.get("stale"),
                "quoteAgeSeconds": tick.get("quoteAgeSeconds"),
            }
    print(f"worker_health={json.dumps(health, sort_keys=True)}", flush=True)
    print(f"biquote_market_states={json.dumps(market_states, sort_keys=True)}", flush=True)
    def market_is_fresh_open(snapshot: dict[str, object]) -> bool:
        age = snapshot.get("quoteAgeSeconds")
        return (
            snapshot.get("marketState") == "open"
            and snapshot.get("stale") is not True
            and isinstance(age, (int, float))
            and age <= QUOTE_MAX_AGE_SECONDS
        )

    unavailable_markets = sorted(
        symbol for symbol in SUPPORTED_SYMBOLS
        if symbol not in market_states or not market_is_fresh_open(market_states[symbol])
    )
    if unavailable_markets:
        raise RuntimeError(
            "biquote_required_markets_not_open_or_fresh:"
            + ",".join(unavailable_markets)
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
    try:
        while loop.time() < deadline:
            now = loop.time()
            connected_seen = connected_seen or price_client.is_connected
            handshake_seen = handshake_seen or price_client.is_handshaken
            ready, _ = state.readiness(set(SUPPORTED_SYMBOLS))
            if ready:
                if readiness_started is None:
                    readiness_started = now
                longest_ready_window = max(
                    longest_ready_window, now - readiness_started,
                )
            else:
                readiness_started = None
            await asyncio.sleep(0.1)
    finally:
        connected_seen = connected_seen or price_client.is_connected
        handshake_seen = handshake_seen or price_client.is_handshaken
        connected_at_end = price_client.is_connected
        handshake_at_end = price_client.is_handshaken
        await price_client.stop()
    ready_at_end, missing_at_end = state.readiness(set(SUPPORTED_SYMBOLS))
    if readiness_started is not None:
        longest_ready_window = max(
            longest_ready_window, loop.time() - readiness_started,
        )
    missing_ticks = sorted(set(SUPPORTED_SYMBOLS).difference(counts))
    print(
        "ENGINE_PRICE_CLIENT_SMOKE_RESULT "
        f"connected={connected_seen} handshake={handshake_seen} "
        f"connected_at_end={connected_at_end} handshake_at_end={handshake_at_end} "
        f"observed_seconds={loop.time() - started:.1f} "
        f"longest_all_symbol_fresh_window={longest_ready_window:.1f} "
        f"ready_at_end={ready_at_end} missing_or_stale_at_end={missing_at_end} "
        f"missing_tick_symbols={missing_ticks} "
        f"tick_counts={dict(sorted(counts.items()))}",
        flush=True,
    )

    if not connected_seen:
        raise RuntimeError("engine_price_client_never_opened_websocket")
    if not handshake_seen:
        raise RuntimeError("engine_price_client_never_completed_worker_handshake")
    if not connected_at_end or not handshake_at_end:
        raise RuntimeError("engine_price_client_not_connected_and_handshaken_at_end")
    if missing_ticks:
        raise RuntimeError(
            "engine_price_client_missing_symbols:" + ",".join(missing_ticks)
        )
    if not ready_at_end:
        raise RuntimeError(
            "engine_price_client_seven_symbol_readiness_not_fresh_at_end:"
            + ",".join(missing_at_end)
        )
    if longest_ready_window < REQUIRED_CONTINUOUS_READINESS_SECONDS:
        raise RuntimeError(
            "engine_price_client_seven_symbol_readiness_not_sustained:"
            f"{longest_ready_window:.1f}s"
        )


if __name__ == "__main__":
    asyncio.run(main())

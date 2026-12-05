from __future__ import annotations

import asyncio
import json
from collections import Counter

import httpx

from trustmoney_engine.marketdata.price_feed import PriceFeedClient, SUPPORTED_SYMBOLS
from trustmoney_engine.marketdata.state import MarketState

BASE_URL = "https://trustmoney-price-feed.amintrade2777.workers.dev"
WS_URL = "wss://trustmoney-price-feed.amintrade2777.workers.dev/ws"
OBSERVATION_SECONDS = 30.0


async def main() -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(f"{BASE_URL}/health")
        response.raise_for_status()
        health = response.json()
    print(f"worker_health={json.dumps(health, sort_keys=True)}", flush=True)

    state = MarketState(max_age_seconds=5.0)
    counts: Counter[str] = Counter()

    def on_quote(quote: object) -> None:
        symbol = getattr(quote, "symbol", None)
        if isinstance(symbol, str):
            counts[symbol] += 1

    price_client = PriceFeedClient(WS_URL, state, on_quote=on_quote)
    await price_client.start()
    connected_seen = False
    handshake_seen = False
    loop = asyncio.get_running_loop()
    deadline = loop.time() + OBSERVATION_SECONDS
    try:
        while loop.time() < deadline:
            connected_seen = connected_seen or price_client.is_connected
            handshake_seen = handshake_seen or price_client.is_handshaken
            await asyncio.sleep(0.1)
    finally:
        connected_seen = connected_seen or price_client.is_connected
        handshake_seen = handshake_seen or price_client.is_handshaken
        await price_client.stop()

    if not connected_seen:
        raise RuntimeError("engine_price_client_never_opened_websocket")
    if not handshake_seen:
        raise RuntimeError("engine_price_client_never_completed_worker_handshake")
    if not counts:
        raise RuntimeError("engine_price_client_received_no_live_ticks")

    missing = sorted(set(SUPPORTED_SYMBOLS).difference(counts))
    print(
        "ENGINE_PRICE_CLIENT_SMOKE_PASS "
        f"connected={connected_seen} handshake={handshake_seen} "
        f"live_symbols={sorted(counts)} missing_symbols={missing} "
        f"tick_counts={dict(sorted(counts.items()))}",
        flush=True,
    )


if __name__ == "__main__":
    asyncio.run(main())

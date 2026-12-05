from __future__ import annotations

import asyncio
import json
from collections import Counter
from decimal import Decimal

import httpx
from websockets.asyncio.client import connect

from trustmoney_engine.marketdata.price_feed import (
    EXPECTED_PROVIDER,
    EXPECTED_SERVICE,
    SUPPORTED_SYMBOLS,
    parse_tick_payload,
)
from trustmoney_engine.marketdata.state import MarketState

BASE_URL = "https://trustmoney-price-feed.amintrade2777.workers.dev"
WS_URL = "wss://trustmoney-price-feed.amintrade2777.workers.dev/ws"
OBSERVATION_TIMEOUT_SECONDS = 30.0


async def main() -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(f"{BASE_URL}/health")
        response.raise_for_status()
        health = response.json()
    print(f"worker_health={json.dumps(health, sort_keys=True)}", flush=True)

    state = MarketState(max_age_seconds=5.0)
    counts: Counter[str] = Counter()
    handshaken = False

    async with connect(WS_URL, open_timeout=10.0, close_timeout=5.0) as websocket:
        print("websocket_connected=true", flush=True)
        try:
            async with asyncio.timeout(OBSERVATION_TIMEOUT_SECONDS):
                while True:
                    raw = await websocket.recv()
                    if not isinstance(raw, str):
                        continue
                    try:
                        payload = json.loads(raw, parse_float=Decimal, parse_int=Decimal)
                    except (json.JSONDecodeError, RecursionError):
                        print("ignored=malformed_json", flush=True)
                        continue
                    if not isinstance(payload, dict):
                        continue

                    if payload.get("type") == "connected":
                        if (
                            payload.get("service") != EXPECTED_SERVICE
                            or payload.get("provider") != EXPECTED_PROVIDER
                        ):
                            raise RuntimeError("worker_handshake_identity_mismatch")
                        handshaken = True
                        print(
                            "handshake=valid "
                            f"feed={payload.get('feed')!r} "
                            f"snapshot_symbols={len(payload.get('prices', {})) if isinstance(payload.get('prices'), dict) else 0}",
                            flush=True,
                        )
                        continue

                    quote = parse_tick_payload(payload)
                    if not handshaken:
                        raise RuntimeError("tick_received_before_valid_handshake")
                    accepted = state.update(quote)
                    if accepted:
                        counts[quote.symbol] += 1
                        print(
                            f"tick symbol={quote.symbol} bid={quote.bid} ask={quote.ask} "
                            f"mid={quote.mid} worker_received_at={quote.received_at.isoformat()}",
                            flush=True,
                        )
        except TimeoutError:
            pass

    if not handshaken:
        raise RuntimeError("worker_handshake_not_received")
    if not counts:
        raise RuntimeError("no_live_tick_received_during_observation_window")
    missing = sorted(set(SUPPORTED_SYMBOLS).difference(counts))
    print(
        "LIVE_PRICE_FEED_SMOKE_PASS "
        f"live_symbols={sorted(counts)} missing_symbols={missing} "
        f"tick_counts={dict(sorted(counts.items()))}",
        flush=True,
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except TimeoutError as exc:
        raise SystemExit(
            "LIVE_PRICE_FEED_SMOKE_FAIL: no live ticks observed within 30 seconds"
        ) from exc

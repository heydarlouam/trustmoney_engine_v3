from __future__ import annotations

import asyncio
import json
import os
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
FEED_STATES = {"connecting", "handshaking", "subscribed", "live", "disconnected", "error"}


async def fetch_market_states(client: httpx.AsyncClient) -> dict[str, dict[str, object]]:
    responses = await asyncio.gather(*(
        client.get(f"https://biquote.io/api/{symbol}")
        for symbol in sorted(SUPPORTED_SYMBOLS)
    ))
    states: dict[str, dict[str, object]] = {}
    for response in responses:
        response.raise_for_status()
        payload = response.json()
        symbol = str(payload.get("symbol", ""))
        if symbol not in SUPPORTED_SYMBOLS:
            raise RuntimeError(f"biquote_market_state_symbol_invalid:{symbol}")
        market_state = payload.get("marketState")
        if market_state not in {"open", "closed"}:
            raise RuntimeError(f"biquote_market_state_unknown:{symbol}")
        states[symbol] = {
            "marketState": market_state,
            "stale": payload.get("stale"),
            "quoteAgeSeconds": payload.get("quoteAgeSeconds"),
        }
    missing = sorted(set(SUPPORTED_SYMBOLS).difference(states))
    if missing:
        raise RuntimeError("biquote_market_state_missing_symbols:" + ",".join(missing))
    return states


def fresh_open(snapshot: dict[str, object]) -> bool:
    age = snapshot.get("quoteAgeSeconds")
    return (
        snapshot.get("marketState") == "open"
        and snapshot.get("stale") is not True
        and isinstance(age, (int, float))
        and age <= QUOTE_MAX_AGE_SECONDS
    )


async def main() -> None:
    async with httpx.AsyncClient(timeout=15.0) as http:
        health_response = await http.get(f"{BASE_URL}/health")
        health_response.raise_for_status()
        health = health_response.json()
        initial_states = await fetch_market_states(http)

    if health.get("status") != "ok":
        raise RuntimeError(f"worker_health_not_ok:{health.get('status')}")
    if health.get("service") != "trustmoney-price-hub":
        raise RuntimeError("worker_health_service_mismatch")
    if health.get("provider") != "BiQuote":
        raise RuntimeError("worker_health_provider_mismatch")
    if health.get("feed") not in {"subscribed", "live"}:
        raise RuntimeError(f"worker_upstream_feed_unhealthy:{health.get('feed')}")
    if health.get("symbols") != 7:
        raise RuntimeError(f"worker_symbol_count_invalid:{health.get('symbols')}")

    worker_states = health.get("marketStates", {})
    for symbol, snapshot in initial_states.items():
        worker_state = worker_states.get(symbol)
        if worker_state != snapshot["marketState"]:
            raise RuntimeError(
                f"worker_biquote_market_state_mismatch:{symbol}:"
                f"worker={worker_state}:biquote={snapshot['marketState']}"
            )

    print(f"worker_health={json.dumps(health, sort_keys=True)}", flush=True)
    print(f"biquote_market_states={json.dumps(initial_states, sort_keys=True)}", flush=True)

    state = MarketState(max_age_seconds=QUOTE_MAX_AGE_SECONDS)
    live_tick_counts: Counter[str] = Counter()

    def on_quote(quote: MarketQuote) -> None:
        # Worker handshake cache is valuation-only and has no Engine receive time.
        if quote.engine_received_at is not None:
            live_tick_counts[quote.symbol] += 1

    price_client = PriceFeedClient(WS_URL, state, on_quote=on_quote)
    await price_client.start()
    connected_seen = False
    handshake_seen = False
    readiness_started: float | None = None
    longest_ready_window = 0.0
    loop = asyncio.get_running_loop()
    started = loop.time()
    deadline = started + OBSERVATION_SECONDS
    ready_at_end = False
    readiness_at_end: dict[str, object] = {}
    final_states: dict[str, str] = {}
    connected_at_end = False
    handshake_at_end = False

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

        connected_at_end = price_client.is_connected
        handshake_at_end = price_client.is_handshaken
        readiness_at_end = market_readiness(state, price_client)
        ready_at_end = readiness_at_end["ready"] is True
        final_states = state.market_states_snapshot()
    finally:
        await price_client.stop()

    async with httpx.AsyncClient(timeout=15.0) as http:
        final_health_response = await http.get(f"{BASE_URL}/health")
        final_health_response.raise_for_status()
        final_health = final_health_response.json()
        final_biquote_states = await fetch_market_states(http)

    open_symbols = sorted(
        symbol for symbol, snapshot in final_biquote_states.items()
        if snapshot["marketState"] == "open"
    )
    closed_symbols = sorted(
        symbol for symbol, snapshot in final_biquote_states.items()
        if snapshot["marketState"] == "closed"
    )
    stale_or_missing_open: list[str] = []
    for symbol in open_symbols:
        snapshot = final_biquote_states[symbol]
        try:
            state.get_fresh(symbol)
        except (KeyError, ValueError):
            stale_or_missing_open.append(symbol)
        if live_tick_counts[symbol] < 1:
            stale_or_missing_open.append(symbol)

    state_mismatches = {
        symbol: {
            "engine": final_states.get(symbol, "unknown"),
            "biquote": snapshot["marketState"],
        }
        for symbol, snapshot in final_biquote_states.items()
        if final_states.get(symbol, "unknown") != snapshot["marketState"]
    }
    worker_state_mismatches = {
        symbol: {
            "worker": final_health.get("marketStates", {}).get(symbol),
            "biquote": snapshot["marketState"],
        }
        for symbol, snapshot in final_biquote_states.items()
        if final_health.get("marketStates", {}).get(symbol) != snapshot["marketState"]
    }
    print(
        "ENGINE_MIXED_MARKET_SMOKE_RESULT "
        f"connected={connected_seen} handshake={handshake_seen} "
        f"connected_at_end={connected_at_end} handshake_at_end={handshake_at_end} "
        f"observed_seconds={loop.time() - started:.1f} "
        f"ready_at_end={ready_at_end} "
        f"longest_ready_window={longest_ready_window:.1f} "
        f"open_symbols={open_symbols} closed_symbols={closed_symbols} "
        f"live_tick_counts={dict(sorted(live_tick_counts.items()))} "
        f"stale_or_missing_open={sorted(set(stale_or_missing_open))} "
        f"engine_state_mismatches={state_mismatches} "
        f"worker_state_mismatches={worker_state_mismatches} "
        f"readiness={readiness_at_end}",
        flush=True,
    )

    if not connected_seen or not handshake_seen:
        raise RuntimeError("engine_price_client_never_connected_and_handshaken")
    if not connected_at_end or not handshake_at_end:
        raise RuntimeError("engine_price_client_not_connected_and_handshaken_at_end")
    if final_health.get("feed") not in {"subscribed", "live"}:
        raise RuntimeError(f"worker_feed_unhealthy_at_end:{final_health.get('feed')}")
    if state_mismatches:
        raise RuntimeError("engine_market_state_mismatch")
    if worker_state_mismatches:
        raise RuntimeError("worker_market_state_mismatch")
    if stale_or_missing_open:
        raise RuntimeError(
            "engine_open_market_without_fresh_live_tick:"
            + ",".join(sorted(set(stale_or_missing_open)))
        )
    if open_symbols and not ready_at_end:
        raise RuntimeError("engine_mixed_market_readiness_not_ready")
    if not open_symbols and len(closed_symbols) != len(SUPPORTED_SYMBOLS):
        raise RuntimeError("no_open_markets_but_not_all_markets_known_closed")
    if longest_ready_window < REQUIRED_CONTINUOUS_READINESS_SECONDS:
        raise RuntimeError(
            "engine_market_readiness_not_sustained:"
            f"{longest_ready_window:.1f}s"
        )

    test_token = os.getenv("PRICE_WORKER_TEST_TOKEN", "")
    if test_token:
        async with httpx.AsyncClient(timeout=15.0) as http:
            response = await http.post(
                f"{BASE_URL}/admin/test-disconnect",
                headers={"x-test-token": test_token},
            )
            response.raise_for_status()
        disconnected_deadline = loop.time() + 15.0
        while loop.time() < disconnected_deadline:
            if all(
                state.market_status(symbol) == "unknown"
                for symbol in SUPPORTED_SYMBOLS
            ):
                break
            await asyncio.sleep(0.1)
        if not all(state.market_status(symbol) == "unknown" for symbol in SUPPORTED_SYMBOLS):
            raise RuntimeError("engine_did_not_invalidate_markets_after_upstream_disconnect")
        print("ENGINE_FEED_DISCONNECT_INVALIDATION_PASS", flush=True)
    else:
        print(
            "ENGINE_FEED_DISCONNECT_TEST_SKIPPED: "
            "PRICE_WORKER_TEST_TOKEN secret is not configured.",
            flush=True,
        )


if __name__ == "__main__":
    asyncio.run(main())

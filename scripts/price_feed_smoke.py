from __future__ import annotations

import asyncio
import json
import os
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from trustmoney_engine.marketdata.price_feed import SUPPORTED_SYMBOLS, PriceFeedClient
from trustmoney_engine.marketdata.readiness import market_readiness
from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.storage.sqlite_store import SQLiteStore

BASE_URL = os.getenv(
    "PRICE_WORKER_BASE_URL",
    "https://trustmoney-price-feed.amintrade2777.workers.dev",
)
WS_URL = os.getenv(
    "PRICE_WORKER_WS_URL",
    "wss://trustmoney-price-feed.amintrade2777.workers.dev/ws",
)
OBSERVATION_SECONDS = float(os.getenv("PRICE_FEED_SMOKE_OBSERVATION_SECONDS", "60"))
REQUIRED_CONTINUOUS_READINESS_SECONDS = float(
    os.getenv("PRICE_FEED_SMOKE_REQUIRED_READY_SECONDS", "30")
)
QUOTE_MAX_AGE_SECONDS = 5.0

async def fetch_market_states(client: httpx.AsyncClient) -> dict[str, str]:
    responses = await asyncio.gather(*(
        client.get(f"https://biquote.io/api/{symbol}")
        for symbol in sorted(SUPPORTED_SYMBOLS)
    ))
    states: dict[str, str] = {}
    for response in responses:
        response.raise_for_status()
        payload = response.json()
        symbol = str(payload.get("symbol", ""))
        market_state = payload.get("marketState")
        if symbol not in SUPPORTED_SYMBOLS or market_state not in {"open", "closed"}:
            raise RuntimeError(f"biquote_market_state_invalid:{symbol}:{market_state}")
        states[symbol] = market_state
    missing = sorted(set(SUPPORTED_SYMBOLS).difference(states))
    if missing:
        raise RuntimeError("biquote_market_state_missing_symbols:" + ",".join(missing))
    return states


class TrackingPriceFeedClient(PriceFeedClient):
    def __init__(
        self,
        url: str,
        state: MarketState,
        *,
        price_feed_token: str,
        source_cursors: Any,
        on_tick_event: Any,
    ) -> None:
        super().__init__(
            url,
            state,
            price_feed_token=price_feed_token,
            source_cursors=source_cursors,
            on_tick_event=on_tick_event,
        )
        self.protocol_events: list[dict[str, Any]] = []

    def handle_message(
        self,
        message: object,
        *,
        local_received_at: Any = None,
    ) -> bool:
        if isinstance(message, str):
            try:
                payload = json.loads(message)
            except (json.JSONDecodeError, RecursionError):
                payload = None
            if isinstance(payload, dict) and payload.get("type") in {
                "feed_status", "market_state", "resume_required",
                "resume_state", "replay_complete", "recovery_required", "tick_event",
            }:
                self.protocol_events.append(payload)
        return super().handle_message(message, local_received_at=local_received_at)


async def wait_until(predicate: Any, *, timeout_seconds: float, label: str) -> None:
    deadline = asyncio.get_running_loop().time() + timeout_seconds
    while asyncio.get_running_loop().time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.1)
    raise RuntimeError(f"timeout_waiting_for:{label}")


async def main() -> None:
    async with httpx.AsyncClient(timeout=15.0) as http:
        health_response = await http.get(f"{BASE_URL}/health")
        health_response.raise_for_status()
        initial_health = health_response.json()
        initial_biquote_states = await fetch_market_states(http)

    if initial_health.get("status") != "ok":
        raise RuntimeError(f"worker_health_not_ok:{initial_health.get('status')}")
    if initial_health.get("service") != "trustmoney-price-hub":
        raise RuntimeError("worker_health_service_mismatch")
    if initial_health.get("provider") != "BiQuote":
        raise RuntimeError("worker_health_provider_mismatch")
    if initial_health.get("feed") not in {"subscribed", "live"}:
        raise RuntimeError(f"worker_upstream_feed_unhealthy:{initial_health.get('feed')}")
    if initial_health.get("symbols") != 7:
        raise RuntimeError(f"worker_symbol_count_invalid:{initial_health.get('symbols')}")

    initial_worker_states = initial_health.get("marketStates", {})
    initial_state_mismatches = {
        symbol: {
            "worker": initial_worker_states.get(symbol),
            "biquote": market_state,
        }
        for symbol, market_state in initial_biquote_states.items()
        if initial_worker_states.get(symbol) != market_state
    }
    if initial_state_mismatches:
        raise RuntimeError(f"worker_biquote_market_state_mismatch:{initial_state_mismatches}")

    print(f"worker_health={json.dumps(initial_health, sort_keys=True)}", flush=True)
    print(f"biquote_market_states={json.dumps(initial_biquote_states, sort_keys=True)}", flush=True)

    engine_token = os.getenv(
        "PRICE_WORKER_ENGINE_TOKEN", os.getenv("TM_PRICE_FEED_TOKEN", "")
    )
    if len(engine_token) < 32:
        raise RuntimeError("price_worker_engine_token_missing_or_too_short")

    state = MarketState(max_age_seconds=QUOTE_MAX_AGE_SECONDS)
    live_tick_counts: Counter[str] = Counter()
    temp_dir = tempfile.TemporaryDirectory(prefix="tm-price-feed-smoke-")
    store = SQLiteStore(Path(temp_dir.name) / "engine-smoke.sqlite3")

    async def persist_tick(
        quote: Any, event_id: str, sequence: int, stream_epoch: int
    ) -> bool:
        if quote.engine_received_at is None:
            raise RuntimeError("engine_receive_timestamp_missing_before_tick_append")
        local_sequence = await asyncio.to_thread(
            store.append_market_tick,
            quote,
            datetime.now(UTC).isoformat(),
            "open",
            event_id,
            sequence,
            stream_epoch,
        )
        if local_sequence is not None:
            live_tick_counts[quote.symbol] += 1
        # append_market_tick returns None only for an exact, already-durable
        # duplicate. It is safe to ACK that event again.
        return True

    price_client = TrackingPriceFeedClient(
        WS_URL,
        state,
        price_feed_token=engine_token,
        source_cursors=store.market_source_cursors,
        on_tick_event=persist_tick,
    )
    await price_client.start()
    connected_seen = False
    handshake_seen = False
    protocol_ready_seen = False
    readiness_started: float | None = None
    longest_ready_window = 0.0
    loop = asyncio.get_running_loop()
    started = loop.time()
    deadline = started + OBSERVATION_SECONDS
    ready_at_end = False
    readiness_at_end: dict[str, object] = {}
    engine_states_at_end: dict[str, str] = {}
    final_health: dict[str, Any] = {}
    final_biquote_states: dict[str, str] = {}
    connected_at_end = False
    handshake_at_end = False

    try:
        while loop.time() < deadline:
            now = loop.time()
            connected_seen = connected_seen or price_client.is_connected
            handshake_seen = handshake_seen or price_client.is_handshaken
            protocol_ready_seen = protocol_ready_seen or price_client.is_protocol_ready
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
        protocol_ready_at_end = price_client.is_protocol_ready
        readiness_at_end = market_readiness(state, price_client)
        ready_at_end = readiness_at_end["ready"] is True
        engine_states_at_end = state.market_states_snapshot()

        async with httpx.AsyncClient(timeout=15.0) as http:
            health_response = await http.get(f"{BASE_URL}/health")
            health_response.raise_for_status()
            final_health = health_response.json()
            final_biquote_states = await fetch_market_states(http)

        open_symbols = sorted(
            symbol for symbol, market_state in final_biquote_states.items()
            if market_state == "open"
        )
        closed_symbols = sorted(
            symbol for symbol, market_state in final_biquote_states.items()
            if market_state == "closed"
        )
        stale_or_missing_open: list[str] = []
        for symbol in open_symbols:
            try:
                state.get_fresh(symbol)
            except (KeyError, ValueError):
                stale_or_missing_open.append(symbol)
            if live_tick_counts[symbol] < 1:
                stale_or_missing_open.append(symbol)

        engine_state_mismatches = {
            symbol: {
                "engine": engine_states_at_end.get(symbol, "unknown"),
                "biquote": market_state,
            }
            for symbol, market_state in final_biquote_states.items()
            if engine_states_at_end.get(symbol, "unknown") != market_state
        }
        worker_state_mismatches = {
            symbol: {
                "worker": final_health.get("marketStates", {}).get(symbol),
                "biquote": market_state,
            }
            for symbol, market_state in final_biquote_states.items()
            if final_health.get("marketStates", {}).get(symbol) != market_state
        }

        print(
            "ENGINE_MIXED_MARKET_SMOKE_RESULT "
            f"connected={connected_seen} handshake={handshake_seen} "
            f"protocol_ready={protocol_ready_seen} protocol_ready_at_end={protocol_ready_at_end} "
            f"connected_at_end={connected_at_end} handshake_at_end={handshake_at_end} "
            f"observed_seconds={loop.time() - started:.1f} "
            f"ready_at_end={ready_at_end} "
            f"longest_ready_window={longest_ready_window:.1f} "
            f"open_symbols={open_symbols} closed_symbols={closed_symbols} "
            f"live_tick_counts={dict(sorted(live_tick_counts.items()))} "
            f"stale_or_missing_open={sorted(set(stale_or_missing_open))} "
            f"engine_state_mismatches={engine_state_mismatches} "
            f"worker_state_mismatches={worker_state_mismatches} "
            f"readiness={readiness_at_end}",
            flush=True,
        )

        if not connected_seen or not handshake_seen or not protocol_ready_seen:
            raise RuntimeError("engine_price_client_never_completed_protocol_v1_resume")
        if not connected_at_end or not handshake_at_end or not protocol_ready_at_end:
            raise RuntimeError("engine_price_client_not_protocol_ready_at_end")
        if final_health.get("feed") not in {"subscribed", "live"}:
            raise RuntimeError(f"worker_feed_unhealthy_at_end:{final_health.get('feed')}")
        if engine_state_mismatches:
            raise RuntimeError(f"engine_market_state_mismatch:{engine_state_mismatches}")
        if worker_state_mismatches:
            raise RuntimeError(f"worker_market_state_mismatch:{worker_state_mismatches}")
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

            await wait_until(
                lambda: any(
                    event.get("type") == "feed_status" and event.get("feed") == "disconnected"
                    for event in price_client.protocol_events
                ),
                timeout_seconds=15.0,
                label="Engine feed_status disconnected",
            )
            disconnected_index = next(
                index for index, event in enumerate(price_client.protocol_events)
                if event.get("type") == "feed_status" and event.get("feed") == "disconnected"
            )
            await wait_until(
                lambda: all(
                    state.market_status(symbol) == "unknown"
                    for symbol in SUPPORTED_SYMBOLS
                ),
                timeout_seconds=5.0,
                label="all Engine market states invalidated",
            )
            print("ENGINE_FEED_DISCONNECT_INVALIDATION_PASS", flush=True)
            await asyncio.sleep(1.0)
            recovered_index = next(
                (
                    index for index, event in enumerate(price_client.protocol_events)
                    if index > disconnected_index
                    and event.get("type") == "feed_status"
                    and event.get("feed") in {"subscribed", "live"}
                ),
                len(price_client.protocol_events),
            )
            unhealthy_window = price_client.protocol_events[
                disconnected_index + 1:recovered_index
            ]
            forbidden_unhealthy_messages = {
                "market_state", "resume_state", "replay_complete", "tick_event"
            }
            if any(
                event.get("type") in forbidden_unhealthy_messages
                for event in unhealthy_window
            ):
                raise RuntimeError("worker_emitted_protocol_state_while_feed_unhealthy")

            await wait_until(
                lambda: any(
                    event.get("type") == "feed_status"
                    and event.get("feed") in {"subscribed", "live"}
                    for event in price_client.protocol_events[disconnected_index + 1:]
                ),
                timeout_seconds=60.0,
                label="Engine feed reconnect status",
            )
            await wait_until(
                lambda: price_client.is_protocol_ready,
                timeout_seconds=60.0,
                label="protocol-v1 replay/recovery resolution",
            )
            await wait_until(
                lambda: all(
                    symbol in price_client.recovery_required_symbols
                    for symbol in SUPPORTED_SYMBOLS
                ),
                timeout_seconds=60.0,
                label="per-symbol recovery-required after upstream continuity gap",
            )
            await wait_until(
                lambda: all(
                    state.market_status(symbol) == final_biquote_states[symbol]
                    for symbol in SUPPORTED_SYMBOLS
                ),
                timeout_seconds=60.0,
                label="Engine market states re-established after reconnect",
            )
            open_after_reconnect = [
                symbol for symbol, market_state in final_biquote_states.items()
                if market_state == "open"
            ]
            if (
                open_after_reconnect
                and market_readiness(state, price_client)["ready"] is True
            ):
                raise RuntimeError(
                    "engine_became_ready_despite_unproven_upstream_continuity"
                )
            recovery_event_indexes = [
                index for index, event in enumerate(price_client.protocol_events)
                if event.get("type") == "recovery_required"
            ]
            if not recovery_event_indexes:
                raise RuntimeError("worker_recovery_required_events_missing")
            recovery_index = max(recovery_event_indexes)
            counts_at_recovery = live_tick_counts.copy()
            await asyncio.sleep(1.0)
            if any(
                live_tick_counts[symbol] > counts_at_recovery[symbol]
                for symbol in SUPPORTED_SYMBOLS
            ):
                raise RuntimeError("worker_sent_new_tick_after_recovery_required")
            if any(
                event.get("type") == "tick_event"
                for event in price_client.protocol_events[recovery_index + 1:]
            ):
                raise RuntimeError("worker_sent_tick_event_after_recovery_required")
            reconnect_report = market_readiness(state, price_client)
            reconnect_states = state.market_states_snapshot()
            if reconnect_states != final_biquote_states:
                raise RuntimeError(f"engine_reconnect_market_state_mismatch:{reconnect_states}")
            print(
                "ENGINE_FEED_RECOVERY_REQUIRED_PASS "
                + json.dumps({
                    "marketStates": reconnect_states,
                    "recoveryRequiredSymbols": price_client.recovery_required_symbols,
                    "durableSourceCursors": store.market_source_cursors(),
                    "readiness": reconnect_report,
                }, sort_keys=True),
                flush=True,
            )
        else:
            print(
                "ENGINE_FEED_DISCONNECT_TEST_SKIPPED: "
                "PRICE_WORKER_TEST_TOKEN secret is not configured.",
                flush=True,
            )
    finally:
        try:
            await price_client.stop()
        finally:
            temp_dir.cleanup()


if __name__ == "__main__":
    asyncio.run(main())

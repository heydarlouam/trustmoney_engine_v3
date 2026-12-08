"""Acceptance probe: speak protocol v1 to a locally running Price Worker.

This is not part of any test suite. It is the closest thing to live acceptance
that can be done without deploying: it connects to `wrangler dev`, performs the
authenticated handshake, sends a first-use `resume` for all seven symbols, and
waits for the full resume/replay handshake of every symbol.

    # terminal 1
    cd trustmoney-price-feed
    npx wrangler dev --port 8790 \
      --var TEST_TOKEN:local-test-token \
      --var PRICE_FEED_TOKEN:local-price-feed-token-0123456789abcd

    # terminal 2
    python scripts/price_feed_local_probe.py

`PRICE_FEED_PROBE_URL` and `PRICE_FEED_PROBE_TOKEN` override the defaults. The
default token is a throwaway local `wrangler dev` value, never a deployment
secret.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

import websockets

URL = os.getenv("PRICE_FEED_PROBE_URL", "ws://127.0.0.1:8790/ws")
TOKEN = os.getenv("PRICE_FEED_PROBE_TOKEN", "local-price-feed-token-0123456789abcd")
SYMBOLS = ["XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"]
REPLAY_DEADLINE_SECONDS = 120.0


def _connect_kwargs() -> dict[str, object]:
    headers = {"Authorization": f"Bearer {TOKEN}"}
    major = int(websockets.__version__.split(".")[0])
    if major >= 14:
        return {"additional_headers": headers}
    return {"extra_headers": headers}


async def main() -> int:
    async with websockets.connect(URL, **_connect_kwargs()) as socket:
        first = json.loads(await asyncio.wait_for(socket.recv(), 20))
        print(
            "FIRST_FRAME",
            json.dumps(
                {
                    "type": first.get("type"),
                    "service": first.get("service"),
                    "provider": first.get("provider"),
                    "protocolVersion": first.get("protocolVersion"),
                    "feed": first.get("feed"),
                    "prices": len(first.get("prices", {})),
                    "marketStates": len(first.get("marketStates", {})),
                },
                sort_keys=True,
            ),
        )

        cursors = {symbol: {"sequence": 0, "streamEpoch": 0} for symbol in SYMBOLS}
        await socket.send(
            json.dumps({"type": "resume", "protocolVersion": 1, "cursors": cursors})
        )

        counts: dict[str, int] = {}
        resume_states: dict[str, dict[str, object]] = {}
        replay_complete: dict[str, dict[str, object]] = {}
        ticks: dict[str, int] = {}
        printed_ticks = 0
        protocol_errors: list[dict[str, object]] = []

        loop = asyncio.get_running_loop()
        deadline = loop.time() + REPLAY_DEADLINE_SECONDS
        while loop.time() < deadline and len(replay_complete) < len(SYMBOLS):
            try:
                message = json.loads(await asyncio.wait_for(socket.recv(), 5))
            except asyncio.TimeoutError:
                continue
            kind = str(message.get("type"))
            counts[kind] = counts.get(kind, 0) + 1

            if kind == "resume_state":
                resume_states[str(message.get("symbol"))] = message
            elif kind == "replay_complete":
                replay_complete[str(message.get("symbol"))] = message
            elif kind == "tick_event":
                symbol = str(message.get("symbol"))
                ticks[symbol] = ticks.get(symbol, 0) + 1
                if printed_ticks < 5:
                    printed_ticks += 1
                    print(
                        "TICK_EVENT",
                        json.dumps(
                            {
                                "symbol": symbol,
                                "sequence": message.get("sequence"),
                                "streamEpoch": message.get("streamEpoch"),
                                "eventId": message.get("eventId"),
                                "marketState": message.get("marketState"),
                            },
                            sort_keys=True,
                        ),
                    )
            elif kind == "protocol_error":
                protocol_errors.append(message)

    print("FRAME_COUNTS", json.dumps(counts, sort_keys=True))
    print("RESUME_STATES", json.dumps(sorted(resume_states), sort_keys=True))
    print("REPLAY_COMPLETE", json.dumps(sorted(replay_complete), sort_keys=True))
    print("TICKS_PER_SYMBOL", json.dumps(ticks, sort_keys=True))
    if resume_states:
        print(
            "RESUME_STATE_SAMPLE",
            json.dumps(resume_states[sorted(resume_states)[0]], sort_keys=True),
        )
    if replay_complete:
        print(
            "REPLAY_COMPLETE_SAMPLE",
            json.dumps(replay_complete[sorted(replay_complete)[0]], sort_keys=True),
        )
    if protocol_errors:
        print("PROTOCOL_ERRORS", json.dumps(protocol_errors, sort_keys=True))

    # `replay_complete` must echo the exact watermark and epoch announced by the
    # matching `resume_state`; the Engine rejects a mismatch.
    watermark_echo_mismatch = [
        symbol
        for symbol, complete in replay_complete.items()
        if symbol in resume_states
        and (
            complete.get("highWatermark") != resume_states[symbol].get("highWatermark")
            or complete.get("streamEpoch") != resume_states[symbol].get("streamEpoch")
        )
    ]
    if watermark_echo_mismatch:
        print("WATERMARK_ECHO_MISMATCH", json.dumps(watermark_echo_mismatch))

    ok = (
        first.get("protocolVersion") == 1
        and first.get("service") == "trustmoney-price-hub"
        and len(resume_states) == len(SYMBOLS)
        and len(replay_complete) == len(SYMBOLS)
        and not watermark_echo_mismatch
        and not protocol_errors
    )
    print("PROBE_RESULT", "PASS" if ok else "INCOMPLETE")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

"""Cross-language conformance check: Price Worker frames -> real Engine parser.

This is a verification harness, not part of the pytest suite: it proves that the
frames the Cloudflare Worker actually builds are accepted by the Engine's real
`PriceFeedClient` (protocol v1), without a network, a Worker deployment or a
Supabase connection.

Produce the frames with the Worker repository:

    # in trustmoney-price-feed
    node --experimental-strip-types conformance/emit_frames.ts frames.json

then validate them here:

    # in trustmoney_engine_v3
    python conformance/check_engine.py ../trustmoney-price-feed/frames.json
"""

from __future__ import annotations

import asyncio
import json
import sys

from trustmoney_engine.marketdata.price_feed import PriceFeedClient
from trustmoney_engine.marketdata.state import MarketState

SYMBOLS = ["XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"]


def main(path: str) -> None:
    with open(path, encoding="utf-8") as handle:
        frames: dict[str, str] = json.load(handle)

    cursors: dict[str, dict[str, int]] = {
        symbol: {"sequence": 0, "streamEpoch": 0} for symbol in SYMBOLS
    }
    persisted: list[tuple[str, int, int]] = []
    replayed: list[str] = []
    market_state_events: list[tuple[str, str]] = []

    def persist(quote: object, event_id: str, sequence: int, epoch: int) -> bool:
        del quote
        persisted.append((event_id, sequence, epoch))
        # The Engine persists the cursor with the tick in one transaction.
        cursors["XAUUSD"] = {"sequence": sequence, "streamEpoch": epoch}
        return True

    async def on_replay_complete(symbol: str) -> None:
        replayed.append(symbol)

    state = MarketState(5.0)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        state,
        price_feed_token="x" * 32,
        source_cursors=lambda: cursors,
        on_tick_event=persist,
        on_market_state=lambda symbol, status: market_state_events.append(
            (symbol, status)
        ),
        on_replay_complete=on_replay_complete,
    )

    assert client.handle_message(frames["connected"]) is True, "handshake rejected"
    assert client.is_handshaken, "client not handshaken"
    assert state.market_status("XAUUSD") == "open", "handshake open state lost"
    assert state.market_status("BTCUSD") == "closed", "handshake closed state lost"

    client.handle_message(frames["resume_state"])
    assert "XAUUSD" in client._resume_state_symbols, "resume_state not registered"

    client.handle_message(frames["tick_event"])
    asyncio.run(client._flush_quote_callbacks())
    assert persisted == [("1:XAUUSD:1", 1, 1)], f"tick_event not persisted: {persisted}"
    assert client._pending_acks, "no ack queued after a durable append"
    assert client._pending_acks[0]["sequence"] == 1

    client.handle_message(frames["replay_complete"])
    asyncio.run(client._flush_quote_callbacks())
    assert replayed == ["XAUUSD"], f"replay_complete not honoured: {replayed}"
    assert client.is_protocol_ready is False, "six symbols were never resumed"

    client.handle_message(frames["market_state"])
    assert state.market_status("BTCUSD") == "closed"

    client.handle_message(frames["feed_status"])
    assert state.market_status("XAUUSD") == "unknown", "feed status did not invalidate"

    client.handle_message(frames["recovery_required"])
    assert "XAGUSD" in client.recovery_required_symbols, "recovery_required ignored"

    # Control frames must be tolerated, never fatal.
    client.handle_message(frames["resume_required"])
    client.handle_message(frames["ack_confirmed"])

    print("CONFORMANCE_OK")
    print("persisted:", persisted)
    print("replayed:", replayed)
    print("market_state_events:", market_state_events)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: check_engine.py <frames.json>")
    main(sys.argv[1])

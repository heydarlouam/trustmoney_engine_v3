"""Cross-language conformance: Price Worker frames must satisfy the real client.

`conformance/frames.json` is produced by the Price Worker repository from its
own frame builders:

    node --experimental-strip-types conformance/emit_frames.ts frames.json

The same frames are also validated by `conformance/check_engine.py`; this test
makes that check part of the Engine suite so the contract cannot silently drift
back to an incompatible shape.

Refresh the fixture after any frame change in either repository.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from trustmoney_engine.marketdata.price_feed import PriceFeedClient
from trustmoney_engine.marketdata.state import MarketState

FRAMES_PATH = Path(__file__).resolve().parents[1] / "conformance" / "frames.json"
SYMBOLS = ["XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"]


def _load_frames() -> dict[str, str]:
    return json.loads(FRAMES_PATH.read_text(encoding="utf-8"))


def test_worker_frames_are_accepted_by_the_real_client() -> None:
    frames = _load_frames()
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

    assert client.handle_message(frames["connected"]) is True
    assert client.is_handshaken
    assert state.market_status("XAUUSD") == "open"
    assert state.market_status("BTCUSD") == "closed"

    client.handle_message(frames["resume_state"])
    client.handle_message(frames["tick_event"])
    asyncio.run(client._flush_quote_callbacks())
    assert persisted == [("1:XAUUSD:1", 1, 1)]
    assert client._pending_acks
    assert client._pending_acks[0]["sequence"] == 1

    client.handle_message(frames["replay_complete"])
    asyncio.run(client._flush_quote_callbacks())
    assert replayed == ["XAUUSD"]
    assert client.is_protocol_ready is False

    client.handle_message(frames["market_state"])
    assert state.market_status("BTCUSD") == "closed"

    client.handle_message(frames["feed_status"])
    assert state.market_status("XAUUSD") == "unknown"

    client.handle_message(frames["recovery_required"])
    assert "XAGUSD" in client.recovery_required_symbols

    # Control frames must be tolerated, never fatal.
    client.handle_message(frames["resume_required"])
    client.handle_message(frames["ack_confirmed"])

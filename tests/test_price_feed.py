from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.marketdata import price_feed as price_feed_module
from trustmoney_engine.marketdata.price_feed import (
    SUPPORTED_SYMBOLS,
    PriceFeedClient,
    PriceFeedPayloadError,
    parse_tick_event_payload,
    parse_tick_payload,
)
from trustmoney_engine.marketdata.readiness import market_readiness
from trustmoney_engine.marketdata.state import MarketState


def tick(symbol: str = "ETHUSD", received: str = "2026-12-05T02:32:56.693Z") -> dict[str, object]:
    return {
        "type": "tick",
        "marketState": "open",
        "symbol": symbol,
        "bid": 1387.47,
        "ask": 1389.57,
        "mid": 1388.52,
        "timestamp": "2026-12-05T02:32:56Z",
        "receivedAt": received,
        "source": "BiQuote",
    }


def test_parse_worker_tick_preserves_decimal_values_and_timestamps() -> None:
    payload = json.dumps(tick(), separators=(",", ":"))
    decoded = json.loads(payload, parse_float=Decimal, parse_int=Decimal)
    quote = parse_tick_payload(decoded)
    assert quote.symbol == "ETHUSD"
    assert quote.bid == Decimal("1387.47")
    assert quote.ask == Decimal("1389.57")
    assert quote.mid == Decimal("1388.52")
    assert quote.timestamp == datetime(2026, 12, 5, 2, 32, 56, tzinfo=UTC)
    assert quote.received_at == datetime(2026, 12, 5, 2, 32, 56, 693000, tzinfo=UTC)
    assert quote.source == "BiQuote"


@pytest.mark.parametrize("field,value", [
    ("source", "OtherFeed"),
    ("symbol", "UNKNOWN"),
    ("bid", True),
    ("mid", 2000.0),
    ("receivedAt", "2026-12-05T02:32:56"),
])
def test_parser_rejects_invalid_worker_tick(field: str, value: object) -> None:
    payload = tick()
    payload[field] = value
    decoded = json.loads(json.dumps(payload), parse_float=Decimal, parse_int=Decimal)
    with pytest.raises(PriceFeedPayloadError):
        parse_tick_payload(decoded)


def test_market_state_freshness_uses_engine_receive_clock_not_worker_clock() -> None:
    quote = parse_tick_payload(json.loads(json.dumps(tick()), parse_float=Decimal, parse_int=Decimal))
    state = MarketState(max_age_seconds=5)
    local_received = datetime(2026, 12, 5, 2, 32, 56, 700000, tzinfo=UTC)
    assert state.update(quote, local_received_at=local_received)
    fresh = state.get_fresh("ETHUSD", now=local_received + timedelta(seconds=4))
    assert fresh == replace(quote, engine_received_at=local_received)
    assert fresh.engine_received_at == local_received
    with pytest.raises(ValueError, match="quote_stale"):
        state.get_fresh("ETHUSD", now=local_received + timedelta(seconds=6))


def test_market_state_rejects_out_of_order_worker_received_at() -> None:
    state = MarketState(max_age_seconds=5)
    first = tick(received="2026-12-05T02:32:56.693Z")
    second = tick(received="2026-12-05T02:32:56.593Z")
    first_quote = parse_tick_payload(json.loads(json.dumps(first), parse_float=Decimal, parse_int=Decimal))
    second_quote = parse_tick_payload(json.loads(json.dumps(second), parse_float=Decimal, parse_int=Decimal))
    local_now = datetime(2026, 12, 5, 2, 32, 57, tzinfo=UTC)
    assert state.update(first_quote, local_received_at=local_now)
    assert not state.update(second_quote, local_received_at=local_now + timedelta(milliseconds=10))
    stored = state.snapshot()["ETHUSD"]
    assert stored == replace(first_quote, engine_received_at=local_now)


def test_client_requires_exact_worker_handshake_identity() -> None:
    client = PriceFeedClient("wss://example.invalid/ws", MarketState(5))
    invalid = json.dumps({"type": "connected", "service": "wrong", "provider": "BiQuote"})
    valid = json.dumps({"type": "connected", "service": "trustmoney-price-hub", "provider": "BiQuote"})
    assert not client.handle_message(invalid)
    assert not client.is_handshaken
    assert client.handle_message(valid)
    assert client.is_handshaken


def test_market_readiness_requires_transport_handshake_and_fresh_open_market() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client._connected = True
    assert market_readiness(state, client)["status"] == "awaiting_handshake"
    handshake = json.dumps({"type": "connected", "service": "trustmoney-price-hub", "provider": "BiQuote"})
    assert client.handle_message(handshake)
    assert market_readiness(state, client)["status"] == "unknown_market_states"
    symbols = ("XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30")
    now = datetime.now(UTC)
    for symbol in symbols:
        payload = tick(symbol=symbol, received=now.isoformat())
        quote = parse_tick_payload(json.loads(json.dumps(payload), parse_float=Decimal, parse_int=Decimal))
        state.update(quote, local_received_at=now)
    assert market_readiness(state, client) == {
        "ready": True,
        "status": "ready",
        "missing_symbols": [],
        "stale_symbols": [],
        "closed_symbols": [],
        "unknown_market_state_symbols": [],
        "recovery_required_symbols": [],
    }


def test_client_publishes_only_accepted_quotes_with_engine_receive_time() -> None:
    received = []
    client = PriceFeedClient(
        "wss://example.invalid/ws", MarketState(5), clock=lambda: datetime.now(UTC),
        on_quote=received.append,
    )
    handshake = json.dumps({"type": "connected", "service": "trustmoney-price-hub", "provider": "BiQuote"})
    assert client.handle_message(handshake)
    assert not client.handle_message(json.dumps(tick()))
    assert len(received) == 1
    assert received[0].symbol == "ETHUSD"
    assert received[0].engine_received_at is not None


def test_closed_market_retains_last_quote_but_disables_fresh_execution() -> None:
    state = MarketState(max_age_seconds=5)
    first = parse_tick_payload(
        json.loads(json.dumps(tick()), parse_float=Decimal, parse_int=Decimal)
    )
    local_now = datetime(2026, 12, 5, 2, 32, 57, tzinfo=UTC)
    assert state.update(first, local_received_at=local_now)
    closed_at = local_now + timedelta(seconds=1)
    assert state.set_market_state("ETHUSD", "closed", checked_at=closed_at)
    assert state.market_status("ETHUSD") == "closed"
    assert state.get_last_valid("ETHUSD") == replace(first, engine_received_at=local_now)
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("ETHUSD", now=closed_at + timedelta(seconds=100))


def test_market_state_message_updates_status_without_discarding_quote() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    quote = parse_tick_payload(
        json.loads(json.dumps(tick()), parse_float=Decimal, parse_int=Decimal)
    )
    local_now = datetime(2026, 12, 5, 2, 32, 57, tzinfo=UTC)
    assert state.update(quote, local_received_at=local_now)
    message = {
        "type": "market_state",
        "symbol": "ETHUSD",
        "marketState": "closed",
        "checkedAt": "2026-12-05T02:32:58Z",
        "source": "BiQuote",
    }
    assert not client.handle_message(json.dumps(message))
    assert state.market_status("ETHUSD") == "closed"
    assert state.get_last_valid("ETHUSD").bid == quote.bid
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("ETHUSD", now=local_now + timedelta(seconds=2))


def test_tick_payload_requires_open_market_state() -> None:
    payload = tick()
    payload["marketState"] = "closed"
    decoded = json.loads(json.dumps(payload), parse_float=Decimal, parse_int=Decimal)
    with pytest.raises(PriceFeedPayloadError, match="tick_market_must_be_open"):
        parse_tick_payload(decoded)


def test_handshake_restores_closed_market_state() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": "2026-12-05T02:32:58Z",
                "source": "BiQuote",
            }
        },
    }
    assert client.handle_message(json.dumps(handshake))
    assert state.market_status("XAUUSD") == "closed"

def test_handshake_unknown_market_state_is_preserved_fail_closed() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "marketStates": {
            "US30": {
                "marketState": "unknown",
                "checkedAt": "2026-12-05T02:32:58Z",
                "source": "BiQuote",
            }
        },
    }
    assert client.handle_message(json.dumps(handshake))
    assert state.market_status("US30") == "unknown"


def test_handshake_restores_cached_closed_quote_for_valuation_only() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    cached = tick(symbol="XAUUSD", received="2026-12-05T02:30:00Z")
    cached["marketState"] = "closed"
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": "2026-12-05T02:32:58Z",
                "source": "BiQuote",
            }
        },
        "prices": {"XAUUSD": cached},
    }
    assert client.handle_message(json.dumps(handshake))
    assert state.market_status("XAUUSD") == "closed"
    assert state.get_last_valid("XAUUSD").bid == Decimal("1387.47")
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("XAUUSD", now=datetime(2026, 12, 5, 2, 33, 0, tzinfo=UTC))


def test_market_readiness_reports_closed_symbols_without_calling_them_stale() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client._connected = True
    handshake = json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
    })
    assert client.handle_message(handshake)
    now = datetime.now(UTC)
    for symbol in ("XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"):
        state.set_market_state(symbol, "closed" if symbol == "XAUUSD" else "open",
                               checked_at=now)
        if symbol != "XAUUSD":
            payload = tick(symbol=symbol, received=(now + timedelta(seconds=1)).isoformat())
            quote = parse_tick_payload(
                json.loads(json.dumps(payload), parse_float=Decimal, parse_int=Decimal)
            )
            state.update(quote, local_received_at=now)
    report = market_readiness(state, client)
    assert report["ready"] is True
    assert report["status"] == "ready"
    assert report["closed_symbols"] == ["XAUUSD"]
    assert report["stale_symbols"] == []


def test_handshake_publishes_restored_closed_quote_for_durable_valuation() -> None:
    restored_quotes = []
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient(
        "wss://example.invalid/ws", state, on_quote=restored_quotes.append
    )
    cached = tick(symbol="XAUUSD", received="2026-12-05T02:30:00Z")
    cached["marketState"] = "closed"
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": "2026-12-05T02:32:58Z",
                "source": "BiQuote",
            }
        },
        "prices": {"XAUUSD": cached},
    }

    assert client.handle_message(json.dumps(handshake))
    assert len(restored_quotes) == 1
    assert restored_quotes[0].symbol == "XAUUSD"
    assert restored_quotes[0].engine_received_at is None



def test_feed_disconnect_invalidates_market_state_but_preserves_last_quote() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=2)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = tick(symbol="XAUUSD", received=old.isoformat())
    cached["marketState"] = "closed"
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": (old + timedelta(seconds=1)).isoformat(),
                "source": "BiQuote",
            }
        },
        "prices": {"XAUUSD": cached},
        "timestamp": (old + timedelta(seconds=2)).isoformat(),
    }

    assert client.handle_message(json.dumps(handshake))
    assert state.market_status("XAUUSD") == "closed"
    assert state.get_last_valid("XAUUSD").received_at == old

    disconnected_at = now
    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "disconnected",
        "timestamp": disconnected_at.isoformat(),
    }))

    assert state.market_status("XAUUSD") == "unknown"
    assert state.snapshot()["XAUUSD"].received_at == old
    with pytest.raises(ValueError, match="last_known_quote_only_available_for_closed_market"):
        state.get_last_valid("XAUUSD")
    with pytest.raises(ValueError, match="market_state_unavailable"):
        state.get_fresh("XAUUSD", now=now)


def test_stale_closed_state_cannot_override_newer_feed_disconnect() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    }))
    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "disconnected",
        "timestamp": now.isoformat(),
    }))
    client.handle_message(json.dumps({
        "type": "market_state",
        "symbol": "XAUUSD",
        "marketState": "closed",
        "checkedAt": (now - timedelta(milliseconds=1)).isoformat(),
        "source": "BiQuote",
    }))
    assert state.market_status("XAUUSD") == "unknown"


def test_subscribed_feed_reestablishes_closed_market_after_status_refresh() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=1)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = tick(symbol="XAUUSD", received=old.isoformat())
    cached["marketState"] = "closed"
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": (old + timedelta(seconds=1)).isoformat(),
                "source": "BiQuote",
            }
        },
        "prices": {"XAUUSD": cached},
        "timestamp": (old + timedelta(seconds=2)).isoformat(),
    }
    assert client.handle_message(json.dumps(handshake))
    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "disconnected",
        "timestamp": now.isoformat(),
    }))
    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "subscribed",
        "timestamp": (now + timedelta(seconds=1)).isoformat(),
    }))
    assert state.market_status("XAUUSD") == "unknown"

    client.handle_message(json.dumps({
        "type": "market_state",
        "symbol": "XAUUSD",
        "marketState": "closed",
        "checkedAt": (now + timedelta(seconds=2)).isoformat(),
        "source": "BiQuote",
    }))
    assert state.market_status("XAUUSD") == "closed"
    assert state.get_last_valid("XAUUSD").received_at == old


def test_feed_live_status_alone_does_not_open_symbols_without_live_ticks() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "disconnected",
        "timestamp": now.isoformat(),
    }))
    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "live",
        "timestamp": (now + timedelta(seconds=1)).isoformat(),
    }))
    assert state.market_status("XAUUSD") == "unknown"
    with pytest.raises(ValueError, match="market_state_unavailable"):
        state.get_fresh("XAUUSD", now=now + timedelta(seconds=2))


def test_closed_tick_is_ignored_while_upstream_feed_is_disconnected() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(minutes=10)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "disconnected",
        "timestamp": old.isoformat(),
    }))
    cached = tick(symbol="XAUUSD", received=old.isoformat())
    cached["marketState"] = "closed"
    client.handle_message(json.dumps(cached))
    assert state.market_status("XAUUSD") == "unknown"
    assert "XAUUSD" not in state.snapshot()



def test_first_live_tick_is_accepted_when_open_state_has_same_timestamp() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    }))
    payload = tick(symbol="BTCUSD", received=now.isoformat())
    quote = parse_tick_payload(
        json.loads(json.dumps(payload), parse_float=Decimal, parse_int=Decimal)
    )
    assert state.set_market_state("BTCUSD", "open", checked_at=quote.received_at)
    assert not client.handle_message(json.dumps(payload), local_received_at=now)
    assert state.get_fresh("BTCUSD", now=now).received_at == quote.received_at


def test_one_fresh_open_symbol_is_ready_while_other_symbols_are_unknown() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    client._connected = True
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    }))
    payload = tick(symbol="BTCUSD", received=now.isoformat())
    assert not client.handle_message(json.dumps(payload), local_received_at=now)

    report = market_readiness(state, client)
    assert report["ready"] is True
    assert report["status"] == "ready"
    assert report["missing_symbols"] == []
    assert report["stale_symbols"] == []
    assert report["unknown_market_state_symbols"] == [
        "ETHUSD", "UKOIL", "US30", "USOIL", "XAGUSD", "XAUUSD"
    ]


def test_feed_status_without_timestamp_is_ignored() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
        "marketStates": {
            "BTCUSD": {
                "marketState": "open",
                "checkedAt": now.isoformat(),
                "source": "BiQuote",
            }
        },
    }))
    client.handle_message(json.dumps({"type": "feed_status", "feed": "disconnected"}))
    assert state.market_status("BTCUSD") == "open"



def test_subscribed_handshake_restores_closed_cache_without_freshness() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=8)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = tick(symbol="XAUUSD", received=old.isoformat())
    cached["marketState"] = "closed"
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": (now - timedelta(seconds=1)).isoformat(),
                "source": "BiQuote",
            }
        },
        "prices": {"XAUUSD": cached},
        "timestamp": now.isoformat(),
    }

    assert client.handle_message(json.dumps(handshake))
    assert state.market_status("XAUUSD") == "closed"
    assert state.get_last_valid("XAUUSD").received_at == old
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("XAUUSD", now=now)


def test_stale_open_symbol_does_not_block_another_fresh_market_readiness() -> None:
    now = datetime.now(UTC)
    stale_at = now - timedelta(seconds=10)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    client._connected = True
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    }))
    stale_payload = tick(symbol="XAUUSD", received=stale_at.isoformat())
    state.update(
        parse_tick_payload(
            json.loads(json.dumps(stale_payload), parse_float=Decimal, parse_int=Decimal)
        ),
        local_received_at=stale_at,
    )
    fresh_payload = tick(symbol="BTCUSD", received=now.isoformat())
    client.handle_message(json.dumps(fresh_payload), local_received_at=now)

    report = market_readiness(state, client)
    assert report["ready"] is True
    assert report["status"] == "ready"
    assert report["stale_symbols"] == ["XAUUSD"]
    assert report["unknown_market_state_symbols"] == [
        "ETHUSD", "UKOIL", "US30", "USOIL", "XAGUSD"
    ]



def test_open_handshake_snapshot_does_not_create_a_fresh_executable_quote() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=3)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached_open = tick(symbol="BTCUSD", received=old.isoformat())
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
        "marketStates": {
            "BTCUSD": {
                "marketState": "open",
                "checkedAt": (now - timedelta(seconds=1)).isoformat(),
                "source": "BiQuote",
            }
        },
        "prices": {"BTCUSD": cached_open},
        "timestamp": now.isoformat(),
    }

    assert client.handle_message(json.dumps(handshake))
    assert state.market_status("BTCUSD") == "open"
    assert "BTCUSD" not in state.snapshot()
    with pytest.raises(KeyError, match="quote_missing"):
        state.get_fresh("BTCUSD", now=now)


def test_first_fresh_tick_after_reconnect_reopens_and_marks_from_current_price() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=1)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = tick(symbol="XAUUSD", received=old.isoformat())
    cached["marketState"] = "closed"
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": (old + timedelta(seconds=1)).isoformat(),
                "source": "BiQuote",
            }
        },
        "prices": {"XAUUSD": cached},
        "timestamp": (old + timedelta(seconds=2)).isoformat(),
    }
    assert client.handle_message(json.dumps(handshake))
    assert state.market_status("XAUUSD") == "closed"

    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "disconnected",
        "timestamp": now.isoformat(),
    }))
    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "subscribed",
        "timestamp": (now + timedelta(seconds=1)).isoformat(),
    }))
    assert state.market_status("XAUUSD") == "unknown"

    reopen_at = now + timedelta(seconds=2)
    client.handle_message(json.dumps({
        "type": "market_state",
        "symbol": "XAUUSD",
        "marketState": "open",
        "checkedAt": reopen_at.isoformat(),
        "source": "BiQuote",
    }))
    fresh_payload = tick(
        symbol="XAUUSD",
        received=reopen_at.isoformat(),
    )
    client.handle_message(
        json.dumps(fresh_payload),
        local_received_at=reopen_at,
    )

    fresh = state.get_fresh("XAUUSD", now=reopen_at)
    assert fresh.received_at == reopen_at
    assert fresh.bid == Decimal("1387.47")
    assert fresh.engine_received_at == reopen_at

def test_async_quote_callback_is_flushed_before_websocket_receive_continues() -> None:
    received: list[MarketQuote] = []

    async def persist_quote(quote: MarketQuote) -> None:
        await asyncio.sleep(0)
        received.append(quote)

    now = datetime.now(UTC)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        clock=lambda: now,
        on_quote=persist_quote,
    )
    handshake = json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    })
    assert client.handle_message(handshake)
    assert not client.handle_message(
        json.dumps(tick(received=now.isoformat())),
        local_received_at=now,
    )
    assert received == []

    asyncio.run(client._flush_quote_callbacks())

    assert len(received) == 1
    assert received[0].symbol == "ETHUSD"
    assert received[0].engine_received_at == now


def test_unexpected_websocket_disconnect_marks_all_symbols_feed_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    notified: list[tuple[str, str]] = []

    class FakeWebSocket:
        async def __aiter__(self):
            yield json.dumps({
                "type": "connected",
                "service": "trustmoney-price-hub",
                "provider": "BiQuote",
                "feed": "live",
            })
            raise OSError("connection_lost")

    class FakeConnection:
        async def __aenter__(self) -> FakeWebSocket:
            return FakeWebSocket()

        async def __aexit__(self, *_args: object) -> bool:
            return False

    def fake_connect(_url: str, **_kwargs: object) -> FakeConnection:
        return FakeConnection()

    monkeypatch.setattr(price_feed_module, "connect", fake_connect)

    async def notify_market_state(symbol: str, status: str) -> None:
        notified.append((symbol, status))

    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        on_market_state=notify_market_state,
        backoff_initial=10,
    )

    async def run() -> None:
        await client.start()
        for _ in range(100):
            if len(notified) >= 7:
                break
            await asyncio.sleep(0.01)
        await client.stop()

    asyncio.run(run())

    unavailable = {symbol for symbol, status in notified if status == "unknown"}
    assert unavailable == {"XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"}

def test_async_market_state_callback_is_flushed_for_symbol_lane_wakeup() -> None:
    received: list[tuple[str, str]] = []

    async def notify_market_state(symbol: str, status: str) -> None:
        await asyncio.sleep(0)
        received.append((symbol, status))

    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        on_market_state=notify_market_state,
    )
    handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
        "marketStates": {
            "XAUUSD": {
                "marketState": "closed",
                "checkedAt": "2026-12-05T02:32:58Z",
                "source": "BiQuote",
            }
        },
    }

    assert client.handle_message(json.dumps(handshake))
    assert received == []
    asyncio.run(client._flush_quote_callbacks())

    assert received == [("XAUUSD", "closed")]



def test_parse_protocol_v1_tick_event_preserves_source_identity() -> None:
    payload = tick()
    payload.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "worker-event-1251",
        "sequence": 1251,
        "streamEpoch": 4,
    })
    decoded = json.loads(
        json.dumps(payload), parse_float=Decimal, parse_int=Decimal
    )

    quote, event_id, sequence, stream_epoch = parse_tick_event_payload(decoded)

    assert quote.symbol == "ETHUSD"
    assert quote.bid == Decimal("1387.47")
    assert event_id == "worker-event-1251"
    assert sequence == 1251
    assert stream_epoch == 4


def test_protocol_v1_requires_versioned_handshake_and_builds_durable_resume() -> None:
    class FakeSocket:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, value: str) -> None:
            self.sent.append(value)

    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        source_cursors=lambda: {
            symbol: {"sequence": 12 if symbol == "XAUUSD" else 0,
                     "streamEpoch": 3 if symbol == "XAUUSD" else 0}
            for symbol in price_feed_module.SUPPORTED_SYMBOLS
        },
    )
    legacy_handshake = {
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
    }
    assert not client.handle_message(json.dumps(legacy_handshake))
    assert not client.is_handshaken

    protocol_handshake = {**legacy_handshake, "protocolVersion": 1, "feed": "subscribed"}
    assert client.handle_message(json.dumps(protocol_handshake))
    assert client.is_handshaken
    assert not client.is_protocol_ready

    socket = FakeSocket()
    asyncio.run(client._send_protocol_messages(socket))
    assert len(socket.sent) == 1
    resume = json.loads(socket.sent[0])
    assert resume["type"] == "resume"
    assert resume["protocolVersion"] == 1
    assert resume["cursors"]["XAUUSD"] == {"sequence": 12, "streamEpoch": 3}


def test_tick_event_ack_is_queued_only_after_durable_callback_finishes() -> None:
    persisted: list[tuple[str, int, int]] = []

    async def persist(
        quote: MarketQuote, event_id: str, sequence: int, stream_epoch: int
    ) -> bool:
        await asyncio.sleep(0)
        persisted.append((event_id, sequence, stream_epoch))
        return True

    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        source_cursors=lambda: {
            "ETHUSD": {
                "sequence": persisted[-1] if persisted else 0,
                "streamEpoch": 1 if persisted else 0,
            }
        },
        on_tick_event=persist,
    )
    handshake = {
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }
    assert client.handle_message(json.dumps(handshake))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 1,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": False,
    }))

    event = tick()
    event.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "worker-event-1",
        "sequence": 1,
        "streamEpoch": 1,
    })
    assert not client.handle_message(json.dumps(event))
    assert persisted == []
    assert client._pending_acks == []

    asyncio.run(client._flush_quote_callbacks())

    assert persisted == [("worker-event-1", 1, 1)]
    assert client._pending_acks == [{
        "type": "ack",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "sequence": 1,
        "streamEpoch": 1,
        "eventId": "worker-event-1",
    }]


def test_protocol_readiness_allows_one_recovery_required_symbol_without_stopping_others() -> None:
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
    )
    handshake = {
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }
    assert client.handle_message(json.dumps(handshake))

    for symbol in price_feed_module.SUPPORTED_SYMBOLS:
        client.handle_message(json.dumps({
            "type": "resume_state",
            "protocolVersion": 1,
            "symbol": symbol,
            "acknowledgedSequence": 0,
            "highWatermark": 0,
            "earliestRetainedSequence": 1,
            "streamEpoch": 1,
            "recoveryRequired": symbol == "XAUUSD",
            "recoveryReason": "worker_retention_gap" if symbol == "XAUUSD" else None,
        }))
        if symbol != "XAUUSD":
            client.handle_message(json.dumps({
                "type": "replay_complete",
                "protocolVersion": 1,
                "symbol": symbol,
                "highWatermark": 0,
                "streamEpoch": 1,
                "recoveryRequired": False,
            }))

    client.handle_message(json.dumps({
        "type": "recovery_required",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "reason": "worker_retention_gap",
        "highWatermark": 0,
    }))

    assert client.is_protocol_ready
    assert client.recovery_required_symbols == {"XAUUSD": "worker_retention_gap"}


def test_replayed_tick_is_not_used_as_live_quote_until_replay_complete() -> None:
    persisted: list[int] = []

    async def persist(
        quote: MarketQuote, event_id: str, sequence: int, stream_epoch: int
    ) -> bool:
        persisted.append(sequence)
        return True

    state = MarketState(5)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        state,
        price_feed_token="x" * 32,
        on_tick_event=persist,
        source_cursors=lambda: {
            "ETHUSD": {"sequence": 1, "streamEpoch": 1},
        },
    )
    handshake = {
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }
    assert client.handle_message(json.dumps(handshake))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 1,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": False,
    }))

    first = tick(received="2026-12-05T02:32:56.693Z")
    first.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "replayed-1",
        "sequence": 1,
        "streamEpoch": 1,
    })
    client.handle_message(json.dumps(first))
    asyncio.run(client._flush_quote_callbacks())

    assert persisted == [1]
    assert state.snapshot() == {}

    client.handle_message(json.dumps({
        "type": "replay_complete",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "highWatermark": 1,
        "streamEpoch": 1,
        "recoveryRequired": False,
    }))

    second = tick(received="2026-12-05T02:32:57.693Z")
    second.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "live-2",
        "sequence": 2,
        "streamEpoch": 1,
    })
    client.handle_message(json.dumps(second))
    asyncio.run(client._flush_quote_callbacks())

    assert persisted == [1, 2]
    assert state.snapshot()["ETHUSD"].received_at == datetime(
        2026, 12, 5, 2, 32, 57, 693000, tzinfo=UTC
    )


def test_market_readiness_excludes_recovery_required_symbols_but_keeps_healthy_lanes() -> None:
    now = datetime.now(UTC)
    state = MarketState(5)
    for symbol in ("XAUUSD", "BTCUSD"):
        state.set_market_state(
            symbol, "open", checked_at=now - timedelta(seconds=1)
        )
        quote = MarketQuote(
            symbol=symbol,
            bid=Decimal(100),
            ask=Decimal(101),
            timestamp=now,
            received_at=now,
        )
        assert state.update(quote, local_received_at=now)

    client = PriceFeedClient("wss://example.invalid/ws", state)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    }))
    client._connected = True
    client._recovery_required_symbols = {"XAUUSD": "worker_retention_gap"}

    report = market_readiness(state, client)
    assert report["ready"] is True
    assert report["recovery_required_symbols"] == ["XAUUSD"]

    client._recovery_required_symbols = {
        "XAUUSD": "worker_retention_gap",
        "BTCUSD": "upstream_feed_disconnected",
    }
    blocked = market_readiness(state, client)
    assert blocked["ready"] is False
    assert blocked["status"] == "recovery_required"


def test_tick_event_is_rejected_after_symbol_recovery_required() -> None:
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        on_tick_event=lambda quote, event_id, sequence, epoch: True,
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 0,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": True,
        "recoveryReason": "worker_retention_gap",
    }))
    client.handle_message(json.dumps({
        "type": "recovery_required",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "reason": "worker_retention_gap",
        "highWatermark": 0,
    }))

    event = tick()
    event.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "after-recovery",
        "sequence": 1,
        "streamEpoch": 1,
    })
    with pytest.raises(
        PriceFeedPayloadError, match="tick_event_after_recovery_required"
    ):
        client.handle_message(json.dumps(event))


def test_replayable_recovery_allows_retained_prefix_then_freezes_symbol() -> None:
    persisted: list[int] = []
    pending_calls: list[tuple[str, str]] = []
    terminal_calls: list[tuple[str, str]] = []

    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        on_tick_event=lambda quote, event_id, sequence, epoch: (
            persisted.append(sequence) or True
        ),
        on_recovery_pending=lambda symbol, reason: pending_calls.append(
            (symbol, reason)
        ),
        on_recovery_required=lambda symbol, reason: terminal_calls.append(
            (symbol, reason)
        ),
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client._replay_complete_symbols.add("ETHUSD")
    client.handle_message(json.dumps({
        "type": "recovery_required",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "reason": "upstream_feed_disconnected",
        "highWatermark": 1,
    }))
    assert client.recovery_required_symbols == {
        "ETHUSD": "upstream_feed_disconnected"
    }
    assert client.terminal_recovery_required_symbols == {}
    assert pending_calls == [("ETHUSD", "upstream_feed_disconnected")]

    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 1,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": True,
        "recoveryReason": "upstream_feed_disconnected",
    }))
    replayed = tick()
    replayed.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "retained-prefix-1",
        "sequence": 1,
        "streamEpoch": 1,
    })
    client.handle_message(json.dumps(replayed))
    asyncio.run(client._flush_quote_callbacks())

    assert persisted == [1]
    assert client._pending_acks[-1]["sequence"] == 1
    assert client.terminal_recovery_required_symbols == {}

    client.handle_message(json.dumps({
        "type": "replay_complete",
        "protocolVersion": 1,
        "symbol": "ETHUSD",
        "highWatermark": 1,
        "streamEpoch": 1,
        "recoveryRequired": True,
    }))
    assert client.terminal_recovery_required_symbols == {
        "ETHUSD": "upstream_feed_disconnected"
    }
    assert terminal_calls == [("ETHUSD", "upstream_feed_disconnected")]

    after_gap = tick()
    after_gap.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "post-recovery-2",
        "sequence": 2,
        "streamEpoch": 1,
    })
    with pytest.raises(
        PriceFeedPayloadError, match="tick_event_after_recovery_required"
    ):
        client.handle_message(json.dumps(after_gap))


def test_market_readiness_includes_local_recovery_pending_symbols() -> None:
    now = datetime.now(UTC)
    state = MarketState(5)
    state.set_market_state("ETHUSD", "open", checked_at=now - timedelta(seconds=1))
    quote = MarketQuote(
        symbol="ETHUSD",
        bid=Decimal(100),
        ask=Decimal(101),
        timestamp=now,
        received_at=now,
    )
    assert state.update(quote, local_received_at=now)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client._connected = True
    client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    }))

    report = market_readiness(
        state, client, symbol_processing_states={"ETHUSD": "RECOVERY_PENDING"}
    )
    assert report["ready"] is False
    assert report["status"] == "recovery_required"
    assert report["recovery_required_symbols"] == ["ETHUSD"]


def test_feed_reconnect_requests_new_durable_resume() -> None:
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client._resume_requested = False
    client._resume_state_symbols.update(SUPPORTED_SYMBOLS)
    client._replay_complete_symbols.update(SUPPORTED_SYMBOLS)

    for feed_status in ("disconnected", "connecting", "subscribed"):
        client.handle_message(json.dumps({
            "type": "feed_status",
            "protocolVersion": 1,
            "feed": feed_status,
            "reason": "upstream_feed_reconnected",
            "timestamp": "2026-12-07T03:00:00Z",
        }))

    assert client._resume_requested is True
    assert client._resume_state_symbols == set()
    assert client._replay_complete_symbols == set()
    assert client.is_protocol_ready is False



def test_replay_complete_clears_local_recovery_only_when_worker_confirms_continuity() -> None:
    completed: list[str] = []
    terminal: list[tuple[str, str]] = []
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        source_cursors=lambda: {
            "XAUUSD": {"sequence": 5, "streamEpoch": 1},
        },
        on_replay_complete=lambda symbol: completed.append(symbol),
        on_recovery_required=lambda symbol, reason: terminal.append((symbol, reason)),
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "acknowledgedSequence": 4,
        "highWatermark": 5,
        "earliestRetainedSequence": 1,
        "streamEpoch": 2,
        "recoveryRequired": False,
        "recoveryReason": None,
    }))

    client.handle_message(json.dumps({
        "type": "replay_complete",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "highWatermark": 5,
        "streamEpoch": 2,
        "recoveryRequired": False,
    }))

    assert completed == ["XAUUSD"]
    assert terminal == []
    assert "XAUUSD" not in client.recovery_required_symbols


def test_replay_complete_keeps_local_recovery_blocked_when_worker_reports_gap() -> None:
    completed: list[str] = []
    terminal: list[tuple[str, str]] = []
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        on_replay_complete=lambda symbol: completed.append(symbol),
        on_recovery_required=lambda symbol, reason: terminal.append((symbol, reason)),
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "BTCUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 5,
        "earliestRetainedSequence": 10,
        "streamEpoch": 2,
        "recoveryRequired": True,
        "recoveryReason": "worker_retention_gap",
    }))
    client.handle_message(json.dumps({
        "type": "replay_complete",
        "protocolVersion": 1,
        "symbol": "BTCUSD",
        "highWatermark": 5,
        "streamEpoch": 2,
        "recoveryRequired": True,
    }))

    assert completed == []
    assert terminal == [("BTCUSD", "worker_retention_gap")]
    assert client.recovery_required_symbols == {"BTCUSD": "worker_retention_gap"}



def test_tick_event_is_not_acked_when_durable_append_is_not_confirmed() -> None:
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        on_tick_event=lambda quote, event_id, sequence, epoch: False,
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 1,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": False,
    }))
    event = tick("XAUUSD")
    event.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "not-durably-appended",
        "sequence": 1,
        "streamEpoch": 1,
    })
    client.handle_message(json.dumps(event))

    with pytest.raises(
        PriceFeedPayloadError, match="tick_event_durable_append_not_confirmed"
    ):
        asyncio.run(client._flush_quote_callbacks())

    assert client._pending_acks == []



def test_replay_complete_is_rejected_when_durable_source_cursor_is_behind() -> None:
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        source_cursors=lambda: {
            "XAUUSD": {"sequence": 4, "streamEpoch": 2},
        },
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "acknowledgedSequence": 4,
        "highWatermark": 5,
        "earliestRetainedSequence": 5,
        "streamEpoch": 2,
        "recoveryRequired": False,
    }))

    with pytest.raises(
        PriceFeedPayloadError, match="replay_complete_source_cursor_mismatch"
    ):
        client.handle_message(json.dumps({
            "type": "replay_complete",
            "protocolVersion": 1,
            "symbol": "XAUUSD",
            "highWatermark": 5,
            "streamEpoch": 2,
            "recoveryRequired": False,
        }))

    assert "XAUUSD" not in client._replay_complete_symbols



def test_tick_event_before_resume_state_is_rejected() -> None:
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(5),
        price_feed_token="x" * 32,
        on_tick_event=lambda quote, event_id, sequence, epoch: True,
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    event = tick()
    event.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "before-resume",
        "sequence": 1,
        "streamEpoch": 1,
    })

    with pytest.raises(
        PriceFeedPayloadError, match="tick_event_before_resume_state"
    ):
        client.handle_message(json.dumps(event))


def test_feed_disconnect_invalidates_resume_and_rejects_ticks_until_new_resume() -> None:
    persisted: list[int] = []

    async def persist(
        quote: MarketQuote, event_id: str, sequence: int, stream_epoch: int
    ) -> bool:
        persisted.append(sequence)
        return True

    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    state.set_market_state("XAUUSD", "open", checked_at=now)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        state,
        price_feed_token="x" * 32,
        clock=lambda: now,
        on_tick_event=persist,
    )
    assert client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    resume_state = {
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 0,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": False,
    }
    client.handle_message(json.dumps(resume_state))
    assert "XAUUSD" in client._resume_state_symbols

    event = tick("XAUUSD")
    event.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "tick-1",
        "sequence": 1,
        "streamEpoch": 1,
    })
    client.handle_message(json.dumps(event))
    asyncio.run(client._flush_quote_callbacks())
    assert persisted == [1]
    assert client._pending_acks[-1]["sequence"] == 1

    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "disconnected",
        "timestamp": now.isoformat(),
    }))
    assert state.market_status("XAUUSD") == "unknown"
    assert client._resume_requested is False
    assert client._resume_state_symbols == set()
    assert client._resume_high_watermarks == {}
    assert client._resume_stream_epochs == {}
    assert client._replay_complete_symbols == set()
    assert client._pending_acks == []

    with pytest.raises(
        PriceFeedPayloadError, match="tick_event_while_feed_unhealthy"
    ):
        client.handle_message(json.dumps(event))
    with pytest.raises(
        PriceFeedPayloadError, match="resume_state_while_feed_unhealthy"
    ):
        client.handle_message(json.dumps(resume_state))
    with pytest.raises(
        PriceFeedPayloadError, match="replay_complete_while_feed_unhealthy"
    ):
        client.handle_message(json.dumps({
            "type": "replay_complete",
            "protocolVersion": 1,
            "symbol": "XAUUSD",
            "highWatermark": 0,
            "streamEpoch": 1,
            "recoveryRequired": False,
        }))
    assert persisted == [1]

    client.handle_message(json.dumps({
        "type": "feed_status",
        "feed": "subscribed",
        "timestamp": (now + timedelta(seconds=1)).isoformat(),
    }))
    assert client._resume_requested is True
    with pytest.raises(
        PriceFeedPayloadError, match="tick_event_before_resume_state"
    ):
        client.handle_message(json.dumps(event))

    replay_resume_state = {**resume_state, "highWatermark": 1}
    client.handle_message(json.dumps(replay_resume_state))
    client.handle_message(json.dumps(event))
    asyncio.run(client._flush_quote_callbacks())

    assert persisted == [1, 1]
    assert len(client._pending_acks) == 1
    assert client._pending_acks[-1]["sequence"] == 1
def test_unhealthy_handshake_defers_resume_until_feed_subscribed() -> None:
    now = datetime.now(UTC)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(max_age_seconds=5),
        price_feed_token="x" * 32,
        clock=lambda: now,
    )
    assert client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "connecting",
        "timestamp": now.isoformat(),
    }))
    assert client._resume_requested is False
    assert client._resume_state_symbols == set()

    client.handle_message(json.dumps({
        "type": "feed_status",
        "protocolVersion": 1,
        "feed": "subscribed",
        "timestamp": (now + timedelta(seconds=1)).isoformat(),
    }))
    assert client._resume_requested is True


def test_protocol_v1_handshake_requires_explicit_feed_status() -> None:
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(max_age_seconds=5),
        price_feed_token="x" * 32,
    )
    assert not client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
    }))
    assert not client.is_handshaken
    assert client._feed_status is None
    assert client._resume_requested is False


@pytest.mark.parametrize(
    ("replay_high_watermark", "replay_stream_epoch", "expected_error"),
    [
        (6, 2, "replay_complete_high_watermark_mismatch"),
        (5, 3, "replay_complete_stream_epoch_mismatch"),
    ],
)
def test_replay_complete_must_match_resume_state_contract(
    replay_high_watermark: int,
    replay_stream_epoch: int,
    expected_error: str,
) -> None:
    now = datetime.now(UTC)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(max_age_seconds=5),
        price_feed_token="x" * 32,
        clock=lambda: now,
        source_cursors=lambda: {
            symbol: {"sequence": 5 if symbol == "XAUUSD" else 0,
                     "streamEpoch": 1 if symbol == "XAUUSD" else 0}
            for symbol in SUPPORTED_SYMBOLS
        },
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 5,
        "earliestRetainedSequence": 1,
        "streamEpoch": 2,
        "recoveryRequired": False,
    }))

    with pytest.raises(PriceFeedPayloadError, match=expected_error):
        client.handle_message(json.dumps({
            "type": "replay_complete",
            "protocolVersion": 1,
            "symbol": "XAUUSD",
            "highWatermark": replay_high_watermark,
            "streamEpoch": replay_stream_epoch,
            "recoveryRequired": False,
        }))


def test_replay_complete_rejects_source_cursor_epoch_regression() -> None:
    now = datetime.now(UTC)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(max_age_seconds=5),
        price_feed_token="x" * 32,
        clock=lambda: now,
        source_cursors=lambda: {
            symbol: {"sequence": 5 if symbol == "XAUUSD" else 0,
                     "streamEpoch": 3 if symbol == "XAUUSD" else 0}
            for symbol in SUPPORTED_SYMBOLS
        },
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 5,
        "earliestRetainedSequence": 1,
        "streamEpoch": 2,
        "recoveryRequired": False,
    }))

    with pytest.raises(
        PriceFeedPayloadError,
        match="replay_complete_source_cursor_epoch_regression",
    ):
        client.handle_message(json.dumps({
            "type": "replay_complete",
            "protocolVersion": 1,
            "symbol": "XAUUSD",
            "highWatermark": 5,
            "streamEpoch": 2,
            "recoveryRequired": False,
        }))


def test_protocol_v1_malformed_feed_status_fails_closed() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    state.set_market_state("BTCUSD", "open", checked_at=now)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        state,
        price_feed_token="x" * 32,
        clock=lambda: now,
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "BTCUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 0,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": False,
    }))

    with pytest.raises(
        PriceFeedPayloadError, match="feed_status_timestamp_invalid"
    ):
        client.handle_message(json.dumps({
            "type": "feed_status",
            "feed": "disconnected",
        }))

    assert client._feed_status == "error"
    assert client._resume_requested is False
    assert client._resume_state_symbols == set()
    assert state.market_status("BTCUSD") == "unknown"


def test_resume_required_discards_pending_acks_before_new_resume() -> None:
    async def persist(
        quote: MarketQuote, event_id: str, sequence: int, stream_epoch: int
    ) -> bool:
        return True

    now = datetime.now(UTC)
    client = PriceFeedClient(
        "wss://example.invalid/ws",
        MarketState(max_age_seconds=5),
        price_feed_token="x" * 32,
        clock=lambda: now,
        on_tick_event=persist,
    )
    client.handle_message(json.dumps({
        "type": "connected",
        "protocolVersion": 1,
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))
    client.handle_message(json.dumps({
        "type": "resume_state",
        "protocolVersion": 1,
        "symbol": "XAUUSD",
        "acknowledgedSequence": 0,
        "highWatermark": 0,
        "earliestRetainedSequence": 1,
        "streamEpoch": 1,
        "recoveryRequired": False,
    }))
    event = tick("XAUUSD")
    event.update({
        "type": "tick_event",
        "protocolVersion": 1,
        "eventId": "tick-pending-ack",
        "sequence": 1,
        "streamEpoch": 1,
    })
    client.handle_message(json.dumps(event))
    asyncio.run(client._flush_quote_callbacks())
    assert len(client._pending_acks) == 1

    client.handle_message(json.dumps({
        "type": "resume_required",
        "protocolVersion": 1,
        "reason": "upstream_feed_disconnected",
    }))
    assert client._pending_acks == []
    assert client._resume_state_symbols == set()
    assert client._resume_high_watermarks == {}
    assert client._resume_stream_epochs == {}
    assert client._resume_requested is True

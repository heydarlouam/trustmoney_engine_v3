from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from trustmoney_engine.marketdata.price_feed import (
    PriceFeedClient,
    PriceFeedPayloadError,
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


def test_market_readiness_requires_all_seven_fresh_symbols_and_handshake() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client._connected = True
    assert market_readiness(state, client)["status"] == "awaiting_handshake"
    handshake = json.dumps({"type": "connected", "service": "trustmoney-price-hub", "provider": "BiQuote"})
    assert client.handle_message(handshake)
    assert market_readiness(state, client)["status"] == "missing_symbols"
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
    assert report["ready"] is False
    assert report["status"] == "closed_markets"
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

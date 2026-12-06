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


SYMBOLS = ("XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30")


def worker_tick(
    symbol: str,
    *,
    status: str,
    received_at: datetime,
    timestamp: datetime | None = None,
    bid: str = "100",
    ask: str = "101",
) -> dict[str, object]:
    quote_time = timestamp or received_at
    return {
        "type": "tick",
        "symbol": symbol,
        "bid": float(Decimal(bid)),
        "ask": float(Decimal(ask)),
        "mid": float((Decimal(bid) + Decimal(ask)) / Decimal(2)),
        "timestamp": quote_time.isoformat(),
        "receivedAt": received_at.isoformat(),
        "source": "BiQuote",
        "marketState": status,
    }


def connected_message(prices: dict[str, dict[str, object]]) -> str:
    return json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "live",
        "prices": prices,
        "timestamp": datetime.now(UTC).isoformat(),
    }, default=str)


def test_worker_handshake_restores_closed_last_quote_without_marking_it_fresh() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=12)
    closed = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient(
        "wss://example.invalid/ws", state, clock=lambda: now,
    )

    assert client.handle_message(connected_message({"XAUUSD": closed}), local_received_at=now)

    assert state.market_status("XAUUSD") == "closed"
    restored = state.get_last_valid("XAUUSD")
    assert restored.bid == Decimal(100)
    assert restored == replace(restored, engine_received_at=None)
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("XAUUSD", now=now)


def test_worker_market_state_timestamp_without_checked_at_or_source_is_accepted() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)

    message = json.dumps({
        "type": "market_state",
        "symbol": "XAUUSD",
        "marketState": "closed",
        "timestamp": now.isoformat(),
    })

    client.handle_message(message)
    assert state.market_status("XAUUSD") == "closed"


def test_worker_closed_sweep_updates_last_quote_but_never_freshness_or_callback() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=2)
    state = MarketState(max_age_seconds=5)
    published = []
    client = PriceFeedClient(
        "wss://example.invalid/ws", state, clock=lambda: now,
        on_quote=published.append,
    )
    client.handle_message(json.dumps({
        "type": "market_state", "symbol": "XAUUSD",
        "marketState": "closed", "timestamp": now.isoformat(),
    }))

    sweep = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)
    sweep["sweptAt"] = now.isoformat()
    client.handle_message(json.dumps(sweep, default=str), local_received_at=now)

    assert state.market_status("XAUUSD") == "closed"
    assert state.get_last_valid("XAUUSD").received_at == old
    assert published == []
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("XAUUSD", now=now)


def test_first_live_tick_after_feed_reconnect_reopens_and_uses_current_market_price() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient(
        "wss://example.invalid/ws", state, clock=lambda: now,
    )
    client.handle_message(json.dumps({
        "type": "market_state", "symbol": "XAUUSD",
        "marketState": "closed", "timestamp": (now - timedelta(minutes=5)).isoformat(),
    }))
    client.handle_message(json.dumps({
        "type": "feed_status", "feed": "disconnected",
        "timestamp": (now - timedelta(seconds=2)).isoformat(),
    }))
    client.handle_message(json.dumps({
        "type": "feed_status", "feed": "subscribed",
        "timestamp": (now - timedelta(seconds=1)).isoformat(),
    }))

    live = worker_tick("XAUUSD", status="open", received_at=now)
    client.handle_message(json.dumps(live, default=str), local_received_at=now)

    assert state.market_status("XAUUSD") == "open"
    assert state.get_fresh("XAUUSD", now=now + timedelta(seconds=1)).bid == Decimal(100)


def test_readiness_allows_closed_symbols_when_open_symbols_have_fresh_quotes() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client._connected = True
    client.handle_message(json.dumps({
        "type": "connected", "service": "trustmoney-price-hub",
        "provider": "BiQuote",
    }))

    closed_at = now - timedelta(hours=8)
    closed = worker_tick("XAUUSD", status="closed", received_at=closed_at, timestamp=closed_at)
    client.handle_message(json.dumps({
        "type": "market_state", "symbol": "XAUUSD",
        "marketState": "closed", "timestamp": now.isoformat(),
    }))
    client.handle_message(json.dumps(closed, default=str), local_received_at=now)

    for symbol in SYMBOLS[1:]:
        live = worker_tick(symbol, status="open", received_at=now)
        client.handle_message(json.dumps(live, default=str), local_received_at=now)

    report = market_readiness(state, client)
    assert report["ready"] is True
    assert report["status"] == "ready"
    assert report["closed_symbols"] == ["XAUUSD"]


def test_worker_handshake_open_snapshot_is_not_a_fresh_live_tick() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(seconds=2)
    cached = worker_tick("BTCUSD", status="open", received_at=old, timestamp=old)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)

    assert client.handle_message(connected_message({"BTCUSD": cached}), local_received_at=now)
    with pytest.raises(ValueError, match="quote_stale"):
        state.get_fresh("BTCUSD", now=now)



def test_worker_feed_disconnect_invalidates_market_state_but_retains_quote() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=2)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)
    assert client.handle_message(connected_message({"XAUUSD": cached}), local_received_at=now)
    assert state.market_status("XAUUSD") == "closed"

    client.handle_message(json.dumps({
        "type": "feed_status", "feed": "disconnected",
        "timestamp": now.isoformat(),
    }))

    assert state.market_status("XAUUSD") == "unknown"
    assert state.snapshot()["XAUUSD"].received_at == old
    with pytest.raises(ValueError, match="last_known_quote_only_available_for_closed_market"):
        state.get_last_valid("XAUUSD")


def test_worker_live_feed_status_does_not_open_symbols_without_live_ticks() -> None:
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client.handle_message(json.dumps({
        "type": "feed_status", "feed": "live",
        "timestamp": datetime.now(UTC).isoformat(),
    }))

    assert state.market_status("XAUUSD") == "unknown"
    with pytest.raises(ValueError, match="market_state_unavailable"):
        state.get_fresh("XAUUSD")


def test_unknown_symbols_do_not_block_a_fresh_known_open_market() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client._connected = True
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
    }))
    live = worker_tick("BTCUSD", status="open", received_at=now)
    client.handle_message(json.dumps(live), local_received_at=now)

    report = market_readiness(state, client)

    assert report["ready"] is True
    assert report["status"] == "ready"
    assert report["unknown_market_state_symbols"] == sorted(
        set(SYMBOLS).difference({"BTCUSD"})
    )
    assert report["missing_symbols"] == []
    assert report["stale_symbols"] == []


def test_stale_or_missing_open_symbol_does_not_block_another_fresh_market() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(seconds=10)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state)
    client._connected = True
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
    }))

    state.set_market_state("XAUUSD", "open", checked_at=old - timedelta(microseconds=1))
    state.update(
        parse_tick_payload(json.loads(json.dumps(worker_tick(
            "XAUUSD", status="open", received_at=old,
        )), parse_float=Decimal, parse_int=Decimal)),
        local_received_at=old,
    )
    state.set_market_state("ETHUSD", "open", checked_at=now - timedelta(microseconds=1))
    live_btc = worker_tick("BTCUSD", status="open", received_at=now)
    client.handle_message(json.dumps(live_btc), local_received_at=now)

    report = market_readiness(state, client)

    assert report["ready"] is True
    assert report["stale_symbols"] == ["XAUUSD"]
    assert report["missing_symbols"] == ["ETHUSD"]


def test_closed_sweep_does_not_assert_market_closed_while_upstream_is_not_live() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=4)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)
    handshake = json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "disconnected",
        "prices": {"XAUUSD": cached},
    })
    assert client.handle_message(handshake, local_received_at=now)
    assert state.market_status("XAUUSD") == "unknown"

    sweep = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)
    sweep["sweptAt"] = now.isoformat()
    client.handle_message(json.dumps(sweep), local_received_at=now)

    assert state.market_status("XAUUSD") == "unknown"
    assert state.snapshot()["XAUUSD"].received_at == old
    disconnected_sweep = worker_tick(
        "XAUUSD", status="closed", received_at=old, timestamp=old,
    )
    disconnected_sweep["sweptAt"] = now.isoformat()
    client.handle_message(json.dumps(disconnected_sweep), local_received_at=now)
    assert state.market_status("XAUUSD") == "unknown"
    with pytest.raises(ValueError, match="last_known_quote_only_available_for_closed_market"):
        state.get_last_valid("XAUUSD")


def test_closed_sweep_can_restore_closed_state_after_feed_subscription_recovers() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=4)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "disconnected",
        "prices": {"XAUUSD": cached},
    }), local_received_at=now)
    client.handle_message(json.dumps({
        "type": "feed_status", "feed": "subscribed",
        "timestamp": now.isoformat(),
    }))

    sweep = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)
    sweep["sweptAt"] = now.isoformat()
    client.handle_message(json.dumps(sweep), local_received_at=now)

    assert state.market_status("XAUUSD") == "closed"
    assert state.get_last_valid("XAUUSD").received_at == old
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("XAUUSD", now=now)


def test_subscribed_handshake_restores_closed_cache_without_freshness() -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=5)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    cached = worker_tick("XAUUSD", status="closed", received_at=old, timestamp=old)

    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
        "prices": {"XAUUSD": cached},
    }), local_received_at=now)

    assert state.market_status("XAUUSD") == "closed"
    assert state.get_last_valid("XAUUSD").received_at == old
    with pytest.raises(ValueError, match="market_closed"):
        state.get_fresh("XAUUSD", now=now)


def test_feed_status_without_timestamp_is_ignored() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    live = worker_tick("BTCUSD", status="open", received_at=now)
    client.handle_message(json.dumps(live), local_received_at=now)

    client.handle_message(json.dumps({
        "type": "feed_status", "feed": "disconnected",
    }))

    assert state.market_status("BTCUSD") == "open"
    assert state.get_fresh("BTCUSD", now=now).bid == Decimal(100)


def test_first_open_tick_is_accepted_when_state_event_has_same_timestamp() -> None:
    now = datetime.now(UTC)
    state = MarketState(max_age_seconds=5)
    client = PriceFeedClient("wss://example.invalid/ws", state, clock=lambda: now)
    assert client.handle_message(json.dumps({
        "type": "connected",
        "service": "trustmoney-price-hub",
        "provider": "BiQuote",
        "feed": "subscribed",
    }))

    client.handle_message(json.dumps({
        "type": "market_state",
        "symbol": "XAUUSD",
        "marketState": "open",
        "timestamp": now.isoformat(),
    }))
    tick = worker_tick("XAUUSD", status="open", received_at=now)
    client.handle_message(json.dumps(tick), local_received_at=now)

    assert state.market_status("XAUUSD") == "open"
    assert state.get_fresh("XAUUSD", now=now).bid == Decimal(100)

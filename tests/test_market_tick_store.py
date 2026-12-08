from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.storage.sqlite_store import SQLiteStore


def _quote(symbol: str, received_at: datetime, bid: str = "2000") -> MarketQuote:
    bid_value = Decimal(bid)
    ask_value = bid_value + Decimal("0.5")
    return MarketQuote(
        symbol=symbol,
        bid=bid_value,
        ask=ask_value,
        timestamp=received_at,
        received_at=received_at,
        mid=(bid_value + ask_value) / Decimal(2),
        source="BiQuote",
        engine_received_at=received_at + timedelta(milliseconds=1),
    )


def test_market_tick_journal_preserves_per_symbol_order_and_decimal_values(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)

    first = store.append_market_tick(_quote("XAUUSD", now, "2000.01"), now.isoformat())
    second = store.append_market_tick(
        _quote("XAUUSD", now + timedelta(milliseconds=1), "2000.02"),
        (now + timedelta(milliseconds=1)).isoformat(),
    )

    assert (first, second) == (1, 2)
    event = store.next_market_tick_event("XAUUSD")
    assert event is not None
    sequence, quote, market_state = event
    assert sequence == 1
    assert market_state == "open"
    assert quote.bid == Decimal("2000.01")
    assert quote.ask == Decimal("2000.51")

    store.mark_market_tick_processed("XAUUSD", sequence)
    next_event = store.next_market_tick_event("XAUUSD")
    assert next_event is not None
    assert next_event[0] == 2
    assert next_event[1].bid == Decimal("2000.02")

    store.mark_market_tick_processed("XAUUSD", 2)
    assert store.next_market_tick_event("XAUUSD") is None
    assert store.pending_market_tick_count() == 0
    assert store.market_tick_cursors() == {"XAUUSD": (2, 2)}


def test_market_tick_journal_recovers_pending_events_after_sqlite_reopen(
    tmp_path: Path,
) -> None:
    database = tmp_path / "engine.sqlite3"
    now = datetime.now(UTC)
    store = SQLiteStore(database)
    store.append_market_tick(_quote("BTCUSD", now, "44000.12345678"), now.isoformat())

    reopened = SQLiteStore(database)
    event = reopened.next_market_tick_event("BTCUSD")

    assert event is not None
    assert event[0] == 1
    assert event[1].bid == Decimal("44000.12345678")
    assert event[1].engine_received_at == now + timedelta(milliseconds=1)
    assert reopened.pending_market_tick_count("BTCUSD") == 1
    assert reopened.market_tick_cursors()["BTCUSD"] == (1, 0)


def test_market_tick_processing_must_advance_contiguously_and_atomically(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.append_market_tick(_quote("ETHUSD", now), now.isoformat())
    store.append_market_tick(
        _quote("ETHUSD", now + timedelta(milliseconds=1)),
        (now + timedelta(milliseconds=1)).isoformat(),
    )

    with pytest.raises(ValueError, match="market_tick_processing_sequence_invalid"):
        store.mark_market_tick_processed("ETHUSD", 2)

    assert store.pending_market_tick_count("ETHUSD") == 2
    assert store.market_tick_cursors()["ETHUSD"] == (2, 0)
    assert store.next_market_tick_event("ETHUSD")[0] == 1

    store.mark_market_tick_processed("ETHUSD", 1)
    assert store.market_tick_cursors()["ETHUSD"] == (2, 1)
    assert store.next_market_tick_event("ETHUSD")[0] == 2


def test_market_tick_symbols_have_independent_cursors(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)

    store.append_market_tick(_quote("XAUUSD", now), now.isoformat())
    store.append_market_tick(_quote("BTCUSD", now), now.isoformat())
    store.append_market_tick(
        _quote("XAUUSD", now + timedelta(milliseconds=1)),
        (now + timedelta(milliseconds=1)).isoformat(),
    )

    assert store.pending_market_tick_symbols() == ["BTCUSD", "XAUUSD"]
    assert store.market_tick_cursors() == {
        "BTCUSD": (1, 0),
        "XAUUSD": (2, 0),
    }
    store.mark_market_tick_processed("BTCUSD", 1)
    assert store.market_tick_cursors()["BTCUSD"] == (1, 1)
    assert store.market_tick_cursors()["XAUUSD"] == (2, 0)


def test_closed_market_retained_quotes_are_not_accepted_as_live_tick_events(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    quote = MarketQuote(
        symbol="XAUUSD",
        bid=Decimal(2000),
        ask=Decimal("2000.5"),
        timestamp=now,
        received_at=now,
        source="BiQuote",
        engine_received_at=None,
    )

    with pytest.raises(
        ValueError, match="market_tick_requires_engine_receive_timestamp"
    ):
        store.append_market_tick(quote, now.isoformat())

    assert store.pending_market_tick_count() == 0

def test_coherent_quote_cut_reports_per_symbol_backlog_atomically(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.append_market_tick(_quote("XAUUSD", now), now.isoformat())

    quotes, backlogged_symbols = store.load_coherent_market_valuations()
    assert quotes["XAUUSD"].bid == Decimal(2000)
    assert backlogged_symbols == {"XAUUSD"}

    store.mark_market_tick_processed("XAUUSD", 1)
    quotes, backlogged_symbols = store.load_coherent_market_valuations()

    assert quotes["XAUUSD"].bid == Decimal(2000)
    assert backlogged_symbols == set()

def test_market_tick_backlog_reports_symbol_depth_and_oldest_event_age(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.append_market_tick(_quote("XAUUSD", now), now.isoformat())
    later = now + timedelta(seconds=3)

    backlog = store.market_tick_backlog(later)

    assert backlog["XAUUSD"]["pending_ticks"] == 1
    assert backlog["XAUUSD"]["oldest_age_seconds"] == pytest.approx(3.0)

def test_symbol_recovery_required_marker_survives_sqlite_reopen(
    tmp_path: Path,
) -> None:
    database = tmp_path / "engine.sqlite3"
    now = datetime.now(UTC)
    store = SQLiteStore(database)
    store.append_market_tick(_quote("XAUUSD", now), now.isoformat())
    store.mark_market_tick_recovery_required(
        "XAUUSD", "disk_write_failed", now.isoformat()
    )

    reopened = SQLiteStore(database)

    assert reopened.market_tick_recovery_required_symbols() == {
        "XAUUSD": "disk_write_failed"
    }
    with pytest.raises(ValueError, match="market_tick_recovery_required"):
        reopened.mark_market_tick_processed("XAUUSD", 1)
    assert reopened.pending_market_tick_count("XAUUSD") == 1
    reopened.clear_market_tick_recovery("XAUUSD")
    reopened.mark_market_tick_processed("XAUUSD", 1)
    assert reopened.market_tick_recovery_required_symbols() == {}

def test_missing_journal_row_is_detected_as_a_sequence_gap(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.append_market_tick(_quote("XAUUSD", now), now.isoformat())
    with store.transaction() as db:
        db.execute(
            "DELETE FROM market_tick_events WHERE symbol='XAUUSD' AND sequence=1"
        )

    with pytest.raises(ValueError, match="market_tick_journal_sequence_gap"):
        store.next_market_tick_event("XAUUSD")

    assert store.pending_market_tick_count("XAUUSD") == 1
    quotes, backlogged_symbols = store.load_coherent_market_valuations()
    assert "XAUUSD" in quotes
    assert backlogged_symbols == {"XAUUSD"}
    backlog = store.market_tick_backlog()
    assert backlog["XAUUSD"]["journal_gap"] == 1



def test_worker_source_cursor_and_local_tick_append_are_atomic_and_idempotent(
    tmp_path: Path,
) -> None:
    database = tmp_path / "engine.sqlite3"
    store = SQLiteStore(database)
    now = datetime.now(UTC)
    quote = _quote("XAUUSD", now, "2000.01")

    first = store.append_market_tick(
        quote, now.isoformat(), "open", "worker-event-1", 1, 1
    )
    duplicate = store.append_market_tick(
        quote, now.isoformat(), "open", "worker-event-1", 1, 1
    )

    assert first == 1
    assert duplicate is None
    assert store.market_source_cursors()["XAUUSD"] == {
        "sequence": 1,
        "streamEpoch": 1,
    }
    assert store.pending_market_tick_count("XAUUSD") == 1

    with pytest.raises(ValueError, match="market_source_sequence_gap"):
        store.append_market_tick(
            _quote("XAUUSD", now + timedelta(milliseconds=1), "2000.02"),
            (now + timedelta(milliseconds=1)).isoformat(),
            "open",
            "worker-event-3",
            3,
            1,
        )

    reopened = SQLiteStore(database)
    assert reopened.market_source_cursors()["XAUUSD"] == {
        "sequence": 1,
        "streamEpoch": 1,
    }
    assert reopened.pending_market_tick_count("XAUUSD") == 1


def test_worker_source_cursor_accepts_contiguous_sequence_across_stream_epoch(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)

    assert store.append_market_tick(
        _quote("BTCUSD", now), now.isoformat(), "open", "btc-1", 1, 1
    ) == 1
    assert store.append_market_tick(
        _quote("BTCUSD", now + timedelta(milliseconds=1), "44001"),
        (now + timedelta(milliseconds=1)).isoformat(),
        "open",
        "btc-2",
        2,
        3,
    ) == 2

    assert store.market_source_cursors()["BTCUSD"] == {
        "sequence": 2,
        "streamEpoch": 3,
    }


def test_worker_source_cursor_rejects_reused_sequence_with_different_event_id(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.append_market_tick(
        _quote("ETHUSD", now), now.isoformat(), "open", "eth-original", 1, 1
    )

    with pytest.raises(
        ValueError, match="market_source_event_identity_conflict"
    ):
        store.append_market_tick(
            _quote("ETHUSD", now), now.isoformat(), "open", "eth-substitute", 1, 1
        )


def test_same_worker_event_id_with_changed_payload_fails_closed(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC)
    store.append_market_tick(
        _quote("XAUUSD", now, "2000.01"),
        now.isoformat(),
        "open",
        "immutable-worker-event",
        1,
        1,
    )

    with pytest.raises(
        ValueError, match="market_source_event_identity_conflict"
    ):
        store.append_market_tick(
            _quote("XAUUSD", now, "2001.01"),
            now.isoformat(),
            "open",
            "immutable-worker-event",
            1,
            1,
        )

"""The pending-fill versus SL/TP-modification race.

Both paths start from the same durable order version: the market loop may fill a
triggered pending order while a client modification for that order is still in
flight. Exactly one of them may persist, and the loser must fail visibly instead
of overwriting the winner.

`SQLiteStore.save_order` is the arbiter: it rejects a lower version
(`order_version_regression`) and rejects a different payload written at the same
version (`order_version_payload_conflict`).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.instruments import INSTRUMENTS
from trustmoney_engine.trading.processor import OrderProcessor


def _quote(symbol: str, bid: str, now: datetime | None = None) -> MarketQuote:
    moment = now or datetime.now(UTC)
    bid_value = Decimal(bid)
    ask_value = bid_value + INSTRUMENTS[symbol].step_size
    return MarketQuote(
        symbol=symbol,
        bid=bid_value,
        ask=ask_value,
        timestamp=moment,
        received_at=moment,
        mid=(bid_value + ask_value) / Decimal(2),
        source="BiQuote",
        engine_received_at=moment - timedelta(milliseconds=1),
    )


def _snapshot(
    *,
    balance: str = "10000",
    used_margin: str = "0",
    pending_margin: str = "0",
    floating_pnl: str = "0",
    free_margin: str = "10000",
    leverage: int = 100,
) -> dict[str, Any]:
    return {
        "balance": balance,
        "used_margin": used_margin,
        "pending_margin": pending_margin,
        "floating_pnl": floating_pnl,
        "free_margin": free_margin,
        "leverage": leverage,
    }


def test_pending_fill_and_sl_tp_modification_cannot_both_persist(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", _snapshot(), 1, now)

    pending_v1 = {
        "id": "order-race",
        "status": "pending",
        "version": 1,
        "stop_loss": "1990.00",
        "take_profit": "2010.00",
    }
    store.save_order("order-race", "u1", "a1", "pending", 1, pending_v1, now)

    filled_v2 = {
        "id": "order-race",
        "status": "open",
        "version": 2,
        "entry_price": "2000.50",
        "stop_loss": "1990.00",
        "take_profit": "2010.00",
    }
    store.save_order("order-race", "u1", "a1", "open", 2, filled_v2, now)

    # The modification was computed against the pending order and arrives after
    # the fill. It carries the same version with different content.
    stale_modification_v2 = {
        "id": "order-race",
        "status": "pending",
        "version": 2,
        "stop_loss": "1995.00",
        "take_profit": "2015.00",
    }
    with pytest.raises(ValueError, match="order_version_payload_conflict"):
        store.save_order(
            "order-race", "u1", "a1", "pending", 2, stale_modification_v2, now
        )

    with store.reader() as db:
        row = db.execute(
            "SELECT status,version,order_json FROM orders WHERE order_id='order-race'"
        ).fetchone()
    assert row["status"] == "open"
    assert row["version"] == 2
    stored = json.loads(row["order_json"])
    assert stored["entry_price"] == "2000.50"
    assert stored["stop_loss"] == "1990.00"


def test_modification_written_before_the_fill_wins_and_blocks_the_replay(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", _snapshot(), 1, now)

    store.save_order(
        "order-race", "u1", "a1", "pending", 1,
        {"id": "order-race", "status": "pending", "version": 1, "stop_loss": "1990.00"},
        now,
    )
    modified_v2 = {
        "id": "order-race",
        "status": "pending",
        "version": 2,
        "stop_loss": "1995.00",
        "take_profit": "2020.00",
    }
    store.save_order("order-race", "u1", "a1", "pending", 2, modified_v2, now)

    # A fill decision computed from version 1 arrives afterwards and must not
    # overwrite the newer modification.
    with pytest.raises(ValueError, match="order_version_regression"):
        store.save_order(
            "order-race", "u1", "a1", "open", 1,
            {"id": "order-race", "status": "open", "version": 1, "entry_price": "2000.50"},
            now,
        )

    with store.reader() as db:
        row = db.execute(
            "SELECT status,version FROM orders WHERE order_id='order-race'"
        ).fetchone()
    assert row["status"] == "pending"
    assert row["version"] == 2


def test_identical_rewrite_of_the_same_version_is_idempotent(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", _snapshot(), 1, now)
    payload = {"id": "order-race", "status": "pending", "version": 1}

    store.save_order("order-race", "u1", "a1", "pending", 1, payload, now)
    store.save_order("order-race", "u1", "a1", "pending", 1, payload, now)

    with store.reader() as db:
        assert db.execute(
            "SELECT count(*) FROM orders WHERE order_id='order-race'"
        ).fetchone()[0] == 1


def test_order_identity_cannot_be_reassigned(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", _snapshot(), 1, now)
    store.save_account("u2", "a2", _snapshot(), 1, now)
    store.save_order("order-race", "u1", "a1", "pending", 1, {"version": 1}, now)

    with pytest.raises(ValueError, match="order_identity_is_immutable"):
        store.save_order("order-race", "u2", "a2", "pending", 2, {"version": 2}, now)


def test_fill_after_modification_keeps_the_new_protection_and_bumps_version() -> None:
    processor = OrderProcessor(INSTRUMENTS)
    now = datetime.now(UTC)

    pending = processor.place_order(
        request_id="limit-race",
        user_id="u1",
        account_id="a1",
        snapshot=_snapshot(),
        symbol="XAUUSD",
        side="buy",
        order_type="limit",
        size=Decimal("0.10"),
        quote=None,
        now=now,
        pending_price=Decimal("2000.00"),
        stop_loss=Decimal("1990.00"),
        take_profit=Decimal("2020.00"),
    ).orders[0]
    assert pending.status == "pending"
    assert pending.version == 1

    modified = processor.modify_protection(
        snapshot=_snapshot(pending_margin="200.00"),
        order=pending,
        stop_loss=Decimal("1995.00"),
        take_profit=Decimal("2030.00"),
    ).orders[0]
    assert modified.version == 2
    assert modified.stop_loss == Decimal("1995.00")

    filled = processor.evaluate_quotes(
        snapshot=_snapshot(pending_margin="200.00"),
        orders=[modified],
        quotes={"XAUUSD": _quote("XAUUSD", "1999.00", now)},
        now=now,
    )
    order = filled.orders[0]

    assert order.status == "open"
    assert order.version == 3
    assert order.stop_loss == Decimal("1995.00")
    assert order.take_profit == Decimal("2030.00")
    assert order.entry_price is not None


def test_fill_releases_pending_margin_exactly_once() -> None:
    processor = OrderProcessor(INSTRUMENTS)
    now = datetime.now(UTC)

    pending = processor.place_order(
        request_id="limit-margin",
        user_id="u1",
        account_id="a1",
        snapshot=_snapshot(),
        symbol="XAUUSD",
        side="buy",
        order_type="limit",
        size=Decimal("0.10"),
        quote=None,
        now=now,
        pending_price=Decimal("2000.00"),
    ).orders[0]

    filled = processor.evaluate_quotes(
        snapshot=_snapshot(pending_margin=format(pending.margin, "f")),
        orders=[pending],
        quotes={"XAUUSD": _quote("XAUUSD", "1999.00", now)},
        now=now,
    )

    assert Decimal(filled.account_snapshot["pending_margin"]) == 0
    assert Decimal(filled.account_snapshot["used_margin"]) == filled.orders[0].margin

    # Re-evaluating the already open order must not move margin again.
    again = processor.evaluate_quotes(
        snapshot=filled.account_snapshot,
        orders=list(filled.orders),
        quotes={"XAUUSD": _quote("XAUUSD", "1999.00", now)},
        now=now,
    )
    assert again.account_snapshot["used_margin"] == filled.account_snapshot["used_margin"]
    assert Decimal(again.account_snapshot["pending_margin"]) == 0

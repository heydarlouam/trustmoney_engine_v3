from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

from trustmoney_engine.domain import Instrument, MarketQuote
from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.market_loop import AccountMarketProcessor
from trustmoney_engine.trading.processor import OrderProcessor


def _order(order_id: str, symbol: str, *, status: str = "open",
           margin: str = "66.66666667", entry: str | None = "2000",
           pending_price: str | None = None) -> dict[str, object]:
    return {
        "id": order_id, "user_id": "u1", "account_id": "a1", "symbol": symbol,
        "side": "buy", "order_type": "market" if status == "open" else "limit",
        "size": "0.10", "status": status, "leverage": 300, "margin": margin,
        "commission": "0", "pnl": "0", "pending_price": pending_price,
        "entry_price": entry, "exit_price": None, "stop_loss": None,
        "take_profit": None, "version": 1, "liquidation_id": None,
        "close_reason": None, "cancel_reason": None, "reject_reason": None,
    }


def _build(tmp_path: Path, snapshot: dict[str, object],
           orders: list[dict[str, object]]) -> tuple[SQLiteStore, RuntimeManager, MarketState, AccountMarketProcessor]:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", snapshot, 1, datetime.now(UTC).isoformat())
    for item in orders:
        store.save_order(str(item["id"]), "u1", "a1", str(item["status"]),
                         int(item["version"]), item, datetime.now(UTC).isoformat())
    runtimes = RuntimeManager(store)
    runtimes.get_or_load("u1")
    instruments = {
        "XAUUSD": Instrument("XAUUSD", D(100), D("0.01"), D(1), D("0.01"), 2),
        "BTCUSD": Instrument("BTCUSD", D(1), D("0.01"), D(1), D("0.01"), 2),
    }
    state = MarketState(5)
    processor = AccountMarketProcessor(store, runtimes, state, OrderProcessor(instruments, 5))
    return store, runtimes, state, processor


def _quote(symbol: str, bid: str, ask: str, at: datetime) -> MarketQuote:
    return MarketQuote(symbol, D(bid), D(ask), at, at, source="BiQuote",
                       mid=(D(bid) + D(ask)) / D(2), engine_received_at=at)


def test_closed_market_keeps_open_and_pending_margin_reserved_and_updates_valuation(
    tmp_path: Path,
) -> None:
    now = datetime.now(UTC)
    old = now - timedelta(hours=8)
    snapshot = {
        "id": "a1", "balance": "1000", "equity": "1000", "floating_pnl": "0",
        "used_margin": "66.66666667", "free_margin": "870.00000000",
        "pending_margin": "63.33333333", "margin_level": "1500",
        "leverage": 300, "account_version": 1, "liquidation_status": "active",
        "is_active": True, "profile_active": True,
    }
    orders = [
        _order("gold-open", "XAUUSD", margin="66.66666667"),
        _order("gold-pending", "XAUUSD", status="pending", margin="63.33333333",
               entry=None, pending_price="1900"),
    ]
    store, _, state, processor = _build(tmp_path, snapshot, orders)
    retained = _quote("XAUUSD", "1990", "1990.5", old)
    assert store.save_market_valuation(retained, old.isoformat())
    assert state.set_market_state("XAUUSD", "closed", checked_at=now)

    result = asyncio.run(processor.process_snapshot(
        {}, now=now, market_states=state.market_states_snapshot()
    ))

    assert result == {"committed_accounts": 1, "skipped_accounts": 0, "committed_transitions": 0}
    account = store.load_account("u1")
    assert account is not None
    assert account["floating_pnl"] == "-100.00000000"
    assert account["equity"] == "900.00000000"
    assert account["used_margin"] == "66.66666667"
    assert account["pending_margin"] == "63.33333333"
    assert account["free_margin"] == "770.00000000"
    active = {item["id"]: item for item in store.list_active_orders("u1")}
    assert active["gold-open"]["status"] == "open"
    assert active["gold-pending"]["status"] == "pending"
    assert active["gold-open"]["margin"] == "66.66666667"
    assert active["gold-pending"]["margin"] == "63.33333333"


def test_account_liquidation_closes_closed_market_at_retained_bid_and_open_market_live_bid(
    tmp_path: Path,
) -> None:
    now = datetime.now(UTC)
    old = now - timedelta(days=3)
    snapshot = {
        "id": "a1", "balance": "100", "equity": "100", "floating_pnl": "0",
        "used_margin": "81.33333334", "free_margin": "-44.66666667",
        "pending_margin": "63.33333333", "margin_level": "122.95081967",
        "leverage": 300, "account_version": 1, "liquidation_status": "active",
        "is_active": True, "profile_active": True,
    }
    orders = [
        _order("gold-open", "XAUUSD", margin="66.66666667", entry="2000"),
        _order("btc-open", "BTCUSD", margin="14.66666667", entry="44000"),
        _order("gold-pending", "XAUUSD", status="pending", margin="63.33333333",
               entry=None, pending_price="1900"),
    ]
    store, _, state, processor = _build(tmp_path, snapshot, orders)
    retained = _quote("XAUUSD", "1990", "1990.5", old)
    assert store.save_market_valuation(retained, old.isoformat())
    assert state.set_market_state("XAUUSD", "closed", checked_at=now)
    btc_quote = _quote("BTCUSD", "43900", "43901", now)
    assert state.update(btc_quote, local_received_at=now)
    assert store.save_market_valuation(btc_quote, now.isoformat())

    result = asyncio.run(processor.process_snapshot(
        state.snapshot(), now=now, market_states=state.market_states_snapshot()
    ))

    assert result == {"committed_accounts": 1, "skipped_accounts": 0, "committed_transitions": 1}
    account = store.load_account("u1")
    assert account is not None
    assert account["balance"] == "-10.00000000"
    assert account["equity"] == "-10.00000000"
    assert account["floating_pnl"] == "0.00000000"
    assert account["used_margin"] == "0.00000000"
    assert account["pending_margin"] == "0.00000000"
    assert account["free_margin"] == "-10.00000000"
    assert account["liquidation_status"] == "liquidated"
    with store.reader() as db:
        row = db.execute("SELECT payload_json FROM outbox WHERE event_type='sync_liquidation'").fetchone()
        assert row is not None
        payload = json.loads(row["payload_json"])
    by_id = {item["id"]: item for item in payload["orders"]}
    assert by_id["gold-open"]["status"] == "closed"
    assert by_id["gold-open"]["exit_price"] == "1990"
    assert by_id["gold-open"]["close_reason"] == "liquidation"
    assert by_id["btc-open"]["status"] == "closed"
    assert by_id["btc-open"]["exit_price"] == "43900"
    assert by_id["gold-pending"]["status"] == "cancelled"
    assert payload["price_provenance"]["XAUUSD"]["market_state"] == "closed"
    assert payload["price_provenance"]["XAUUSD"]["price_basis"] == "last_known_closed_market"
    assert payload["price_provenance"]["XAUUSD"]["bid"] == 1990
    assert payload["price_provenance"]["XAUUSD"]["quote_timestamp"] == old.isoformat()
    assert payload["price_provenance"]["BTCUSD"]["price_basis"] == "live_market"

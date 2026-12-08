from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.trading.outbox_recovery import rebase_account_outbox

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_snapshots (
    user_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL UNIQUE,
    snapshot_json TEXT NOT NULL,
    account_version INTEGER NOT NULL CHECK(account_version > 0),
    local_version INTEGER NOT NULL DEFAULT 1 CHECK(local_version > 0),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','open','closed','cancelled','rejected')),
    version INTEGER NOT NULL CHECK(version > 0),
    order_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_user_status_idx ON orders(user_id,status);
CREATE TABLE IF NOT EXISTS request_receipts (
    request_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('accepted','processing','completed','rejected')),
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intake_queue (
    request_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('accepted','processing','completed','failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 10,
    next_attempt_at TEXT NOT NULL,
    lease_expires_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_error TEXT,
    order_intent_state INTEGER NOT NULL DEFAULT 0 CHECK(order_intent_state IN (0,1,2))
);
CREATE INDEX IF NOT EXISTS intake_user_status_idx ON intake_queue(user_id,status,next_attempt_at,created_at);
CREATE TABLE IF NOT EXISTS outbox (
    outbox_id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL UNIQUE,
    user_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','processing','delivered','failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 10,
    next_attempt_at TEXT NOT NULL,
    lease_expires_at TEXT,
    created_at TEXT NOT NULL,
    acknowledged_at TEXT,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS outbox_user_status_idx ON outbox(user_id,status,next_attempt_at);
CREATE TABLE IF NOT EXISTS market_valuations (
    symbol TEXT PRIMARY KEY,
    quote_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_tick_cursors (
    symbol TEXT PRIMARY KEY,
    ingested_sequence INTEGER NOT NULL DEFAULT 0 CHECK(ingested_sequence >= 0),
    processed_sequence INTEGER NOT NULL DEFAULT 0 CHECK(processed_sequence >= 0),
    CHECK(processed_sequence <= ingested_sequence)
);
CREATE TABLE IF NOT EXISTS market_tick_events (
    symbol TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK(sequence > 0),
    quote_json TEXT NOT NULL,
    received_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(symbol, sequence),
    FOREIGN KEY(symbol) REFERENCES market_tick_cursors(symbol) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS market_tick_events_pending_idx
    ON market_tick_events(symbol, sequence);
CREATE TABLE IF NOT EXISTS market_tick_recovery (
    symbol TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_source_cursors (
    symbol TEXT PRIMARY KEY,
    sequence INTEGER NOT NULL CHECK(sequence >= 0),
    stream_epoch INTEGER NOT NULL CHECK(stream_epoch >= 0),
    event_id TEXT,
    payload_hash TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS engine_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _now_text() -> str:
    return datetime.now(UTC).isoformat()


def _json_dumps(value: Any) -> str:
    """Serialize Decimal values as JSON numbers without binary-float conversion."""
    replacements: dict[str, str] = {}

    def normalize(item: Any) -> Any:
        if isinstance(item, Decimal):
            token = f"__trustmoney_decimal_{len(replacements)}__"
            replacements[token] = format(item, "f")
            return token
        if isinstance(item, dict):
            return {key: normalize(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [normalize(child) for child in item]
        return item

    encoded = json.dumps(normalize(value), separators=(",", ":"))
    for token, number in replacements.items():
        encoded = encoded.replace(json.dumps(token), number)
    return encoded


def _load_json_object(value: str) -> dict[str, Any]:
    decoded: object = json.loads(value, parse_float=Decimal)
    if not isinstance(decoded, dict) or not all(isinstance(key, str) for key in decoded):
        raise ValueError("stored_json_object_invalid")
    return {key: item for key, item in decoded.items()}


class SQLiteStore:
    """SQLite durability boundary. Account snapshots survive Runtime eviction."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
            connection.executescript(SCHEMA)
            source_cursor_columns = {
                str(row["name"])
                for row in connection.execute(
                    "PRAGMA table_info(market_source_cursors)"
                ).fetchall()
            }
            if "payload_hash" not in source_cursor_columns:
                connection.execute(
                    "ALTER TABLE market_source_cursors "
                    "ADD COLUMN payload_hash TEXT NOT NULL DEFAULT ''"
                )
            intake_columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(intake_queue)").fetchall()
            }
            if "order_intent_state" not in intake_columns:
                connection.execute(
                    "ALTER TABLE intake_queue ADD COLUMN order_intent_state INTEGER NOT NULL DEFAULT 0"
                )
            connection.execute(
                "UPDATE intake_queue SET order_intent_state=1 "
                "WHERE operation <> 'place_order' AND order_intent_state=0"
            )
        finally:
            connection.close()

    @contextmanager
    def reader(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def save_account(self, user_id: str, account_id: str, snapshot: dict[str, Any],
                     version: int, now: str, local_version: int | None = None) -> None:
        encoded = _json_dumps(snapshot)
        with self.transaction() as db:
            existing = db.execute(
                "SELECT account_id,account_version,local_version FROM account_snapshots WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if existing is not None:
                if existing["account_id"] != account_id:
                    raise ValueError("account_identity_is_immutable")
                if version < existing["account_version"]:
                    raise ValueError("supabase_account_version_regression")
                if local_version is None:
                    local_version = int(existing["local_version"])
                if local_version < existing["local_version"]:
                    raise ValueError("local_account_version_regression")
            elif local_version is None:
                local_version = 1
            db.execute(
                """INSERT INTO account_snapshots(
                       user_id,account_id,snapshot_json,account_version,local_version,updated_at
                   ) VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                   snapshot_json=excluded.snapshot_json,
                   account_version=excluded.account_version,
                   local_version=excluded.local_version,updated_at=excluded.updated_at""",
                (user_id, account_id, encoded, version, local_version, now),
            )

    def save_bootstrap_state(
        self,
        *,
        user_id: str,
        account_id: str,
        snapshot: dict[str, Any],
        account_version: int,
        active_orders: list[dict[str, Any]],
        now: str,
    ) -> None:
        """Atomically hydrate one Supabase bootstrap response into durable local state."""
        if account_version < 1:
            raise ValueError("bootstrap_account_version_invalid")
        encoded_snapshot = _json_dumps(snapshot)
        seen_order_ids: set[str] = set()
        with self.transaction() as db:
            account = db.execute(
                "SELECT account_id,account_version,local_version FROM account_snapshots WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if account is not None:
                if account["account_id"] != account_id:
                    raise ValueError("account_identity_is_immutable")
                if account_version < int(account["account_version"]):
                    raise ValueError("supabase_account_version_regression")
                local_version = int(account["local_version"])
            else:
                local_version = 1

            active_local = db.execute(
                "SELECT 1 FROM orders WHERE user_id=? AND status IN ('open','pending') LIMIT 1",
                (user_id,),
            ).fetchone()
            unresolved_outbox = db.execute(
                "SELECT 1 FROM outbox WHERE user_id=? AND status<>'delivered' LIMIT 1",
                (user_id,),
            ).fetchone()
            if active_local is not None or unresolved_outbox is not None:
                raise ValueError("bootstrap_conflicts_with_local_operational_state")

            db.execute(
                """INSERT INTO account_snapshots(
                       user_id,account_id,snapshot_json,account_version,local_version,updated_at
                   ) VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                   snapshot_json=excluded.snapshot_json,account_version=excluded.account_version,
                   local_version=excluded.local_version,updated_at=excluded.updated_at""",
                (user_id,account_id,encoded_snapshot,account_version,local_version,now),
            )

            for order in active_orders:
                order_id = str(order.get("id", ""))
                order_user_id = str(order.get("user_id", ""))
                order_account_id = str(order.get("account_id", ""))
                status = str(order.get("status", ""))
                version = order.get("version")
                if (
                    not order_id or order_id in seen_order_ids
                    or order_user_id != user_id or order_account_id != account_id
                    or status not in {"open", "pending"}
                    or isinstance(version, bool) or not isinstance(version, int) or version < 1
                ):
                    raise ValueError("bootstrap_active_order_identity_or_state_invalid")
                seen_order_ids.add(order_id)
                previous = db.execute(
                    "SELECT user_id,account_id,version,order_json FROM orders WHERE order_id=?",
                    (order_id,),
                ).fetchone()
                encoded_order = _json_dumps(order)
                if previous is not None:
                    if previous["user_id"] != user_id or previous["account_id"] != account_id:
                        raise ValueError("order_identity_is_immutable")
                    if version < int(previous["version"]):
                        raise ValueError("order_version_regression")
                    if version == int(previous["version"]) and encoded_order != previous["order_json"]:
                        raise ValueError("order_version_payload_conflict")
                db.execute(
                    """INSERT INTO orders(order_id,user_id,account_id,status,version,order_json,updated_at)
                       VALUES(?,?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET
                       status=excluded.status,version=excluded.version,
                       order_json=excluded.order_json,updated_at=excluded.updated_at""",
                    (order_id,user_id,account_id,status,version,encoded_order,now),
                )


    def account_versions(self, user_id: str) -> tuple[int, int]:
        with self.reader() as db:
            row = db.execute(
                "SELECT account_version,local_version FROM account_snapshots WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if row is None:
                raise KeyError("account_snapshot_not_found")
            return int(row["account_version"]), int(row["local_version"])

    def load_account(self, user_id: str) -> dict[str, Any] | None:
        with self.reader() as db:
            row = db.execute("SELECT snapshot_json FROM account_snapshots WHERE user_id=?", (user_id,)).fetchone()
            return None if row is None else json.loads(row["snapshot_json"], parse_float=Decimal)

    def save_market_valuation(self, quote: MarketQuote, now: str) -> bool:
        """Persist the newest known quote for valuation; it is never an execution signal."""
        encoded = _json_dumps({
            "symbol": quote.symbol,
            "bid": quote.bid,
            "ask": quote.ask,
            "mid": quote.mid,
            "timestamp": quote.timestamp.isoformat(),
            "received_at": quote.received_at.isoformat(),
            "source": quote.source,
            "engine_received_at": (
                quote.engine_received_at.isoformat()
                if quote.engine_received_at is not None else None
            ),
        })
        with self.transaction() as db:
            previous = db.execute(
                "SELECT quote_json FROM market_valuations WHERE symbol=?",
                (quote.symbol,),
            ).fetchone()
            if previous is not None:
                old = _load_json_object(str(previous["quote_json"]))
                old_received = datetime.fromisoformat(str(old["received_at"]))
                if quote.received_at <= old_received:
                    return False
            db.execute(
                """INSERT INTO market_valuations(symbol,quote_json,updated_at)
                   VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET
                   quote_json=excluded.quote_json,updated_at=excluded.updated_at""",
                (quote.symbol, encoded, now),
            )
            return True

    def market_source_cursors(self) -> dict[str, dict[str, int]]:
        """Return the highest source Tick durably appended for every supported symbol."""
        symbols = ("XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30")
        with self.reader() as db:
            rows = db.execute(
                "SELECT symbol,sequence,stream_epoch FROM market_source_cursors"
            ).fetchall()
        stored = {
            str(row["symbol"]): {
                "sequence": int(row["sequence"]),
                "streamEpoch": int(row["stream_epoch"]),
            }
            for row in rows
        }
        return {
            symbol: stored.get(symbol, {"sequence": 0, "streamEpoch": 0})
            for symbol in symbols
        }

    def append_market_tick(
        self,
        quote: MarketQuote,
        now: str,
        market_state: str = "open",
        source_event_id: str | None = None,
        source_sequence: int | None = None,
        source_stream_epoch: int | None = None,
    ) -> int | None:
        """Durably append one Tick and its Worker cursor in the same SQLite transaction.

        Returns None for an exact duplicate delivery, which is safe to ACK again.
        """
        if quote.engine_received_at is None:
            raise ValueError("market_tick_requires_engine_receive_timestamp")
        if market_state != "open":
            raise ValueError("market_tick_requires_open_market_state")
        source_values = (source_event_id, source_sequence, source_stream_epoch)
        has_source_metadata = any(value is not None for value in source_values)
        if has_source_metadata and (
            not isinstance(source_event_id, str)
            or not source_event_id
            or isinstance(source_sequence, bool)
            or not isinstance(source_sequence, int)
            or source_sequence < 1
            or isinstance(source_stream_epoch, bool)
            or not isinstance(source_stream_epoch, int)
            or source_stream_epoch < 1
        ):
            raise ValueError("market_source_event_identity_invalid")
        source_payload_hash = ""
        if has_source_metadata:
            # The validation above guarantees these protocol fields are present
            # whenever source metadata is supplied; assert for static narrowing.
            assert isinstance(source_event_id, str)
            assert isinstance(source_sequence, int) and not isinstance(source_sequence, bool)
            assert isinstance(source_stream_epoch, int) and not isinstance(source_stream_epoch, bool)
            source_payload = _json_dumps({
                "symbol": quote.symbol,
                "bid": quote.bid,
                "ask": quote.ask,
                "mid": quote.mid,
                "timestamp": quote.timestamp.isoformat(),
                "received_at": quote.received_at.isoformat(),
                "source": quote.source,
                "market_state": market_state,
                "source_event_id": source_event_id,
                "source_sequence": source_sequence,
                "source_stream_epoch": source_stream_epoch,
            })
            source_payload_hash = hashlib.sha256(
                source_payload.encode("utf-8")
            ).hexdigest()
        encoded = _json_dumps({
            "symbol": quote.symbol,
            "bid": quote.bid,
            "ask": quote.ask,
            "mid": quote.mid,
            "timestamp": quote.timestamp.isoformat(),
            "received_at": quote.received_at.isoformat(),
            "source": quote.source,
            "engine_received_at": quote.engine_received_at.isoformat(),
            "market_state": market_state,
            "source_event_id": source_event_id,
            "source_sequence": source_sequence,
            "source_stream_epoch": source_stream_epoch,
        })
        with self.transaction() as db:
            if has_source_metadata:
                source_cursor = db.execute(
                    "SELECT sequence,stream_epoch,event_id,payload_hash FROM market_source_cursors WHERE symbol=?",
                    (quote.symbol,),
                ).fetchone()
                previous_sequence = int(source_cursor["sequence"]) if source_cursor else 0
                previous_epoch = int(source_cursor["stream_epoch"]) if source_cursor else 0
                previous_event_id = str(source_cursor["event_id"]) if source_cursor and source_cursor["event_id"] is not None else None
                previous_payload_hash = str(source_cursor["payload_hash"]) if source_cursor else ""
                if source_sequence == previous_sequence:
                    if (
                        source_stream_epoch == previous_epoch
                        and source_event_id == previous_event_id
                        and source_payload_hash == previous_payload_hash
                    ):
                        return None
                    raise ValueError("market_source_event_identity_conflict")
                if source_sequence != previous_sequence + 1:
                    raise ValueError("market_source_sequence_gap")
                if source_stream_epoch is None:
                    raise ValueError("market_source_event_identity_invalid")
                if source_stream_epoch < previous_epoch:
                    raise ValueError("market_source_stream_epoch_regression")
                if source_cursor is None and source_sequence != 1:
                    raise ValueError("market_source_initial_sequence_invalid")

            db.execute(
                "INSERT OR IGNORE INTO market_tick_cursors(symbol) VALUES(?)",
                (quote.symbol,),
            )
            cursor = db.execute(
                "SELECT ingested_sequence FROM market_tick_cursors WHERE symbol=?",
                (quote.symbol,),
            ).fetchone()
            if cursor is None:
                raise RuntimeError("market_tick_cursor_missing")
            sequence = int(cursor["ingested_sequence"]) + 1
            db.execute(
                """INSERT INTO market_tick_events(
                       symbol,sequence,quote_json,received_at,created_at
                   ) VALUES(?,?,?,?,?)""",
                (quote.symbol, sequence, encoded, quote.received_at.isoformat(), now),
            )
            db.execute(
                "UPDATE market_tick_cursors SET ingested_sequence=? WHERE symbol=?",
                (sequence, quote.symbol),
            )
            if has_source_metadata:
                db.execute(
                    """INSERT INTO market_source_cursors(
                           symbol,sequence,stream_epoch,event_id,payload_hash,updated_at
                       ) VALUES(?,?,?,?,?,?)
                       ON CONFLICT(symbol) DO UPDATE SET
                       sequence=excluded.sequence,stream_epoch=excluded.stream_epoch,
                       event_id=excluded.event_id,payload_hash=excluded.payload_hash,
                       updated_at=excluded.updated_at""",
                    (
                        quote.symbol, source_sequence, source_stream_epoch,
                        source_event_id, source_payload_hash, now,
                    ),
                )
            previous = db.execute(
                "SELECT quote_json FROM market_valuations WHERE symbol=?",
                (quote.symbol,),
            ).fetchone()
            should_update_mark = True
            if previous is not None:
                old = _load_json_object(str(previous["quote_json"]))
                old_received = datetime.fromisoformat(str(old["received_at"]))
                should_update_mark = quote.received_at > old_received
            if should_update_mark:
                db.execute(
                    """INSERT INTO market_valuations(symbol,quote_json,updated_at)
                       VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET
                       quote_json=excluded.quote_json,updated_at=excluded.updated_at""",
                    (quote.symbol, encoded, now),
                )
            return sequence

    def next_market_tick_event(self, symbol: str) -> tuple[int, MarketQuote, str] | None:
        """Read only the next contiguous unprocessed tick for one symbol."""
        with self.reader() as db:
            cursor = db.execute(
                """SELECT processed_sequence,ingested_sequence
                   FROM market_tick_cursors WHERE symbol=?""",
                (symbol,),
            ).fetchone()
            if cursor is None:
                return None
            expected = int(cursor["processed_sequence"]) + 1
            if int(cursor["ingested_sequence"]) < expected:
                return None
            row = db.execute(
                """SELECT sequence,quote_json FROM market_tick_events
                   WHERE symbol=? AND sequence=?""",
                (symbol, expected),
            ).fetchone()
        if row is None:
            raise ValueError("market_tick_journal_sequence_gap")
        item = _load_json_object(str(row["quote_json"]))
        engine_received = item.get("engine_received_at")
        quote = MarketQuote(
            symbol=str(item["symbol"]),
            bid=Decimal(str(item["bid"])),
            ask=Decimal(str(item["ask"])),
            timestamp=datetime.fromisoformat(str(item["timestamp"])),
            received_at=datetime.fromisoformat(str(item["received_at"])),
            mid=Decimal(str(item["mid"])) if item.get("mid") is not None else None,
            source=str(item["source"]),
            engine_received_at=(
                datetime.fromisoformat(str(engine_received))
                if engine_received is not None else None
            ),
        )
        market_state = str(item.get("market_state", "open"))
        if market_state != "open":
            raise ValueError("market_tick_event_market_state_invalid")
        return int(row["sequence"]), quote, market_state

    def mark_market_tick_processed(self, symbol: str, sequence: int) -> None:
        """Advance a per-symbol cursor and remove its event in one transaction."""
        with self.transaction() as db:
            recovery = db.execute(
                "SELECT 1 FROM market_tick_recovery WHERE symbol=?",
                (symbol,),
            ).fetchone()
            if recovery is not None:
                raise ValueError("market_tick_recovery_required")
            cursor = db.execute(
                "SELECT processed_sequence,ingested_sequence FROM market_tick_cursors WHERE symbol=?",
                (symbol,),
            ).fetchone()
            if cursor is None or sequence != int(cursor["processed_sequence"]) + 1:
                raise ValueError("market_tick_processing_sequence_invalid")
            if sequence > int(cursor["ingested_sequence"]):
                raise ValueError("market_tick_processing_ahead_of_ingestion")
            deleted = db.execute(
                "DELETE FROM market_tick_events WHERE symbol=? AND sequence=?",
                (symbol, sequence),
            ).rowcount
            if deleted != 1:
                raise ValueError("market_tick_event_missing")
            db.execute(
                "UPDATE market_tick_cursors SET processed_sequence=? WHERE symbol=?",
                (sequence, symbol),
            )

    def pending_market_tick_count(self, symbol: str | None = None) -> int:
        with self.reader() as db:
            if symbol is None:
                row = db.execute(
                    """SELECT COALESCE(sum(ingested_sequence-processed_sequence),0) AS total
                       FROM market_tick_cursors"""
                ).fetchone()
            else:
                row = db.execute(
                    """SELECT COALESCE(sum(ingested_sequence-processed_sequence),0) AS total
                       FROM market_tick_cursors WHERE symbol=?""",
                    (symbol,),
                ).fetchone()
            return int(row["total"]) if row is not None else 0

    def market_tick_backlog(
        self, now: datetime | None = None
    ) -> dict[str, dict[str, int | float]]:
        """Report durable backlog depth, age and journal gaps per symbol."""
        current_time = now or datetime.now(UTC)
        with self.reader() as db:
            rows = db.execute(
                """SELECT c.symbol,
                          c.ingested_sequence-c.processed_sequence AS pending_ticks,
                          min(e.created_at) AS oldest_created_at,
                          count(e.sequence) AS stored_events
                   FROM market_tick_cursors AS c
                   LEFT JOIN market_tick_events AS e ON e.symbol=c.symbol
                     AND e.sequence>c.processed_sequence
                   WHERE c.ingested_sequence>c.processed_sequence
                   GROUP BY c.symbol,c.ingested_sequence,c.processed_sequence
                   ORDER BY c.symbol"""
            ).fetchall()
        result: dict[str, dict[str, int | float]] = {}
        for row in rows:
            oldest_value = row["oldest_created_at"]
            age = (
                max(
                    0.0,
                    (current_time - datetime.fromisoformat(str(oldest_value))).total_seconds(),
                )
                if oldest_value is not None else 0.0
            )
            result[str(row["symbol"])] = {
                "pending_ticks": int(row["pending_ticks"]),
                "oldest_age_seconds": age,
                "journal_gap": int(
                    int(row["pending_ticks"]) > int(row["stored_events"])
                ),
            }
        return result

    def pending_market_tick_symbols(self) -> list[str]:
        with self.reader() as db:
            rows = db.execute(
                """SELECT symbol FROM market_tick_cursors
                   WHERE ingested_sequence>processed_sequence ORDER BY symbol"""
            ).fetchall()
            return [str(row["symbol"]) for row in rows]

    def mark_market_tick_recovery_required(
        self, symbol: str, reason: str, occurred_at: str
    ) -> None:
        """Persist a fail-closed symbol state after an unpreserved live tick."""
        if not symbol or not reason:
            raise ValueError("market_tick_recovery_marker_invalid")
        with self.transaction() as db:
            db.execute(
                """INSERT INTO market_tick_recovery(symbol,reason,occurred_at)
                   VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET
                   reason=excluded.reason,occurred_at=excluded.occurred_at""",
                (symbol, reason[:256], occurred_at),
            )

    def clear_market_tick_recovery(self, symbol: str) -> None:
        """Clear recovery only after an external continuity check succeeds."""
        with self.transaction() as db:
            db.execute(
                "DELETE FROM market_tick_recovery WHERE symbol=?",
                (symbol,),
            )

    def market_tick_recovery_required_symbols(self) -> dict[str, str]:
        with self.reader() as db:
            rows = db.execute(
                "SELECT symbol,reason FROM market_tick_recovery ORDER BY symbol"
            ).fetchall()
            return {str(row["symbol"]): str(row["reason"]) for row in rows}

    def market_symbol_requires_replay(self, symbol: str) -> bool:
        """Return whether a feed interruption can have skipped work for this symbol."""
        with self.reader() as db:
            cursor = db.execute(
                "SELECT ingested_sequence FROM market_tick_cursors WHERE symbol=?",
                (symbol,),
            ).fetchone()
            if cursor is not None and int(cursor["ingested_sequence"]) > 0:
                return True
            active_orders = db.execute(
                """SELECT order_json FROM orders
                   WHERE status IN ('open','pending')"""
            ).fetchall()
            return any(
                str(_load_json_object(str(row["order_json"])).get("symbol", "")) == symbol
                for row in active_orders
            )

    def market_tick_cursors(self) -> dict[str, tuple[int, int]]:
        with self.reader() as db:
            rows = db.execute(
                "SELECT symbol,ingested_sequence,processed_sequence FROM market_tick_cursors ORDER BY symbol"
            ).fetchall()
            return {
                str(row["symbol"]): (
                    int(row["ingested_sequence"]), int(row["processed_sequence"])
                )
                for row in rows
            }

    def load_coherent_market_valuations(
        self,
    ) -> tuple[dict[str, MarketQuote], set[str]]:
        """Read a quote cut and its per-symbol backlog state atomically."""
        with self.reader() as db:
            db.execute("BEGIN")
            backlog_rows = db.execute(
                """SELECT symbol FROM market_tick_cursors
                   WHERE ingested_sequence > processed_sequence ORDER BY symbol"""
            ).fetchall()
            rows = db.execute(
                "SELECT quote_json FROM market_valuations ORDER BY symbol"
            ).fetchall()
        result: dict[str, MarketQuote] = {}
        for row in rows:
            item = _load_json_object(str(row["quote_json"]))
            engine_received = item.get("engine_received_at")
            quote = MarketQuote(
                symbol=str(item["symbol"]),
                bid=Decimal(str(item["bid"])),
                ask=Decimal(str(item["ask"])),
                timestamp=datetime.fromisoformat(str(item["timestamp"])),
                received_at=datetime.fromisoformat(str(item["received_at"])),
                mid=Decimal(str(item["mid"])) if item.get("mid") is not None else None,
                source=str(item["source"]),
                engine_received_at=(
                    datetime.fromisoformat(str(engine_received))
                    if engine_received is not None else None
                ),
            )
            result[quote.symbol] = quote
        backlogged_symbols = {str(row["symbol"]) for row in backlog_rows}
        return result, backlogged_symbols

    def load_market_valuations(self) -> dict[str, MarketQuote]:
        """Return last-known marks for accounting only; callers must gate execution separately."""
        with self.reader() as db:
            rows = db.execute(
                "SELECT quote_json FROM market_valuations ORDER BY symbol"
            ).fetchall()
        result: dict[str, MarketQuote] = {}
        for row in rows:
            item = _load_json_object(str(row["quote_json"]))
            engine_received = item.get("engine_received_at")
            quote = MarketQuote(
                symbol=str(item["symbol"]),
                bid=Decimal(str(item["bid"])),
                ask=Decimal(str(item["ask"])),
                timestamp=datetime.fromisoformat(str(item["timestamp"])),
                received_at=datetime.fromisoformat(str(item["received_at"])),
                mid=Decimal(str(item["mid"])) if item.get("mid") is not None else None,
                source=str(item["source"]),
                engine_received_at=(
                    datetime.fromisoformat(str(engine_received))
                    if engine_received is not None else None
                ),
            )
            result[quote.symbol] = quote
        return result

    def save_order(self, order_id: str, user_id: str, account_id: str, status: str,
                   version: int, order: dict[str, Any], now: str) -> None:
        with self.transaction() as db:
            encoded_order = _json_dumps(order)
            previous = db.execute(
                "SELECT user_id,account_id,version,order_json FROM orders WHERE order_id=?", (order_id,)
            ).fetchone()
            if previous is not None:
                if previous["user_id"] != user_id or previous["account_id"] != account_id:
                    raise ValueError("order_identity_is_immutable")
                if version < previous["version"]:
                    raise ValueError("order_version_regression")
                if version == previous["version"] and encoded_order != previous["order_json"]:
                    raise ValueError("order_version_payload_conflict")
            db.execute(
                """INSERT INTO orders(order_id,user_id,account_id,status,version,order_json,updated_at)
                   VALUES(?,?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET
                   status=excluded.status,version=excluded.version,order_json=excluded.order_json,
                   updated_at=excluded.updated_at""",
                (order_id,user_id,account_id,status,version,encoded_order,now),
            )

    def list_users_requiring_runtime(self) -> list[str]:
        """Return accounts with active positions or durable work that needs recovery."""
        with self.reader() as db:
            rows = db.execute(
                """SELECT DISTINCT a.user_id FROM account_snapshots AS a
                   WHERE EXISTS (
                       SELECT 1 FROM orders AS o
                       WHERE o.user_id=a.user_id AND o.status IN ('open','pending')
                   )
                   OR EXISTS (
                       SELECT 1 FROM intake_queue AS q
                       WHERE q.user_id=a.user_id AND q.status<>'completed'
                   )
                   OR EXISTS (
                       SELECT 1 FROM outbox AS o
                       WHERE o.user_id=a.user_id AND o.status<>'delivered'
                   )
                   ORDER BY a.user_id"""
            ).fetchall()
            return [str(row["user_id"]) for row in rows]

    def list_users_with_account_snapshots(self) -> list[str]:
        """Return every account retained in the durable local account ledger."""
        with self.reader() as db:
            rows = db.execute(
                "SELECT user_id FROM account_snapshots ORDER BY user_id"
            ).fetchall()
            return [str(row["user_id"]) for row in rows]

    def list_users_with_active_orders(self) -> list[str]:
        """Return users with locally active orders."""
        with self.reader() as db:
            rows = db.execute(
                "SELECT DISTINCT user_id FROM orders WHERE status IN ('open','pending') ORDER BY user_id"
            ).fetchall()
            return [str(row["user_id"]) for row in rows]

    def list_users_with_idle_account_snapshots(self) -> list[str]:
        """Return durable account snapshots that currently have no local active orders."""
        with self.reader() as db:
            rows = db.execute(
                """SELECT a.user_id FROM account_snapshots AS a
                   WHERE NOT EXISTS (
                       SELECT 1 FROM orders AS o
                       WHERE o.user_id=a.user_id AND o.status IN ('open','pending')
                   )
                   ORDER BY a.user_id"""
            ).fetchall()
            return [str(row["user_id"]) for row in rows]

    def list_active_orders(self, user_id: str) -> list[dict[str, Any]]:
        with self.reader() as db:
            rows = db.execute(
                "SELECT order_json FROM orders WHERE user_id=? AND status IN ('open','pending') ORDER BY updated_at,order_id",
                (user_id,),
            ).fetchall()
            return [json.loads(row["order_json"], parse_float=Decimal) for row in rows]

    def get_request_receipt(
        self,
        request_id: str,
        user_id: str,
        operation: str,
        payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Return a prior receipt only when request identity and payload match."""
        with self.reader() as db:
            row = db.execute(
                """SELECT r.user_id,r.operation,r.response_json,q.payload_json
                   FROM request_receipts AS r
                   LEFT JOIN intake_queue AS q ON q.request_id=r.request_id
                   WHERE r.request_id=?""",
                (request_id,),
            ).fetchone()
        if row is None:
            return None
        if row["user_id"] != user_id or row["operation"] != operation:
            raise ValueError("request_id_reused_with_different_identity")
        if row["payload_json"] is None:
            raise ValueError("request_receipt_payload_unavailable")
        previous_payload = json.loads(row["payload_json"], parse_float=Decimal)
        if previous_payload != payload:
            raise ValueError("request_id_reused_with_different_payload")
        return _load_json_object(row["response_json"])

    def has_request_receipt(self, request_id: str) -> bool:
        """Return whether this idempotency key has already been durably accepted."""
        with self.reader() as db:
            row = db.execute(
                "SELECT 1 FROM request_receipts WHERE request_id=?",
                (request_id,),
            ).fetchone()
        return row is not None

    def order_intent_registration_state(self, request_id: str) -> int | None:
        """Return 0=not registered, 1=registered, 2=rejected; None if not a local place intent."""
        with self.reader() as db:
            row = db.execute(
                """SELECT order_intent_state FROM intake_queue
                   WHERE request_id=? AND operation='place_order'""",
                (request_id,),
            ).fetchone()
        return None if row is None else int(row["order_intent_state"])

    def accept_request(
        self,
        request_id: str,
        user_id: str,
        operation: str,
        payload: dict[str, Any],
        now: str,
        *,
        order_intent_registered: bool = True,
    ) -> dict[str, Any]:
        """Durably accepts an intent into the local intake queue; it does not create an outbox sync yet."""
        response = {"request_id": request_id, "state": "accepted_for_processing"}
        encoded_response = json.dumps(response, separators=(",", ":"))
        encoded_payload = json.dumps(payload, separators=(",", ":"))
        with self.transaction() as db:
            existing = db.execute(
                """SELECT r.user_id,r.operation,r.response_json,q.payload_json
                   FROM request_receipts AS r
                   LEFT JOIN intake_queue AS q ON q.request_id=r.request_id
                   WHERE r.request_id=?""",
                (request_id,),
            ).fetchone()
            if existing is not None:
                if existing["user_id"] != user_id or existing["operation"] != operation:
                    raise ValueError("request_id_reused_with_different_identity")
                previous_payload = json.loads(existing["payload_json"] or "{}")
                if previous_payload != payload:
                    raise ValueError("request_id_reused_with_different_payload")
                return _load_json_object(existing["response_json"])
            db.execute(
                "INSERT INTO request_receipts VALUES(?,?,?,?,?,?,?)",
                (request_id,user_id,operation,"accepted",encoded_response,now,now),
            )
            db.execute(
                """INSERT INTO intake_queue(
                       request_id,user_id,operation,payload_json,status,next_attempt_at,
                       order_intent_state,created_at,updated_at
                   ) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    request_id,user_id,operation,encoded_payload,"accepted",now,
                    1 if order_intent_registered or operation != "place_order" else 0,
                    now,now,
                ),
            )
        return response

    def claim_intake(self, batch_size: int = 1, lease_seconds: int = 30) -> list[dict[str, Any]]:
        from datetime import datetime, timedelta

        if batch_size < 1 or batch_size > 50 or lease_seconds < 5 or lease_seconds > 300:
            raise ValueError("invalid_intake_claim_parameters")
        now = datetime.now(UTC)
        now_text = now.isoformat()
        lease_until = (now + timedelta(seconds=lease_seconds)).isoformat()
        claimed: list[dict[str, Any]] = []
        with self.transaction() as db:
            db.execute(
                """UPDATE intake_queue SET status='failed',lease_expires_at=NULL,
                   last_error=COALESCE(last_error,'lease expired after maximum attempts'),updated_at=?
                   WHERE status='processing' AND lease_expires_at <= ? AND attempts >= max_attempts""",
                (now_text,now_text),
            )
            rows = db.execute(
                """SELECT q.request_id,q.user_id,q.operation,q.payload_json
                   FROM intake_queue AS q
                   WHERE q.attempts < q.max_attempts
                     AND q.next_attempt_at <= ?
                     AND (q.status='accepted' OR
                          (q.status='processing' AND q.lease_expires_at <= ?))
                     AND (q.operation <> 'place_order' OR q.order_intent_state=1)
                     AND NOT EXISTS (
                       SELECT 1 FROM intake_queue AS earlier
                       WHERE earlier.user_id=q.user_id
                         AND (earlier.created_at,earlier.request_id) < (q.created_at,q.request_id)
                         AND earlier.status <> 'completed'
                         AND NOT (
                           earlier.operation='place_order'
                           AND earlier.status='failed'
                           AND earlier.order_intent_state=2
                         )
                     )
                   ORDER BY q.created_at,q.request_id
                   LIMIT ?""",
                (now_text,now_text,batch_size),
            ).fetchall()
            for row in rows:
                db.execute(
                    """UPDATE intake_queue SET status='processing',attempts=attempts+1,
                       lease_expires_at=?,updated_at=? WHERE request_id=?""",
                    (lease_until,now_text,row["request_id"]),
                )
                claimed.append({
                    "request_id": row["request_id"],
                    "user_id": row["user_id"],
                    "operation": row["operation"],
                    "payload": json.loads(row["payload_json"], parse_float=Decimal),
                })
        return claimed

    def defer_intake(self, request_id: str, reason: str, retry_delay_seconds: int = 5) -> None:
        """Release a claimed intent without consuming an attempt while its market is unavailable."""
        from datetime import datetime, timedelta

        if retry_delay_seconds < 1 or retry_delay_seconds > 3600:
            raise ValueError("invalid_intake_retry_delay")
        now = datetime.now(UTC)
        retry_at = (now + timedelta(seconds=min(retry_delay_seconds, 300))).isoformat()
        with self.transaction() as db:
            cursor = db.execute(
                """UPDATE intake_queue SET status='accepted',
                   attempts=CASE WHEN attempts > 0 THEN attempts - 1 ELSE 0 END,
                   lease_expires_at=NULL,next_attempt_at=?,last_error=?,updated_at=?
                   WHERE request_id=? AND status='processing'""",
                (retry_at, reason[:2000], now.isoformat(), request_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("intake_request_not_processing")

    def fail_intake(self, request_id: str, error: str, retry_delay_seconds: int = 5) -> str:
        from datetime import datetime, timedelta

        if retry_delay_seconds < 1 or retry_delay_seconds > 3600:
            raise ValueError("invalid_intake_retry_delay")
        now = datetime.now(UTC)
        retry_at = (now + timedelta(seconds=min(retry_delay_seconds,300))).isoformat()
        with self.transaction() as db:
            row = db.execute(
                "SELECT attempts,max_attempts,status FROM intake_queue WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if row is None or row["status"] != "processing":
                raise ValueError("intake_request_not_processing")
            state = "failed" if row["attempts"] >= row["max_attempts"] else "accepted"
            db.execute(
                """UPDATE intake_queue SET status=?,lease_expires_at=NULL,next_attempt_at=?,
                   last_error=?,updated_at=? WHERE request_id=?""",
                (state,retry_at,error[:2000],now.isoformat(),request_id),
            )
            return state

    def claim_outbox(self, batch_size: int = 10, lease_seconds: int = 30) -> list[dict[str, Any]]:
        from datetime import datetime, timedelta

        if batch_size < 1 or batch_size > 50 or lease_seconds < 5 or lease_seconds > 300:
            raise ValueError("invalid_outbox_claim_parameters")
        now = datetime.now(UTC)
        now_text = now.isoformat()
        lease_until = (now + timedelta(seconds=lease_seconds)).isoformat()
        claimed: list[dict[str, Any]] = []
        with self.transaction() as db:
            db.execute(
                """UPDATE outbox SET status='failed',lease_expires_at=NULL,
                   last_error=COALESCE(last_error,'lease expired after maximum attempts')
                   WHERE status='processing' AND lease_expires_at <= ? AND attempts >= max_attempts""",
                (now_text,),
            )
            rows = db.execute(
                """SELECT o.outbox_id,o.request_id,o.user_id,o.event_type,o.payload_json
                   FROM outbox AS o
                   WHERE o.attempts < o.max_attempts AND o.next_attempt_at <= ?
                     AND (o.status='pending' OR (o.status='processing' AND o.lease_expires_at <= ?))
                     AND NOT EXISTS (
                       SELECT 1 FROM outbox AS earlier
                       WHERE earlier.user_id=o.user_id
                         AND earlier.outbox_id < o.outbox_id
                         AND earlier.status <> 'delivered'
                     )
                   ORDER BY o.outbox_id LIMIT ?""",
                (now_text,now_text,batch_size),
            ).fetchall()
            for row in rows:
                db.execute(
                    """UPDATE outbox SET status='processing',attempts=attempts+1,
                       lease_expires_at=? WHERE outbox_id=?""",
                    (lease_until,row["outbox_id"]),
                )
                claimed.append({
                    "request_id": row["request_id"],
                    "user_id": row["user_id"],
                    "event_type": row["event_type"],
                    "payload": json.loads(row["payload_json"], parse_float=Decimal),
                })
        return claimed

    def fail_outbox(self, request_id: str, error: str, retry_delay_seconds: int = 5) -> str:
        from datetime import datetime, timedelta

        if retry_delay_seconds < 1 or retry_delay_seconds > 3600:
            raise ValueError("invalid_outbox_retry_delay")
        now = datetime.now(UTC)
        retry_at = (now + timedelta(seconds=min(retry_delay_seconds,300))).isoformat()
        with self.transaction() as db:
            row = db.execute(
                "SELECT attempts,max_attempts,status FROM outbox WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if row is None or row["status"] != "processing":
                raise ValueError("outbox_request_not_processing")
            state = "failed" if row["attempts"] >= row["max_attempts"] else "pending"
            db.execute(
                """UPDATE outbox SET status=?,lease_expires_at=NULL,next_attempt_at=?,
                   last_error=? WHERE request_id=?""",
                (state,retry_at,error[:2000],request_id),
            )
            return state

    def retry_failed_intake(self, request_id: str) -> None:
        from datetime import datetime

        with self.transaction() as db:
            cursor = db.execute(
                """UPDATE intake_queue
                   SET status='accepted',attempts=0,lease_expires_at=NULL,
                       order_intent_state=CASE WHEN operation='place_order' THEN 0 ELSE order_intent_state END,
                       next_attempt_at=?,last_error=NULL,updated_at=?
                   WHERE request_id=? AND status='failed'""",
                (datetime.now(UTC).isoformat(),datetime.now(UTC).isoformat(),request_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("failed_intake_request_not_found")

    def retry_failed_outbox(self, request_id: str) -> None:
        from datetime import datetime

        now = datetime.now(UTC).isoformat()
        with self.transaction() as db:
            cursor = db.execute(
                """UPDATE outbox SET status='pending',attempts=0,lease_expires_at=NULL,
                   next_attempt_at=?,last_error=NULL WHERE request_id=? AND status='failed'""",
                (now,request_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("failed_outbox_request_not_found")

    def commit_local_result(
        self, request_id: str, user_id: str, operation: str, event_type: str,
        account_id: str, account_snapshot: dict[str, Any], supabase_version: int,
        local_version: int, order: dict[str, Any] | None, sync_payload: dict[str, Any], now: str,
    ) -> None:
        """Atomically commits local decision, account/order state, intake completion and sync outbox."""
        encoded_snapshot = json.dumps(account_snapshot, separators=(",", ":"))
        encoded_payload = _json_dumps(sync_payload)
        with self.transaction() as db:
            existing_outbox = db.execute(
                "SELECT payload_json FROM outbox WHERE request_id=?", (request_id,)
            ).fetchone()
            if existing_outbox is not None:
                if existing_outbox["payload_json"] != encoded_payload:
                    raise ValueError("outbox_request_id_payload_conflict")
                return

            intake = db.execute(
                "SELECT user_id,status FROM intake_queue WHERE request_id=?", (request_id,)
            ).fetchone()
            if intake is None or intake["user_id"] != user_id or intake["status"] != "processing":
                raise ValueError("intake_request_is_not_owned_and_processing")

            account = db.execute(
                "SELECT account_id,account_version,local_version FROM account_snapshots WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if account is not None:
                if account["account_id"] != account_id:
                    raise ValueError("account_identity_is_immutable")
                if supabase_version != account["account_version"]:
                    raise ValueError("supabase_account_version_conflict")
                if local_version <= account["local_version"]:
                    raise ValueError("local_account_version_must_increase")
            db.execute(
                """INSERT INTO account_snapshots(
                       user_id,account_id,snapshot_json,account_version,local_version,updated_at
                   ) VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                   snapshot_json=excluded.snapshot_json,account_version=excluded.account_version,
                   local_version=excluded.local_version,updated_at=excluded.updated_at""",
                (user_id,account_id,encoded_snapshot,supabase_version,local_version,now),
            )
            if order is not None:
                order_id = str(order["id"])
                status = str(order["status"])
                version = int(order["version"])
                previous = db.execute(
                    "SELECT user_id,account_id,version FROM orders WHERE order_id=?", (order_id,)
                ).fetchone()
                if previous is not None:
                    if previous["user_id"] != user_id or previous["account_id"] != account_id:
                        raise ValueError("order_identity_is_immutable")
                    if version <= previous["version"]:
                        raise ValueError("order_version_must_increase")
                db.execute(
                    """INSERT INTO orders(order_id,user_id,account_id,status,version,order_json,updated_at)
                       VALUES(?,?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET
                       status=excluded.status,version=excluded.version,order_json=excluded.order_json,
                       updated_at=excluded.updated_at""",
                    (order_id,user_id,account_id,status,version,
                     json.dumps(order,separators=(",",":")),now),
                )
            db.execute(
                """UPDATE intake_queue SET status='completed',lease_expires_at=NULL,
                   updated_at=?,last_error=NULL WHERE request_id=? AND user_id=?""",
                (now,request_id,user_id),
            )
            db.execute(
                "UPDATE request_receipts SET state='completed',updated_at=? WHERE request_id=? AND user_id=?",
                (now,request_id,user_id),
            )
            db.execute(
                """INSERT INTO outbox(request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (request_id,user_id,event_type,encoded_payload,"pending",now,now),
            )

    def commit_market_tick(
        self,
        *,
        user_id: str,
        account_id: str,
        account_snapshot: dict[str, Any],
        expected_account_version: int,
        expected_local_version: int,
        new_local_version: int,
        changed_orders: list[dict[str, Any]],
        sync_events: list[dict[str, Any]],
        now: str,
    ) -> bool:
        """Atomically persist one account valuation and every order transition from a tick."""
        if new_local_version <= expected_local_version:
            raise ValueError("market_tick_local_version_must_increase")
        encoded_snapshot = json.dumps(account_snapshot, separators=(",", ":"))
        with self.transaction() as db:
            account = db.execute(
                """SELECT account_id,snapshot_json,account_version,local_version
                   FROM account_snapshots WHERE user_id=?""",
                (user_id,),
            ).fetchone()
            if account is None:
                raise KeyError("account_snapshot_not_found")
            if account["account_id"] != account_id:
                raise ValueError("account_identity_is_immutable")
            if int(account["account_version"]) != expected_account_version:
                raise ValueError("market_tick_supabase_version_conflict")
            if int(account["local_version"]) != expected_local_version:
                raise ValueError("market_tick_local_version_conflict")
            if (
                account["snapshot_json"] == encoded_snapshot
                and not changed_orders
                and not sync_events
            ):
                return False

            for order in changed_orders:
                order_id = str(order["id"])
                if str(order["user_id"]) != user_id or str(order["account_id"]) != account_id:
                    raise ValueError("market_tick_order_identity_mismatch")
                status = str(order["status"])
                version = int(order["version"])
                previous = db.execute(
                    "SELECT user_id,account_id,version FROM orders WHERE order_id=?",
                    (order_id,),
                ).fetchone()
                if previous is None:
                    raise ValueError("market_tick_order_missing_from_local_store")
                if previous["user_id"] != user_id or previous["account_id"] != account_id:
                    raise ValueError("order_identity_is_immutable")
                if version <= int(previous["version"]):
                    raise ValueError("market_tick_order_version_must_increase")
                db.execute(
                    """UPDATE orders SET status=?,version=?,order_json=?,updated_at=?
                       WHERE order_id=? AND user_id=?""",
                    (
                        status,
                        version,
                        json.dumps(order, separators=(",", ":")),
                        now,
                        order_id,
                        user_id,
                    ),
                )

            db.execute(
                """UPDATE account_snapshots
                   SET snapshot_json=?,local_version=?,updated_at=?
                   WHERE user_id=? AND account_id=?""",
                (encoded_snapshot, new_local_version, now, user_id, account_id),
            )

            for event in sync_events:
                request_id = str(event["request_id"])
                event_type = str(event["event_type"])
                payload = event["payload"]
                if not isinstance(payload, dict) or payload.get("request_id") != request_id:
                    raise ValueError("market_tick_sync_event_payload_invalid")
                db.execute(
                    """INSERT INTO outbox(
                           request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
                       ) VALUES(?,?,?,?,'pending',?,?)""",
                    (
                        request_id,
                        user_id,
                        event_type,
                        _json_dumps(payload),
                        now,
                        now,
                    ),
                )
        return True

    def commit_liquidation(
        self, *, user_id: str, account_id: str, account_snapshot: dict[str, Any],
        expected_account_version: int, expected_local_version: int, new_local_version: int,
        changed_orders: list[dict[str, Any]], request_id: str, liquidation_id: str,
        sync_payload: dict[str, Any], now: str,
    ) -> bool:
        """Atomically persist all terminal orders and one account-level sync event."""
        if new_local_version <= expected_local_version:
            raise ValueError("liquidation_local_version_must_increase")
        if (sync_payload.get("request_id") != request_id
            or sync_payload.get("liquidation_id") != liquidation_id
            or sync_payload.get("orders") != changed_orders
            or account_snapshot.get("liquidation_status") != "liquidated"):
            raise ValueError("liquidation_sync_payload_invalid")
        if not changed_orders:
            raise ValueError("liquidation_requires_active_orders")
        encoded_snapshot = json.dumps(account_snapshot, separators=(",", ":"))
        encoded_payload = _json_dumps(sync_payload)
        with self.transaction() as db:
            existing = db.execute(
                "SELECT user_id,event_type,payload_json FROM outbox WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if existing is not None:
                if (existing["user_id"] == user_id
                    and existing["event_type"] == "sync_liquidation"
                    and existing["payload_json"] == encoded_payload):
                    return False
                raise ValueError("liquidation_request_id_payload_conflict")
            account = db.execute(
                """SELECT account_id,account_version,local_version
                   FROM account_snapshots WHERE user_id=?""", (user_id,)
            ).fetchone()
            if account is None or account["account_id"] != account_id:
                raise ValueError("liquidation_account_not_found")
            if int(account["account_version"]) != expected_account_version:
                raise ValueError("liquidation_supabase_version_conflict")
            if int(account["local_version"]) != expected_local_version:
                raise ValueError("liquidation_local_version_conflict")
            active = db.execute(
                """SELECT order_id FROM orders WHERE user_id=? AND account_id=?
                   AND status IN ('open','pending') ORDER BY order_id""",
                (user_id, account_id),
            ).fetchall()
            expected_ids = [str(row["order_id"]) for row in active]
            supplied_ids = sorted(str(order["id"]) for order in changed_orders)
            if expected_ids != supplied_ids:
                raise ValueError("liquidation_must_include_every_active_order")
            for order in changed_orders:
                order_id = str(order["id"])
                previous = db.execute(
                    """SELECT user_id,account_id,status,version FROM orders WHERE order_id=?""",
                    (order_id,),
                ).fetchone()
                if (previous is None or previous["user_id"] != user_id
                    or previous["account_id"] != account_id
                    or previous["status"] not in {"open", "pending"}
                    or int(order["version"]) != int(previous["version"]) + 1):
                    raise ValueError("liquidation_order_identity_or_version_conflict")
                terminal = "closed" if previous["status"] == "open" else "cancelled"
                if order["status"] != terminal or order.get("liquidation_id") != liquidation_id:
                    raise ValueError("liquidation_order_terminal_state_invalid")
                db.execute(
                    """UPDATE orders SET status=?,version=?,order_json=?,updated_at=?
                       WHERE order_id=? AND user_id=?""",
                    (terminal, int(order["version"]),
                     json.dumps(order, separators=(",", ":")), now, order_id, user_id),
                )
            db.execute(
                """UPDATE account_snapshots SET snapshot_json=?,local_version=?,updated_at=?
                   WHERE user_id=? AND account_id=?""",
                (encoded_snapshot, new_local_version, now, user_id, account_id),
            )
            db.execute(
                """INSERT INTO outbox(
                       request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
                   ) VALUES(?,?,'sync_liquidation',?,'pending',?,?)""",
                (request_id, user_id, encoded_payload, now, now),
            )
        return True

    def acknowledge_outbox(self, request_id: str, now: str,
                           synced_result: dict[str, Any] | None = None) -> None:
        """Call only after the exact outbox payload has received a Supabase ACK."""
        with self.transaction() as db:
            row = db.execute(
                "SELECT user_id,event_type,payload_json FROM outbox WHERE request_id=?", (request_id,)
            ).fetchone()
            if row is None:
                return
            payload = json.loads(row["payload_json"])
            result = synced_result or {}
            terminal_status = result.get("status", result.get("order_status", payload.get("result_status")))
            order_id = result.get("order_id", payload.get("order_id"))
            db.execute(
                """UPDATE outbox SET status='delivered',lease_expires_at=NULL,
                   acknowledged_at=?,last_error=NULL WHERE request_id=?""",
                (now,request_id),
            )
            confirmed_version = result.get("account_version")
            if confirmed_version is not None:
                if isinstance(confirmed_version, bool) or not isinstance(confirmed_version, int):
                    raise ValueError("invalid_confirmed_account_version")
                confirmed_version_int = confirmed_version
                if confirmed_version_int < 1:
                    raise ValueError("invalid_confirmed_account_version")
                db.execute(
                    """UPDATE account_snapshots SET account_version=?,updated_at=?
                       WHERE user_id=? AND account_version < ?""",
                    (confirmed_version_int,now,row["user_id"],confirmed_version_int),
                )
            if row["event_type"] == "sync_liquidation":
                liquidation_id = payload.get("liquidation_id")
                if result.get("account_status") != "liquidated" or not liquidation_id:
                    raise ValueError("invalid_liquidation_ack")
                terminal_rows = db.execute(
                    """SELECT order_id,order_json FROM orders
                       WHERE user_id=? AND account_id=? AND status IN ('closed','cancelled')""",
                    (row["user_id"], str(payload.get("account_id"))),
                ).fetchall()
                for terminal in terminal_rows:
                    order_data = _load_json_object(terminal["order_json"])
                    if order_data.get("liquidation_id") == liquidation_id:
                        db.execute(
                            "DELETE FROM orders WHERE order_id=? AND user_id=?",
                            (terminal["order_id"], row["user_id"]),
                        )
            if terminal_status in {"closed","cancelled","rejected"} and order_id:
                db.execute(
                    "DELETE FROM orders WHERE order_id=? AND user_id=?",
                    (str(order_id),row["user_id"]),
                )

    def rebase_outbox_account_version(
        self,
        *,
        user_id: str,
        request_id: str,
        bootstrap: dict[str, Any],
        now: str,
    ) -> int:
        """Atomically rebase all unresolved events after a confirmed version conflict."""
        account = bootstrap.get("account")
        remote_orders = bootstrap.get("active_orders")
        if not isinstance(account, dict) or not isinstance(remote_orders, list):
            raise TypeError("outbox_recovery_bootstrap_invalid")
        with self.transaction() as db:
            stored = db.execute(
                """SELECT account_id,snapshot_json,account_version,local_version
                   FROM account_snapshots WHERE user_id=?""",
                (user_id,),
            ).fetchone()
            if stored is None:
                raise ValueError("outbox_recovery_local_account_missing")
            account_id = str(stored["account_id"])
            local_snapshot = _load_json_object(stored["snapshot_json"])
            local_snapshot["id"] = account_id
            local_snapshot["account_version"] = int(stored["account_version"])
            if str(account.get("id")) != account_id:
                raise ValueError("outbox_recovery_account_identity_mismatch")

            rows = db.execute(
                """SELECT outbox_id,request_id,event_type,payload_json,status
                   FROM outbox WHERE user_id=? AND status<>'delivered'
                   ORDER BY outbox_id""",
                (user_id,),
            ).fetchall()
            if not rows or str(rows[0]["request_id"]) != request_id:
                raise ValueError("outbox_recovery_fifo_head_mismatch")
            if rows[0]["status"] != "processing":
                raise ValueError("outbox_recovery_head_not_processing")

            events: list[dict[str, Any]] = []
            for row in rows:
                payload = json.loads(row["payload_json"], parse_float=Decimal)
                if not isinstance(payload, dict):
                    raise TypeError("outbox_recovery_payload_invalid")
                if payload.get("request_id") != str(row["request_id"]):
                    raise ValueError("outbox_recovery_request_identity_mismatch")
                if str(payload.get("user_id")) != user_id:
                    raise ValueError("outbox_recovery_user_identity_mismatch")
                if str(payload.get("account_id")) != account_id:
                    raise ValueError("outbox_recovery_payload_account_mismatch")
                if row["event_type"] == "sync_liquidation":
                    if payload.get("event_type") not in {None, "liquidation"}:
                        raise ValueError("outbox_recovery_event_type_mismatch")
                else:
                    expected_rpc_type = {
                        "sync_order": {
                            "place_order", "close_order", "cancel_order",
                            "modify_order", "reject_pending_order",
                        },
                        "sync_pending_fill": {"pending_fill"},
                    }.get(str(row["event_type"]), set())
                    if payload.get("event_type") not in expected_rpc_type:
                        raise ValueError("outbox_recovery_event_type_mismatch")
                events.append({
                    "request_id": str(row["request_id"]),
                    "event_type": str(row["event_type"]),
                    "status": str(row["status"]),
                    "payload": payload,
                })

            local_order_rows = db.execute(
                """SELECT order_json FROM orders
                   WHERE user_id=? AND account_id=? AND status IN ('open','pending')
                   ORDER BY order_id""",
                (user_id, account_id),
            ).fetchall()
            local_orders = [_load_json_object(row["order_json"]) for row in local_order_rows]
            merged, rebased = rebase_account_outbox(
                local_snapshot=local_snapshot,
                remote_account=account,
                remote_orders=remote_orders,
                local_orders=local_orders,
                events=events,
            )

            db.execute(
                """UPDATE account_snapshots
                   SET snapshot_json=?,account_version=?,local_version=local_version+1,updated_at=?
                   WHERE user_id=? AND account_id=? AND account_version=?""",
                (
                    _json_dumps(merged),
                    int(account["account_version"]),
                    now,
                    user_id,
                    account_id,
                    int(stored["account_version"]),
                ),
            )
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                raise ValueError("outbox_recovery_snapshot_update_conflict")

            for event in rebased:
                db.execute(
                    """UPDATE outbox SET payload_json=?
                       WHERE request_id=? AND user_id=? AND status=?""",
                    (
                        _json_dumps(event["payload"]),
                        event["request_id"],
                        user_id,
                        event["status"],
                    ),
                )
                if db.execute("SELECT changes()").fetchone()[0] != 1:
                    raise ValueError("outbox_recovery_event_update_conflict")

            db.execute(
                """UPDATE outbox SET status='pending',lease_expires_at=NULL,
                   next_attempt_at=?,last_error=NULL
                   WHERE request_id=? AND user_id=? AND status='processing'""",
                (now, request_id, user_id),
            )
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                raise ValueError("outbox_recovery_head_release_conflict")
            return len(rebased)

    def pending_outbox_count(self, user_id: str) -> int:
        with self.reader() as db:
            row = db.execute(
                "SELECT count(*) AS pending FROM outbox WHERE user_id=? AND status<>'delivered'",
                (user_id,),
            ).fetchone()
            return int(row["pending"])

    def has_unresolved_outbox(
        self, user_id: str, excluding_request_id: str | None = None
    ) -> bool:
        with self.reader() as db:
            row = db.execute(
                """SELECT EXISTS(
                       SELECT 1 FROM outbox
                       WHERE user_id=? AND status<>'delivered'
                         AND (? IS NULL OR request_id<>?)
                   ) AS pending""",
                (user_id, excluding_request_id, excluding_request_id),
            ).fetchone()
            return bool(row["pending"])

    def has_unresolved_work(
        self, user_id: str, excluding_intake_request_id: str | None = None
    ) -> bool:
        with self.reader() as db:
            if excluding_intake_request_id is None:
                row = db.execute(
                    """SELECT EXISTS(
                           SELECT 1 FROM intake_queue
                           WHERE user_id=? AND status<>'completed'
                       )
                       OR EXISTS(SELECT 1 FROM outbox WHERE user_id=? AND status<>'delivered')
                       AS busy""",
                    (user_id, user_id),
                ).fetchone()
            else:
                # The caller owns the FIFO head. Later accepted requests must not block it.
                row = db.execute(
                    """SELECT EXISTS(
                           SELECT 1 FROM intake_queue AS q
                           WHERE q.user_id=? AND q.status<>'completed'
                             AND (q.created_at,q.request_id) < (
                                 SELECT current.created_at,current.request_id
                                 FROM intake_queue AS current
                                 WHERE current.user_id=? AND current.request_id=?
                             )
                       )
                       OR EXISTS(SELECT 1 FROM outbox WHERE user_id=? AND status<>'delivered')
                       AS busy""",
                    (user_id, user_id, excluding_intake_request_id, user_id),
                ).fetchone()
            return bool(row["busy"])

    def list_unregistered_order_intents(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if limit < 1 or limit > 500:
            raise ValueError("invalid_order_intent_limit")
        with self.reader() as db:
            rows = db.execute(
                """SELECT request_id,user_id,payload_json
                   FROM intake_queue
                   WHERE operation='place_order' AND order_intent_state=0
                     AND status IN ('accepted','processing')
                   ORDER BY created_at,request_id LIMIT ?""",
                (limit,),
            ).fetchall()
        return [
            {
                "request_id": str(row["request_id"]),
                "user_id": str(row["user_id"]),
                "payload": json.loads(row["payload_json"], parse_float=Decimal),
            }
            for row in rows
        ]

    def mark_order_intent_registered(self, request_id: str) -> None:
        with self.transaction() as db:
            db.execute(
                """UPDATE intake_queue SET order_intent_state=1,updated_at=?
                   WHERE request_id=? AND operation='place_order'
                     AND status IN ('accepted','processing')""",
                (_now_text(), request_id),
            )

    def list_failed_order_intents(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if limit < 1 or limit > 500:
            raise ValueError("invalid_failed_order_intent_limit")
        with self.reader() as db:
            rows = db.execute(
                """SELECT request_id,user_id,last_error
                   FROM intake_queue
                   WHERE operation='place_order' AND order_intent_state=1
                     AND status='failed'
                   ORDER BY updated_at,request_id LIMIT ?""",
                (limit,),
            ).fetchall()
        return [
            {
                "request_id": str(row["request_id"]),
                "user_id": str(row["user_id"]),
                "error": str(row["last_error"] or "Order intake failed"),
            }
            for row in rows
        ]

    def mark_order_intent_rejected(self, request_id: str) -> None:
        with self.transaction() as db:
            db.execute(
                """UPDATE intake_queue SET order_intent_state=2,updated_at=?
                   WHERE request_id=? AND operation='place_order' AND status='failed'""",
                (_now_text(), request_id),
            )

    def reconcile_account_snapshot(
        self,
        *,
        user_id: str,
        account_id: str,
        remote_snapshot: dict[str, Any],
        remote_account_version: int,
        now: str,
    ) -> dict[str, Any]:
        with self.transaction() as db:
            row = db.execute(
                """SELECT account_id,account_version,local_version,snapshot_json
                   FROM account_snapshots WHERE user_id=?""",
                (user_id,),
            ).fetchone()
            if row is None:
                raise ValueError("local_account_snapshot_missing")
            if row["account_id"] != account_id or str(remote_snapshot.get("id")) != account_id:
                raise ValueError("account_identity_mismatch")
            if (
                isinstance(remote_account_version, bool)
                or not isinstance(remote_account_version, int)
                or remote_account_version < 1
            ):
                raise ValueError("remote_account_version_invalid")
            if (
                remote_snapshot.get("account_version") is not None
                and remote_snapshot.get("account_version") != remote_account_version
            ):
                raise ValueError("remote_account_version_payload_mismatch")

            local_version = int(row["account_version"])
            if remote_account_version < local_version:
                raise ValueError("remote_account_version_regression")

            local = json.loads(row["snapshot_json"], parse_float=Decimal)

            def decimal_field(snapshot: dict[str, Any], field: str) -> Decimal:
                try:
                    value = Decimal(str(snapshot[field]))
                except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
                    raise ValueError("account_snapshot_numeric_field_invalid") from exc
                if not value.is_finite():
                    raise ValueError("account_snapshot_numeric_field_invalid")
                return value

            local_balance = decimal_field(local, "balance")
            remote_balance = decimal_field(remote_snapshot, "balance")
            local_used = decimal_field(local, "used_margin")
            remote_used = decimal_field(remote_snapshot, "used_margin")
            local_pending = decimal_field(local, "pending_margin")
            remote_pending = decimal_field(remote_snapshot, "pending_margin")
            floating = decimal_field(local, "floating_pnl")

            if remote_account_version == local_version and remote_balance != local_balance:
                raise ValueError("same_version_balance_conflict")
            if remote_used != local_used or remote_pending != local_pending:
                raise ValueError("remote_margin_state_conflict")

            merged = dict(local)
            merged["balance"] = remote_balance
            merged["account_version"] = remote_account_version
            for key in (
                "profile_active","profile_role","can_trade",
                "is_active","liquidation_status","leverage",
            ):
                if key in remote_snapshot:
                    merged[key] = remote_snapshot[key]

            scale = Decimal("0.00000001")
            equity = (remote_balance + floating).quantize(scale, rounding=ROUND_HALF_UP)
            free_margin = (equity - local_used - local_pending).quantize(
                scale, rounding=ROUND_HALF_UP
            )
            merged["equity"] = equity
            merged["free_margin"] = free_margin
            merged["margin_level"] = (
                None
                if local_used == 0
                else ((equity / local_used) * Decimal(100)).quantize(
                    scale, rounding=ROUND_HALF_UP
                )
            )

            if merged != local or remote_account_version != local_version:
                db.execute(
                    """UPDATE account_snapshots
                       SET snapshot_json=?,account_version=?,local_version=local_version+1,updated_at=?
                       WHERE user_id=? AND account_version=?""",
                    (_json_dumps(merged),remote_account_version,now,user_id,local_version),
                )
                if db.execute("SELECT changes()").fetchone()[0] != 1:
                    raise ValueError("account_snapshot_reconcile_conflict")
            return merged

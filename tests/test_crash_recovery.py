from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import textwrap
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.outbox import OutboxDispatcher


def _run_crashing_child(source: str, database: Path, *args: str) -> subprocess.CompletedProcess[str]:
    project_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    source_root = str(project_root / "src")
    env["PYTHONPATH"] = source_root + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(source), str(database), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )


def test_process_crash_after_intake_claim_recovers_same_durable_request(tmp_path: Path) -> None:
    database = tmp_path / "engine.sqlite3"
    store = SQLiteStore(database)
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", {"balance": "100"}, 1, now)
    accepted = store.accept_request(
        "crash-intake-1", "u1", "place_order",
        {"request_id": "crash-intake-1", "symbol": "XAUUSD"}, now,
    )
    assert accepted["state"] == "accepted_for_processing"

    child = _run_crashing_child(
        """
        import os, sys
        from trustmoney_engine.storage.sqlite_store import SQLiteStore
        store = SQLiteStore(sys.argv[1])
        claimed = store.claim_intake(batch_size=1, lease_seconds=30)
        assert len(claimed) == 1
        assert claimed[0]["request_id"] == "crash-intake-1"
        os._exit(71)
        """,
        database,
    )
    assert child.returncode == 71, child.stderr

    recovered_store = SQLiteStore(database)
    from trustmoney_engine.runtime.manager import RuntimeManager

    runtimes = RuntimeManager(recovered_store)
    assert runtimes.restore_required_runtimes() == 1
    assert runtimes.cached_user_ids() == {"u1"}
    with recovered_store.transaction() as db:
        db.execute(
            "UPDATE intake_queue SET lease_expires_at=? WHERE request_id=?",
            ("2000-01-01T00:00:00+00:00", "crash-intake-1"),
        )
    recovered = recovered_store.claim_intake(batch_size=1, lease_seconds=30)

    assert len(recovered) == 1
    assert recovered[0]["request_id"] == "crash-intake-1"
    assert recovered[0]["payload"]["symbol"] == "XAUUSD"
    with recovered_store.reader() as db:
        row = db.execute(
            "SELECT status,attempts FROM intake_queue WHERE request_id=?",
            ("crash-intake-1",),
        ).fetchone()
    assert row["status"] == "processing"
    assert row["attempts"] == 2
    assert recovered_store.load_account("u1") == {"balance": "100"}


class _PersistentIdempotentSupabase:
    def __init__(self, ledger_path: Path) -> None:
        self.ledger_path = ledger_path
        self.calls = 0

    async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        ledger = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        assert ledger["payload"] == payload
        ledger["replay_count"] += 1
        self.ledger_path.write_text(json.dumps(ledger), encoding="utf-8")
        return {**ledger["ack"], "idempotent": True}

    async def sync_pending_fill(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("unexpected_pending_fill")

    async def sync_liquidation(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("unexpected_liquidation")


def test_hard_crash_after_remote_commit_before_local_ack_replays_idempotently(
    tmp_path: Path,
) -> None:
    database = tmp_path / "engine.sqlite3"
    ledger_path = tmp_path / "remote-ledger.json"
    store = SQLiteStore(database)
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", {"balance": "90"}, 1, now)
    store.save_order(
        "o-terminal", "u1", "a1", "closed", 2,
        {"id": "o-terminal", "status": "closed"}, now,
    )
    payload = {
        "request_id": "crash-after-rpc-1",
        "event_type": "close_order",
        "expected_account_version": 1,
        "order": {"id": "o-terminal", "status": "closed"},
    }
    with store.transaction() as db:
        db.execute(
            """INSERT INTO outbox(
                   request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
               ) VALUES(?,?,?,?, 'pending', ?, ?)""",
            (
                payload["request_id"], "u1", "sync_order", json.dumps(payload),
                now, now,
            ),
        )

    child = _run_crashing_child(
        """
        import json, os, sys
        from datetime import UTC, datetime
        from trustmoney_engine.storage.sqlite_store import SQLiteStore
        database, ledger_path = sys.argv[1], sys.argv[2]
        store = SQLiteStore(database)
        claimed = store.claim_outbox(batch_size=1, lease_seconds=30)
        assert len(claimed) == 1
        item = claimed[0]
        payload = item["payload"]
        # Model the remote transaction committing successfully. The process dies
        # before it can persist the HTTP ACK in the local SQLite outbox.
        ack = {
            "request_id": payload["request_id"],
            "account_version": payload["expected_account_version"] + 1,
            "order_id": payload["order"]["id"],
            "order_status": payload["order"]["status"],
            "event_type": payload["event_type"],
        }
        with open(ledger_path, "w", encoding="utf-8") as stream:
            json.dump({"payload": payload, "ack": ack, "remote_apply_count": 1,
                       "replay_count": 0}, stream)
        os._exit(72)
        """,
        database,
        str(ledger_path),
    )
    assert child.returncode == 72, child.stderr
    assert ledger_path.exists()

    restarted_store = SQLiteStore(database)
    with restarted_store.reader() as db:
        row = db.execute(
            "SELECT status FROM outbox WHERE request_id=?",
            (payload["request_id"],),
        ).fetchone()
        terminal = db.execute(
            "SELECT status FROM orders WHERE order_id='o-terminal'"
        ).fetchone()
    assert row["status"] == "processing"
    assert terminal["status"] == "closed"

    with restarted_store.transaction() as db:
        db.execute(
            "UPDATE outbox SET lease_expires_at=?,next_attempt_at=? WHERE request_id=?",
            ("2000-01-01T00:00:00+00:00", now, payload["request_id"]),
        )
    from trustmoney_engine.runtime.manager import RuntimeManager

    runtimes = RuntimeManager(restarted_store)
    assert runtimes.restore_required_runtimes() == 1
    assert runtimes.cached_user_ids() == {"u1"}
    remote = _PersistentIdempotentSupabase(ledger_path)
    result = asyncio.run(
        OutboxDispatcher(restarted_store, remote, runtimes).process_batch()
    )
    assert runtimes.cached_user_ids() == set()

    assert result == {"claimed": 1, "delivered": 1, "failed": 0}
    assert remote.calls == 1
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert ledger["remote_apply_count"] == 1
    assert ledger["replay_count"] == 1
    assert ledger["payload"] == payload
    with restarted_store.reader() as db:
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id=?",
            (payload["request_id"],),
        ).fetchone()["status"] == "delivered"
        assert db.execute(
            "SELECT count(*) FROM orders WHERE order_id='o-terminal'"
        ).fetchone()[0] == 0
        assert db.execute(
            "SELECT account_version FROM account_snapshots WHERE user_id='u1'"
        ).fetchone()["account_version"] == 2


def test_sqlite_recovers_uncommitted_transaction_after_process_is_killed(
    tmp_path: Path,
) -> None:
    database = tmp_path / "engine.sqlite3"
    store = SQLiteStore(database)
    store.save_account("u1", "a1", {"balance": "100"}, 1, "before-crash")

    child = _run_crashing_child(
        """
        import os, sys
        from trustmoney_engine.storage.sqlite_store import SQLiteStore
        store = SQLiteStore(sys.argv[1])
        with store.transaction() as db:
            db.execute(
                "UPDATE account_snapshots SET snapshot_json=?,updated_at=? WHERE user_id=?",
                ('{"balance":"999"}', 'uncommitted', 'u1'),
            )
            os._exit(73)
        """,
        database,
    )
    assert child.returncode == 73, child.stderr

    recovered = SQLiteStore(database)
    assert recovered.load_account("u1") == {"balance": "100"}
    with recovered.reader() as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"

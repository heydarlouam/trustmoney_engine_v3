from datetime import UTC, datetime
from pathlib import Path

from trustmoney_engine.storage.sqlite_store import SQLiteStore


def test_account_snapshot_survives_runtime_eviction(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    snapshot = {"balance": "1000", "liquidation_status": "active"}
    store.save_account("u1", "a1", snapshot, 1, "2026-12-05T00:00:00+00:00")
    assert store.load_account("u1") == snapshot


def test_request_and_outbox_are_committed_together_and_idempotent(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    payload = {"user_id": "u1", "order_id": "o1"}
    first = store.accept_request("r1", "u1", "place_order", payload, "now")
    second = store.accept_request("r1", "u1", "place_order", payload, "later")
    assert first == second
    with store.reader() as db:
        assert db.execute("select count(*) from request_receipts").fetchone()[0] == 1
        assert db.execute("select count(*) from intake_queue").fetchone()[0] == 1
        assert db.execute("select count(*) from outbox").fetchone()[0] == 0


def test_terminal_order_deleted_only_after_sync_ack(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_order("o1", "u1", "a1", "open", 1,
                     {"id": "o1", "status": "open", "version": 1}, "now")
    store.accept_request("r1", "u1", "close_order", {"order_id": "o1"}, "now")
    from datetime import datetime
    # Use a real UTC queue timestamp so the item is immediately claimable.
    with store.transaction() as db:
        db.execute("UPDATE intake_queue SET next_attempt_at=? WHERE request_id='r1'", (datetime.now(UTC).isoformat(),))
    assert store.claim_intake()[0]["request_id"] == "r1"
    store.commit_local_result(
        "r1", "u1", "close_order", "sync_order", "a1",
        {"balance": "50"}, 1, 2,
        {"id": "o1", "status": "closed", "version": 2},
        {"request_id": "r1", "order": {"id": "o1", "status": "closed"}}, "now",
    )
    assert store.list_active_orders("u1") == []
    with store.reader() as before_ack:
        assert before_ack.execute("select count(*) from orders where order_id='o1'").fetchone()[0] == 1
    store.acknowledge_outbox("r1", "ack", {"order_id": "o1", "status": "closed", "account_version": 2})
    with store.reader() as db:
        assert db.execute("select count(*) from orders where order_id='o1'").fetchone()[0] == 0
        assert db.execute("select count(*) from account_snapshots").fetchone()[0] == 1


def test_unresolved_outbox_prevents_idle_eviction(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    from datetime import datetime
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "place_order", {}, now)
    assert store.has_unresolved_work("u1") is True
    claimed = store.claim_intake()
    assert claimed[0]["request_id"] == "r1"
    store.commit_local_result(
        "r1", "u1", "place_order", "sync_order", "a1",
        {"balance": "50"}, 1, 2, None,
        {"request_id": "r1", "event_type": "place_order"}, now,
    )
    assert store.has_unresolved_work("u1") is True
    store.acknowledge_outbox("r1", "ack", {"account_version": 2})
    assert store.has_unresolved_work("u1") is False


def test_request_id_cannot_be_reused_with_different_payload(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.accept_request("r1", "u1", "place_order", {"size": "0.01"}, "now")
    import pytest
    with pytest.raises(ValueError, match="different_payload"):
        store.accept_request("r1", "u1", "place_order", {"size": "0.10"}, "later")


def test_account_versions_cannot_move_backwards(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", {"balance": "10"}, 4, "now", local_version=5)
    import pytest
    with pytest.raises(ValueError, match="supabase_account_version_regression"):
        store.save_account("u1", "a1", {"balance": "9"}, 3, "later", local_version=6)


def test_outbox_claim_preserves_per_user_order(tmp_path: Path) -> None:
    from datetime import datetime
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    for request_id, user_id, local_version in (("r1", "u1", 1), ("r2", "u1", 2), ("r3", "u2", 1)):
        store.accept_request(request_id, user_id, "place_order", {"request_id": request_id}, now)
        store.claim_intake()
        store.commit_local_result(
            request_id,user_id,"place_order","sync_order",f"a-{user_id}",
            {"balance":"100"},1,local_version,None,{"request_id":request_id},now,
        )
    claimed = store.claim_outbox(batch_size=10)
    claimed_ids = {item["request_id"] for item in claimed}
    assert "r1" in claimed_ids and "r3" in claimed_ids
    assert "r2" not in claimed_ids



def test_acknowledgement_never_regresses_supabase_account_version(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", {"balance": "100"}, 5, "initial")

    for request_id, acknowledged_version, acknowledged_at in (
        ("ack-old", 4, "old-ack"),
        ("ack-equal", 5, "equal-ack"),
        ("ack-newer", 6, "newer-ack"),
    ):
        with store.transaction() as db:
            db.execute(
                """INSERT INTO outbox(
                       request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
                   ) VALUES(?,?,?,?,'pending',?,?)""",
                (request_id, "u1", "sync_order", "{}", acknowledged_at, acknowledged_at),
            )
        store.acknowledge_outbox(
            request_id, acknowledged_at, {"account_version": acknowledged_version}
        )
        with store.reader() as db:
            account = db.execute(
                "SELECT account_version,updated_at FROM account_snapshots WHERE user_id='u1'"
            ).fetchone()
        if acknowledged_version < 5 or acknowledged_version == 5:
            assert account["account_version"] == 5
            assert account["updated_at"] == "initial"
        else:
            assert account["account_version"] == 6
            assert account["updated_at"] == "newer-ack"


def test_dead_letter_intake_blocks_later_requests_until_explicit_retry(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.accept_request("r1", "u1", "place_order", {"n": 1}, now)
    store.accept_request("r2", "u1", "place_order", {"n": 2}, now)
    store.accept_request("r3", "u2", "place_order", {"n": 3}, now)
    with store.transaction() as db:
        db.execute("UPDATE intake_queue SET max_attempts=1 WHERE request_id='r1'")

    first_claim = store.claim_intake(batch_size=10)
    assert {item["request_id"] for item in first_claim} == {"r1", "r3"}
    assert store.fail_intake("r1", "attempt limit reached") == "failed"

    # The dead-lettered r1 remains the FIFO barrier for u1, but not for u2.
    assert store.claim_intake(batch_size=10) == []

    store.retry_failed_intake("r1")
    # Retried place_order requests must reserve their Supabase intent again.
    store.mark_order_intent_registered("r1")
    retried = store.claim_intake(batch_size=10)
    assert [item["request_id"] for item in retried] == ["r1"]
    store.commit_local_result(
        "r1", "u1", "place_order", "sync_order", "a1",
        {"balance": "100"}, 1, 1, None, {"request_id": "r1"}, now,
    )
    following = store.claim_intake(batch_size=10)
    assert [item["request_id"] for item in following] == ["r2"]


def test_dead_letter_outbox_blocks_later_events_until_explicit_retry(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    with store.transaction() as db:
        for request_id, user_id in (("r1", "u1"), ("r2", "u1"), ("r3", "u2")):
            db.execute(
                """INSERT INTO outbox(
                       request_id,user_id,event_type,payload_json,status,
                       attempts,max_attempts,next_attempt_at,created_at
                   ) VALUES(?,?,?,'{}','pending',0,?,?,?)""",
                (request_id, user_id, "sync_order", 1 if request_id == "r1" else 10, now, now),
            )

    first_claim = store.claim_outbox(batch_size=10)
    assert {item["request_id"] for item in first_claim} == {"r1", "r3"}
    assert store.fail_outbox("r1", "attempt limit reached") == "failed"

    # The dead-lettered r1 remains the FIFO barrier for u1.
    assert store.claim_outbox(batch_size=10) == []

    store.retry_failed_outbox("r1")
    retried = store.claim_outbox(batch_size=10)
    assert [item["request_id"] for item in retried] == ["r1"]
    store.acknowledge_outbox("r1", now)
    following = store.claim_outbox(batch_size=10)
    assert [item["request_id"] for item in following] == ["r2"]

def test_invalid_ack_version_rolls_back_delivery_and_terminal_cleanup(tmp_path: Path) -> None:
    import pytest

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account("u1", "a1", {"balance": "100"}, 4, "initial")
    store.save_order(
        "o1", "u1", "a1", "open", 1,
        {"id": "o1", "status": "open", "version": 1}, "initial",
    )
    with store.transaction() as db:
        db.execute(
            """INSERT INTO outbox(
                   request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
               ) VALUES('r1','u1','sync_order','{}','pending','now','now')"""
        )

    with pytest.raises(ValueError, match="invalid_confirmed_account_version"):
        store.acknowledge_outbox(
            "r1", "ack", {"order_id": "o1", "status": "closed", "account_version": 5.5}
        )

    with store.reader() as db:
        outbox = db.execute(
            "SELECT status,acknowledged_at FROM outbox WHERE request_id='r1'"
        ).fetchone()
        account = db.execute(
            "SELECT account_version,updated_at FROM account_snapshots WHERE user_id='u1'"
        ).fetchone()
        order_count = db.execute(
            "SELECT count(*) FROM orders WHERE order_id='o1'"
        ).fetchone()[0]

    assert outbox["status"] == "pending"
    assert outbox["acknowledged_at"] is None
    assert account["account_version"] == 4
    assert account["updated_at"] == "initial"
    assert order_count == 1


def test_market_tick_commit_rolls_back_snapshot_orders_and_outbox_together(tmp_path: Path) -> None:
    import pytest

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    store.save_account(
        "u1", "a1", {"balance": "1000", "floating_pnl": "0"}, 1, "initial"
    )
    store.save_order(
        "o1", "u1", "a1", "open", 1,
        {"id": "o1", "user_id": "u1", "account_id": "a1", "status": "open", "version": 1},
        "initial",
    )
    changed_order = {
        "id": "o1", "user_id": "u1", "account_id": "a1", "status": "closed", "version": 2
    }
    missing_order = {
        "id": "missing", "user_id": "u1", "account_id": "a1", "status": "closed", "version": 2
    }
    with pytest.raises(ValueError, match="market_tick_order_missing_from_local_store"):
        store.commit_market_tick(
            user_id="u1", account_id="a1",
            account_snapshot={"balance": "900", "floating_pnl": "0"},
            expected_account_version=1, expected_local_version=1, new_local_version=2,
            changed_orders=[changed_order, missing_order],
            sync_events=[{
                "request_id": "r-market-1", "event_type": "sync_order",
                "payload": {"request_id": "r-market-1", "order": changed_order},
            }],
            now="tick",
        )
    assert store.load_account("u1") == {"balance": "1000", "floating_pnl": "0"}
    with store.reader() as db:
        order = db.execute("SELECT status,version FROM orders WHERE order_id='o1'").fetchone()
        assert tuple(order) == ("open", 1)
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0
    assert store.account_versions("u1") == (1, 1)


def test_request_receipt_lookup_is_payload_bound_and_replay_stable(
    tmp_path: Path,
) -> None:
    import pytest

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    payload = {"request_id": "r1", "size": "0.01"}
    accepted = store.accept_request("r1", "u1", "place_order", payload, "now")

    assert store.get_request_receipt("r1", "u1", "place_order", payload) == accepted
    assert store.get_request_receipt("r2", "u1", "place_order", payload) is None
    with pytest.raises(ValueError, match="different_payload"):
        store.get_request_receipt(
            "r1", "u1", "place_order", {"request_id": "r1", "size": "0.02"}
        )
    with pytest.raises(ValueError, match="different_identity"):
        store.get_request_receipt("r1", "u2", "place_order", payload)

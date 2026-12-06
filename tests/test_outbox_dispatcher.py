from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.outbox import OutboxDispatcher


class FakeSupabase:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_once = False

    async def _reply(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, payload))
        if self.fail_once:
            self.fail_once = False
            raise TimeoutError("ambiguous_network_timeout")
        event = payload.get("event_type")
        result: dict[str, Any] = {
            "request_id": payload["request_id"],
            "account_version": payload["expected_account_version"] + 1,
            "idempotent": False,
        }
        if name == "sync_order":
            result.update({
                "order_id": payload["order"]["id"],
                "order_status": payload["order"]["status"],
                "event_type": event,
            })
        elif name == "sync_pending_fill":
            result.update({
                "order_id": payload["order"]["id"],
                "order_status": "open",
                "event_type": "pending_fill",
            })
        else:
            result.update({
                "account_id": payload["account_id"],
                "liquidation_id": payload["liquidation_id"],
                "account_status": "liquidated",
                "event_type": "liquidation",
            })
        return result

    async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._reply("sync_order", payload)

    async def sync_pending_fill(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._reply("sync_pending_fill", payload)

    async def sync_liquidation(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._reply("sync_liquidation", payload)


def _insert_outbox(
    store: SQLiteStore, request_id: str, user_id: str, event_type: str,
    payload: dict[str, Any],
) -> None:
    now = datetime.now(UTC).isoformat()
    import json

    with store.transaction() as db:
        db.execute(
            """INSERT INTO outbox(
                   request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
               ) VALUES(?,?,?,?,'pending',?,?)""",
            (request_id, user_id, event_type, json.dumps(payload), now, now),
        )


def test_dispatcher_routes_all_supported_sync_event_types(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    fake = FakeSupabase()
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", {"balance": "10"}, 1, now)
    store.save_account("u2", "a2", {"balance": "10"}, 1, now)
    store.save_account("u3", "a3", {"balance": "10"}, 1, now)
    _insert_outbox(store, "r1", "u1", "sync_order", {
        "request_id": "r1", "event_type": "place_order",
        "expected_account_version": 1, "order": {"id": "o1", "status": "open"},
    })
    _insert_outbox(store, "r2", "u2", "sync_pending_fill", {
        "request_id": "r2", "expected_account_version": 1,
        "order": {"id": "o2", "status": "open"},
    })
    _insert_outbox(store, "r3", "u3", "sync_liquidation", {
        "request_id": "r3", "expected_account_version": 1,
        "account_id": "a3", "liquidation_id": "l3",
    })

    result = asyncio.run(OutboxDispatcher(store, fake).process_batch())

    assert result == {"claimed": 3, "delivered": 3, "failed": 0}
    assert [call[0] for call in fake.calls] == [
        "sync_order", "sync_pending_fill", "sync_liquidation"
    ]
    with store.reader() as db:
        statuses = db.execute("SELECT status FROM outbox ORDER BY outbox_id").fetchall()
    assert [row["status"] for row in statuses] == ["delivered"] * 3


def test_dispatcher_retries_ambiguous_rpc_failure_with_same_payload(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    fake = FakeSupabase()
    fake.fail_once = True
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", {"balance": "10"}, 1, now)
    payload = {
        "request_id": "r1", "event_type": "place_order",
        "expected_account_version": 1, "order": {"id": "o1", "status": "open"},
    }
    _insert_outbox(store, "r1", "u1", "sync_order", payload)
    dispatcher = OutboxDispatcher(store, fake)

    first = asyncio.run(dispatcher.process_batch())
    assert first == {"claimed": 1, "delivered": 0, "failed": 1}
    with store.reader() as db:
        row = db.execute(
            "SELECT status,attempts,payload_json FROM outbox WHERE request_id='r1'"
        ).fetchone()
    assert row["status"] == "pending"
    assert row["attempts"] == 1

    with store.transaction() as db:
        db.execute(
            "UPDATE outbox SET next_attempt_at=? WHERE request_id='r1'", (now,)
        )
    second = asyncio.run(dispatcher.process_batch())
    assert second == {"claimed": 1, "delivered": 1, "failed": 0}
    assert fake.calls[0][1] == fake.calls[1][1]
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id='r1'"
        ).fetchone()["status"] == "delivered"


def test_dispatcher_rebases_outbox_after_explicit_account_version_conflict(
    tmp_path: Path,
) -> None:
    class ConflictResponse:
        status_code = 400

        @staticmethod
        def json() -> dict[str, str]:
            return {
                "code": "P0001",
                "message": "Account version conflict: expected 7, current 8",
            }

    class AccountVersionConflict(Exception):
        response = ConflictResponse()

    class ConflictOnce(FakeSupabase):
        def __init__(self) -> None:
            super().__init__()
            self.conflict = True
            self.bootstrap_calls = 0

        async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]:
            self.calls.append(("sync_order", payload))
            if self.conflict:
                self.conflict = False
                raise AccountVersionConflict("account_version_conflict")
            return await self._reply("sync_order", payload)

        async def bootstrap_account(self, user_id: str) -> dict[str, Any]:
            assert user_id == "u1"
            self.bootstrap_calls += 1
            return {
                "account": {
                    "id": "a1", "account_version": 8, "leverage": 300,
                    "balance": Decimal("1100.00000000"),
                    "equity": Decimal("1100.00000000"),
                    "floating_pnl": Decimal("0"),
                    "used_margin": Decimal("0"), "free_margin": Decimal("1100"),
                    "pending_margin": Decimal("0"), "margin_level": None,
                    "is_active": True, "liquidation_status": "active",
                },
                "active_orders": [],
            }

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    order = {
        "id": "o1", "account_id": "a1", "user_id": "u1",
        "symbol": "XAUUSD", "side": "buy", "order_type": "market",
        "size": Decimal("0.10"), "status": "open", "leverage": 300,
        "margin": Decimal("66.66666667"), "commission": Decimal("4.00000000"),
        "pnl": Decimal("0"), "entry_price": Decimal("2000.50"), "version": 1,
        "pending_price": None, "stop_loss": None, "take_profit": None,
        "liquidation_id": None, "execution_request_id": "r1",
    }
    snapshot = {
        "balance": Decimal("996.00000000"),
        "equity": Decimal("1008.50000000"),
        "floating_pnl": Decimal("12.50000000"),
        "used_margin": Decimal("66.66666667"),
        "free_margin": Decimal("941.83333333"),
        "pending_margin": Decimal("0"),
        "margin_level": Decimal("1512.75000000"),
        "leverage": 300, "is_active": True, "liquidation_status": "active",
    }
    store.save_account("u1", "a1", snapshot, 7, now)
    store.save_order("o1", "u1", "a1", "open", 1, order, now)
    payload = {
        "request_id": "r1", "event_type": "place_order",
        "user_id": "u1", "account_id": "a1",
        "expected_account_version": 7,
        "order": order,
        "account_snapshot": {
            "balance": Decimal("996.00000000"),
            "equity": Decimal("1008.50000000"),
            "floating_pnl": Decimal("12.50000000"),
            "used_margin": Decimal("66.66666667"),
            "free_margin": Decimal("941.83333333"),
            "pending_margin": Decimal("0"),
            "margin_level": Decimal("1512.75000000"),
        },
    }
    _insert_outbox(store, "r1", "u1", "sync_order", payload)
    fake = ConflictOnce()
    dispatcher = OutboxDispatcher(store, fake)

    recovered = asyncio.run(dispatcher.process_batch())

    assert recovered == {"claimed": 1, "delivered": 0, "failed": 1}
    assert fake.bootstrap_calls == 1
    with store.reader() as db:
        row = db.execute(
            "SELECT status,payload_json FROM outbox WHERE request_id='r1'"
        ).fetchone()
        account = db.execute(
            "SELECT account_version,snapshot_json FROM account_snapshots WHERE user_id='u1'"
        ).fetchone()
    assert row["status"] == "pending"
    rebased_payload = json.loads(row["payload_json"], parse_float=Decimal)
    assert rebased_payload["expected_account_version"] == 8
    assert rebased_payload["account_snapshot"]["balance"] == Decimal("1096.00000000")
    assert account["account_version"] == 8
    rebased_account = json.loads(account["snapshot_json"], parse_float=Decimal)
    assert rebased_account["balance"] == Decimal("1096.00000000")

    delivered = asyncio.run(dispatcher.process_batch())
    assert delivered == {"claimed": 1, "delivered": 1, "failed": 0}
    assert fake.calls[-1][1]["expected_account_version"] == 8
    assert fake.calls[-1][1]["account_snapshot"]["balance"] == Decimal("1096.00000000")


def test_dispatcher_rejects_mismatched_ack_and_keeps_event_pending(
    tmp_path: Path,
) -> None:
    class WrongAck(FakeSupabase):
        async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]:
            result = await self._reply("sync_order", payload)
            result["request_id"] = "another-request"
            return result

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    _insert_outbox(store, "r1", "u1", "sync_order", {
        "request_id": "r1", "event_type": "place_order",
        "expected_account_version": 1, "order": {"id": "o1", "status": "open"},
    })
    result = asyncio.run(OutboxDispatcher(store, WrongAck()).process_batch())
    assert result == {"claimed": 1, "delivered": 0, "failed": 1}
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id='r1'"
        ).fetchone()["status"] == "pending"


def test_liquidation_ack_refreshes_and_evicts_idle_runtime_after_terminal_cleanup(
    tmp_path: Path,
) -> None:
    from trustmoney_engine.runtime.manager import RuntimeManager

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account(
        "u1", "a1",
        {
            "balance": "-10", "equity": "-10", "floating_pnl": "0",
            "used_margin": "0", "free_margin": "-10", "pending_margin": "0",
            "margin_level": None, "liquidation_status": "liquidated",
        },
        1, now,
    )
    store.save_order(
        "o1", "u1", "a1", "closed", 2,
        {"id": "o1", "status": "closed", "liquidation_id": "l1"}, now,
    )
    _insert_outbox(store, "r1", "u1", "sync_liquidation", {
        "request_id": "r1", "expected_account_version": 1,
        "account_id": "a1", "liquidation_id": "l1",
    })
    runtimes = RuntimeManager(store)
    runtimes.get_or_load("u1")
    fake = FakeSupabase()

    result = asyncio.run(OutboxDispatcher(store, fake, runtimes).process_batch())

    assert result == {"claimed": 1, "delivered": 1, "failed": 0}
    assert runtimes.cached_user_ids() == set()
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM orders").fetchone()[0] == 0


def test_outbox_claim_preserves_decimal_json_numbers_exactly(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    with store.transaction() as db:
        db.execute(
            """INSERT INTO outbox(
                   request_id,user_id,event_type,payload_json,status,next_attempt_at,created_at
               ) VALUES(?,?,?,?,?,?,?)""",
            (
                "r-decimal", "u-decimal", "sync_order",
                '{"request_id":"r-decimal","amount":123456789.12345678}',
                "pending", now, now,
            ),
        )

    claimed = store.claim_outbox()

    assert claimed[0]["payload"]["amount"] == Decimal("123456789.12345678")
    assert isinstance(claimed[0]["payload"]["amount"], Decimal)


def test_dispatcher_rejects_liquidation_ack_with_wrong_event_type(tmp_path: Path) -> None:
    class WrongLiquidationAck(FakeSupabase):
        async def sync_liquidation(self, payload: dict[str, Any]) -> dict[str, Any]:
            result = await self._reply("sync_liquidation", payload)
            result["event_type"] = "sync_liquidation"
            return result

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    _insert_outbox(store, "liq-1", "u1", "sync_liquidation", {
        "request_id": "liq-1", "expected_account_version": 1,
        "account_id": "a1", "liquidation_id": "l1",
    })
    result = asyncio.run(
        OutboxDispatcher(store, WrongLiquidationAck()).process_batch()
    )
    assert result == {"claimed": 1, "delivered": 0, "failed": 1}
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id='liq-1'"
        ).fetchone()["status"] == "pending"


def test_outbox_fifo_is_per_user_and_expired_lease_is_reclaimed(
    tmp_path: Path,
) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    first = {
        "request_id": "fifo-1", "event_type": "place_order",
        "expected_account_version": 1,
        "order": {"id": "o1", "status": "open"},
    }
    second = {
        "request_id": "fifo-2", "event_type": "close_order",
        "expected_account_version": 2,
        "order": {"id": "o1", "status": "closed"},
    }
    other_user = {
        "request_id": "other-user", "event_type": "place_order",
        "expected_account_version": 1,
        "order": {"id": "o2", "status": "open"},
    }
    _insert_outbox(store, "fifo-1", "u1", "sync_order", first)
    _insert_outbox(store, "fifo-2", "u1", "sync_order", second)
    _insert_outbox(store, "other-user", "u2", "sync_order", other_user)

    claimed = store.claim_outbox(batch_size=10)

    assert {item["request_id"] for item in claimed} == {"fifo-1", "other-user"}
    assert next(item for item in claimed if item["request_id"] == "fifo-1")["payload"] == first
    with store.transaction() as db:
        db.execute(
            "UPDATE outbox SET lease_expires_at=? WHERE request_id='fifo-1'",
            ("2000-01-01T00:00:00+00:00",),
        )

    # A fresh dispatcher/store instance sees the durable expired lease and reclaims
    # the same immutable request rather than generating a new operation.
    recovered = store.claim_outbox(batch_size=10)
    assert [item["request_id"] for item in recovered] == ["fifo-1"]
    assert recovered[0]["payload"] == first
    with store.reader() as db:
        row = db.execute(
            "SELECT attempts,status FROM outbox WHERE request_id='fifo-1'"
        ).fetchone()
    assert row["attempts"] == 2
    assert row["status"] == "processing"


def test_dead_letter_is_fifo_barrier_until_explicit_retry(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    fake = FakeSupabase()
    fake.fail_once = True
    first = {
        "request_id": "dead-1", "event_type": "place_order",
        "expected_account_version": 1,
        "order": {"id": "o1", "status": "open"},
    }
    second = {
        "request_id": "dead-2", "event_type": "place_order",
        "expected_account_version": 2,
        "order": {"id": "o2", "status": "open"},
    }
    _insert_outbox(store, "dead-1", "u1", "sync_order", first)
    _insert_outbox(store, "dead-2", "u1", "sync_order", second)
    with store.transaction() as db:
        db.execute("UPDATE outbox SET max_attempts=1 WHERE request_id='dead-1'")

    failed = asyncio.run(OutboxDispatcher(store, fake).process_batch())
    assert failed == {"claimed": 1, "delivered": 0, "failed": 1}
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id='dead-1'"
        ).fetchone()["status"] == "failed"
    assert store.claim_outbox(batch_size=10) == []

    store.retry_failed_outbox("dead-1")
    recovered = asyncio.run(OutboxDispatcher(store, fake).process_batch())
    assert recovered == {"claimed": 1, "delivered": 1, "failed": 0}
    following = asyncio.run(OutboxDispatcher(store, fake).process_batch())
    assert following == {"claimed": 1, "delivered": 1, "failed": 0}
    assert [call[1]["request_id"] for call in fake.calls] == [
        "dead-1", "dead-1", "dead-2"
    ]


def test_ambiguous_remote_commit_replays_exact_request_and_deletes_terminal_only_after_ack(
    tmp_path: Path,
) -> None:
    class CommitThenTimeout(FakeSupabase):
        def __init__(self) -> None:
            super().__init__()
            self.committed_request_ids: set[str] = set()
            self.fail_after_commit = True

        async def sync_order(self, payload: dict[str, Any]) -> dict[str, Any]:
            self.calls.append(("sync_order", payload))
            self.committed_request_ids.add(str(payload["request_id"]))
            if self.fail_after_commit:
                self.fail_after_commit = False
                raise TimeoutError("response_lost_after_remote_commit")
            result = await self._reply("sync_order", payload)
            result["idempotent"] = payload["request_id"] in self.committed_request_ids
            return result

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_order(
        "o-terminal", "u1", "a1", "closed", 2,
        {"id": "o-terminal", "status": "closed"}, now,
    )
    payload = {
        "request_id": "ambiguous-1", "event_type": "close_order",
        "expected_account_version": 1,
        "order": {"id": "o-terminal", "status": "closed"},
    }
    _insert_outbox(store, "ambiguous-1", "u1", "sync_order", payload)
    fake = CommitThenTimeout()
    dispatcher = OutboxDispatcher(store, fake)

    first = asyncio.run(dispatcher.process_batch())
    assert first == {"claimed": 1, "delivered": 0, "failed": 1}
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM orders WHERE order_id='o-terminal'"
        ).fetchone() is not None
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id='ambiguous-1'"
        ).fetchone()["status"] == "pending"

    with store.transaction() as db:
        db.execute(
            "UPDATE outbox SET next_attempt_at=? WHERE request_id='ambiguous-1'",
            (now,),
        )
    second = asyncio.run(dispatcher.process_batch())
    assert second == {"claimed": 1, "delivered": 1, "failed": 0}
    assert fake.calls[0][1] == fake.calls[1][1]
    assert len(fake.committed_request_ids) == 1
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id='ambiguous-1'"
        ).fetchone()["status"] == "delivered"
        assert db.execute(
            "SELECT count(*) FROM orders WHERE order_id='o-terminal'"
        ).fetchone()[0] == 0


def test_runtime_refresh_failure_after_durable_ack_invalidates_cache_without_retry(
    tmp_path: Path,
) -> None:
    from trustmoney_engine.runtime.manager import RuntimeManager

    class BrokenRefreshRuntime(RuntimeManager):
        def refresh(self, user_id: str) -> Any:
            raise RuntimeError("simulated_cache_refresh_failure")

    store = SQLiteStore(tmp_path / "engine.sqlite3")
    now = datetime.now(UTC).isoformat()
    store.save_account("u1", "a1", {"balance": "10"}, 1, now)
    store.save_order(
        "o1", "u1", "a1", "closed", 2,
        {"id": "o1", "status": "closed"}, now,
    )
    _insert_outbox(store, "r1", "u1", "sync_order", {
        "request_id": "r1", "event_type": "close_order",
        "expected_account_version": 1,
        "order": {"id": "o1", "status": "closed"},
    })
    runtimes = BrokenRefreshRuntime(store)
    runtimes.get_or_load("u1")

    result = asyncio.run(
        OutboxDispatcher(store, FakeSupabase(), runtimes).process_batch()
    )

    assert result == {"claimed": 1, "delivered": 1, "failed": 0}
    assert runtimes.cached_user_ids() == set()
    with store.reader() as db:
        assert db.execute(
            "SELECT status FROM outbox WHERE request_id='r1'"
        ).fetchone()["status"] == "delivered"
        assert db.execute(
            "SELECT count(*) FROM orders WHERE order_id='o1'"
        ).fetchone()[0] == 0
        assert db.execute(
            "SELECT account_version FROM account_snapshots WHERE user_id='u1'"
        ).fetchone()["account_version"] == 2

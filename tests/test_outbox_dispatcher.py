from __future__ import annotations

import asyncio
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

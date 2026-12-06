
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import trustmoney_engine.api.app as app_module
from trustmoney_engine.api.app import create_app
from trustmoney_engine.storage.sqlite_store import SQLiteStore


def test_order_intake_requires_configured_processing_and_is_durable_before_202(
    tmp_path: Path,
) -> None:
    token = "x" * 40
    body = {
        "request_id": str(uuid4()),
        "user_id": str(uuid4()),
        "account_id": str(uuid4()),
        "operation": "place_order",
        "symbol": "XAUUSD",
        "side": "buy",
        "order_type": "market",
        "size": "0.01",
    }
    unconfigured_db = tmp_path / "unconfigured.sqlite3"
    unconfigured_app = create_app(unconfigured_db, token)
    unconfigured_client = TestClient(unconfigured_app)
    assert unconfigured_client.post("/internal/v1/order-intents", json=body).status_code == 401
    unavailable = unconfigured_client.post(
        "/internal/v1/order-intents", json=body,
        headers={"X-Worker-Token": token},
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["detail"] == "order_intake_unavailable"
    unconfigured_store = SQLiteStore(unconfigured_db)
    with unconfigured_store.reader() as db:
        assert db.execute("select count(*) from request_receipts").fetchone()[0] == 0
        assert db.execute("select count(*) from intake_queue").fetchone()[0] == 0

    configured_db = tmp_path / "configured.sqlite3"
    class IdleSupabase:
        async def register_order_intent(self, _payload: dict[str, object]) -> dict[str, object]:
            return {"status": "pending", "idempotent": False}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(app_module, "SupabaseEngineClient", lambda *_args, **_kwargs: IdleSupabase())
    configured_app = create_app(
        configured_db, token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
    try:
        with TestClient(configured_app) as configured_client:
            assert configured_app.state.order_intake_worker.is_running
            configured_app.state.market_state.set_market_state(
                "XAUUSD", "open", checked_at=datetime.now(UTC)
            )
            response = configured_client.post(
                "/internal/v1/order-intents", json=body,
                headers={"X-Worker-Token": token},
            )
            assert response.status_code == 202
            assert response.json()["state"] == "accepted_for_processing"
            configured_store = SQLiteStore(configured_db)
            with configured_store.reader() as db:
                assert db.execute("select count(*) from request_receipts").fetchone()[0] == 1
                assert db.execute("select count(*) from intake_queue").fetchone()[0] == 1
                intent_state = db.execute(
                    "select order_intent_state from intake_queue where request_id=?",
                    (body["request_id"],),
                ).fetchone()[0]
                assert intent_state == 1
                assert db.execute("select count(*) from outbox").fetchone()[0] == 0
    finally:
        monkeypatch.undo()

def test_market_readiness_is_unavailable_without_configured_feed(tmp_path: Path) -> None:
    app = create_app(tmp_path / "engine.sqlite3", "x" * 40)
    with TestClient(app) as client:
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {
        "ready": False,
        "status": "disconnected",
        "missing_symbols": [],
        "stale_symbols": [],
        "closed_symbols": [],
        "unknown_market_state_symbols": [],
    }


def test_fastapi_lifespan_restores_durable_work_and_manages_workers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = tmp_path / "engine.sqlite3"
    store = SQLiteStore(database)
    now = datetime.now(UTC).isoformat()
    store.save_account(
        "u1", "a1",
        {
            "id": "a1", "balance": "100", "equity": "100",
            "floating_pnl": "0", "used_margin": "0", "free_margin": "100",
            "pending_margin": "0", "margin_level": None, "leverage": 300,
            "account_version": 1, "is_active": True,
            "profile_active": True, "liquidation_status": "active",
        },
        1, now,
    )
    store.accept_request(
        "r-startup", "u1", "place_order",
        {
            "request_id": "r-startup", "user_id": "u1", "account_id": "a1",
            "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
            "order_type": "market", "size": "0.01",
        },
        now,
        order_intent_registered=False,
    )
    monkeypatch.setattr(
        app_module, "SupabaseEngineClient",
        lambda *_args, **_kwargs: object(),
    )
    app = create_app(
        database, "x" * 40,
        supabase_url="https://example.invalid",
        supabase_service_role_key="test-service-role-key",
    )

    with TestClient(app):
        intake = app.state.order_intake_worker
        outbox = app.state.outbox_dispatcher
        assert intake is not None and intake.is_running
        assert outbox is not None and outbox.is_running
        assert intake.runtimes.cached_user_ids() == {"u1"}
        with store.reader() as db:
            queue = db.execute(
                "SELECT status,attempts FROM intake_queue WHERE request_id='r-startup'"
            ).fetchone()
        # Without a live feed, startup recovery preserves the intent without consuming retries.
        assert tuple(queue) == ("accepted", 0)

    assert not intake.is_running
    assert not outbox.is_running


def test_closed_market_rejects_market_order_and_manual_close_before_queueing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "x" * 40
    database = tmp_path / "engine.sqlite3"
    store = SQLiteStore(database)
    user_id = str(uuid4())
    account_id = str(uuid4())
    order_id = str(uuid4())
    now = datetime.now(UTC).isoformat()
    store.save_account(
        user_id, account_id,
        {
            "id": account_id, "balance": "1000", "equity": "1000",
            "floating_pnl": "0", "used_margin": "66.66666667",
            "free_margin": "933.33333333", "pending_margin": "0",
            "margin_level": "1500", "leverage": 300,
            "account_version": 1, "is_active": True,
            "profile_active": True, "liquidation_status": "active",
        },
        1, now,
    )
    order = {
        "id": order_id, "user_id": user_id, "account_id": account_id,
        "symbol": "XAUUSD", "side": "buy", "order_type": "market",
        "size": "0.10", "status": "open", "leverage": 300,
        "margin": "66.66666667", "commission": "4", "pnl": "0",
        "pending_price": None, "entry_price": "2000", "exit_price": None,
        "stop_loss": None, "take_profit": None, "version": 1,
    }
    store.save_order(order_id, user_id, account_id, "open", 1, order, now)

    class IdleSupabase:
        async def claim_outbox(
            self, *_args: object, **_kwargs: object
        ) -> list[dict[str, object]]:
            return []

    class ConnectedFeed:
        def __init__(self, _url: str, _state: object, **_kwargs: object) -> None:
            self.is_connected = False
            self.is_handshaken = False

        async def start(self) -> None:
            self.is_connected = True
            self.is_handshaken = True

        async def stop(self) -> None:
            self.is_connected = False
            self.is_handshaken = False

    monkeypatch.setattr(
        app_module, "SupabaseEngineClient",
        lambda *_args, **_kwargs: IdleSupabase(),
    )
    monkeypatch.setattr(app_module, "PriceFeedClient", ConnectedFeed)
    app = create_app(
        database, token,
        price_feed_url="wss://example.invalid/ws",
        price_startup_timeout_seconds=0.01,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )

    with TestClient(app) as client:
        app.state.market_state.set_market_state(
            "XAUUSD", "closed", checked_at=datetime.now(UTC)
        )
        close_response = client.post(
            "/internal/v1/order-intents",
            json={
                "request_id": str(uuid4()), "user_id": user_id, "account_id": account_id,
                "operation": "close_order", "order_id": order_id,
            },
            headers={"X-Worker-Token": token},
        )
        market_response = client.post(
            "/internal/v1/order-intents",
            json={
                "request_id": str(uuid4()), "user_id": user_id, "account_id": account_id,
                "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
                "order_type": "market", "size": "0.01",
            },
            headers={"X-Worker-Token": token},
        )
        assert close_response.status_code == 409, close_response.text
        assert close_response.json()["detail"] == "market_closed_manual_close_not_allowed"
        assert market_response.status_code == 409, market_response.text
        assert market_response.json()["detail"] == "market_closed"

    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 0


def test_order_intent_replay_returns_original_receipt_before_market_checks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "x" * 40
    database = tmp_path / "engine.sqlite3"
    register_calls: list[dict[str, object]] = []

    class RecordingSupabase:
        async def register_order_intent(
            self, payload: dict[str, object]
        ) -> dict[str, object]:
            register_calls.append(dict(payload))
            return {"status": "pending", "idempotent": False}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    monkeypatch.setattr(
        app_module, "SupabaseEngineClient",
        lambda *_args, **_kwargs: RecordingSupabase(),
    )
    app = create_app(
        database, token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
    user_id = str(uuid4())
    account_id = str(uuid4())
    headers = {"X-Worker-Token": token}

    with TestClient(app) as client:
        app.state.market_state.set_market_state(
            "XAUUSD", "open", checked_at=datetime.now(UTC)
        )
        bodies = [
            {
                "request_id": str(uuid4()), "user_id": user_id, "account_id": account_id,
                "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
                "order_type": "market", "size": "0.01",
            }
            for _ in range(3)
        ]

        # Three intentional buys with distinct request IDs are three independent intents.
        accepted = [
            client.post("/internal/v1/order-intents", json=body, headers=headers)
            for body in bodies
        ]
        assert [response.status_code for response in accepted] == [202, 202, 202]
        assert len(register_calls) == 3

        app.state.market_state.set_market_state(
            "XAUUSD", "closed", checked_at=datetime.now(UTC)
        )
        replay = client.post(
            "/internal/v1/order-intents", json=bodies[0], headers=headers
        )
        assert replay.status_code == 202
        assert replay.json() == accepted[0].json()
        assert len(register_calls) == 3

        changed_payload = {**bodies[0], "size": "0.02"}
        reused_id = client.post(
            "/internal/v1/order-intents", json=changed_payload, headers=headers
        )
        assert reused_id.status_code == 409
        assert reused_id.json()["detail"] == "request_id_reused_with_different_payload"
        assert len(register_calls) == 3

    with SQLiteStore(database).reader() as db:
        assert db.execute("SELECT count(*) FROM request_receipts").fetchone()[0] == 3
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 3


@pytest.mark.asyncio
async def test_concurrent_order_intent_retries_create_one_receipt_and_reservation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    import httpx

    token = "x" * 40
    database = tmp_path / "engine.sqlite3"
    register_calls: list[dict[str, object]] = []

    class RecordingSupabase:
        async def register_order_intent(
            self, payload: dict[str, object]
        ) -> dict[str, object]:
            register_calls.append(dict(payload))
            await asyncio.sleep(0.02)
            return {"status": "pending", "idempotent": False}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

        async def claim_outbox(
            self, *_args: object, **_kwargs: object
        ) -> list[dict[str, object]]:
            return []

    monkeypatch.setattr(
        app_module, "SupabaseEngineClient",
        lambda *_args, **_kwargs: RecordingSupabase(),
    )
    app = create_app(
        database, token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
    body = {
        "request_id": str(uuid4()), "user_id": str(uuid4()), "account_id": str(uuid4()),
        "operation": "place_order", "symbol": "XAUUSD", "side": "buy",
        "order_type": "market", "size": "0.01",
    }

    async with app.router.lifespan_context(app):
        app.state.market_state.set_market_state(
            "XAUUSD", "open", checked_at=datetime.now(UTC)
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://engine") as client:
            responses = await asyncio.gather(*(
                client.post(
                    "/internal/v1/order-intents",
                    json=body,
                    headers={"X-Worker-Token": token},
                )
                for _ in range(8)
            ))

    assert [response.status_code for response in responses] == [202] * 8
    assert all(response.json() == responses[0].json() for response in responses)
    assert len(register_calls) == 1
    with SQLiteStore(database).reader() as db:
        assert db.execute("SELECT count(*) FROM request_receipts").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 1

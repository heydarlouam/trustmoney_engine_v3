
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
    report = response.json()
    assert response.status_code == 503
    assert report["ready"] is False
    assert report["status"] == "disconnected"
    assert report["missing_symbols"] == []
    assert report["stale_symbols"] == []
    assert report["closed_symbols"] == []
    assert report["unknown_market_state_symbols"] == []
    assert report["tick_processing"]["pending_ticks"] == 0
    assert set(report["symbol_processing_states"]) == {
        "XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"
    }
    assert all(
        state == "LIVE" for state in report["symbol_processing_states"].values()
    )
    assert all(
        metrics["pending_ticks"] == 0
        for metrics in report["symbol_tick_metrics"].values()
    )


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


def test_closed_market_rejects_market_and_mutations_but_accepts_pending_intent(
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

        async def register_order_intent(
            self, _payload: dict[str, object]
        ) -> dict[str, str]:
            return {"status": "pending"}

    class ConnectedFeed:
        def __init__(self, _url: str, _state: object, **_kwargs: object) -> None:
            self.is_connected = False
            self.is_handshaken = False
            self.is_protocol_ready = False
            self.recovery_required_symbols: dict[str, str] = {}

        async def start(self) -> None:
            self.is_connected = True
            self.is_handshaken = True
            self.is_protocol_ready = True

        async def stop(self) -> None:
            self.is_connected = False
            self.is_handshaken = False
            self.is_protocol_ready = False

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
        cancel_response = client.post(
            "/internal/v1/order-intents",
            json={
                "request_id": str(uuid4()), "user_id": user_id, "account_id": account_id,
                "operation": "cancel_order", "order_id": order_id,
            },
            headers={"X-Worker-Token": token},
        )
        modify_response = client.post(
            "/internal/v1/order-intents",
            json={
                "request_id": str(uuid4()), "user_id": user_id, "account_id": account_id,
                "operation": "modify_order", "order_id": order_id, "stop_loss": "1990",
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
        pending_request_id = str(uuid4())
        pending_response = client.post(
            "/internal/v1/order-intents",
            json={
                "request_id": pending_request_id, "user_id": user_id,
                "account_id": account_id, "operation": "place_order",
                "symbol": "XAUUSD", "side": "buy", "order_type": "limit",
                "size": "0.01", "pending_price": "1900",
            },
            headers={"X-Worker-Token": token},
        )
        assert close_response.status_code == 409, close_response.text
        assert close_response.json()["detail"] == "market_closed_manual_close_not_allowed"
        assert cancel_response.status_code == 409, cancel_response.text
        assert cancel_response.json()["detail"] == "market_closed_order_mutation_not_allowed"
        assert modify_response.status_code == 409, modify_response.text
        assert modify_response.json()["detail"] == "market_closed_order_mutation_not_allowed"
        assert market_response.status_code == 409, market_response.text
        assert market_response.json()["detail"] == "market_closed"
        assert pending_response.status_code == 202, pending_response.text
        assert store.order_intent_registration_state(pending_request_id) == 1

        app.state.market_state.mark_all_unknown()
        unknown_request_id = str(uuid4())
        unknown_pending_response = client.post(
            "/internal/v1/order-intents",
            json={
                "request_id": unknown_request_id, "user_id": user_id,
                "account_id": account_id, "operation": "place_order",
                "symbol": "XAUUSD", "side": "buy", "order_type": "limit",
                "size": "0.01", "pending_price": "1900",
            },
            headers={"X-Worker-Token": token},
        )
        assert unknown_pending_response.status_code == 409
        assert unknown_pending_response.json()["detail"] == "market_state_unavailable"

    with store.reader() as db:
        queued = db.execute(
            "SELECT operation,order_intent_state FROM intake_queue WHERE request_id=?",
            (pending_request_id,),
        ).fetchone()
        assert queued is not None
        assert tuple(queued) == ("place_order", 1)
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 1


def test_duplicate_order_request_replays_receipt_without_reregistering_or_market_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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

    class CountingSupabase:
        def __init__(self) -> None:
            self.register_calls = 0

        async def register_order_intent(
            self, _payload: dict[str, object]
        ) -> dict[str, object]:
            self.register_calls += 1
            return {"status": "pending", "idempotent": self.register_calls > 1}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    fake = CountingSupabase()
    monkeypatch.setattr(
        app_module, "SupabaseEngineClient", lambda *_args, **_kwargs: fake
    )
    app = create_app(
        tmp_path / "idempotent.sqlite3",
        token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
    headers = {"X-Worker-Token": token}

    with TestClient(app) as client:
        app.state.market_state.set_market_state(
            "XAUUSD", "open", checked_at=datetime.now(UTC)
        )
        first = client.post("/internal/v1/order-intents", json=body, headers=headers)
        assert first.status_code == 202, first.text
        assert fake.register_calls == 1

        # The market may close after acceptance; a retry must replay the
        # original acceptance instead of applying current-state validation.
        app.state.market_state.set_market_state(
            "XAUUSD", "closed", checked_at=datetime.now(UTC)
        )
        replay = client.post("/internal/v1/order-intents", json=body, headers=headers)
        assert replay.status_code == 202, replay.text
        assert replay.json() == first.json()
        assert fake.register_calls == 1

        # A previously rejected local intent must not be resurrected by an
        # API replay. Only the explicit failed-intake retry path may re-register.
        store = SQLiteStore(tmp_path / "idempotent.sqlite3")
        with store.transaction() as db:
            db.execute(
                """UPDATE intake_queue SET status='failed',order_intent_state=2
                   WHERE request_id=?""",
                (body["request_id"],),
            )
        rejected_replay = client.post(
            "/internal/v1/order-intents", json=body, headers=headers
        )
        assert rejected_replay.status_code == 202, rejected_replay.text
        assert rejected_replay.json() == first.json()
        assert fake.register_calls == 1

        changed = {**body, "size": "0.02"}
        conflict = client.post(
            "/internal/v1/order-intents", json=changed, headers=headers
        )
        assert conflict.status_code == 409
        assert conflict.json()["detail"] == "request_id_reused_with_different_payload"
        assert fake.register_calls == 1

    with SQLiteStore(tmp_path / "idempotent.sqlite3").reader() as db:
        assert db.execute("SELECT count(*) FROM request_receipts").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 1


def test_duplicate_order_request_retries_only_an_unconfirmed_intent_registration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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

    class FlakySupabase:
        def __init__(self) -> None:
            self.register_calls = 0

        async def register_order_intent(
            self, _payload: dict[str, object]
        ) -> dict[str, object]:
            self.register_calls += 1
            if self.register_calls == 1:
                raise TimeoutError("simulated registration timeout")
            return {"status": "pending", "idempotent": True}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    fake = FlakySupabase()
    monkeypatch.setattr(
        app_module, "SupabaseEngineClient", lambda *_args, **_kwargs: fake
    )
    app = create_app(
        tmp_path / "registration-retry.sqlite3",
        token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
    headers = {"X-Worker-Token": token}

    with TestClient(app) as client:
        app.state.market_state.set_market_state(
            "XAUUSD", "open", checked_at=datetime.now(UTC)
        )
        first = client.post("/internal/v1/order-intents", json=body, headers=headers)
        assert first.status_code == 503
        assert fake.register_calls == 1

        app.state.market_state.set_market_state(
            "XAUUSD", "closed", checked_at=datetime.now(UTC)
        )
        replay = client.post("/internal/v1/order-intents", json=body, headers=headers)
        assert replay.status_code == 202, replay.text
        assert fake.register_calls == 2

        store = SQLiteStore(tmp_path / "registration-retry.sqlite3")
        assert store.order_intent_registration_state(body["request_id"]) == 1
        with store.reader() as db:
            assert db.execute("SELECT count(*) FROM request_receipts").fetchone()[0] == 1
            assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 1

def test_api_rejects_market_order_only_when_its_symbol_lane_requires_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = "x" * 40
    database = tmp_path / "symbol-recovery.sqlite3"

    class IdleSupabase:
        async def register_order_intent(
            self, _payload: dict[str, object]
        ) -> dict[str, object]:
            return {"status": "pending", "idempotent": False}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    monkeypatch.setattr(
        app_module,
        "SupabaseEngineClient",
        lambda *_args, **_kwargs: IdleSupabase(),
    )
    app = create_app(
        database,
        token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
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

    with TestClient(app) as client:
        client.app.state.market_tick_processor._symbol_states["XAUUSD"] = (
            "RECOVERY_REQUIRED"
        )
        response = client.post(
            "/internal/v1/order-intents",
            json=body,
            headers={"X-Worker-Token": token},
        )

    assert response.status_code == 409
    assert response.json()["detail"] == "market_tick_recovery_required"
    store = SQLiteStore(database)
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM request_receipts").fetchone()[0] == 0

def test_api_accepts_market_order_during_transient_backpressure_for_deferred_processing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = "x" * 40
    database = tmp_path / "symbol-backpressure.sqlite3"

    class IdleSupabase:
        async def register_order_intent(
            self, _payload: dict[str, object]
        ) -> dict[str, object]:
            return {"status": "pending", "idempotent": False}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    monkeypatch.setattr(
        app_module,
        "SupabaseEngineClient",
        lambda *_args, **_kwargs: IdleSupabase(),
    )
    app = create_app(
        database,
        token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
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

    with TestClient(app) as client:
        client.app.state.market_tick_processor._symbol_states["XAUUSD"] = (
            "BACKPRESSURED"
        )
        client.app.state.market_state.set_market_state(
            "XAUUSD", "open", checked_at=datetime.now(UTC)
        )
        response = client.post(
            "/internal/v1/order-intents",
            json=body,
            headers={"X-Worker-Token": token},
        )

    assert response.status_code == 202
    store = SQLiteStore(database)
    with store.reader() as db:
        row = db.execute(
            "SELECT status,attempts FROM intake_queue WHERE request_id=?",
            (body["request_id"],),
        ).fetchone()
    assert row is not None
    assert row["status"] == "accepted"
    assert row["attempts"] == 0


@pytest.mark.asyncio
async def test_concurrent_same_request_retries_serialize_registration_and_preserve_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    import httpx

    token = "x" * 40
    database = tmp_path / "concurrent-idempotency.sqlite3"
    register_calls = 0

    class FlakySupabase:
        async def register_order_intent(
            self, _payload: dict[str, object]
        ) -> dict[str, object]:
            nonlocal register_calls
            register_calls += 1
            await asyncio.sleep(0.02)
            if register_calls == 1:
                raise TimeoutError("simulated ambiguous registration timeout")
            return {"status": "pending", "idempotent": True}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    fake = FlakySupabase()
    monkeypatch.setattr(
        app_module, "SupabaseEngineClient", lambda *_args, **_kwargs: fake
    )
    app = create_app(
        database,
        token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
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

    assert sum(response.status_code == 503 for response in responses) == 1
    assert sum(response.status_code == 202 for response in responses) == 7
    assert register_calls == 2
    store = SQLiteStore(database)
    assert store.order_intent_registration_state(body["request_id"]) == 1
    with store.reader() as db:
        assert db.execute("SELECT count(*) FROM request_receipts").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM intake_queue").fetchone()[0] == 1


@pytest.mark.asyncio
async def test_distinct_intent_ids_are_not_serialized_or_deduplicated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    import httpx

    token = "x" * 40
    database = tmp_path / "distinct-intents.sqlite3"
    register_calls: list[str] = []

    class RecordingSupabase:
        async def register_order_intent(
            self, payload: dict[str, object]
        ) -> dict[str, object]:
            register_calls.append(str(payload["request_id"]))
            await asyncio.sleep(0.02)
            return {"status": "pending", "idempotent": False}

        async def reject_order_intent(
            self, _request_id: str, _user_id: str, _error: str
        ) -> dict[str, object]:
            return {"status": "rejected", "idempotent": False}

    fake = RecordingSupabase()
    monkeypatch.setattr(
        app_module, "SupabaseEngineClient", lambda *_args, **_kwargs: fake
    )
    app = create_app(
        database,
        token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
    user_id = str(uuid4())
    account_id = str(uuid4())
    bodies = [
        {
            "request_id": str(uuid4()),
            "user_id": user_id,
            "account_id": account_id,
            "operation": "place_order",
            "symbol": "XAUUSD",
            "side": "buy",
            "order_type": "market",
            "size": "0.01",
        }
        for _ in range(3)
    ]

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
                for body in bodies
            ))

    assert [response.status_code for response in responses] == [202, 202, 202]
    assert len(set(register_calls)) == 3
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

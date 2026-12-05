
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
    configured_app = create_app(
        configured_db, token,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="test-service-role-key",
    )
    class IdleSupabase:
        async def claim_financial_events(self, *_args: object, **_kwargs: object) -> list[dict[str, object]]:
            return []

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(app_module, "SupabaseEngineClient", lambda *_args, **_kwargs: IdleSupabase())
    try:
        with TestClient(configured_app) as configured_client:
            assert configured_app.state.order_intake_worker.is_running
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

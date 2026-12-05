from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from trustmoney_engine.api.app import create_app


def test_worker_only_intake_is_durable_before_202(tmp_path: Path) -> None:
    app = create_app(tmp_path / "engine.sqlite3", "x" * 40)
    client = TestClient(app)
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
    assert client.post("/internal/v1/order-intents", json=body).status_code == 401
    response = client.post(
        "/internal/v1/order-intents", json=body, headers={"X-Worker-Token": "x" * 40}
    )
    assert response.status_code == 202
    assert response.json()["state"] == "accepted_for_processing"
    from trustmoney_engine.storage.sqlite_store import SQLiteStore
    store = SQLiteStore(tmp_path / "engine.sqlite3")
    with store.reader() as db:
        assert db.execute("select count(*) from request_receipts").fetchone()[0] == 1
        assert db.execute("select count(*) from intake_queue").fetchone()[0] == 1
        assert db.execute("select count(*) from outbox").fetchone()[0] == 0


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

from __future__ import annotations

import hmac
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, model_validator

from trustmoney_engine.storage.sqlite_store import SQLiteStore


class OrderIntent(BaseModel):
    request_id: UUID
    user_id: UUID
    account_id: UUID
    operation: str = Field(pattern="^(place_order|modify_order|cancel_order|close_order)$")
    order_id: UUID | None = None
    symbol: str | None = None
    side: str | None = Field(default=None, pattern="^(buy|sell)$")
    order_type: str | None = Field(default=None, pattern="^(market|limit|stop)$")
    size: str | None = None
    pending_price: str | None = None
    stop_loss: str | None = None
    take_profit: str | None = None

    @model_validator(mode="after")
    def validate_operation_shape(self) -> "OrderIntent":
        if self.operation == "place_order":
            if not all((self.symbol, self.side, self.order_type, self.size)):
                raise ValueError("place_order_requires_symbol_side_type_and_size")
        elif self.order_id is None:
            raise ValueError("order_id_required_for_order_mutation")
        return self


def create_app(database_path: Path, worker_token: str) -> FastAPI:
    app = FastAPI(title="TrustMoney Engine V3", version="0.1.0")
    store = SQLiteStore(database_path)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "trustmoney-engine-v3"}

    @app.post("/internal/v1/order-intents", status_code=202)
    def accept_order_intent(
        intent: OrderIntent,
        x_worker_token: str | None = Header(default=None),
    ) -> dict[str, str]:
        if x_worker_token is None or not hmac.compare_digest(x_worker_token, worker_token):
            raise HTTPException(status_code=401, detail="unauthorized_worker")
        now = datetime.now(timezone.utc).isoformat()
        payload = intent.model_dump(mode="json")
        try:
            return store.accept_request(
                request_id=str(intent.request_id),
                user_id=str(intent.user_id),
                operation=intent.operation,
                payload=payload,
                now=now,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return app

from __future__ import annotations

import asyncio
import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from trustmoney_engine.marketdata.price_feed import PriceFeedClient
from trustmoney_engine.marketdata.readiness import market_readiness
from trustmoney_engine.marketdata.state import MarketState
from trustmoney_engine.runtime.manager import RuntimeManager
from trustmoney_engine.storage.sqlite_store import SQLiteStore
from trustmoney_engine.trading.instruments import INSTRUMENTS
from trustmoney_engine.trading.market_loop import AccountMarketProcessor
from trustmoney_engine.trading.processor import OrderProcessor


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
    def validate_operation_shape(self) -> OrderIntent:
        if self.operation == "place_order":
            if not all((self.symbol, self.side, self.order_type, self.size)):
                raise ValueError("place_order_requires_symbol_side_type_and_size")
        elif self.order_id is None:
            raise ValueError("order_id_required_for_order_mutation")
        return self


def create_app(
    database_path: Path,
    worker_token: str,
    *,
    price_feed_url: str = "",
    price_staleness_seconds: float = 5.0,
    price_startup_timeout_seconds: float = 15.0,
) -> FastAPI:
    store = SQLiteStore(database_path)
    market_state = MarketState(price_staleness_seconds)
    runtimes = RuntimeManager(store)
    order_processor = OrderProcessor(INSTRUMENTS, price_staleness_seconds)
    market_processor = AccountMarketProcessor(store, runtimes, market_state, order_processor)
    price_client = (
        PriceFeedClient(price_feed_url, market_state, on_quote=market_processor.notify_quote)
        if price_feed_url.strip()
        else None
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.market_state = market_state
        app.state.price_feed_client = price_client
        app.state.market_tick_processor = market_processor
        if price_client is not None:
            await market_processor.start()
            await price_client.start()
            deadline = asyncio.get_running_loop().time() + price_startup_timeout_seconds
            while asyncio.get_running_loop().time() < deadline:
                report = market_readiness(market_state, price_client)
                if report["ready"] is True:
                    break
                await asyncio.sleep(0.1)
        try:
            yield
        finally:
            if price_client is not None:
                await price_client.stop()
                await market_processor.stop()

    app = FastAPI(title="TrustMoney Engine V3", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "trustmoney-engine-v3"}

    @app.get("/ready")
    def readiness(response: Response) -> dict[str, object]:
        report = market_readiness(market_state, price_client)
        if market_processor.fatal_error is not None:
            report["ready"] = False
            report["status"] = "processing_degraded"
            report["processing_error"] = market_processor.fatal_error
        if report["ready"] is not True:
            response.status_code = 503
        return report

    @app.post("/internal/v1/order-intents", status_code=202)
    def accept_order_intent(
        intent: OrderIntent,
        x_worker_token: str | None = Header(default=None),
    ) -> dict[str, str]:
        if x_worker_token is None or not hmac.compare_digest(x_worker_token, worker_token):
            raise HTTPException(status_code=401, detail="unauthorized_worker")
        now = datetime.now(UTC).isoformat()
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

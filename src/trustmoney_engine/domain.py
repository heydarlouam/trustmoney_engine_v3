from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

Side = Literal["buy", "sell"]
OrderType = Literal["market", "limit", "stop"]
OrderStatus = Literal["pending", "open", "closed", "cancelled", "rejected"]
LiquidationStatus = Literal["active", "liquidating", "liquidated"]


@dataclass(frozen=True, slots=True)
class Instrument:
    symbol: str
    contract_size: Decimal
    min_size: Decimal
    max_size: Decimal
    step_size: Decimal
    price_precision: int
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class MarketQuote:
    symbol: str
    bid: Decimal
    ask: Decimal
    timestamp: datetime
    received_at: datetime
    source: str = "BiQuote"
    mid: Decimal | None = None
    engine_received_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    user_id: str
    account_id: str
    balance: Decimal
    equity: Decimal
    floating_pnl: Decimal
    used_margin: Decimal
    free_margin: Decimal
    pending_margin: Decimal
    margin_level: Decimal | None
    leverage: int
    account_version: int
    liquidation_status: LiquidationStatus
    is_active: bool
    profile_active: bool


@dataclass(frozen=True, slots=True)
class Order:
    id: str
    user_id: str
    account_id: str
    symbol: str
    side: Side
    order_type: OrderType
    size: Decimal
    status: OrderStatus
    leverage: int
    margin: Decimal
    commission: Decimal
    pnl: Decimal = Decimal(0)
    pending_price: Decimal | None = None
    entry_price: Decimal | None = None
    exit_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    version: int = 1
    liquidation_id: str | None = None
    close_reason: str | None = None
    cancel_reason: str | None = None
    reject_reason: str | None = None
    closed_at: str | None = None
    filled_at: str | None = None
    execution_request_id: str | None = None
    client_request_id: str | None = None

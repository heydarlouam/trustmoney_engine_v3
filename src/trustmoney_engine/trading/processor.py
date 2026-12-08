from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from trustmoney_engine.domain import Instrument, MarketQuote, Order, OrderType, Side
from trustmoney_engine.trading.calculations import (
    account_metrics,
    close_execution_price,
    commission,
    margin,
    market_execution_price,
    money,
    realized_pnl,
    unrealized_pnl,
    validate_quote_freshness,
    validate_size,
)

ZERO = Decimal(0)


def _decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise TypeError(f"{field}_invalid")
    try:
        result = Decimal(str(value))
    except Exception as exc:
        raise ValueError(f"{field}_invalid") from exc
    if not result.is_finite():
        raise ValueError(f"{field}_invalid")
    return result


def _snapshot_decimal(snapshot: Mapping[str, Any], field: str) -> Decimal:
    if field not in snapshot:
        raise ValueError(f"account_{field}_missing")
    return _decimal(snapshot[field], f"account_{field}")


@dataclass(frozen=True, slots=True)
class OrderTransition:
    order: Order
    reason: str
    account_snapshot: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ProcessingResult:
    account_snapshot: dict[str, Any]
    orders: tuple[Order, ...]
    transitions: tuple[OrderTransition, ...]


class OrderProcessor:
    """Deterministic Decimal-only trading decisions; persistence is owned by SQLiteStore."""

    def __init__(
        self,
        instruments: Mapping[str, Instrument],
        quote_staleness_seconds: float = 5.0,
    ) -> None:
        if quote_staleness_seconds <= 0:
            raise ValueError("quote_staleness_seconds_must_be_positive")
        self.instruments = dict(instruments)
        self.quote_staleness_seconds = quote_staleness_seconds

    def place_order(
        self,
        *,
        request_id: str,
        user_id: str,
        account_id: str,
        snapshot: Mapping[str, Any],
        symbol: str,
        side: Side,
        order_type: OrderType,
        size: Decimal,
        quote: MarketQuote | None,
        now: datetime | None = None,
        pending_price: Decimal | None = None,
        stop_loss: Decimal | None = None,
        take_profit: Decimal | None = None,
    ) -> ProcessingResult:
        instrument = self._instrument(symbol)
        validate_size(size, instrument)
        self._validate_protection(side, stop_loss, take_profit)
        self._validate_protection_precision(instrument, stop_loss, take_profit)
        leverage = self._leverage(snapshot)
        balance = _snapshot_decimal(snapshot, "balance")
        used_margin = _snapshot_decimal(snapshot, "used_margin")
        pending_margin = _snapshot_decimal(snapshot, "pending_margin")
        floating_pnl = _snapshot_decimal(snapshot, "floating_pnl")
        free_margin = _snapshot_decimal(snapshot, "free_margin")
        order_id = request_id

        if order_type == "market":
            if pending_price is not None:
                raise ValueError("market_order_cannot_have_pending_price")
            if quote is None:
                raise ValueError("market_quote_required")
            self._validate_quote(quote, symbol, now)
            entry = market_execution_price(side, quote)
            required_margin = margin(size, entry, instrument, leverage)
            fee = commission(size, instrument)
            if free_margin < required_margin + fee:
                raise ValueError("insufficient_free_margin")
            order = Order(
                id=order_id, user_id=user_id, account_id=account_id, symbol=symbol,
                side=side, order_type=order_type, size=size, status="open",
                leverage=leverage, margin=required_margin, commission=fee,
                entry_price=entry, stop_loss=stop_loss, take_profit=take_profit,
                client_request_id=request_id,
            )
            balance = balance - fee
            used_margin += required_margin
            new_pending_margin = pending_margin
            reason = "market_opened"
        else:
            if pending_price is None or pending_price <= ZERO:
                raise ValueError("pending_order_requires_positive_price")
            if pending_price != pending_price.quantize(Decimal(1).scaleb(-instrument.price_precision)):
                raise ValueError("pending_price_precision_invalid")
            required_margin = margin(size, pending_price, instrument, leverage)
            if free_margin < required_margin:
                raise ValueError("insufficient_free_margin")
            order = Order(
                id=order_id, user_id=user_id, account_id=account_id, symbol=symbol,
                side=side, order_type=order_type, size=size, status="pending",
                leverage=leverage, margin=required_margin, commission=ZERO,
                pending_price=pending_price, stop_loss=stop_loss, take_profit=take_profit,
                client_request_id=request_id,
            )
            new_pending_margin = pending_margin + required_margin
            reason = "pending_accepted"

        updated = self._snapshot(
            snapshot, balance, floating_pnl, used_margin, new_pending_margin
        )
        return ProcessingResult(updated, (order,), (OrderTransition(order, reason),))

    def evaluate_quotes(
        self,
        *,
        snapshot: Mapping[str, Any],
        orders: tuple[Order, ...] | list[Order],
        quotes: Mapping[str, MarketQuote],
        now: datetime | None = None,
        closed_symbols: set[str] | frozenset[str] = frozenset(),
        blocked_symbols: set[str] | frozenset[str] = frozenset(),
        blocked_pending_symbols: set[str] | frozenset[str] = frozenset(),
        replay_symbols: set[str] | frozenset[str] = frozenset(),
        execution_symbols: set[str] | frozenset[str] | None = None,
    ) -> ProcessingResult:
        active_symbols = {order.symbol for order in orders if order.status == "open"}
        active_symbols.update(
            order.symbol for order in orders
            if order.status == "pending" and order.symbol not in blocked_symbols
        )
        for symbol in active_symbols:
            quote = quotes.get(symbol)
            if quote is None:
                raise ValueError("required_quote_missing")
            if (
                symbol not in closed_symbols
                and symbol not in blocked_symbols
                and symbol not in replay_symbols
            ):
                self._validate_quote(quote, symbol, now)

        balance = _snapshot_decimal(snapshot, "balance")
        used_margin = _snapshot_decimal(snapshot, "used_margin")
        pending_margin = _snapshot_decimal(snapshot, "pending_margin")
        floating_total = ZERO
        for order in orders:
            if order.status == "open":
                quote = quotes[order.symbol]
                floating_total += unrealized_pnl(
                    order.side, order.size, self._required(order.entry_price, "entry_price"),
                    quote, self._instrument(order.symbol),
                )

        updated_orders: list[Order] = []
        transitions: list[OrderTransition] = []
        for order in orders:
            if order.status not in {"open", "pending"}:
                updated_orders.append(order)
                continue
            instrument = self._instrument(order.symbol)
            if order.status == "pending":
                if (
                    order.symbol in blocked_symbols
                    or order.symbol in closed_symbols
                    or order.symbol in blocked_pending_symbols
                ):
                    updated_orders.append(order)
                    continue
                quote = quotes[order.symbol]
                if not self._pending_triggered(order, quote):
                    updated_orders.append(order)
                    continue
                entry = market_execution_price(order.side, quote)
                required_margin = margin(order.size, entry, instrument, order.leverage)
                fee = commission(order.size, instrument)
                pending_margin -= order.margin
                available = balance + floating_total - used_margin - pending_margin
                if available < required_margin + fee:
                    rejected = self._replace_order(
                        order, status="rejected", version=order.version + 1,
                        reject_reason="insufficient_margin",
                    )
                    updated_orders.append(rejected)
                    transitions.append(OrderTransition(
                        rejected, "pending_fill_insufficient_margin",
                        self._snapshot(snapshot, balance, floating_total, used_margin, pending_margin),
                    ))
                    continue
                opened = self._replace_order(
                    order, status="open", version=order.version + 1,
                    entry_price=entry, margin=required_margin, commission=fee,
                    execution_request_id=str(uuid4()), filled_at=(now or datetime.now(UTC)).isoformat(),
                )
                balance -= fee
                used_margin += required_margin
                floating_total += unrealized_pnl(order.side, order.size, entry, quote, instrument)
                updated_orders.append(opened)
                transitions.append(OrderTransition(
                    opened, "pending_filled",
                    self._snapshot(snapshot, balance, floating_total, used_margin, pending_margin),
                ))
                continue

            quote = quotes[order.symbol]
            current_pnl = unrealized_pnl(
                order.side, order.size, self._required(order.entry_price, "entry_price"),
                quote, instrument,
            )
            exit_reason = (
                None
                if (
                    order.symbol in closed_symbols
                    or order.symbol in blocked_symbols
                    or (
                        execution_symbols is not None
                        and order.symbol not in execution_symbols
                    )
                )
                else self._exit_reason(order, quote)
            )
            if exit_reason is None:
                updated_orders.append(order)
                continue
            exit_price = close_execution_price(order.side, quote)
            realized = realized_pnl(
                order.side, order.size, self._required(order.entry_price, "entry_price"),
                exit_price, instrument,
            )
            closed = self._replace_order(
                order, status="closed", version=order.version + 1,
                exit_price=exit_price, pnl=realized,
                close_reason=exit_reason, closed_at=(now or datetime.now(UTC)).isoformat(),
                cancel_reason=None, reject_reason=None,
            )
            balance += realized
            used_margin -= order.margin
            floating_total -= current_pnl
            updated_orders.append(closed)
            transitions.append(OrderTransition(
                closed, exit_reason,
                self._snapshot(snapshot, balance, floating_total, used_margin, pending_margin),
            ))

        floating_total = sum(
            (
                unrealized_pnl(
                    item.side, item.size, self._required(item.entry_price, "entry_price"),
                    quotes[item.symbol], self._instrument(item.symbol),
                )
                for item in updated_orders
                if item.status == "open"
            ),
            ZERO,
        )
        updated = self._snapshot(snapshot, balance, floating_total, used_margin, pending_margin)
        return ProcessingResult(updated, tuple(updated_orders), tuple(transitions))

    def current_equity(
        self,
        *,
        snapshot: Mapping[str, Any],
        orders: tuple[Order, ...] | list[Order],
        quotes: Mapping[str, MarketQuote],
        now: datetime | None = None,
        closed_symbols: set[str] | frozenset[str] = frozenset(),
    ) -> Decimal:
        """Calculate mark-to-market equity, using retained quotes for closed markets."""
        floating = ZERO
        for order in orders:
            if order.status != "open":
                continue
            quote = quotes.get(order.symbol)
            if quote is None:
                raise ValueError("required_quote_missing")
            if order.symbol not in closed_symbols:
                self._validate_quote(quote, order.symbol, now)
            floating += unrealized_pnl(
                order.side, order.size, self._required(order.entry_price, "entry_price"),
                quote, self._instrument(order.symbol),
            )
        return money(_snapshot_decimal(snapshot, "balance") + floating)

    def liquidate_account(
        self,
        *,
        snapshot: Mapping[str, Any],
        orders: tuple[Order, ...] | list[Order],
        quotes: Mapping[str, MarketQuote],
        liquidation_id: str,
        now: datetime,
        closed_symbols: set[str] | frozenset[str] = frozenset(),
    ) -> ProcessingResult | None:
        """Close/cancel all active orders; closed symbols use their retained last quote."""
        equity = self.current_equity(
            snapshot=snapshot, orders=orders, quotes=quotes, now=now,
            closed_symbols=closed_symbols,
        )
        if equity > ZERO:
            return None
        balance = _snapshot_decimal(snapshot, "balance")
        used_margin = _snapshot_decimal(snapshot, "used_margin")
        pending_margin = _snapshot_decimal(snapshot, "pending_margin")
        changed: list[Order] = []
        transitions: list[OrderTransition] = []
        for order in orders:
            if order.status == "open":
                quote = quotes[order.symbol]
                instrument = self._instrument(order.symbol)
                exit_price = close_execution_price(order.side, quote)
                realized = realized_pnl(
                    order.side, order.size,
                    self._required(order.entry_price, "entry_price"),
                    exit_price, instrument,
                )
                closed = self._replace_order(
                    order, status="closed", version=order.version + 1,
                    exit_price=exit_price, pnl=realized,
                    close_reason="liquidation", cancel_reason=None, reject_reason=None,
                    liquidation_id=liquidation_id, closed_at=now.isoformat(),
                )
                balance += realized
                used_margin -= order.margin
                changed.append(closed)
                transitions.append(OrderTransition(closed, "liquidation"))
            elif order.status == "pending":
                cancelled = self._replace_order(
                    order, status="cancelled", version=order.version + 1,
                    cancel_reason="liquidation", close_reason=None, reject_reason=None,
                    liquidation_id=liquidation_id,
                )
                pending_margin -= order.margin
                changed.append(cancelled)
                transitions.append(OrderTransition(cancelled, "liquidation"))
        if used_margin < ZERO or pending_margin < ZERO:
            raise ValueError("liquidation_margin_invariant_violation")
        if used_margin != ZERO or pending_margin != ZERO:
            raise ValueError("liquidation_did_not_release_all_margin")
        updated = self._snapshot(snapshot, balance, ZERO, ZERO, ZERO)
        updated["liquidation_status"] = "liquidated"
        updated["liquidation_id"] = liquidation_id
        updated["liquidated_at"] = now.isoformat()
        if _decimal(updated["equity"], "equity") > ZERO:
            raise ValueError("liquidation_equity_must_be_non_positive")
        return ProcessingResult(updated, tuple(changed), tuple(transitions))

    def cancel_order(
        self, *, snapshot: Mapping[str, Any], order: Order
    ) -> ProcessingResult:
        if order.status != "pending":
            raise ValueError("only_pending_orders_can_be_cancelled")
        pending_margin = _snapshot_decimal(snapshot, "pending_margin") - order.margin
        if pending_margin < ZERO:
            raise ValueError("pending_margin_invariant_violation")
        cancelled = self._replace_order(
            order, status="cancelled", version=order.version + 1,
            cancel_reason="manual",
        )
        updated = self._snapshot(
            snapshot, _snapshot_decimal(snapshot, "balance"),
            _snapshot_decimal(snapshot, "floating_pnl"),
            _snapshot_decimal(snapshot, "used_margin"), pending_margin,
        )
        return ProcessingResult(updated, (cancelled,), (OrderTransition(cancelled, "manual_cancel"),))

    def modify_protection(
        self, *, snapshot: Mapping[str, Any], order: Order,
        stop_loss: Decimal | None, take_profit: Decimal | None
    ) -> ProcessingResult:
        if order.status not in {"open", "pending"}:
            raise ValueError("terminal_order_cannot_be_modified")
        self._validate_protection(order.side, stop_loss, take_profit)
        instrument = self._instrument(order.symbol)
        self._validate_protection_precision(instrument, stop_loss, take_profit)
        modified = self._replace_order(
            order, stop_loss=stop_loss, take_profit=take_profit, version=order.version + 1
        )
        return ProcessingResult(
            dict(snapshot), (modified,), (OrderTransition(modified, "protection_modified"),)
        )

    def modify_pending_order(
        self,
        *,
        snapshot: Mapping[str, Any],
        order: Order,
        size: Decimal | None,
        pending_price: Decimal | None,
        stop_loss: Decimal | None,
        take_profit: Decimal | None,
    ) -> ProcessingResult:
        if order.status != "pending":
            raise ValueError("only_pending_orders_can_be_modified")
        instrument = self._instrument(order.symbol)
        new_size = order.size if size is None else size
        new_pending_price = order.pending_price if pending_price is None else pending_price
        if new_pending_price is None or new_pending_price <= ZERO:
            raise ValueError("pending_price_invalid")
        precision = Decimal(1).scaleb(-instrument.price_precision)
        if new_pending_price != new_pending_price.quantize(precision):
            raise ValueError("pending_price_precision_invalid")
        validate_size(new_size, instrument)
        self._validate_protection(order.side, stop_loss, take_profit)
        self._validate_protection_precision(instrument, stop_loss, take_profit)
        if (
            new_size == order.size
            and new_pending_price == order.pending_price
            and stop_loss == order.stop_loss
            and take_profit == order.take_profit
        ):
            raise ValueError("pending_order_modification_noop")

        new_margin = margin(new_size, new_pending_price, instrument, order.leverage)
        current_pending_margin = _snapshot_decimal(snapshot, "pending_margin")
        available_margin = (
            _snapshot_decimal(snapshot, "free_margin") + order.margin
        )
        if new_margin > available_margin:
            raise ValueError("insufficient_free_margin")
        pending_margin = current_pending_margin - order.margin + new_margin
        if pending_margin < ZERO:
            raise ValueError("pending_margin_invariant_violation")

        modified = self._replace_order(
            order,
            size=new_size,
            pending_price=new_pending_price,
            margin=new_margin,
            stop_loss=stop_loss,
            take_profit=take_profit,
            version=order.version + 1,
        )
        updated = self._snapshot(
            snapshot,
            _snapshot_decimal(snapshot, "balance"),
            _snapshot_decimal(snapshot, "floating_pnl"),
            _snapshot_decimal(snapshot, "used_margin"),
            pending_margin,
        )
        return ProcessingResult(
            updated,
            (modified,),
            (OrderTransition(modified, "pending_order_modified"),),
        )

    def close_order(
        self, *, snapshot: Mapping[str, Any], order: Order, quote: MarketQuote,
        now: datetime | None = None,
    ) -> ProcessingResult:
        if order.status != "open":
            raise ValueError("only_open_orders_can_be_closed")
        self._validate_quote(quote, order.symbol, now)
        instrument = self._instrument(order.symbol)
        entry = self._required(order.entry_price, "entry_price")
        exit_price = close_execution_price(order.side, quote)
        realized = realized_pnl(order.side, order.size, entry, exit_price, instrument)
        current_floating = unrealized_pnl(order.side, order.size, entry, quote, instrument)
        used_margin = _snapshot_decimal(snapshot, "used_margin") - order.margin
        if used_margin < ZERO:
            raise ValueError("used_margin_invariant_violation")
        closed = self._replace_order(
            order, status="closed", version=order.version + 1,
            exit_price=exit_price, pnl=realized, close_reason="manual",
            closed_at=(now or datetime.now(UTC)).isoformat(),
        )
        balance = _snapshot_decimal(snapshot, "balance") + realized
        floating = _snapshot_decimal(snapshot, "floating_pnl") - current_floating
        updated = self._snapshot(
            snapshot, balance, floating, used_margin,
            _snapshot_decimal(snapshot, "pending_margin"),
        )
        return ProcessingResult(updated, (closed,), (OrderTransition(closed, "manual_close"),))

    @staticmethod
    def _replace_order(order: Order, **changes: Any) -> Order:
        from dataclasses import replace
        return replace(order, **changes)

    @staticmethod
    def _required(value: Decimal | None, field: str) -> Decimal:
        if value is None:
            raise ValueError(f"order_{field}_missing")
        return value

    def _instrument(self, symbol: str) -> Instrument:
        instrument = self.instruments.get(symbol)
        if instrument is None or not instrument.enabled:
            raise ValueError("instrument_unavailable")
        return instrument

    def _validate_quote(self, quote: MarketQuote, symbol: str, now: datetime | None) -> None:
        if quote.symbol != symbol:
            raise ValueError("quote_symbol_mismatch")
        validate_quote_freshness(quote, self.quote_staleness_seconds, now)

    @staticmethod
    def _leverage(snapshot: Mapping[str, Any]) -> int:
        value = snapshot.get("leverage")
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError("account_leverage_invalid")
        return value

    @staticmethod
    def _validate_protection_precision(
        instrument: Instrument,
        stop_loss: Decimal | None,
        take_profit: Decimal | None,
    ) -> None:
        precision = Decimal(1).scaleb(-instrument.price_precision)
        for value in (stop_loss, take_profit):
            if value is not None and value != value.quantize(precision):
                raise ValueError("protection_price_invalid")

    @staticmethod
    def _validate_protection(
        side: Side, stop_loss: Decimal | None, take_profit: Decimal | None
    ) -> None:
        if stop_loss is not None and stop_loss <= ZERO:
            raise ValueError("stop_loss_invalid")
        if take_profit is not None and take_profit <= ZERO:
            raise ValueError("take_profit_invalid")
        if stop_loss is not None and take_profit is not None:
            if side == "buy" and stop_loss >= take_profit:
                raise ValueError("buy_stop_loss_must_be_below_take_profit")
            if side == "sell" and stop_loss <= take_profit:
                raise ValueError("sell_stop_loss_must_be_above_take_profit")

    @staticmethod
    def _pending_triggered(order: Order, quote: MarketQuote) -> bool:
        price = OrderProcessor._required(order.pending_price, "pending_price")
        if order.order_type == "limit":
            return quote.ask <= price if order.side == "buy" else quote.bid >= price
        return quote.ask >= price if order.side == "buy" else quote.bid <= price

    @staticmethod
    def _exit_reason(order: Order, quote: MarketQuote) -> str | None:
        if order.stop_loss is not None:
            stop_hit = quote.bid <= order.stop_loss if order.side == "buy" else quote.ask >= order.stop_loss
            if stop_hit:
                return "stop_loss"
        if order.take_profit is not None:
            target_hit = quote.bid >= order.take_profit if order.side == "buy" else quote.ask <= order.take_profit
            if target_hit:
                return "take_profit"
        return None

    @staticmethod
    def _snapshot(
        original: Mapping[str, Any],
        balance: Decimal,
        floating_pnl: Decimal,
        used_margin: Decimal,
        pending_margin: Decimal,
    ) -> dict[str, Any]:
        balance = money(balance)
        floating_pnl = money(floating_pnl)
        used_margin = money(used_margin)
        pending_margin = money(pending_margin)
        equity, free_margin, margin_level = account_metrics(
            balance, floating_pnl, used_margin, pending_margin
        )
        result = dict(original)
        result.update({
            "balance": format(balance, "f"),
            "equity": format(equity, "f"),
            "floating_pnl": format(floating_pnl, "f"),
            "used_margin": format(used_margin, "f"),
            "free_margin": format(free_margin, "f"),
            "pending_margin": format(pending_margin, "f"),
            "margin_level": None if margin_level is None else format(margin_level, "f"),
        })
        return result

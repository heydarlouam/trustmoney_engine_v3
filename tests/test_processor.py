from datetime import UTC, datetime
from decimal import Decimal as D

import pytest

from trustmoney_engine.domain import Instrument, MarketQuote, Order
from trustmoney_engine.trading.processor import OrderProcessor


@pytest.fixture
def processor() -> OrderProcessor:
    instrument = Instrument("XAUUSD", D(100), D("0.01"), D("1.00"), D("0.01"), 2)
    return OrderProcessor({"XAUUSD": instrument})


@pytest.fixture
def now() -> datetime:
    return datetime.now(UTC)


def quote(now: datetime, bid: str = "2000", ask: str = "2000.5") -> MarketQuote:
    return MarketQuote("XAUUSD", D(bid), D(ask), now, now)


def account(**overrides: str | int | None) -> dict[str, str | int | None]:
    result: dict[str, str | int | None] = {
        "balance": "1000", "equity": "1000", "floating_pnl": "0",
        "used_margin": "0", "free_margin": "1000", "pending_margin": "0",
        "margin_level": None, "leverage": 300, "is_active": True,
        "profile_active": True, "liquidation_status": "active",
    }
    result.update(overrides)
    return result


def test_market_buy_opens_at_ask_and_charges_commission(
    processor: OrderProcessor, now: datetime
) -> None:
    result = processor.place_order(
        request_id="req-1", user_id="u1", account_id="a1", snapshot=account(),
        symbol="XAUUSD", side="buy", order_type="market", size=D("0.10"),
        quote=quote(now), now=now,
    )
    order = result.orders[0]
    assert order.status == "open"
    assert order.entry_price == D("2000.5")
    assert order.commission == D("4.00000000")
    assert result.account_snapshot["balance"] == "996.00000000"
    assert result.account_snapshot["used_margin"] == "66.68333333"


def test_pending_buy_limit_fills_at_current_ask_and_releases_reservation(
    processor: OrderProcessor, now: datetime
) -> None:
    pending = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="limit", size=D("0.10"), status="pending",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        pending_price=D(2001), version=1,
    )
    result = processor.evaluate_quotes(
        snapshot=account(pending_margin="66.66666667", free_margin="933.33333333"),
        orders=[pending], quotes={"XAUUSD": quote(now)}, now=now,
    )
    filled = result.orders[0]
    assert filled.status == "open"
    assert filled.entry_price == D("2000.5")
    assert filled.version == 2
    assert result.account_snapshot["pending_margin"] == "0.00000000"
    assert result.account_snapshot["balance"] == "996.00000000"


def test_stop_loss_has_precedence_over_take_profit(
    processor: OrderProcessor, now: datetime
) -> None:
    order = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), stop_loss=D(2005), take_profit=D(2010),
        version=1,
    )
    result = processor.evaluate_quotes(
        snapshot=account(used_margin="66.66666667"),
        orders=[order], quotes={"XAUUSD": quote(now, "2004", "2004.5")}, now=now,
    )
    assert result.orders[0].status == "closed"
    assert result.transitions[0].reason == "stop_loss"
    assert result.orders[0].exit_price == D(2004)
    assert result.orders[0].margin == order.margin
    assert result.orders[0].close_reason == "stop_loss"
    assert result.orders[0].closed_at is not None


def test_open_position_floating_pnl_uses_close_side_quote(
    processor: OrderProcessor, now: datetime
) -> None:
    order = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), version=1,
    )
    result = processor.evaluate_quotes(
        snapshot=account(used_margin="66.66666667"),
        orders=[order], quotes={"XAUUSD": quote(now, "2010", "2010.5")}, now=now,
    )
    assert result.account_snapshot["floating_pnl"] == "100.00000000"
    assert result.account_snapshot["equity"] == "1100.00000000"
    assert result.account_snapshot["free_margin"] == "1033.33333333"


def test_missing_or_stale_quote_blocks_valuation(
    processor: OrderProcessor, now: datetime
) -> None:
    order = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), version=1,
    )
    with pytest.raises(ValueError, match="required_quote_missing"):
        processor.evaluate_quotes(snapshot=account(), orders=[order], quotes={}, now=now)
    old = now.replace(year=now.year - 1)
    with pytest.raises(ValueError, match="quote_stale"):
        processor.evaluate_quotes(
            snapshot=account(), orders=[order],
            quotes={"XAUUSD": MarketQuote("XAUUSD", D(2000), D("2000.5"), old, old)},
            now=now,
        )


def test_market_order_rejected_when_free_margin_is_insufficient(
    processor: OrderProcessor, now: datetime
) -> None:
    with pytest.raises(ValueError, match="insufficient_free_margin"):
        processor.place_order(
            request_id="req-1", user_id="u1", account_id="a1",
            snapshot=account(free_margin="1"), symbol="XAUUSD", side="buy",
            order_type="market", size=D("0.10"), quote=quote(now), now=now,
        )


def test_buy_protection_levels_must_be_ordered(
    processor: OrderProcessor, now: datetime
) -> None:
    with pytest.raises(ValueError, match="buy_stop_loss_must_be_below_take_profit"):
        processor.place_order(
            request_id="req-1", user_id="u1", account_id="a1", snapshot=account(),
            symbol="XAUUSD", side="buy", order_type="market", size=D("0.10"),
            quote=quote(now), now=now, stop_loss=D(2010), take_profit=D(2005),
        )


def test_cancel_pending_order_releases_pending_margin(processor: OrderProcessor) -> None:
    pending = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="limit", size=D("0.10"), status="pending",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        pending_price=D(1990), version=1,
    )
    result = processor.cancel_order(
        snapshot=account(pending_margin="66.66666667"), order=pending
    )
    assert result.orders[0].status == "cancelled"
    assert result.account_snapshot["pending_margin"] == "0.00000000"
    assert result.orders[0].version == 2


def test_manual_close_realizes_pnl_and_releases_margin(
    processor: OrderProcessor, now: datetime
) -> None:
    opened = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), version=1,
    )
    result = processor.close_order(
        snapshot=account(used_margin="66.66666667", floating_pnl="100"),
        order=opened, quote=quote(now, "2010", "2010.5"), now=now,
    )
    assert result.orders[0].status == "closed"
    assert result.orders[0].pnl == D("100.00000000")
    assert result.account_snapshot["balance"] == "1100.00000000"
    assert result.account_snapshot["floating_pnl"] == "0.00000000"
    assert result.account_snapshot["used_margin"] == "0.00000000"


def test_modify_protection_increments_order_version(
    processor: OrderProcessor,
) -> None:
    opened = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), version=1,
    )
    result = processor.modify_protection(
        snapshot=account(), order=opened,
        stop_loss=D(1990), take_profit=D(2020),
    )
    assert result.orders[0].version == 2
    assert result.orders[0].stop_loss == D(1990)
    assert result.orders[0].take_profit == D(2020)
    assert result.account_snapshot["balance"] == "1000"


def test_pending_fill_rejection_preserves_original_reservation_terms(
    processor: OrderProcessor, now: datetime
) -> None:
    pending = Order(
        id="o1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="limit", size=D("0.10"), status="pending",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        pending_price=D(2001), version=1,
    )
    result = processor.evaluate_quotes(
        snapshot=account(
            balance="10", equity="10", pending_margin="66.66666667",
            free_margin="-56.66666667",
        ),
        orders=[pending], quotes={"XAUUSD": quote(now)}, now=now,
    )
    rejected = result.orders[0]
    assert rejected.status == "rejected"
    assert rejected.reject_reason == "insufficient_margin"
    assert rejected.margin == pending.margin
    assert rejected.pending_price == pending.pending_price
    assert result.account_snapshot["pending_margin"] == "0.00000000"


def test_pending_order_modification_updates_size_price_and_margin(
    processor: OrderProcessor,
) -> None:
    pending = Order(
        id="pending-1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="limit", size=D("0.10"), status="pending",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        pending_price=D(2000), stop_loss=D(1900), take_profit=D(2100), version=1,
    )
    result = processor.modify_pending_order(
        snapshot=account(
            pending_margin="66.66666667", free_margin="933.33333333",
        ),
        order=pending,
        size=D("0.20"),
        pending_price=D(1900),
        stop_loss=pending.stop_loss,
        take_profit=pending.take_profit,
    )

    modified = result.orders[0]
    assert modified.version == 2
    assert modified.size == D("0.20")
    assert modified.pending_price == D(1900)
    assert modified.margin == D("126.66666667")
    assert modified.stop_loss == D(1900)
    assert modified.take_profit == D(2100)
    assert result.account_snapshot["pending_margin"] == "126.66666667"
    assert result.account_snapshot["free_margin"] == "873.33333333"
    assert result.transitions[0].reason == "pending_order_modified"


def test_pending_order_modification_rejects_insufficient_free_margin(
    processor: OrderProcessor,
) -> None:
    pending = Order(
        id="pending-1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="limit", size=D("0.10"), status="pending",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        pending_price=D(2000), version=1,
    )
    with pytest.raises(ValueError, match="insufficient_free_margin"):
        processor.modify_pending_order(
            snapshot=account(
                balance="10", equity="10", pending_margin="66.66666667",
                free_margin="-56.66666667",
            ),
            order=pending,
            size=D("0.20"),
            pending_price=D(2000),
            stop_loss=None,
            take_profit=None,
        )


def test_pending_order_modification_validates_size_step_and_price_precision(
    processor: OrderProcessor,
) -> None:
    pending = Order(
        id="pending-1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="limit", size=D("0.10"), status="pending",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        pending_price=D(2000), version=1,
    )
    with pytest.raises(ValueError, match="size_step_invalid"):
        processor.modify_pending_order(
            snapshot=account(
                pending_margin="66.66666667", free_margin="933.33333333",
            ),
            order=pending, size=D("0.105"), pending_price=D(2000),
            stop_loss=None, take_profit=None,
        )
    with pytest.raises(ValueError, match="pending_price_precision_invalid"):
        processor.modify_pending_order(
            snapshot=account(
                pending_margin="66.66666667", free_margin="933.33333333",
            ),
            order=pending, size=None, pending_price=D("2000.001"),
            stop_loss=None, take_profit=None,
        )


def test_pending_order_modification_rejects_open_orders(
    processor: OrderProcessor,
) -> None:
    opened = Order(
        id="open-1", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), version=1,
    )
    with pytest.raises(ValueError, match="only_pending_orders_can_be_modified"):
        processor.modify_pending_order(
            snapshot=account(used_margin="66.66666667", free_margin="933.33333333"),
            order=opened, size=D("0.20"), pending_price=D(1900),
            stop_loss=None, take_profit=None,
        )


def test_pending_order_can_be_created_without_live_quote_while_market_is_closed(
    processor: OrderProcessor,
) -> None:
    result = processor.place_order(
        request_id="pending-closed", user_id="u1", account_id="a1",
        snapshot=account(), symbol="XAUUSD", side="buy", order_type="limit",
        size=D("0.10"), quote=None, pending_price=D(1900),
    )
    order = result.orders[0]
    assert order.status == "pending"
    assert order.pending_price == D(1900)
    assert order.margin == D("63.33333333")


def test_closed_market_defers_sl_tp_and_pending_triggers_but_keeps_mark_to_market(
    processor: OrderProcessor, now: datetime,
) -> None:
    old = now.replace(year=now.year - 1)
    closed_quote = MarketQuote("XAUUSD", D(1990), D("1990.5"), old, old)
    opened = Order(
        id="open-closed", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), stop_loss=D(1995), take_profit=D(2020), version=1,
    )
    pending = Order(
        id="pending-closed", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="limit", size=D("0.10"), status="pending",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        pending_price=D(2000), version=1,
    )
    result = processor.evaluate_quotes(
        snapshot=account(
            used_margin="66.66666667", pending_margin="66.66666667",
            free_margin="866.66666666",
        ),
        orders=[opened, pending],
        quotes={"XAUUSD": closed_quote},
        now=now,
        closed_symbols={"XAUUSD"},
    )
    assert [item.status for item in result.orders] == ["open", "pending"]
    assert result.transitions == ()
    assert result.account_snapshot["floating_pnl"] == "-100.00000000"
    assert result.account_snapshot["pending_margin"] == "66.66666667"


def test_open_market_orders_continue_processing_while_other_symbol_is_closed(
    now: datetime,
) -> None:
    btc_instrument = Instrument("BTCUSD", D(1), D("0.01"), D(1), D("0.01"), 2)
    processor = OrderProcessor(
        {
            "XAUUSD": Instrument("XAUUSD", D(100), D("0.01"), D(1), D("0.01"), 2),
            "BTCUSD": btc_instrument,
        }
    )
    old = now.replace(year=now.year - 1)
    closed_gold = MarketQuote("XAUUSD", D(1990), D("1990.5"), old, old)
    live_btc = MarketQuote("BTCUSD", D(43900), D(43901), now, now)
    gold = Order(
        id="gold", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), stop_loss=D(1995), version=1,
    )
    btc = Order(
        id="btc", user_id="u1", account_id="a1", symbol="BTCUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("14.66666667"), commission=D(0),
        entry_price=D(44000), stop_loss=D(43950), version=1,
    )
    result = processor.evaluate_quotes(
        snapshot=account(used_margin="81.33333334", free_margin="918.66666666"),
        orders=[gold, btc],
        quotes={"XAUUSD": closed_gold, "BTCUSD": live_btc},
        now=now,
        closed_symbols={"XAUUSD"},
    )
    by_id = {item.id: item for item in result.orders}
    assert by_id["gold"].status == "open"
    assert by_id["btc"].status == "closed"
    assert result.transitions[0].reason == "stop_loss"


def test_liquidation_uses_retained_quote_for_closed_market(
    processor: OrderProcessor, now: datetime,
) -> None:
    old = now.replace(year=now.year - 1)
    closed_quote = MarketQuote("XAUUSD", D(1990), D("1990.5"), old, old)
    opened = Order(
        id="open-closed", user_id="u1", account_id="a1", symbol="XAUUSD",
        side="buy", order_type="market", size=D("0.10"), status="open",
        leverage=300, margin=D("66.66666667"), commission=D(0),
        entry_price=D(2000), version=1,
    )
    result = processor.liquidate_account(
        snapshot=account(
            balance="100", equity="100", floating_pnl="0",
            used_margin="66.66666667", free_margin="33.33333333",
        ),
        orders=[opened],
        quotes={"XAUUSD": closed_quote},
        liquidation_id="liq-closed",
        now=now,
        closed_symbols={"XAUUSD"},
    )
    assert result is not None
    assert result.orders[0].status == "closed"
    assert result.orders[0].exit_price == D(1990)
    assert result.orders[0].close_reason == "liquidation"
    assert result.account_snapshot["liquidation_status"] == "liquidated"



def test_new_order_protection_prices_must_match_instrument_precision(
    processor: OrderProcessor, now: datetime
) -> None:
    with pytest.raises(ValueError, match="protection_price_invalid"):
        processor.place_order(
            request_id="req-precision",
            user_id="u1",
            account_id="a1",
            snapshot=account(),
            symbol="XAUUSD",
            side="buy",
            order_type="market",
            size=D("0.10"),
            quote=quote(now),
            now=now,
            stop_loss=D("1999.999"),
            take_profit=D("2010.00"),
        )

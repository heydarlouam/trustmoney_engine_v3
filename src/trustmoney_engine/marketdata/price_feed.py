from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final, Protocol, cast

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.marketdata.state import MarketState, MarketStatus

logger = logging.getLogger(__name__)

SUPPORTED_SYMBOLS: Final[frozenset[str]] = frozenset(
    {"XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "UKOIL", "USOIL", "US30"}
 )
EXPECTED_SERVICE: Final[str] = "trustmoney-price-hub"
EXPECTED_PROVIDER: Final[str] = "BiQuote"
REPLAYABLE_RECOVERY_REASONS: Final[frozenset[str]] = frozenset({
    "upstream_feed_disconnected",
    "worker_restart_during_active_feed",
    "unacknowledged_retention_limit_reached",
    "durable_tick_append_failed",
    "tick_journal_state_unavailable",
})


class PriceFeedPayloadError(ValueError):
    """A worker message does not match the documented price-feed contract."""


class _WebSocketSender(Protocol):
    async def send(self, data: str) -> None: ...


def _integer(value: object, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool):
        raise PriceFeedPayloadError(f"{field}_must_be_integer")
    if isinstance(value, Decimal):
        if not value.is_finite() or value != value.to_integral_value():
            raise PriceFeedPayloadError(f"{field}_must_be_integer")
        result = int(value)
    elif isinstance(value, int):
        result = value
    else:
        raise PriceFeedPayloadError(f"{field}_must_be_integer")
    if result < minimum:
        raise PriceFeedPayloadError(f"{field}_below_minimum")
    return result


def _decimal(value: object, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise PriceFeedPayloadError(f"{field}_must_be_json_number")
    if not value.is_finite() or value <= 0:
        raise PriceFeedPayloadError(f"{field}_must_be_finite_positive")
    return value


def _timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise PriceFeedPayloadError(f"{field}_must_be_iso8601_string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise PriceFeedPayloadError(f"{field}_must_be_iso8601") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PriceFeedPayloadError(f"{field}_must_include_timezone")
    return parsed.astimezone(UTC)


def parse_tick_payload(payload: object, *, allow_closed: bool = False) -> MarketQuote:
    """Parse a live tick or, when explicitly requested, a retained valuation quote."""
    if not isinstance(payload, dict) or payload.get("type") != "tick":
        raise PriceFeedPayloadError("message_must_be_tick_object")
    market_state = payload.get("marketState")
    allowed_states = {"open", "closed"} if allow_closed else {"open"}
    if market_state not in allowed_states:
        raise PriceFeedPayloadError("tick_market_must_be_open")
    symbol = payload.get("symbol")
    if not isinstance(symbol, str) or symbol not in SUPPORTED_SYMBOLS:
        raise PriceFeedPayloadError("unsupported_symbol")
    bid = _decimal(payload.get("bid"), "bid")
    ask = _decimal(payload.get("ask"), "ask")
    mid = _decimal(payload.get("mid"), "mid")
    if ask < bid:
        raise PriceFeedPayloadError("ask_below_bid")
    if mid < bid or mid > ask:
        raise PriceFeedPayloadError("mid_outside_bid_ask")
    received_at = _timestamp(payload.get("receivedAt"), "receivedAt")
    timestamp_value = payload.get("timestamp")
    timestamp = received_at if timestamp_value is None else _timestamp(timestamp_value, "timestamp")
    source = payload.get("source")
    if source != EXPECTED_PROVIDER:
        raise PriceFeedPayloadError("unexpected_price_source")
    return MarketQuote(
        symbol=symbol,
        bid=bid,
        ask=ask,
        timestamp=timestamp,
        received_at=received_at,
        source=source,
        mid=mid,
    )



def parse_tick_event_payload(
    payload: object,
) -> tuple[MarketQuote, str, int, int]:
    if not isinstance(payload, dict) or payload.get("type") != "tick_event":
        raise PriceFeedPayloadError("message_must_be_tick_event_object")
    if payload.get("protocolVersion") != 1:
        raise PriceFeedPayloadError("unsupported_tick_protocol_version")
    event_id = payload.get("eventId")
    if not isinstance(event_id, str) or not event_id.strip() or len(event_id) > 256:
        raise PriceFeedPayloadError("tick_event_id_invalid")
    sequence = _integer(payload.get("sequence"), "tick_sequence", minimum=1)
    stream_epoch = _integer(payload.get("streamEpoch"), "tick_stream_epoch", minimum=1)
    tick_payload = dict(payload)
    tick_payload["type"] = "tick"
    quote = parse_tick_payload(tick_payload)
    return quote, event_id, sequence, stream_epoch


def parse_market_state_payload(payload: object) -> tuple[str, MarketStatus, datetime]:
    if not isinstance(payload, dict) or payload.get("type") != "market_state":
        raise PriceFeedPayloadError("message_must_be_market_state_object")
    symbol = payload.get("symbol")
    if not isinstance(symbol, str) or symbol not in SUPPORTED_SYMBOLS:
        raise PriceFeedPayloadError("unsupported_symbol")
    status = payload.get("marketState")
    if status not in {"open", "closed", "unknown"}:
        raise PriceFeedPayloadError("market_state_value_invalid")
    if payload.get("source") != EXPECTED_PROVIDER:
        raise PriceFeedPayloadError("unexpected_market_state_source")
    checked_at = _timestamp(payload.get("checkedAt"), "checkedAt")
    return symbol, cast(MarketStatus, status), checked_at


class PriceFeedClient:
    """Reconnectable WebSocket consumer for the Cloudflare Price Worker."""

    def __init__(
        self,
        url: str,
        state: MarketState,
        *,
        clock: Callable[[], datetime] | None = None,
        connect_timeout: float = 10.0,
        backoff_initial: float = 0.5,
        backoff_max: float = 30.0,
        on_quote: Callable[[MarketQuote], Awaitable[object] | None] | None = None,
        on_market_state: Callable[[str, MarketStatus], Awaitable[None] | None] | None = None,
        price_feed_token: str | None = None,
        source_cursors: Callable[[], dict[str, dict[str, int]]] | None = None,
        on_tick_event: Callable[[MarketQuote, str, int, int], Awaitable[bool] | bool] | None = None,
        on_recovery_required: Callable[[str, str], Awaitable[None] | None] | None = None,
        on_recovery_pending: Callable[[str, str], Awaitable[None] | None] | None = None,
        on_replay_complete: Callable[[str], Awaitable[None] | None] | None = None,
    ) -> None:
        if not url.strip():
            raise ValueError("price_feed_url_must_not_be_empty")
        if min(connect_timeout, backoff_initial, backoff_max) <= 0 or backoff_max < backoff_initial:
            raise ValueError("invalid_price_feed_timing_configuration")
        self.url = url
        self.state = state
        self._clock = clock or (lambda: datetime.now(UTC))
        self._connect_timeout = connect_timeout
        self._backoff_initial = backoff_initial
        self._backoff_max = backoff_max
        self._on_quote = on_quote
        self._on_market_state = on_market_state
        self._price_feed_token = price_feed_token
        self._source_cursors = source_cursors or (
            lambda: {
                symbol: {"sequence": 0, "streamEpoch": 0}
                for symbol in SUPPORTED_SYMBOLS
            }
        )
        self._on_tick_event = on_tick_event
        self._on_recovery_required = on_recovery_required
        self._on_recovery_pending = on_recovery_pending
        self._on_replay_complete = on_replay_complete
        self._require_protocol_v1 = price_feed_token is not None
        self._pending_callbacks: list[Awaitable[object]] = []
        self._pending_acks: list[dict[str, object]] = []
        self._resume_requested = False
        self._resume_state_symbols: set[str] = set()
        self._resume_high_watermarks: dict[str, int] = {}
        self._resume_stream_epochs: dict[str, int] = {}
        self._resume_recovery_reasons: dict[str, str] = {}
        self._replay_complete_symbols: set[str] = set()
        self._recovery_pending_symbols: dict[str, str] = {}
        self._recovery_required_symbols: dict[str, str] = {}
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._connected = False
        self._handshaken = False
        self._feed_status: str | None = None
        self._feed_discontinuity_seen = False
        self._connection_attempts = 0
        self._last_error: str | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def is_handshaken(self) -> bool:
        return self._handshaken

    @property
    def is_protocol_ready(self) -> bool:
        if not self._require_protocol_v1:
            return self._handshaken
        resolved = self._replay_complete_symbols | set(self._recovery_required_symbols)
        return (
            self._handshaken
            and self._resume_state_symbols == set(SUPPORTED_SYMBOLS)
            and resolved == set(SUPPORTED_SYMBOLS)
        )

    @property
    def recovery_required_symbols(self) -> dict[str, str]:
        return {
            **self._recovery_pending_symbols,
            **self._recovery_required_symbols,
        }

    @property
    def terminal_recovery_required_symbols(self) -> dict[str, str]:
        return dict(self._recovery_required_symbols)

    @property
    def connection_attempts(self) -> int:
        return self._connection_attempts

    @property
    def last_error(self) -> str | None:
        return self._last_error

    async def start(self) -> None:
        if self.is_running:
            raise RuntimeError("price_feed_already_started")
        self._stopping = False
        self._task = asyncio.create_task(self._run(), name="trustmoney-price-feed")

    async def stop(self) -> None:
        self._stopping = True
        task = self._task
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._task = None
        self._close_pending_callbacks(self._pending_callbacks)
        self._pending_callbacks = []
        self._connected = False
        self._handshaken = False
        self._feed_status = "disconnected"
        self._resume_state_symbols.clear()
        self._resume_high_watermarks.clear()
        self._resume_stream_epochs.clear()
        self._resume_recovery_reasons.clear()
        self._replay_complete_symbols.clear()
        self._recovery_pending_symbols.clear()
        self._pending_acks.clear()
        self._resume_requested = False
        self.state.mark_all_unknown()

    def handle_message(self, message: object, *, local_received_at: datetime | None = None) -> bool:
        """Handle a text frame; return True only for a valid connected handshake."""
        if not isinstance(message, str):
            logger.warning("price_feed_drop_non_text_frame")
            return False
        try:
            payload = json.loads(message, parse_float=Decimal, parse_int=Decimal)
        except (json.JSONDecodeError, RecursionError):
            logger.warning("price_feed_drop_malformed_json")
            return False
        if not isinstance(payload, dict):
            return False
        message_type = payload.get("type")
        if message_type == "connected":
            if self._require_protocol_v1 and payload.get("protocolVersion") != 1:
                logger.error("price_feed_protocol_version_required")
                return False
            valid = payload.get("service") == EXPECTED_SERVICE and payload.get("provider") == EXPECTED_PROVIDER
            if not valid:
                logger.error("price_feed_invalid_handshake")
                return False
            feed_status = payload.get("feed")
            allowed_feed_statuses = {
                "live", "subscribed", "connecting", "handshaking",
                "disconnected", "error",
            }
            if self._require_protocol_v1 and (
                not isinstance(feed_status, str)
                or feed_status not in allowed_feed_statuses
            ):
                logger.error("price_feed_protocol_v1_handshake_feed_status_required")
                return False
            if feed_status is not None and (
                not isinstance(feed_status, str)
                or feed_status not in allowed_feed_statuses
            ):
                logger.warning("price_feed_drop_invalid_handshake_feed_status")
                return False
            self._feed_status = feed_status or "live"
            self._feed_discontinuity_seen = (
                self._feed_status not in {"live", "subscribed"}
            )
            feed_is_healthy = self._feed_status in {"live", "subscribed"}
            if not feed_is_healthy:
                self.state.mark_all_unknown()
                for symbol in SUPPORTED_SYMBOLS:
                    self._dispatch_market_state_callback(symbol, "unknown")

            market_states = payload.get("marketStates", {})
            if feed_is_healthy and isinstance(market_states, dict):
                for symbol, item in market_states.items():
                    if not isinstance(item, dict):
                        continue
                    try:
                        state_payload = {
                            "type": "market_state",
                            "symbol": symbol,
                            "marketState": item.get("marketState"),
                            "checkedAt": item.get("checkedAt"),
                            "source": item.get("source"),
                        }
                        parsed_symbol, status, checked_at = parse_market_state_payload(state_payload)
                        self.state.set_market_state(parsed_symbol, status, checked_at=checked_at)
                        self._dispatch_market_state_callback(parsed_symbol, status)
                    except (PriceFeedPayloadError, ValueError):
                        logger.warning("price_feed_drop_invalid_handshake_market_state")
            prices = payload.get("prices")
            if feed_is_healthy and isinstance(prices, dict):
                for symbol, item in prices.items():
                    if not isinstance(item, dict) or item.get("marketState") != "closed":
                        continue
                    try:
                        cached_payload = dict(item)
                        cached_payload["type"] = "tick"
                        quote = parse_tick_payload(cached_payload, allow_closed=True)
                        if self.state.market_status(symbol) == "closed":
                            self.state.restore_last_valid(quote)
                            if self._on_quote is not None:
                                restored = self.state.snapshot().get(symbol)
                                if restored is not None:
                                    self._dispatch_quote_callback(restored)
                    except (PriceFeedPayloadError, ValueError, KeyError):
                        logger.warning(
                            "price_feed_drop_invalid_handshake_last_known_quote",
                            extra={"symbol": symbol},
                        )
            self._handshaken = True
            self._resume_state_symbols.clear()
            self._resume_high_watermarks.clear()
            self._resume_stream_epochs.clear()
            self._resume_recovery_reasons.clear()
            self._replay_complete_symbols.clear()
            self._recovery_pending_symbols.clear()
            self._recovery_required_symbols.clear()
            self._pending_acks.clear()
            self._resume_requested = (
                self._require_protocol_v1
                and self._feed_status in {"live", "subscribed"}
            )
            return True
        if message_type == "resume_required":
            if payload.get("protocolVersion") != 1:
                raise PriceFeedPayloadError("unsupported_resume_protocol_version")
            self._resume_state_symbols.clear()
            self._resume_high_watermarks.clear()
            self._resume_stream_epochs.clear()
            self._resume_recovery_reasons.clear()
            self._replay_complete_symbols.clear()
            self._pending_acks.clear()
            self._resume_requested = self._feed_status in {"live", "subscribed"}
            return False
        if message_type == "resume_state":
            if payload.get("protocolVersion") != 1:
                raise PriceFeedPayloadError("unsupported_resume_state_protocol_version")
            if self._feed_status not in {"live", "subscribed"}:
                raise PriceFeedPayloadError("resume_state_while_feed_unhealthy")
            resume_symbol = payload.get("symbol")
            if not isinstance(resume_symbol, str) or resume_symbol not in SUPPORTED_SYMBOLS:
                raise PriceFeedPayloadError("resume_state_symbol_invalid")
            acknowledged_sequence = _integer(
                payload.get("acknowledgedSequence"), "resume_acknowledged_sequence"
            )
            high_watermark = _integer(
                payload.get("highWatermark"), "resume_high_watermark"
            )
            _integer(
                payload.get("earliestRetainedSequence"),
                "resume_earliest_retained_sequence",
                minimum=1,
            )
            stream_epoch = _integer(
                payload.get("streamEpoch"), "resume_stream_epoch", minimum=1
            )
            if acknowledged_sequence > high_watermark:
                raise PriceFeedPayloadError("resume_acknowledged_sequence_ahead_of_high_watermark")
            if not isinstance(payload.get("recoveryRequired"), bool):
                raise PriceFeedPayloadError("resume_recovery_state_invalid")
            recovery_reason = payload.get("recoveryReason")
            if recovery_reason is not None and not isinstance(recovery_reason, str):
                raise PriceFeedPayloadError("resume_recovery_reason_invalid")
            if resume_symbol in self._resume_state_symbols and (
                self._resume_high_watermarks.get(resume_symbol) != high_watermark
                or self._resume_stream_epochs.get(resume_symbol) != stream_epoch
            ):
                raise PriceFeedPayloadError("resume_state_conflict")
            self._resume_high_watermarks[resume_symbol] = high_watermark
            self._resume_stream_epochs[resume_symbol] = stream_epoch
            if isinstance(recovery_reason, str):
                self._resume_recovery_reasons[resume_symbol] = recovery_reason
            if payload.get("recoveryRequired") is True:
                reason = (
                    recovery_reason
                    if isinstance(recovery_reason, str)
                    else "worker_reported_recovery_required"
                )
                if reason in REPLAYABLE_RECOVERY_REASONS:
                    self._recovery_pending_symbols[resume_symbol] = reason
                    callback = self._on_recovery_pending
                else:
                    self._recovery_required_symbols[resume_symbol] = reason
                    callback = self._on_recovery_required
                if callback is not None:
                    result = callback(resume_symbol, reason)
                    if result is not None:
                        self._pending_callbacks.append(result)
            self._resume_state_symbols.add(resume_symbol)
            return False
        if message_type == "replay_complete":
            if payload.get("protocolVersion") != 1:
                raise PriceFeedPayloadError("unsupported_replay_complete_protocol_version")
            if self._feed_status not in {"live", "subscribed"}:
                raise PriceFeedPayloadError("replay_complete_while_feed_unhealthy")
            replay_symbol = payload.get("symbol")
            if not isinstance(replay_symbol, str) or replay_symbol not in SUPPORTED_SYMBOLS:
                raise PriceFeedPayloadError("replay_complete_symbol_invalid")
            high_watermark = _integer(
                payload.get("highWatermark"), "replay_high_watermark"
            )
            stream_epoch = _integer(
                payload.get("streamEpoch"), "replay_stream_epoch", minimum=1
            )
            recovery_required = payload.get("recoveryRequired")
            if not isinstance(recovery_required, bool):
                raise PriceFeedPayloadError("replay_recovery_state_invalid")
            if replay_symbol not in self._resume_state_symbols:
                raise PriceFeedPayloadError("replay_complete_before_resume_state")
            if self._resume_high_watermarks.get(replay_symbol) != high_watermark:
                raise PriceFeedPayloadError("replay_complete_high_watermark_mismatch")
            if self._resume_stream_epochs.get(replay_symbol) != stream_epoch:
                raise PriceFeedPayloadError("replay_complete_stream_epoch_mismatch")
            if not recovery_required:
                source_cursor = self._source_cursors().get(replay_symbol)
                if (
                    not isinstance(source_cursor, dict)
                    or source_cursor.get("sequence") != high_watermark
                ):
                    raise PriceFeedPayloadError(
                        "replay_complete_source_cursor_mismatch"
                    )
                source_epoch = source_cursor.get("streamEpoch")
                if (
                    not isinstance(source_epoch, int)
                    or source_epoch > stream_epoch
                ):
                    raise PriceFeedPayloadError(
                        "replay_complete_source_cursor_epoch_regression"
                    )
            self._replay_complete_symbols.add(replay_symbol)
            self._recovery_pending_symbols.pop(replay_symbol, None)
            if recovery_required:
                reason = self._resume_recovery_reasons.get(
                    replay_symbol, "worker_reported_recovery_required"
                )
                already_reported = (
                    self._recovery_required_symbols.get(replay_symbol) == reason
                )
                self._recovery_required_symbols[replay_symbol] = reason
                if self._on_recovery_required is not None and not already_reported:
                    result = self._on_recovery_required(replay_symbol, reason)
                    if result is not None:
                        self._pending_callbacks.append(result)
            else:
                self._recovery_required_symbols.pop(replay_symbol, None)
                if self._on_replay_complete is not None:
                    result = self._on_replay_complete(replay_symbol)
                    if result is not None:
                        self._pending_callbacks.append(result)
            return False
        if message_type == "recovery_required":
            if payload.get("protocolVersion") != 1:
                raise PriceFeedPayloadError("unsupported_recovery_protocol_version")
            recovery_symbol = payload.get("symbol")
            recovery_reason_value = payload.get("reason")
            if not isinstance(recovery_symbol, str) or recovery_symbol not in SUPPORTED_SYMBOLS:
                raise PriceFeedPayloadError("recovery_symbol_invalid")
            if not isinstance(recovery_reason_value, str) or not recovery_reason_value.strip():
                raise PriceFeedPayloadError("recovery_reason_invalid")
            if (
                recovery_reason_value in REPLAYABLE_RECOVERY_REASONS
                and recovery_symbol not in self._recovery_required_symbols
            ):
                self._replay_complete_symbols.discard(recovery_symbol)
                self._recovery_pending_symbols[recovery_symbol] = recovery_reason_value
                callback = self._on_recovery_pending
            else:
                self._recovery_pending_symbols.pop(recovery_symbol, None)
                self._recovery_required_symbols[recovery_symbol] = recovery_reason_value
                callback = self._on_recovery_required
            if callback is not None:
                result = callback(recovery_symbol, recovery_reason_value)
                if result is not None:
                    self._pending_callbacks.append(result)
            return False
        if message_type == "protocol_error":
            code = payload.get("code")
            raise PriceFeedPayloadError(
                f"worker_protocol_error:{code if isinstance(code, str) else 'unknown'}"
            )
        if message_type == "ack_confirmed":
            if payload.get("protocolVersion") != 1:
                raise PriceFeedPayloadError("unsupported_ack_confirmation_version")
            return False
        if message_type == "feed_status":
            feed_status = payload.get("feed")
            allowed_feed_statuses = {
                "live", "subscribed", "connecting", "handshaking",
                "disconnected", "error",
            }
            if (
                not isinstance(feed_status, str)
                or feed_status not in allowed_feed_statuses
            ):
                if self._require_protocol_v1:
                    self._invalidate_feed_authorization("error")
                    raise PriceFeedPayloadError("feed_status_invalid")
                logger.warning("price_feed_drop_invalid_feed_status")
                return False
            try:
                _timestamp(payload.get("timestamp"), "timestamp")
            except PriceFeedPayloadError:
                if self._require_protocol_v1:
                    self._invalidate_feed_authorization("error")
                    raise PriceFeedPayloadError("feed_status_timestamp_invalid")
                logger.warning("price_feed_drop_invalid_feed_status_timestamp")
                return False
            self._feed_status = feed_status
            if feed_status not in {"live", "subscribed"}:
                self._invalidate_feed_authorization(feed_status)
            elif self._feed_discontinuity_seen:
                self._feed_discontinuity_seen = False
                self._resume_requested = True
                self._resume_state_symbols.clear()
                self._resume_high_watermarks.clear()
                self._resume_stream_epochs.clear()
                self._resume_recovery_reasons.clear()
                self._replay_complete_symbols.clear()
                self._recovery_pending_symbols.clear()
            return False

        if message_type == "market_state":
            try:
                symbol, status, checked_at = parse_market_state_payload(payload)
                if (
                    self._feed_status not in (None, "live", "subscribed")
                    and status != "unknown"
                ):
                    return False
                self.state.set_market_state(symbol, status, checked_at=checked_at)
                self._dispatch_market_state_callback(symbol, status)
            except (PriceFeedPayloadError, ValueError) as exc:
                logger.warning("price_feed_drop_invalid_market_state", extra={"reason": str(exc)})
            return False
        if message_type == "tick_event":
            if not self._require_protocol_v1 or not self._handshaken:
                raise PriceFeedPayloadError("tick_event_before_protocol_handshake")
            if self._feed_status not in {"live", "subscribed"}:
                raise PriceFeedPayloadError("tick_event_while_feed_unhealthy")
            quote, event_id, sequence, stream_epoch = parse_tick_event_payload(payload)
            if quote.symbol not in self._resume_state_symbols:
                raise PriceFeedPayloadError("tick_event_before_resume_state")
            if quote.symbol in self._recovery_required_symbols:
                raise PriceFeedPayloadError("tick_event_after_recovery_required")
            if self._on_tick_event is None:
                raise PriceFeedPayloadError("tick_event_persistence_callback_missing")
            self._dispatch_tick_event_callback(
                quote, event_id, sequence, stream_epoch, local_received_at
            )
            return False
        if message_type != "tick":
            return False
        if self._require_protocol_v1:
            raise PriceFeedPayloadError("legacy_tick_not_allowed_for_protocol_v1")
        try:
            if payload.get("marketState") == "closed":
                quote = parse_tick_payload(payload, allow_closed=True)
                if self._feed_status not in (None, "live", "subscribed"):
                    return False
                swept_at_value = payload.get("sweptAt")
                checked_at = (
                    _timestamp(swept_at_value, "sweptAt")
                    if swept_at_value is not None else quote.received_at
                )
                if self.state.market_status(quote.symbol) != "closed":
                    self.state.set_market_state(
                        quote.symbol, "closed", checked_at=checked_at
                    )
                self.state.restore_last_valid(quote)
                return False

            quote = parse_tick_payload(payload)
            self._feed_status = "live"
            local_time = local_received_at or self._clock()
            if local_time.tzinfo is None or local_time.utcoffset() is None:
                raise PriceFeedPayloadError("engine_receive_time_must_be_timezone_aware")
            if self.state.market_status(quote.symbol) != "open":
                self.state.set_market_state(
                    quote.symbol, "open",
                    checked_at=quote.received_at - timedelta(microseconds=1),
                )
            accepted = self.state.update(quote, local_received_at=local_time)
            if not accepted:
                logger.warning("price_feed_drop_out_of_order_tick", extra={"symbol": quote.symbol})
            elif self._on_quote is not None:
                stored_quote = self.state.snapshot().get(quote.symbol)
                if stored_quote is not None:
                    try:
                        self._dispatch_quote_callback(stored_quote)
                    except Exception as exc:
                        logger.exception(
                            "price_feed_quote_callback_failed",
                            extra={"error_type": type(exc).__name__},
                        )
        except (PriceFeedPayloadError, ValueError) as exc:
            logger.warning("price_feed_drop_invalid_tick", extra={"reason": str(exc)})
        return False

    def _dispatch_tick_event_callback(
        self,
        quote: MarketQuote,
        event_id: str,
        sequence: int,
        stream_epoch: int,
        local_received_at: datetime | None,
    ) -> None:
        callback = self._on_tick_event
        if callback is None:
            raise PriceFeedPayloadError("tick_event_persistence_callback_missing")

        async def persist_then_ack() -> None:
            local_time = local_received_at or self._clock()
            if local_time.tzinfo is None or local_time.utcoffset() is None:
                raise PriceFeedPayloadError(
                    "engine_receive_time_must_be_timezone_aware"
                )
            engine_quote = replace(
                quote, engine_received_at=local_time.astimezone(UTC)
            )
            result = callback(engine_quote, event_id, sequence, stream_epoch)
            if inspect.isawaitable(result):
                result = await result
            if result is not True:
                raise PriceFeedPayloadError(
                    "tick_event_durable_append_not_confirmed"
                )
            # A source replay may be an exact duplicate already present in
            # SQLite. It is still safe to ACK after the durable cursor confirms it.
            # Retained replay events are journal input, not a live freshness
            # signal. Only ticks delivered after this symbol's replay_complete
            # handoff may refresh the quote used for new execution.
            if (
                engine_quote.symbol in self._replay_complete_symbols
                and self._feed_status in {"live", "subscribed"}
                and self.state.market_status(engine_quote.symbol) != "closed"
            ):
                self.state.update(engine_quote, local_received_at=local_time)
            self._pending_acks.append({
                "type": "ack",
                "protocolVersion": 1,
                "symbol": quote.symbol,
                "sequence": sequence,
                "streamEpoch": stream_epoch,
                "eventId": event_id,
            })

        self._pending_callbacks.append(persist_then_ack())

    def _dispatch_quote_callback(self, quote: MarketQuote) -> None:
        if self._on_quote is None:
            return
        result = self._on_quote(quote)
        if result is not None:
            self._pending_callbacks.append(result)

    def _dispatch_market_state_callback(
        self, symbol: str, status: MarketStatus
    ) -> None:
        if self._on_market_state is None:
            return
        result = self._on_market_state(symbol, status)
        if result is not None:
            self._pending_callbacks.append(result)

    def _invalidate_feed_authorization(self, status: str) -> None:
        self._feed_status = status
        self._feed_discontinuity_seen = True
        self._resume_requested = False
        self._resume_state_symbols.clear()
        self._resume_high_watermarks.clear()
        self._resume_stream_epochs.clear()
        self._resume_recovery_reasons.clear()
        self._replay_complete_symbols.clear()
        self._recovery_pending_symbols.clear()
        self._pending_acks.clear()
        self.state.mark_all_unknown()
        for symbol in SUPPORTED_SYMBOLS:
            self._dispatch_market_state_callback(symbol, "unknown")

    @staticmethod
    def _close_pending_callbacks(callbacks: list[Awaitable[object]]) -> None:
        for callback in callbacks:
            close = getattr(callback, "close", None)
            if callable(close):
                close()

    async def _flush_quote_callbacks(self) -> None:
        callbacks = self._pending_callbacks
        self._pending_callbacks = []
        first_error: Exception | None = None
        for index, callback in enumerate(callbacks):
            try:
                await callback
            except asyncio.CancelledError:
                self._close_pending_callbacks(callbacks[index + 1 :])
                raise
            except Exception as exc:  # noqa: BLE001 - callbacks are supplied by runtime components.
                if first_error is None:
                    first_error = exc
        if first_error is not None:
            raise first_error

    async def _send_protocol_messages(self, websocket: _WebSocketSender) -> None:
        if self._resume_requested and self._feed_status in {"live", "subscribed"}:
            cursors = self._source_cursors()
            if set(cursors) != set(SUPPORTED_SYMBOLS):
                raise PriceFeedPayloadError("engine_source_cursor_symbol_set_invalid")
            await websocket.send(json.dumps({
                "type": "resume",
                "protocolVersion": 1,
                "cursors": cursors,
            }, separators=(",", ":")))
            self._resume_requested = False
        pending_acks = self._pending_acks
        self._pending_acks = []
        for acknowledgement in pending_acks:
            await websocket.send(json.dumps(acknowledgement, separators=(",", ":")))

    async def _run(self) -> None:
        backoff = self._backoff_initial
        while not self._stopping:
            self._connection_attempts += 1
            try:
                if self._require_protocol_v1 and (
                    not isinstance(self._price_feed_token, str)
                    or len(self._price_feed_token) < 32
                ):
                    raise RuntimeError("price_feed_token_missing_or_too_short")
                headers = (
                    {"Authorization": f"Bearer {self._price_feed_token}"}
                    if self._price_feed_token is not None else None
                )
                async with connect(
                    self.url,
                    open_timeout=self._connect_timeout,
                    additional_headers=headers,
                ) as websocket:
                    self._connected = True
                    self._handshaken = False
                    async for message in websocket:
                        if self._stopping:
                            break
                        local_time = self._clock()
                        if self.handle_message(message, local_received_at=local_time):
                            backoff = self._backoff_initial
                        await self._flush_quote_callbacks()
                        await self._send_protocol_messages(websocket)
            except asyncio.CancelledError:
                raise
            except (OSError, TimeoutError, ValueError, WebSocketException) as exc:
                self._last_error = type(exc).__name__
                logger.warning(
                    "price_feed_connection_lost",
                    extra={"attempt": self._connection_attempts, "error_type": self._last_error},
                )
            except Exception as exc:
                self._last_error = type(exc).__name__
                logger.exception(
                    "price_feed_message_processing_failed",
                    extra={"attempt": self._connection_attempts, "error_type": self._last_error},
                )
            finally:
                self._connected = False
                self._handshaken = False
                self._feed_status = "disconnected"
                self._feed_discontinuity_seen = True
                self._resume_state_symbols.clear()
                self._resume_high_watermarks.clear()
                self._resume_stream_epochs.clear()
                self._resume_recovery_reasons.clear()
                self._replay_complete_symbols.clear()
                self._pending_acks.clear()
                self._resume_requested = False
                self.state.mark_all_unknown()
                if not self._stopping and self._on_market_state is not None:
                    for symbol in SUPPORTED_SYMBOLS:
                        self._dispatch_market_state_callback(symbol, "unknown")
                    try:
                        await self._flush_quote_callbacks()
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        self._last_error = type(exc).__name__
                        logger.exception(
                            "price_feed_disconnect_state_callback_failed",
                            extra={"error_type": self._last_error},
                        )
            if self._stopping:
                break
            try:
                await asyncio.sleep(backoff)
            except asyncio.CancelledError:
                break
            backoff = min(backoff * 2, self._backoff_max)

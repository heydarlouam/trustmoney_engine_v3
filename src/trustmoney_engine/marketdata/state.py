from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from threading import RLock
from typing import Literal

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.trading.calculations import validate_quote_freshness

MarketStatus = Literal["open", "closed", "unknown"]


class MarketState:
    """Thread-safe quotes and per-symbol open/closed state.

    Engine-local receive time controls live quote freshness. Cached Worker
    snapshots are retained for closed-market liquidation provenance only and
    are deliberately never considered fresh executable prices.
    """

    def __init__(self, max_age_seconds: float) -> None:
        if max_age_seconds <= 0:
            raise ValueError("max_age_seconds must be positive")
        self.max_age_seconds = max_age_seconds
        self._quotes: dict[str, MarketQuote] = {}
        self._local_received_at: dict[str, datetime] = {}
        self._market_status: dict[str, MarketStatus] = {}
        self._market_status_checked_at: dict[str, datetime] = {}
        self._lock = RLock()

    def set_market_state(
        self,
        symbol: str,
        status: MarketStatus,
        *,
        checked_at: datetime,
    ) -> bool:
        if not symbol.strip():
            raise ValueError("market_state_symbol_invalid")
        if status not in {"open", "closed", "unknown"}:
            raise ValueError("market_state_value_invalid")
        if checked_at.tzinfo is None or checked_at.utcoffset() is None:
            raise ValueError("market_state_timestamp_must_be_timezone_aware")
        checked_utc = checked_at.astimezone(UTC)
        with self._lock:
            previous = self._market_status_checked_at.get(symbol)
            if previous is not None and checked_utc <= previous:
                return False
            self._market_status[symbol] = status
            self._market_status_checked_at[symbol] = checked_utc
            return True

    def mark_all_unknown(self) -> None:
        """Invalidate session assertions after the downstream feed disconnects."""
        with self._lock:
            for symbol in self._market_status:
                self._market_status[symbol] = "unknown"
            self._market_status_checked_at.clear()

    def market_status(self, symbol: str) -> MarketStatus:
        with self._lock:
            return self._market_status.get(symbol, "unknown")

    def market_states_snapshot(self) -> dict[str, MarketStatus]:
        with self._lock:
            return dict(self._market_status)

    def update(self, quote: MarketQuote, *, local_received_at: datetime | None = None) -> bool:
        received_at = local_received_at or quote.received_at
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise ValueError("local_received_at must be timezone-aware")
        local_utc = received_at.astimezone(UTC)
        stored_quote = replace(quote, engine_received_at=local_utc)
        with self._lock:
            status = self._market_status.get(quote.symbol, "unknown")
            if status == "closed":
                return False
            checked_at = self._market_status_checked_at.get(quote.symbol)
            if checked_at is not None and quote.received_at.astimezone(UTC) <= checked_at:
                return False
            current = self._quotes.get(quote.symbol)
            if current is not None and quote.received_at <= current.received_at:
                return False
            self._quotes[quote.symbol] = stored_quote
            self._local_received_at[quote.symbol] = local_utc
            if self._market_status.get(quote.symbol, "unknown") == "unknown":
                self._market_status[quote.symbol] = "open"
                self._market_status_checked_at[quote.symbol] = quote.received_at.astimezone(UTC)
            return True

    def restore_last_quote(self, quote: MarketQuote) -> bool:
        """Retain a Worker-cached quote without granting it live freshness."""
        if quote.received_at.tzinfo is None or quote.received_at.utcoffset() is None:
            raise ValueError("quote_received_at_must_be_timezone_aware")
        stale_sentinel = datetime.min.replace(tzinfo=UTC)
        with self._lock:
            current = self._quotes.get(quote.symbol)
            if current is not None and quote.received_at <= current.received_at:
                return False
            self._quotes[quote.symbol] = replace(quote, engine_received_at=None)
            self._local_received_at[quote.symbol] = stale_sentinel
            return True

    def get_fresh(self, symbol: str, now: datetime | None = None) -> MarketQuote:
        current_time = now or datetime.now(UTC)
        with self._lock:
            status = self._market_status.get(symbol, "unknown")
            quote = self._quotes.get(symbol)
            local_received_at = self._local_received_at.get(symbol)
        if status == "closed":
            raise ValueError("market_closed")
        if status != "open":
            raise ValueError("market_state_unavailable")
        if quote is None or local_received_at is None:
            raise KeyError("quote_missing")
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        age = (current_time.astimezone(UTC) - local_received_at).total_seconds()
        if age < 0 or age > self.max_age_seconds:
            raise ValueError("quote_stale")
        validate_quote_freshness(quote, self.max_age_seconds, now=current_time)
        return quote

    def get_last_valid(self, symbol: str) -> MarketQuote:
        with self._lock:
            status = self._market_status.get(symbol, "unknown")
            quote = self._quotes.get(symbol)
        if status != "closed":
            raise ValueError("last_known_quote_only_available_for_closed_market")
        if quote is None:
            raise KeyError("closed_market_quote_missing")
        return quote

    def readiness(self, required_symbols: set[str]) -> tuple[bool, list[str]]:
        open_symbols = {
            symbol for symbol in required_symbols
            if self.market_status(symbol) == "open"
        }
        all_closed = bool(required_symbols) and all(
            self.market_status(symbol) == "closed" for symbol in required_symbols
        )
        missing_or_stale: list[str] = []
        fresh_count = 0
        for symbol in sorted(open_symbols):
            try:
                self.get_fresh(symbol)
                fresh_count += 1
            except (KeyError, ValueError):
                missing_or_stale.append(symbol)
        return fresh_count > 0 or all_closed, missing_or_stale

    def snapshot(self) -> dict[str, MarketQuote]:
        with self._lock:
            return dict(self._quotes)

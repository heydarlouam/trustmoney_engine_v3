from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from threading import RLock

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.trading.calculations import validate_quote_freshness


class MarketState:
    """Thread-safe latest quotes with separate ordering and freshness clocks.

    Worker received_at is used only to reject out-of-order messages. Freshness
    is measured from the Engine-local receive time captured by the WebSocket
    client. Direct callers may omit it for deterministic injection.
    """

    def __init__(self, max_age_seconds: float) -> None:
        if max_age_seconds <= 0:
            raise ValueError("max_age_seconds must be positive")
        self.max_age_seconds = max_age_seconds
        self._quotes: dict[str, MarketQuote] = {}
        self._local_received_at: dict[str, datetime] = {}
        self._lock = RLock()

    def update(self, quote: MarketQuote, *, local_received_at: datetime | None = None) -> bool:
        received_at = local_received_at or quote.received_at
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise ValueError("local_received_at must be timezone-aware")
        local_utc = received_at.astimezone(UTC)
        stored_quote = replace(quote, engine_received_at=local_utc)
        with self._lock:
            current = self._quotes.get(quote.symbol)
            if current is not None and quote.received_at <= current.received_at:
                return False
            self._quotes[quote.symbol] = stored_quote
            self._local_received_at[quote.symbol] = local_utc
            return True

    def get_fresh(self, symbol: str, now: datetime | None = None) -> MarketQuote:
        current_time = now or datetime.now(UTC)
        with self._lock:
            quote = self._quotes.get(symbol)
            local_received_at = self._local_received_at.get(symbol)
        if quote is None or local_received_at is None:
            raise KeyError("quote_missing")
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        age = (current_time.astimezone(UTC) - local_received_at).total_seconds()
        if age < 0 or age > self.max_age_seconds:
            raise ValueError("quote_stale")
        validate_quote_freshness(quote, self.max_age_seconds, now=current_time)
        return quote

    def readiness(self, required_symbols: set[str]) -> tuple[bool, list[str]]:
        missing_or_stale: list[str] = []
        for symbol in sorted(required_symbols):
            try:
                self.get_fresh(symbol)
            except (KeyError, ValueError):
                missing_or_stale.append(symbol)
        return not missing_or_stale, missing_or_stale

    def snapshot(self) -> dict[str, MarketQuote]:
        with self._lock:
            return dict(self._quotes)

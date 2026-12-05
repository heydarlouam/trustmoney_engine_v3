from __future__ import annotations

from datetime import datetime, timezone
from threading import RLock

from trustmoney_engine.domain import MarketQuote
from trustmoney_engine.trading.calculations import validate_quote_freshness


class MarketState:
    def __init__(self, max_age_seconds: float) -> None:
        self.max_age_seconds = max_age_seconds
        self._quotes: dict[str, MarketQuote] = {}
        self._lock = RLock()

    def update(self, quote: MarketQuote) -> bool:
        with self._lock:
            current = self._quotes.get(quote.symbol)
            if current is not None and quote.received_at <= current.received_at:
                return False
            self._quotes[quote.symbol] = quote
            return True

    def get_fresh(self, symbol: str, now: datetime | None = None) -> MarketQuote:
        with self._lock:
            quote = self._quotes.get(symbol)
        if quote is None:
            raise KeyError("quote_missing")
        validate_quote_freshness(quote, self.max_age_seconds, now or datetime.now(timezone.utc))
        return quote

    def readiness(self, required_symbols: set[str]) -> tuple[bool, list[str]]:
        missing_or_stale: list[str] = []
        for symbol in sorted(required_symbols):
            try:
                self.get_fresh(symbol)
            except (KeyError, ValueError):
                missing_or_stale.append(symbol)
        return not missing_or_stale, missing_or_stale

from __future__ import annotations

from decimal import Decimal

from trustmoney_engine.domain import Instrument

D = Decimal

INSTRUMENTS: dict[str, Instrument] = {
    "XAUUSD": Instrument("XAUUSD", D(100), D("0.01"), D("1.00"), D("0.01"), 2),
    "XAGUSD": Instrument("XAGUSD", D(100), D("0.01"), D("1.00"), D("0.01"), 3),
    "BTCUSD": Instrument("BTCUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2),
    "ETHUSD": Instrument("ETHUSD", D(1), D("0.01"), D("1.00"), D("0.01"), 2),
    "UKOIL": Instrument("UKOIL", D(1000), D("0.01"), D("1.00"), D("0.01"), 3),
    "USOIL": Instrument("USOIL", D(1000), D("0.01"), D("1.00"), D("0.01"), 3),
    "US30": Instrument("US30", D(1), D("0.01"), D("1.00"), D("0.01"), 2),
}

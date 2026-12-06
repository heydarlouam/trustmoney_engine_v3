# Market State Contract — Worker ↔ Engine

Status: Engine-side implementation is in progress on `work/financial-http-acceptance`.
The Price Worker repository has not yet been updated or deployed. Do not deploy this
Engine build against the current Worker until the message contract below is implemented.

## Worker → Engine messages

Every market-state event must use this shape:

```json
{
  "type": "market_state",
  "symbol": "XAUUSD",
  "marketState": "open",
  "checkedAt": "2026-12-05T20:30:00.000Z",
  "source": "BiQuote"
}
```

Allowed states are `open` and `closed`. `checkedAt` must be a timezone-aware
ISO-8601 timestamp generated when the Worker successfully checks BiQuote status.
The existing connected handshake must include a `marketStates` object keyed by
symbol, with `marketState`, `checkedAt`, and `source` in each value.

Every live tick must include `marketState: "open"`. The Worker must not broadcast
a closed-market REST last-known quote as a new tick, and must not overwrite its
cached last live tick when a market closes.

## Status source and polling

For each supported symbol, the Worker should query the existing BiQuote status
endpoint `https://biquote.io/api/{symbol}`. Accept only explicit `marketState`
values `open` or `closed`. Poll approximately every 30 seconds and refresh on
new downstream WebSocket connection. A failed status request must not fabricate
an open state; retain the last known state, and leave an uninitialized symbol
unknown in the Engine.

Supported symbols: XAUUSD, XAGUSD, BTCUSD, ETHUSD, UKOIL, USOIL, US30.

## Engine behavior

- Market orders require an open market and a fresh quote for that symbol.
- Pending orders may be registered while a market is closed; their margin is
  reserved normally, but they must not trigger until the market reopens.
- Manual close requests for a closed market are rejected with an English error.
- Open positions in a closed market retain their last valid quote and floating PnL.
- SL/TP evaluation is deferred while that symbol is closed.
- Open symbols continue processing normally even when another symbol is closed.
- On reopening, wait for the first fresh live tick. Evaluate pending triggers and
  SL/TP against that first tradable bid/ask; never execute at the crossed target.
- Liquidation is account-wide. Each open position symbol must be either open
  with a fresh quote or closed with a retained last quote. A stale/unknown open
  symbol blocks the entire liquidation. Symbols without active positions do not
  require liquidation quotes.

## Liquidation price provenance

The Engine should attach per-symbol/per-order provenance to the durable liquidation
outbox payload: market state, price basis (`live_market` or
`last_known_closed_market`), bid, ask, quote timestamp, Worker receive timestamp,
Engine receive timestamp, and source. Persist this metadata inside the existing
liquidation event/result JSON where supported; no new Supabase table is authorized.

## Deployment order and acceptance

1. Implement and typecheck the Worker contract first.
2. Deploy the Worker and verify handshake plus market-state events for all seven symbols.
3. Deploy the Engine that requires the new tick field and consumes status events.
4. Test open → closed → open transitions, stale-quote suppression, pending trigger
   deferral, SL/TP deferral, gap execution at first live price, mixed open/closed
   symbols, manual-close rejection, and account-wide liquidation with price provenance.

A WebSocket connection or cached quote alone is not proof that a market is open.

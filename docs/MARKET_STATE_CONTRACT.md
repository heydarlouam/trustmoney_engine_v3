# Market State Contract — BiQuote Worker ↔ Engine

Status: Engine compatibility work is being verified on branch
`work/market-state-worker-compat`. The deployed Worker source was reviewed from
`heydarlouam/trustmoney-price-feed/src/index.ts`. No Worker deployment has been
changed by this Engine branch.

## 1. Price source and transport

The trading price path is exclusively:

`BiQuote SignalR → Cloudflare Price Worker / Durable Object → Engine WebSocket`

- Upstream SignalR: `wss://biquote.io/hubs/tick`
- Downstream Worker: `wss://trustmoney-price-feed.amintrade2777.workers.dev/ws`
- REST is not polled by Engine and is not part of the trading price path.
- The Worker currently infers a symbol as closed after five minutes without a
  newer exchange tick. This is a feed-derived session heuristic, not a separate
  authoritative market-hours service.

Supported symbols: XAUUSD, XAGUSD, BTCUSD, ETHUSD, UKOIL, USOIL, US30.

## 2. Deployed Worker message shapes

### Initial connected handshake

The current Worker sends a snapshot shaped like:

```json
{
  "type": "connected",
  "service": "trustmoney-price-hub",
  "provider": "BiQuote",
  "feed": "live",
  "prices": {
    "BTCUSD": {
      "type": "tick",
      "symbol": "BTCUSD",
      "bid": 43900.0,
      "ask": 43901.0,
      "mid": 43900.5,
      "timestamp": "2026-12-06T07:18:35.000Z",
      "receivedAt": "2026-12-06T07:18:35.159Z",
      "source": "BiQuote",
      "marketState": "open"
    }
  },
  "timestamp": "2026-12-06T07:18:35.200Z"
}
```

The `prices` object is keyed by symbol and contains cached last ticks. It is not
a fresh live-tick stream merely because it was sent during the handshake.

### Live tick

Every actual open-market tick contains `type=tick`, symbol, numeric bid/ask/mid,
exchange `timestamp`, Worker `receivedAt`, `source=BiQuote`, and
`marketState=open`.

### Market-state transition

The deployed Worker currently sends:

```json
{
  "type": "market_state",
  "symbol": "XAUUSD",
  "marketState": "closed",
  "timestamp": "2026-12-06T07:23:35.000Z"
}
```

The current message uses `timestamp`, not `checkedAt`, and does not include
`source`. The Engine accepts this deployed shape while continuing to validate
the symbol, status, and timezone-aware timestamp.

### Closed-market sweep

Every sweep may rebroadcast the last quote with:
- `marketState=closed`
- original exchange `timestamp`
- original `receivedAt`
- new `sweptAt`

The sweep timestamp must never replace the original quote timestamp or
`receivedAt`.

## 3. Engine acceptance rules

- A live `marketState=open` tick is the only message allowed to refresh live
  quote freshness or reach the trading quote callback.
- Handshake snapshots and closed-market sweep ticks may restore a retained
  quote, but are marked stale in Engine-local freshness and cannot execute
  normal orders.
- A closed quote is accessible only through the explicit last-known-closed
  market path used by account liquidation and valuation.
- A closed-market state event prevents Market execution, manual close,
  Pending triggers, and SL/TP evaluation for that symbol.
- Pending orders may be registered while a market is closed; normal margin
  reservation remains in place.
- Open symbols continue processing even when another symbol is closed.
- On reopening, the first fresh live tick is the first tradable price. Pending
  fills and SL/TP exits use that tick's executable bid/ask, not the crossed
  historical trigger level.
- A closed symbol with no retained quote cannot be used for liquidation. The
  affected account is skipped atomically; the Engine never invents a price.
- A downstream WebSocket disconnect invalidates market-session assertions.
  Cached quotes remain stored but are not executable.

## 4. Mixed-session readiness

Global Engine readiness no longer requires all seven symbols to be open at
once. It requires:
- a connected and handshaken Worker stream;
- at least one known open market with a fresh Engine-received live quote, or
  all seven markets explicitly known closed.

Stale, missing, or unknown symbols are reported but do not block unrelated
fresh live symbols. Market orders for those symbols are rejected as unavailable;
Pending orders may remain deferred. Per-account processing requires a usable
quote for every open position. An account with an open position in a closed or
unknown market and no retained quote is skipped without partial mutation.
Pending orders with no usable quote do not block valuation and processing of
the account's other open positions.

## 5. Remaining Worker safety requirement

The current Worker does not broadcast upstream feed-connection transitions to
already-connected downstream Engine clients. Its sweep may therefore infer
`closed` from tick silence while the upstream SignalR connection is actually
disconnected. Those are different conditions and must not be conflated.

Required Worker-only follow-up, still pending:
1. Broadcast `{type: "feed_status", feed, timestamp}` when upstream state
   changes (`connecting`, `handshaking`, `subscribed`, `live`,
   `disconnected`, or `error`).
2. Do not infer or broadcast closed-market transitions while the upstream
   SignalR connection is connecting, handshaking, errored, or disconnected.
   Permit sweeps only after subscription is established (`subscribed`) or
   fresh ticks prove the feed live.
3. Report market states as `unknown` in health while the upstream feed is
   connecting, handshaking, errored, or disconnected.
4. Engine already accepts `feed_status`. A status transition invalidates old
   session assertions while preserving cached quotes. After `subscribed`, valid
   closed sweeps may re-establish closed states; fresh open ticks re-establish
   open states.
5. Keep all price delivery on SignalR/WebSocket. Do not add REST polling to the
   trading path.

The Worker repository currently rejects write access for this GitHub
integration (HTTP 403). Therefore this Worker-only follow-up is not claimed as
implemented or deployed. Engine-side changes must not be deployed as fully
outage-safe until this Worker event is applied and verified.

## 6. Acceptance tests

Deterministic tests cover:
- current Worker handshake with `prices` snapshot;
- open and closed market-state messages using `timestamp`;
- cached open handshake snapshots remaining stale;
- closed sweep retaining the original quote time without refreshing freshness;
- feed loss invalidating market state while retaining quote provenance;
- first live tick reopening a symbol;
- mixed open/closed/unknown seven-symbol readiness;
- Pending and SL/TP deferral while closed;
- first tradable post-reopen execution at current bid/ask;
- continued processing of other open symbols;
- closed-market liquidation using only retained quote provenance.

The live smoke workflow uses Worker health plus the real downstream WebSocket.
It does not query BiQuote REST or require all seven markets to be open
simultaneously. When no symbol is open, live-tick verification is explicitly
reported as skipped; deterministic tests still exercise the open/reopen path.

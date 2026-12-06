# Required Worker Patch — Upstream Feed Status

Status: **Not applied.** The current GitHub integration can read
`heydarlouam/trustmoney-price-feed` but branch creation/write operations return
HTTP 403. Do not mark the complete market-session integration production-ready
until this patch is applied and the live smoke test passes.

## Why this change is required

The deployed Worker changes its internal `feedStatus` to `disconnected` when
the upstream BiQuote SignalR socket closes, but it does not broadcast that
change to already-connected Engine WebSocket clients. Its alarm continues to
call `sweepStaleSymbols(true)`, which can classify every old cached quote as
`closed` even though the actual cause is an upstream feed outage.

A disconnected feed is not proof that the exchange market is closed. Engine
must not use a stale quote as a closed-market liquidation quote in that case.

## Required changes in src/index.ts

### 1. Add one status broadcaster inside the Durable Object

Place it next to the existing `broadcast` method:

```ts
private setFeedStatus(status: string): void {
  if (this.feedStatus === status) return;

  this.feedStatus = status;
  this.broadcast({
    type: "feed_status",
    feed: status,
    timestamp: new Date().toISOString(),
  });
}
```

Replace direct status assignments in connection lifecycle code with this
method for `connecting`, `handshaking`, `error`, `disconnected`, and
`subscribed`.

### 2. Only call the feed live after a fresh open-market tick

In `handleTick`, replace the unconditional assignment:

```ts
this.feedStatus = "live";
```

with:

```ts
if (price.marketState === "open") {
  this.setFeedStatus("live");
}
```

A replayed stale quote for a closed symbol must not prove that the upstream
price stream is live.

### 3. Do not sweep while the upstream socket is unhealthy

At the beginning of `sweepStaleSymbols`, add:

```ts
if (this.feedStatus !== "live" && this.feedStatus !== "subscribed") {
  return;
}
```

The `subscribed` state means the SignalR handshake and symbol subscription
have completed. It allows a market that has no ticks because it is closed to
be classified from its cached quote. The `connecting`, `handshaking`,
`error`, and `disconnected` states must never generate closed-market
transitions.

### 4. Report unknown market states while the upstream feed is unhealthy

In the `/health` response, change the market-state map so it returns
`unknown` unless feed status is `live` or `subscribed`:

```ts
marketStates: Object.fromEntries(
  SYMBOLS.map((symbol) => [
    symbol,
    this.feedStatus === "live" || this.feedStatus === "subscribed"
      ? this.latestPrices[symbol]?.marketState ?? "unknown"
      : "unknown",
  ]),
),
```

The existing connected handshake already includes `feed: this.feedStatus`;
keep that field.

## Expected downstream behavior

- `feed_status=connecting/handshaking/error/disconnected`: Engine marks all
  symbol sessions unknown and preserves cached quotes only as non-executable
  provenance.
- `feed_status=subscribed`: Engine invalidates old session assertions; Worker
  may then re-establish closed states through valid closed sweeps.
- `feed_status=live`: Engine knows the upstream stream is active; each symbol
  still becomes open only after its own live tick.
- A closed sweep never refreshes `timestamp` or `receivedAt`.
- REST is not added to the trading path.

## Required verification after deployment

1. Keep an Engine WebSocket client connected and force the Worker upstream
   SignalR connection to disconnect.
2. Confirm Engine receives `feed_status=disconnected`, all symbols become
   unknown, and no subsequent sweep changes them to closed.
3. Reconnect SignalR; confirm `subscribed`, then live ticks and closed sweeps
   re-establish the correct per-symbol states.
4. Confirm BTCUSD/ETHUSD can remain open while metal/oil/index symbols are
   closed.
5. Run the Engine live smoke workflow and inspect the health and tick counts.

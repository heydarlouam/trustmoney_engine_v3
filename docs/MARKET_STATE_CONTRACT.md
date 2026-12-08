# Market State Contract — BiQuote Worker ↔ Engine

Status: Two Worker safety patches are merged to
`heydarlouam/trustmoney-price-feed` main:
- `0bfa2094cb9ac21ab48372027331bb9bdec3af3a`: feed-status transitions and
  upstream-health gating.
- `094df6f871ba5f8cb3149b3dbb171cdc0cb75e1a`: only accept SignalR ticks when
  BiQuote REST authoritatively reports that symbol `open`; invalidate all
  market states on upstream loss and refresh immediately after subscription.

The deployed Worker + Engine mixed-market smoke passed on the current
Worker main (run `47675679527`): 120 BTCUSD and 48 ETHUSD live ticks over 60
seconds, five closed markets, zero Worker/Engine/BiQuote state mismatches, and
58.6 seconds of continuous readiness. The controlled local Worker + Engine
disconnect/reconnect integration also passed (run `47675679509`): all seven
Engine market states became unknown on upstream disconnect, no market-state
events were emitted while unhealthy, reconnect restored all seven states, and
new live ticks arrived only for open symbols. This uses a local test token and
does not interrupt the production Worker.

Engine-side feed-status consumption, mixed-market readiness, durable valuation
marks, atomic liquidation gates, and first-live-price execution behavior are
implemented in the current review chain. The later Tick Queue Backpressure
Engine implementation is integrated into `production-readiness`; PR #29 is the historical implementation PR. See
[`TICK_QUEUE_BACKPRESSURE.md`](TICK_QUEUE_BACKPRESSURE.md) for its journal,
per-symbol processing, recovery, and Worker integration boundary. PR #29 CI
run `47730611352` passed 197 tests, Ruff, and Mypy (26 source files).

## 1. Price path and symbols

The trading price path is exclusively:

`BiQuote SignalR → Cloudflare Price Worker / Durable Object → Engine WebSocket`

- Upstream SignalR: `wss://biquote.io/hubs/tick`
- Downstream Worker: `wss://trustmoney-price-feed.amintrade2777.workers.dev/ws`
- Market open/closed status comes from the existing BiQuote REST
  `GET https://biquote.io/api/{symbol}`, but only while the upstream SignalR
  session is healthy. REST is not polled by Engine and is not the trading-price
  path.
- Supported symbols: XAUUSD, XAGUSD, BTCUSD, ETHUSD, UKOIL, USOIL, US30.

## 2. Worker → Engine message contract

### Connected handshake

The first downstream frame is a `connected` snapshot containing:

- `type: "connected"`
- `service: "trustmoney-price-hub"`
- `provider: "BiQuote"`
- `feed`: one of the feed states below
- `prices`: retained last quote per symbol; this is not automatically fresh
- `marketStates`: symbol-keyed records with `marketState`, `source`, and
  `checkedAt`

### Feed-session transitions

Whenever the upstream SignalR state changes, the Worker broadcasts:

```json
{
  "type": "feed_status",
  "feed": "disconnected",
  "timestamp": "2026-12-06T12:00:00.000Z"
}
```

Allowed `feed` values are `connecting`, `handshaking`, `subscribed`,
`live`, `disconnected`, and `error`. The Worker broadcasts transitions
only, not periodic heartbeat status messages.

Only `subscribed` and `live` are healthy upstream states. While connecting,
handshaking, disconnected, or errored:

- the Worker does not refresh or broadcast market-state results;
- health and new handshakes report every symbol as `unknown`;
- cached prices remain historical context only.

A valid live SignalR tick moves the feed to `live`. A new connection moves
through `connecting` → `handshaking` → `subscribed` → `live`.

### Market-state event

```json
{
  "type": "market_state",
  "symbol": "XAUUSD",
  "marketState": "closed",
  "source": "BiQuote",
  "checkedAt": "2026-12-06T12:00:00.000Z"
}
```

Allowed values are `open`, `closed`, and `unknown`. A failed BiQuote status
request is isolated to that symbol and reported as `unknown`; it is never
inferred as closed.

### Live tick

Every live tick contains `type=tick`, symbol, numeric bid/ask/mid, exchange
`timestamp`, Worker `receivedAt`, `source=BiQuote`, and
`marketState=open`. Cached handshake prices and closed-market retained marks
must never be treated as fresh executable ticks.

## 3. Engine behavior

- Feed states `connecting`, `handshaking`, `disconnected`, and `error`
  invalidate all market-session assertions while preserving quote history.
- `subscribed` also invalidates the previous session; subsequent authoritative
  market-state events re-establish each symbol. `live` alone does not open any
  symbol; only that symbol's first fresh live tick does.
- A stale event from an unhealthy feed cannot restore a symbol to `closed` or
  `open`.
- Market orders require that symbol to be open with a fresh Engine-received
  quote. Manual close on closed/unknown markets is rejected with an English
  error.
- New Pending orders are rejected while the market is closed. Existing pending
  orders retain their margin reservation and their triggers are deferred until
  the first fresh live tick after reopen.
- SL/TP evaluation is deferred while the symbol is closed, unknown, or has only
  a stale quote. On reopen, the first fresh live bid/ask is the execution price;
  never execute at the crossed historical trigger level.
- Open symbols continue processing while unrelated symbols are closed, stale,
  or unknown. Readiness requires a connected/handshaken stream and at least one
  fresh open symbol, or all seven markets explicitly known closed.
- Stale/unknown symbols may use their durable last-known SQLite mark for account
  valuation, but never for execution. If an open position has no known mark,
  that account's valuation is deferred.
- Liquidation is account-wide and atomic. Every open position symbol must have
  either a fresh open-market quote or a retained quote with an explicit closed
  state. A stale/unknown open symbol blocks the entire liquidation; no partial
  liquidation or guessed price is allowed. Symbols without open positions do
  not require liquidation quotes.
- Pending-only symbols without a usable quote do not block valuation or
  processing of unrelated open positions.

## 4. Liquidation price provenance

The durable liquidation Outbox payload records per-symbol provenance in the
existing event JSON: market state, price basis (`live_market` or
`last_known_closed_market`), bid, ask, quote timestamp, Worker receive
timestamp, Engine receive timestamp, and source. No new Supabase table is
authorized for this metadata.

## 5. Deployment and acceptance order

1. Worker feed-status safety patch is merged to main and its Worker CI passed.
2. Verify the deployed Worker health endpoint, connected handshake, all seven
   symbol states, and live ticks.
3. Run a controlled upstream disconnect while an Engine WebSocket client stays
   connected. Verify `feed_status=disconnected`, all symbols become unknown,
   and no closed-market status is emitted while upstream is unhealthy.
4. Verify reconnect transitions through `connecting`, `handshaking`,
   `subscribed`, then `live`; closed states are re-established only after
   valid BiQuote status refreshes, and open states only after fresh ticks.
5. Merge/deploy Engine only after CI, PostgREST, and controlled outage tests pass.
6. Test open → closed → open, stale suppression, pending trigger deferral,
   SL/TP deferral, gap execution at first live price, mixed open/closed symbols,
   manual-close rejection, and account-wide liquidation with price provenance.

### Disconnect/reconnect evidence — two distinct test scopes

- **Controlled local Worker + Engine integration: PASSED.** Engine workflow run
  [47675679509](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47675679509)
  completed successfully. Its job log contains both
  `ENGINE_FEED_DISCONNECT_INVALIDATION_PASS` and
  `ENGINE_FEED_RECONNECT_PASS`. The workflow starts a local Worker with a
  dedicated local test token; it does not require the repository secret and
  does not interrupt the deployed Worker.
- **Deployed Worker mixed-market smoke: PASSED, outage injection SKIPPED.**
  Run [47675679527](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47675679527)
  verified the deployed Worker/Engine mixed-market stream and sustained
  readiness, but its log explicitly reports
  `ENGINE_FEED_DISCONNECT_TEST_SKIPPED` because
  `PRICE_WORKER_TEST_TOKEN` was not configured for that run.

Therefore the local disconnect/reconnect behavior is accepted, but a controlled
disconnect/reconnect against the deployed Worker is **not** accepted. The
`price-feed-live-smoke.yml` workflow passes the optional repository secret to
the smoke script; when absent, the script deliberately skips the protected
`/admin/test-disconnect` step. Do not treat the successful mixed-market live
smoke as proof of deployed outage recovery. No secret was inspected, changed,
or added during this audit.


## Closed-market account reservation and liquidation

- An open position remains open while its symbol is closed. Its used margin is
  not released; its floating PnL and account equity continue to use the durable
  last valid pre-close Bid/Ask mark. Pending orders keep their pending-margin
  reservation as well.
- Free margin remains equity minus used margin minus pending margin. Other open
  symbols continue normal quote processing independently.
- Ordinary cancel, close, and modify requests for an order whose market is
  closed are rejected at API ingress. The Intake worker repeats the market
  state check, including immediately before local commit. If a request was
  accepted while the market was open but the market closes before processing,
  it is deferred without consuming an attempt or changing the order/account.
- Account liquidation is the explicit exception to the closed-market freeze.
  When account equity reaches the liquidation threshold, all open positions
  are closed in one account-wide transaction. A closed symbol uses its last
  valid retained quote: Buy closes at Bid and Sell closes at Ask. Pending orders
  are cancelled and their pending margin is released.
- Liquidation Outbox records per-symbol market state, price basis, Bid/Ask,
  quote timestamps, and source. No stale/unknown open-market quote is accepted
  as a substitute for a closed-market retained quote.
- This is a demo-engine accounting/settlement rule. It does not assert that a
  real external venue can execute a trade while closed.


## Verification record

- Engine CI push run 47712260204 and PR run 47712254289 passed on
  1adbcb7029843cd58f4d91bc96e6606eb7f8a3c7.
- Result: 170 tests passed, Ruff passed, and Mypy passed for 26 source files.
- One Starlette/httpx TestClient deprecation warning remains; it did not fail CI.


## Phase sign-off — 2026-12-07

The closed-market margin and liquidation phase is **CLOSED — user approved**.
Final validation: 170 tests, Ruff, Mypy (26 source files), Push CI
`47712364401`, and PR CI `47712368697` passed. PR #28 remains Draft and
unmerged; no Production, Supabase, or Worker changes were made.

Tick Queue Backpressure — Engine implementation is integrated into
`production-readiness` and CI-verified. The separate Price Worker durable
ACK/Replay protocol remains open; see
[`TICK_QUEUE_BACKPRESSURE.md`](TICK_QUEUE_BACKPRESSURE.md).


## Tick queue durability and processing — Engine PR #29

Status: implemented, CI-verified, and integrated into `production-readiness`. Draft PR #29 is the historical implementation PR; this does not mean the separate Worker delivery protocol is complete or that deployment is authorized.

- Each accepted live Tick is committed to the Engine-local SQLite journal before its symbol consumer is woken. The journal stores a local monotonically increasing per-symbol sequence, the Decimal quote, the Engine receive time, and the market state observed when the Tick entered the journal.
- Seven independent sequential symbol consumers process their own journals. The in-memory wake-up events do not hold Tick payloads or full market snapshots. SQLite journal rows and ingested/processed cursors survive restart.
- A Tick received while its market was open remains an open-market event even if a later close/disconnect update arrives before the consumer reaches it. The consumer evaluates that pre-close Tick in order; the later market state does not retroactively invalidate it.
- A normal pending journal is not automatically classified as `BACKPRESSURED`. The symbol is briefly `INGESTING` while a Tick is durably appended. Same-symbol order Intake waits for earlier journaled Ticks to drain without consuming retry attempts. A real processing/storage failure can set `BACKPRESSURED`; an unprovable journal gap or failed durable ingest sets `RECOVERY_REQUIRED`; a feed disconnect sets `RECOVERY_REQUIRED` when that symbol has prior local Tick history or any active/pending order; reconnect and a latest quote do not clear it. `FEED_UNAVAILABLE` is reserved for a first-use symbol with no local Tick history and no active order.
- Account-wide liquidation is evaluated only by the coherent quote-cut coordinator. If an open symbol has unprocessed journal events or an unavailable/stale quote, the account-wide liquidation decision is deferred. Healthy symbol lanes continue processing their own SL/TP events. Closed markets retain the existing explicit last-valid-quote valuation/liquidation provenance rule.
- Shutdown leaves unprocessed journal rows intact. Startup resumes those rows in per-symbol sequence order. Failed account processing does not advance the symbol's processed cursor.
- The configured backlog warning remains observability only; it is not a hard capacity limit. Production-like sustained capacity testing is intentionally deferred until the near-Production acceptance phase, as agreed.

**Important boundary:** these sequences are Engine-local. The current Price Worker protocol does not yet supply upstream event IDs, stream epochs, source sequences, durable acknowledgements, or replay batches. Therefore this Engine phase does not claim end-to-end Worker-to-Engine continuity or exactly-once delivery. The next Worker phase must implement durable retention, contiguous ACK cursors, replay/high-watermark handoff, and explicit `RECOVERY_REQUIRED` behavior for retention gaps before Production use.

Verification on final implementation head `b1fefa117e5ad2a7ccc8e05fa30b257ddc8ebfc0`:
- PR CI run `47730611352`: **197 tests passed**, Ruff passed, Mypy passed for 26 source files.
- One non-blocking Starlette/httpx TestClient deprecation warning remains.
- No Supabase schema/data, Cloudflare Worker, Production, merge, or deployment change was made in this Engine phase.


### Feed interruption continuity gate

If an upstream disconnect/unknown state occurs for a symbol with prior Engine-local Tick history or an active/pending order, the Engine persists `RECOVERY_REQUIRED` for that symbol. A reconnect, refreshed open market state, or latest quote cannot resume processing. The symbol resumes only after the Price Worker Replay/continuity protocol proves the missing range and the explicit Engine recovery handoff is invoked. A first-use symbol with no local Tick history and no active orders remains `FEED_UNAVAILABLE` until a first durable live Tick establishes its baseline. Other symbol lanes remain independent.


### New-order gate clarification

A symbol confirmed closed rejects every new order type at API ingress, including Limit and Stop orders. A request accepted while the symbol was open but reaching Intake after the close is not rejected or consumed: it remains durably queued, consumes no retry attempt, and is processed only after the symbol is confirmed open again. Existing pending orders retain their reservation while closed.

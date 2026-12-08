# Engine Price Feed Protocol v1

Status: the Engine-side protocol-v1 client and durable source-cursor integration are on `main`. The Price Worker `main` implements the matching wire contract, and the Worker's real frames are replayed through the real client by `tests/test_price_feed_conformance.py`. Live cross-service acceptance against a deployed Durable Object remains pending.

## 1. Connection and authentication

- Engine connects to the Worker `/ws` endpoint using `Authorization: Bearer <TM_PRICE_FEED_TOKEN>`.
- The token is configuration only; it is not logged or persisted in SQLite.
- The Worker token must be at least 32 characters. Missing/short configuration fails closed; the Engine does not establish an unauthenticated protocol-v1 connection.
- The first Worker message must identify `trustmoney-price-hub`, `BiQuote`, and `protocolVersion: 1`.
- The protocol-v1 `connected` handshake must also include an explicit `feed` status (`live`, `subscribed`, `connecting`, `handshaking`, `disconnected`, or `error`). Missing/unknown status rejects the handshake; Engine requests resume only when the status is `live` or `subscribed`.
- Legacy `tick` frames are not accepted as a protocol-v1 connection. The Worker and Engine must be upgraded together.

## 2. Durable resume cursor

SQLite stores one source cursor per symbol in `market_source_cursors`:

- `sequence`: highest contiguous Worker source sequence durably appended to the Engine Tick journal.
- `stream_epoch`: epoch attached to that source event.
- `event_id`: stable Worker event identity.
- `payload_hash`: SHA-256 of the stable source payload (excluding Engine-local receive time), preventing changed-payload reuse of an already accepted identity.

On every authenticated connection, Engine sends a `resume` message containing all seven symbols. A first-use symbol sends sequence/epoch zero. The cursor is read from the same SQLite database that stores the Tick journal.

## 3. Tick append and ACK

For every `tick_event`:

1. Validate protocol version, symbol, event ID, source sequence/epoch, bid/ask/mid, source and timestamps.
2. Require the next contiguous source sequence. Reject gaps, sequence reuse with a different identity/payload, and epoch regression.
3. In one SQLite transaction, append the exact Decimal Tick to `market_tick_events`, advance the local Tick cursor, and advance `market_source_cursors`.
4. The persistence callback must explicitly return `True`; only then does the client enqueue and send the Worker ACK. A false/unknown callback result or exception fails closed.
5. Exact duplicate delivery is idempotent: no second local Tick is created, but the already durable source identity may be ACKed again.
6. If durable append fails or continuity is inconsistent, do not ACK; persist per-symbol `RECOVERY_REQUIRED` and fail closed.

The ACK boundary is durable Engine SQLite append, not completion of trading evaluation. Local Tick processing remains at-least-once as documented in `TICK_QUEUE_BACKPRESSURE.md`.

## 4. Replay and readiness

- The Engine tracks `resume_state` for all seven symbols.
- Each symbol must reach either `replay_complete` or an explicit `recovery_required` state before the protocol handshake is considered resolved.
- `resume_required` invalidates the previous resume/replay completion set and sends the current durable source cursors again.
- A `tick_event` is rejected until that symbol's `resume_state` has been received.
- `resume_state` requires `acknowledgedSequence <= highWatermark`. `replay_complete` must echo the exact `highWatermark` and `streamEpoch` recorded in that symbol's `resume_state`; a mismatch is a protocol error.
- When `recoveryRequired` is false, the Engine's durable SQLite source sequence must exactly equal `highWatermark`, and its stored source epoch must not be ahead of the Worker `streamEpoch`. Any mismatch fails closed and cannot clear local recovery.
- A symbol reported `recovery_required` is persisted in the Engine's existing local recovery marker and remains blocked. Reconnect, market-open state, or a latest quote cannot clear it; only `replay_complete` with `recoveryRequired: false` invokes the explicit local recovery handoff. If the Worker reports a remaining gap, the Engine persists terminal recovery and keeps that symbol blocked.
- Other symbols remain independently eligible after their own replay/recovery state is resolved. A symbol with an unprovable gap is not treated as healthy merely because other symbols are ready.
- Market readiness waits for the protocol handshake and the per-symbol resume/replay result, in addition to the existing market-state and fresh-quote checks.

## 5. Upstream feed status and market-state authority

The protocol supports a Worker `feed_status` message with an ISO timestamp and one of `live`, `subscribed`, `connecting`, `handshaking`, `disconnected`, or `error`.

- On `connecting`, `handshaking`, `disconnected`, or `error`, Engine marks every symbol market state `unknown`, not `closed`. Cached quotes remain provenance only and cannot be used for fresh execution or closed-market liquidation.
- The unhealthy transition immediately clears per-symbol resume/replay authorization and suppresses resume sends. `resume_state`, `replay_complete`, and `tick_event` received while the feed is unhealthy are rejected. This prevents a stale pre-disconnect resume authorization from admitting a tick during the outage.
- A malformed protocol-v1 `feed_status` (unknown state or missing/invalid timestamp) also fails closed: Engine changes feed state to `error`, invalidates resume authorization, marks every symbol unknown, and reconnects instead of retaining the last healthy state.
- On feed outage, a new handshake, or `resume_required`, Engine discards only its in-memory pending ACK queue. The durable SQLite source cursor remains authoritative; the next resume reconciles already-persisted events, and exact duplicates can be ACKed again after the new per-symbol resume state.
- On a transition back to `live` or `subscribed` after a discontinuity, Engine invalidates the previous resume/replay completion set and requests a new durable resume. It does not restore market tradability from feed status alone.
- `subscribed` confirms the upstream connection and symbol subscription; it does not prove that any individual market is open. Each symbol still requires valid market-state evidence and its own replay/live handoff.
- The Worker must broadcast feed-status transitions to already-connected Engine clients, not only include the state in the initial handshake. Otherwise an upstream BiQuote disconnect can remain invisible while the Engine WebSocket stays connected.
- The Worker must not classify stale cached prices as `closed` while the upstream feed is unhealthy. Stale-market sweeps should run only while the upstream status is `live` or `subscribed`; `live` should be established by a fresh open-market tick, not by replaying a stale cached quote.
- Engine unit coverage exists for feed-status invalidation, ignoring closed sweeps during disconnection, and requiring a new resume after reconnection. These tests are part of the suite and pass.

The Engine-side handler is implemented and the Worker side is now implemented on `main` as well: authenticated handshake with `protocolVersion: 1` and an explicit `feed` field, timestamped `feed_status` broadcast on every transition, feed-gated market-state refreshes, and matching resume/tick/replay frames. The two sides are checked against each other by `tests/test_price_feed_conformance.py` (Engine) and the `engine-contract` job in the Worker's CI.

## 6. Closed-market and interruption handling

A Worker `tick_event` is an event accepted while its market was open. If it is replayed after the Engine has observed a later close/disconnect, the Engine still appends it with arrival-time `market_state=open`; it does not rewrite a valid pre-close event as a closed-market execution quote. A confirmed closed-market state rejects every new order placement and order mutation. A request accepted while the market was open but reaching Intake after the close is deferred without consuming an attempt until reopen. Existing pending orders retain their reservation and are not triggered until the first fresh live tick.

If the symbol is already locally `RECOVERY_REQUIRED`, retained Worker events may still be durably appended and ACKed so source continuity is not lost again. The local processing lane remains blocked by its recovery marker; those rows are not executed until an explicitly verified recovery handoff is performed. This is intentionally fail-closed.

## 7. Verification and deployment boundary

- Engine unit tests cover protocol parsing, authenticated-version handshake behavior, resume cursor construction, ACK-after-callback ordering, source sequence continuity, stream epoch progression, duplicate delivery, changed-payload rejection, SQLite restart persistence, and durable replay append while a symbol is recovery-blocked.
- The full Engine suite passes locally: `243 passed` (including `tests/test_price_feed_conformance.py`, which replays frames produced by the Worker's own frame builders).
- Price Worker `main` now implements this contract: `protocolVersion: 1` in the
  handshake and every protocol frame, Bearer authentication on `/ws`, a durable
  per-symbol journal with contiguous `sequence`/`streamEpoch`/`eventId`,
  `resume`/`resume_state`/`replay_complete`, ACK-driven pruning, and a
  fail-closed `recoveryRequired` path for an unprovable gap. Verification today
  is static plus cross-language conformance (`conformance/check_engine.py`
  against the Worker's own frame builders), the Worker's unit tests, and a local
  `wrangler dev` run that confirms the auth path (401 without a token, 101 with
  it). It has not yet been exercised against a deployed Durable Object with a
  live Engine; that remains the acceptance item in
  `docs/INTEGRATION_CONTRACT_V1.md`.
- Live Cloudflare Durable Object tests are still required; Node SQLite tests are not represented as a live Durable Object acceptance.
- Engine and Worker protocol-v1 changes must be reviewed together. Do not deploy the Worker before this compatible Engine branch is integrated and the live replay/ACK/disconnect tests pass.
- No Supabase schema/data change, Worker deployment, Engine deployment, or multi-Engine routing is included in this phase.

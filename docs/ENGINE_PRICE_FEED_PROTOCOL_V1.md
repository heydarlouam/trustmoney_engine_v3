# Engine Price Feed Protocol v1

Status: Engine-side protocol-v1 client and durable source-cursor integration have been ported to `integration/engine-refactor` from Draft PR #30, based on the integrated `production-readiness` Engine baseline. Final tests and live cross-service acceptance are pending.

## 1. Connection and authentication

- Engine connects to the Worker `/ws` endpoint using `Authorization: Bearer <TM_PRICE_FEED_TOKEN>`.
- The token is configuration only; it is not logged or persisted in SQLite.
- The Worker token must be at least 32 characters. Missing/short configuration fails closed; the Engine does not establish an unauthenticated protocol-v1 connection.
- The first Worker message must identify `trustmoney-price-hub`, `BiQuote`, and `protocolVersion: 1`.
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
- A successful `replay_complete` is accepted only when the Engine's durable source sequence for that symbol exactly equals the Worker `highWatermark`; a mismatch cannot clear local recovery.
- A symbol reported `recovery_required` is persisted in the Engine's existing local recovery marker and remains blocked. Reconnect, market-open state, or a latest quote cannot clear it; only `replay_complete` with `recoveryRequired: false` invokes the explicit local recovery handoff. If the Worker reports a remaining gap, the Engine persists terminal recovery and keeps that symbol blocked.
- Other symbols remain independently eligible after their own replay/recovery state is resolved. A symbol with an unprovable gap is not treated as healthy merely because other symbols are ready.
- Market readiness waits for the protocol handshake and the per-symbol resume/replay result, in addition to the existing market-state and fresh-quote checks.

## 5. Closed-market and interruption handling

A Worker `tick_event` is an event accepted while its market was open. If it is replayed after the Engine has observed a later close/disconnect, the Engine still appends it with arrival-time `market_state=open`; it does not rewrite a valid pre-close event as a closed-market execution quote. Current closed-market state continues to gate new order mutations and execution.

If the symbol is already locally `RECOVERY_REQUIRED`, retained Worker events may still be durably appended and ACKed so source continuity is not lost again. The local processing lane remains blocked by its recovery marker; those retained rows are not executed until an explicitly verified recovery handoff is performed. This is intentionally fail-closed.

## 6. Verification and deployment boundary

- Engine unit tests cover protocol parsing, authenticated-version handshake behavior, resume cursor construction, ACK-after-callback ordering, source sequence continuity, stream epoch progression, duplicate delivery, changed-payload rejection, SQLite restart persistence, and durable replay append while a symbol is recovery-blocked.
- Tests for protocol parsing, durable cursor/ACK, replay, recovery handoff, and failure-to-ACK behavior have been added to the final test suite; they have intentionally not been run yet.
- CI evidence: pending.
- Worker protocol implementation is in Price Worker Draft PR #4. It has not been merged or deployed.
- Live Cloudflare Durable Object tests are still required; Node SQLite tests are not represented as a live Durable Object acceptance.
- Engine and Worker protocol-v1 changes must be reviewed together. Do not deploy the Worker before this compatible Engine branch is integrated and the live replay/ACK/disconnect tests pass.
- No Supabase schema/data change, Worker deployment, Engine deployment, or multi-Engine routing is included in this phase.

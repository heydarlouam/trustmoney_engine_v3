# Engine Price Feed Protocol v1

Status: Engine-side protocol-v1 parsing and durable source-cursor integration are
implemented. The matching Price Worker implementation is being changed to a
memory-only transport. Live Cloudflare acceptance remains pending until the
Worker change is deployed and verified against the Runflare Engine.

## 1. Connection and authentication

- Engine connects to Worker `/ws` using
  `Authorization: Bearer <TM_PRICE_FEED_TOKEN>`.
- The token is configuration only; it is not logged or persisted in SQLite.
- The Worker token must be at least 32 characters. Missing/short configuration
  fails closed.
- The first Worker frame identifies `trustmoney-price-hub`, `BiQuote`, and
  `protocolVersion: 1`, with an explicit feed status.
- Legacy `tick` frames are not accepted when protocol v1 is configured.

## 2. Engine durable source cursor

Engine SQLite stores one source cursor per symbol in `market_source_cursors`:

- `sequence`: highest contiguous source sequence durably appended to the
  Engine Tick journal;
- `stream_epoch`: epoch attached to that source event;
- `event_id`: stable source event identity;
- `payload_hash`: SHA-256 of the stable source payload, excluding
  Engine-local receive time.

On each authenticated connection, Engine sends a `resume` frame containing
all seven symbols. A first-use symbol sends sequence and epoch zero. This
SQLite cursor is the durable authority for delivery progress.

## 3. Tick append and ACK

For every `tick_event`:

1. Validate protocol version, symbol, event ID, source sequence/epoch,
   bid/ask/mid, source and timestamps.
2. Require the next contiguous source sequence. Reject gaps, sequence reuse
   with a different identity/payload, and epoch regression.
3. In one SQLite transaction, append the exact Decimal Tick to
   `market_tick_events`, advance the local Tick cursor, and advance
   `market_source_cursors`.
4. The persistence callback must explicitly return `True`; only then does the
   client send the Worker ACK.
5. Exact duplicate delivery is idempotent and may be ACKed after the durable
   cursor confirms the event.
6. If durable append fails or continuity is inconsistent, do not ACK and fail
   closed.

The ACK boundary is durable Engine SQLite append, not completion of trading
evaluation.

## 4. Resume and memory-only Worker semantics

The Price Worker does not persist price history, tick events, ACK cursors,
latest-price snapshots, or market-state snapshots. It is an in-memory live
transport. Engine SQLite remains the durable cursor and acceptance record.

For each symbol, after receiving the Engine's `resume` cursor, the Worker:

- starts a stream epoch greater than the Engine's reported epoch;
- sets its in-memory sequence counter to the Engine's committed sequence;
- sends `resume_state` with `acknowledgedSequence` and `highWatermark`
  equal to that committed sequence;
- sets `earliestRetainedSequence = highWatermark + 1`;
- sends `replay_complete` echoing the same watermark and epoch;
- sends only subsequent live `tick_event` frames; there is no replay window.

The Engine already requires `acknowledgedSequence <= highWatermark`, an exact
`replay_complete` watermark/epoch echo, and (when recovery is false) its
durable source sequence to equal the announced watermark. The memory-only
resume satisfies those checks by deriving the watermark directly from the
Engine cursor.

The Worker allows one authoritative Engine session and at most one
unacknowledged event per symbol. Newer ticks are coalesced to the latest quote
in memory while the Engine commits the in-flight event. The matching ACK
releases the next latest quote. This provides bounded backpressure without a
Worker-side price journal.

If the Engine disconnects or the Worker restarts, the Engine's durable cursor
is sent again. A tick not durably accepted by Engine is not part of that cursor;
the Worker rebases from the last committed sequence and sends fresh quotes.
The Engine must remain not-ready until fresh prices arrive for all seven
symbols. No Worker replay or automatic recovery-history drill exists.

## 5. Feed status and market-state authority

The protocol supports timestamped `feed_status` values
`live`, `subscribed`, `connecting`, `handshaking`, `disconnected`,
and `error`.

- On unhealthy feed status, Engine marks all symbols `unknown`, invalidates
  previous resume authorization, and does not trade from stale prices.
- When the feed becomes healthy again, Engine requests a fresh resume.
- `subscribed` does not prove a symbol is open. Each symbol still requires
  valid market-state evidence and fresh live quotes.
- BiQuote REST is authoritative for open/closed state; a REST failure is
  `unknown`, never `closed`.
- A live tick is accepted only when the feed is healthy and the symbol is
  confirmed open.

## 6. Closed-market and interruption handling

A tick accepted while the market was open remains a historical valuation event;
it must not be used as a fresh execution price after a later close or feed
interruption. A confirmed closed state rejects new order placement and
mutations. Existing pending orders retain their reservation and are not
triggered until the market reopens and a fresh live tick arrives.

A Worker restart clears its in-memory quote cache. The Engine must wait for new
quotes and must not infer readiness from the initial handshake alone.

## 7. Verification and deployment boundary

- Engine tests cover parsing, authenticated-version handshake, resume cursor
  construction, ACK-after-callback ordering, source sequence continuity,
  stream epoch progression, duplicate delivery, changed-payload rejection,
  and SQLite restart persistence.
- Worker CI checks unit tests, TypeScript, bundle build, and the real Worker
  frame builders against the Engine parser.
- Live Cloudflare Durable Object ↔ Runflare Engine acceptance is still
  required: initial connection, all seven fresh symbols, Engine restart,
  Worker restart, controlled upstream disconnect, and recovery to readiness.
- Do not claim production readiness from a healthy HTTP handler alone.
- No Supabase price storage or schema change is part of this protocol.

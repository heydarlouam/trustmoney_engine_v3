# Tick Queue Backpressure — Engine Implementation

Status: **Implemented, CI-verified, and integrated into `production-readiness`.** This is the Engine-local durability phase only. PR #29 was the historical implementation PR. The separate Worker-originated ACK/Replay protocol remains a release gate.

## 1. Purpose and scope

The previous market loop queued full quote/status snapshots in an unbounded in-memory `asyncio.Queue`. The queue's configured size was a warning threshold, not a hard capacity limit. This implementation replaces that design with a durable SQLite Tick journal and independent sequential consumers for the seven supported symbols.

In scope:

- Durable local acceptance of live Tick events before a consumer is woken.
- Per-symbol order and independent processing lanes.
- Restart recovery for events already committed to the local journal.
- Retry without advancing the processed cursor after a failed processing attempt.
- Safe handling of close/disconnect events that arrive while a valid earlier Tick is waiting.
- Account-wide liquidation and account valuation gates that do not use an incoherent mixture of symbol states.
- Same-symbol order Intake deferral while earlier journaled Ticks remain unprocessed.
- Observable backlog and per-symbol processing/recovery state.

Out of scope for this Engine phase:

- Worker-generated source sequence, event ID, stream epoch, durable event retention, ACK, or Replay protocol.
- End-to-end Worker-to-Engine no-loss delivery guarantees.
- Multi-Engine distribution, cross-host coordination, or distributed fencing.
- Production capacity claims or sustained load testing. The user explicitly deferred those tests until the near-Production acceptance phase.
- Supabase schema/data changes, Cloudflare Worker changes, and deployment.

## 2. Runtime architecture

```text
BiQuote
  │
  ▼
Cloudflare Price Worker (existing live WebSocket protocol)
  │  tick frame
  ▼
PriceFeedClient / MarketState validation
  │  accepted MarketQuote
  ▼
AccountMarketProcessor.notify_quote()
  │
  ├─ SQLite append (durable transaction; local per-symbol sequence)
  │
  ├─ update latest market valuation mark
  │
  └─ signal one symbol wake-up (no Tick payload in memory)
       │
       ├─ XAUUSD sequential consumer ─┐
       ├─ XAGUSD sequential consumer  │
       ├─ BTCUSD sequential consumer  │
       ├─ ETHUSD sequential consumer  ├─ account-locked processing
       ├─ UKOIL sequential consumer   │  (bounded account concurrency)
       ├─ USOIL sequential consumer  │
       └─ US30 sequential consumer ──┘
                         │
                         ▼
              coherent quote-cut coordinator
              (account-wide valuation/liquidation)
```

There are seven long-lived symbol tasks. Each task reads only the next contiguous event for its symbol. A delayed symbol does not hold a global Tick queue lock or stop the other six symbol tasks. Account processing remains serialized per account through the existing Runtime lock and bounded by `max_concurrency` (default 16; configured range 1–32).

SQLite and account-list reads are called through `asyncio.to_thread` on these hot paths so synchronous database operations do not directly block the WebSocket event loop. SQLite still serializes write transactions; this design does not claim parallel SQLite writers.

## 3. Durable SQLite journal

The Engine adds these local tables (no Supabase schema change):

### `market_tick_cursors`

| Column | Meaning |
|---|---|
| `symbol` | Instrument key; primary key |
| `ingested_sequence` | Highest local per-symbol sequence durably appended |
| `processed_sequence` | Highest contiguous local sequence completed |

Database constraint: `processed_sequence <= ingested_sequence`.

### `market_tick_events`

| Column | Meaning |
|---|---|
| `symbol`, `sequence` | Composite primary key; local per-symbol order |
| `quote_json` | Exact quote values serialized as decimal strings, including source timestamps, Engine receive timestamp, and arrival-time `market_state` |
| `received_at` | Worker receive timestamp used by the existing ordering contract |
| `created_at` | Engine journal append timestamp |

The pending index is `(symbol, sequence)`. The event row and cursor increment are committed in the same SQLite transaction. The current schema does not include an upstream Worker event ID, stream epoch, or source sequence.

### `market_tick_recovery`

Stores a durable per-symbol recovery-required marker, reason, and occurrence time. A journal sequence gap, invalid journal event, or failed durable ingest promotes the symbol to recovery-required. The consumer does not skip the missing event or advance its processed cursor.

### Append and process lifecycle

1. `PriceFeedClient` validates the incoming Worker frame and `MarketState` accepts the quote.
2. `notify_quote` temporarily sets the affected symbol to `INGESTING`, gates same-symbol order Intake, and appends the Tick using a background thread.
3. SQLite allocates the next local sequence and commits the event, ingested cursor, and latest valuation mark transactionally.
4. Only after the append succeeds does the Engine wake that symbol's consumer.
5. The consumer reads exactly `processed_sequence + 1`. A missing row where the cursor says an event exists is a journal gap and fails closed.
6. The consumer evaluates the event in sequence order. Account-level changes and their existing local synchronization records are committed through the existing per-account transaction path.
7. Only after account processing completes without failed/skipped account work does the Engine advance the processed cursor and delete that event in a SQLite transaction.

**Crash/retry semantics:** a journal row remains pending until the processed cursor advances. If processing fails, the same event is retried with bounded exponential delay (0.1 seconds initially, capped at 2 seconds); the cursor does not move. A process crash after some per-account commits but before the symbol cursor advances can cause the event to be replayed locally. Therefore the design is at-least-once at the local processing boundary, not exactly-once; existing account locks, order-state transitions, SQLite transactions, and Outbox idempotency must continue to make repeated evaluation safe. The account commits and the separate journal-cursor advance are not one cross-operation transaction.

The in-memory `asyncio.Event` objects are wake-up signals only. They are not the source of truth and carry no Tick payload. Stop leaves unprocessed SQLite rows in place; startup scans pending symbols, marks them locally `REPLAYING`, and resumes from each durable processed cursor.

## 4. Ordering and market-state semantics

The arrival-time market state is serialized with the Tick. If a valid Tick was accepted while the symbol was `open`, a later close or feed-disconnect update must not retroactively invalidate that earlier event while it waits in the journal. During processing, the consumer uses the event's captured `open` state for that symbol and the current market-state snapshot for other symbols.

A Tick journal event is only accepted with an Engine receive timestamp and arrival market state `open`. Closed-market retained valuation quotes are stored through the existing valuation path; they are not inserted as live Tick execution events.

This preserves the existing closed-market rules:

- A closed symbol's positions and pending orders retain their margin.
- Retained last-valid quotes may be used for valuation and the explicit closed-market liquidation exception, with provenance.
- Closed-market ordinary order mutations and pending/SL/TP execution remain deferred according to the market-state contract.
- A valid pre-close Tick already accepted into the journal is processed in order; a later close event does not erase it.

## 5. Symbol states and recovery behavior

| State | Meaning / behavior |
|---|---|
| `LIVE` | Symbol lane may process its next durable event; normal backlog alone does not change this state. |
| `INGESTING` | Brief same-symbol Intake gate while the incoming Tick is committed to SQLite. |
| `BACKPRESSURED` | Transient journal read or account-processing/storage failure. The same event is retained and retried; no sequence is skipped. |
| `REPLAYING` | Local pending journal events are being resumed after process startup or recovery handoff. This name does not mean Worker Replay is implemented. |
| `FEED_UNAVAILABLE` | Upstream feed/market state is unknown and this symbol has no prior local Tick history or active order. A confirmed closed state or first durable live Tick may establish a baseline. If prior Tick history or an active order exists, disconnect/unknown promotes the symbol to `RECOVERY_REQUIRED`. |
| `RECOVERY_REQUIRED` | Continuity cannot be proven locally (e.g. append failure, invalid event, sequence gap). Processing and order operations for that symbol fail closed. |

A normal pending journal is not automatically backpressure. The configured backlog warning threshold (default 10,000 pending Ticks) is observability only; it is not a hard queue limit and does not stop a symbol at an arbitrary low depth. No safe throughput number is claimed.

A symbol in `RECOVERY_REQUIRED` is not cleared by a socket reconnect or by receiving only the latest quote. The code exposes `complete_symbol_recovery_after_replay` as a recovery handoff that must only be called after continuity has actually been verified. The current Worker does not yet provide the durable replay protocol required to use that handoff end-to-end.

## 6. Account coherence and liquidation

Per-symbol workers process their symbol's events independently so a lagging BTCUSD lane does not stop healthy XAUUSD or other symbol lanes from evaluating their own events.

Account-wide valuation/liquidation is separate. The coherent coordinator reads the durable quote marks and the set of symbols with pending journal events. For each account, if an open position depends on a symbol whose Tick is backlogged, recovery-required, unavailable, or stale, the account-wide decision is deferred rather than made from a mixed/incomplete quote cut. The existing closed-market retained-quote exception remains valid with its market-state provenance.

This does not turn liquidation into seven independent symbol operations. Liquidation remains account-wide and atomic under the existing account processor contract.

## 7. Order Intake behavior

Before accepting a new order or ordinary mutation for a symbol, API ingress checks the market state and Intake checks the symbol's processing state, pending journal count, and market state again. If earlier Ticks have not drained, the request is deferred using the existing market-not-tradable deferred path; it does not consume a retry attempt. A symbol in `RECOVERY_REQUIRED` is rejected/fails closed with the explicit recovery-required response. Healthy unrelated symbols remain eligible.

A confirmed closed/unknown market rejects new order submissions at ingress for all order types. If the order was accepted while open but the market closes before Intake commits it, the durable request is deferred without consuming an attempt until reopen. Existing pending orders keep their margin reservation. The gate is per symbol, not a global Engine stop.

## 8. Observability

The processor exposes aggregate metrics and per-symbol metrics from the SQLite journal, including:

- pending Tick count;
- oldest pending event age;
- detected journal gap indicator;
- symbol state;
- processed Tick count;
- failed processing attempts;
- last and maximum processing duration;
- aggregate committed/skipped accounts and committed transitions;
- counts of backpressured and recovery-required symbols.

These are local process/journal metrics. They are not upstream ACK positions and do not prove Worker continuity. The configured backlog threshold only emits a warning.

## 9. Failure handling and operator guidance

- **Transient processing or SQLite read failure:** keep the same event pending, set/retain `BACKPRESSURED`, inspect the logged error and SQLite health, and allow retry. Do not skip the sequence.
- **Journal gap or invalid event:** `RECOVERY_REQUIRED`; do not clear the marker by restarting, reconnecting, or accepting a latest-price snapshot. Restore/verify continuity through the future Worker Replay contract before invoking the recovery handoff.
- **Upstream disconnect / unknown market state:** if the symbol has any local Tick history or active order, persist `RECOVERY_REQUIRED`; reconnect, open-state refresh, or latest quote does not clear it. Only verified upstream continuity/replay may invoke the recovery handoff. `FEED_UNAVAILABLE` is reserved for a symbol with no prior local Tick history and no active orders; its first durable Tick may establish a baseline.
- **Shutdown/restart:** pending events are recovered from SQLite cursors; no in-memory queue restoration is required.
- **Backlog warning only:** investigate throughput and resource metrics; do not infer data loss solely from queue depth.

Do not manually edit journal rows/cursors in a live database. Any repair must preserve contiguous sequence history and account/order/outbox consistency.

## 10. Verification and CI evidence

Final implementation head: `b1fefa117e5ad2a7ccc8e05fa30b257ddc8ebfc0`.

- PR CI: [47730611352](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47730611352) — success.
- pytest: **197 passed**, one non-blocking Starlette/httpx TestClient deprecation warning.
- Ruff: passed.
- Mypy: passed, no issues in 26 source files.
- Earlier code head `58afda52debe303751da12ae7dfe87a669b2f22a) also passed PR and push CI: [47730369679](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47730369679) and [47730363257](https://github.com/heydarlouam/trustmoney_engine_v3/actions/runs/47730363257).

Relevant automated coverage includes per-symbol ordering and cursor contiguity, Decimal persistence, SQLite reopen recovery, gap detection, independent symbol cursors, durable backlog without automatic backpressure, transient processing retry, pre-close event preservation, first-use feed-unavailable gating, disconnect-to-recovery with active orders/history, explicit replay-only recovery, durable-ingest failure isolation, account coherence/liquidation deferral, and same-symbol Intake deferral.

The CI workflow was also adjusted to run on Pull Requests and pushes to `main` (plus manual dispatch), avoiding a duplicate full CI run for each push to a branch that already has an open PR. The workflow change passed PR CI.

## 11. Remaining release gates

This Engine phase is not end-to-end reliable Tick delivery and is not Production approval. Before Production:

1. Extend the Price Worker protocol with per-symbol source sequence, event ID, stream epoch, and schema version.
2. Persist each Worker event before broadcasting; retain unacknowledged events and per-symbol ACK cursors.
3. Implement Engine contiguous `INGEST_ACK` only after local durable append.
4. Implement Worker Replay batches with a high-watermark/live handoff that cannot create a gap between replay and new live events.
5. Treat retention gaps / unavailable replay as `RECOVERY_REQUIRED`; never resume from latest price alone.
6. Run cross-component disconnect, reconnect, Worker restart, Engine restart, replay, retention-full, and gap acceptance tests.
7. Near Production, run the explicitly deferred sustained capacity and mixed-load tests, measure safe capacity and headroom, and verify SQLite backup/restore and operational recovery.

No Worker, Supabase, Production, or multi-Engine work is included in this PR.

# TrustMoney Integration Contract v1

Status: **normative for the three services.** This document is the one place
that defines how `trustmoney-price-feed`, `trustmoney_engine_v3` and
`trustmoney-order-worker` fit together, which service owns which decision, and
how the combination is accepted.

It does not replace the detailed documents it points at. It exists so a change in
any repository can be checked against the same list before it is merged.

Related documents:

- [`ENGINE_PRICE_FEED_PROTOCOL_V1.md`](ENGINE_PRICE_FEED_PROTOCOL_V1.md) — the
  exact price-stream frames.
- [`MARKET_STATE_CONTRACT.md`](MARKET_STATE_CONTRACT.md) — market open/close
  behaviour and closed-market accounting.
- [`TICK_QUEUE_BACKPRESSURE.md`](TICK_QUEUE_BACKPRESSURE.md) — Engine-local
  durable tick journal.
- [`ORDER_IDEMPOTENCY.md`](ORDER_IDEMPOTENCY.md) — request identity rules.
- [`SUPABASE_CONTRACT.md`](SUPABASE_CONTRACT.md) — Supabase ownership.

## 1. Services and ownership

| Service | Runtime | Owns | Must never |
|---|---|---|---|
| `trustmoney-price-feed` | Cloudflare Worker + Durable Object (SQLite) | upstream BiQuote session, authoritative market state, durable per-symbol tick journal, delivery/ACK/replay | decide orders, hold user data, touch Supabase |
| `trustmoney_engine_v3` | Python (FastAPI + SQLite) | all trading math, order lifecycle, margin, PnL, SL/TP, liquidation, account snapshots | serve prices to clients, be the order ingress for clients, mutate financial balances |
| `trustmoney-order-worker` | Cloudflare Worker (JWT + Durable Object rate limiter) | authenticate the caller, validate an order intent, forward it to the Engine, relay the answer | hold trading state, compute financials, accept deposits/withdrawals, hold `SUPABASE_SERVICE_ROLE_KEY` |
| Supabase | Postgres + Auth + RPC | identity, accounts, instruments, financial RPCs, durable financial history, order/liquidation sync procedures | receive prices, act as the order ingress queue |

Data flow (single direction per concern):

```text
BiQuote ──► Price Worker ──tick_event/replay──► Engine ──► SQLite (durable state)
                                                │
Flutter ──JWT──► Order Worker ──X-Worker-Token──► Engine API
                                                │
                                                └──order / pending-fill / liquidation sync RPC──► Supabase
Flutter ──authenticated RPC──► Supabase (deposits, withdrawals, admin, balances)
```

## 2. Price stream contract (v1)

Binding, and verified by the cross-language conformance check (§6):

- `GET /ws` on the Price Worker requires `Authorization: Bearer <token>`;
  token ≥ 32 characters; missing/short configuration is HTTP 503, a wrong token
  is HTTP 401. The Engine fails closed when `TM_PRICE_FEED_TOKEN` is shorter
  than 32 characters.
- First frame: `connected` with `service: "trustmoney-price-hub"`,
  `provider: "BiQuote"`, `protocolVersion: 1`, an explicit `feed`, retained
  `prices` and `marketStates`.
- Delivery frames: `tick_event` (`eventId`, contiguous per-symbol `sequence`
  starting at 1, `streamEpoch` ≥ 1, numeric bid/ask/mid, ISO-8601 timestamps
  with timezone, `source: "BiQuote"`, `marketState: "open"`), `market_state`,
  `feed_status`, `resume_state`, `replay_complete`, `recovery_required`,
  `resume_required`, `ack_confirmed`, `protocol_error`.
- Engine → Worker frames: `resume` (all seven symbols with
  `{sequence, streamEpoch}`), `ack` (`symbol`, `sequence`, `streamEpoch`,
  `eventId`).
- The Worker ACKs nothing; the Engine ACKs after its own durable SQLite append.
  Only then may the Worker prune.
- No `tick_event`, `resume_state` or `replay_complete` is emitted while the
  upstream feed is `connecting`, `handshaking`, `disconnected` or `error`.
- A lost upstream session with prior tick history marks the symbol
  `recoveryRequired: true`; the sequence stops advancing. Recovery is an
  explicit operational action, never automatic.
- The Engine rejects: `acknowledgedSequence > highWatermark`, a
  `replay_complete` that does not echo the announced
  `highWatermark`/`streamEpoch`, a cursor mismatch after a
  `recoveryRequired: false` replay, a sequence gap, sequence reuse with a
  different identity, and an epoch regression. `/health` reports
  `protocolVersion`, `streamEpoch`, `recovery` and a per-symbol `journal`
  snapshot.

## 3. Order path contract

`POST /v1/order-intents` (Order Worker) → `POST /internal/v1/order-intents`
(Engine). The shared body is the Engine's `OrderIntent` model:

| Field | Rule |
|---|---|
| `request_id` | UUID; one per intentional user action; a retry reuses it with an identical payload |
| `user_id` | UUID derived by the Order Worker from the verified JWT `sub` only |
| `account_id` | UUID; ownership is verified by the Engine |
| `operation` | `place_order` \| `modify_order` \| `cancel_order` \| `close_order` |
| `order_id` | required for the three mutation operations |
| `symbol`, `side`, `order_type`, `size` | required for `place_order`; sizes and prices are decimal **strings**, never JS numbers |
| `pending_price`, `stop_loss`, `take_profit` | optional for `place_order`, modifiable for `modify_order` |

Semantics both sides must keep:

- Authentication: caller JWT verified by the Order Worker against the Supabase
  JWKS; the Engine authenticates the Order Worker with `X-Worker-Token`
  (`hmac.compare_digest`).
- `202` means *durably accepted for processing*, not filled.
- A same `request_id` with a different user/operation/payload is a conflict, not
  a retry.
- Engine timeout or transport failure at the Order Worker → `502` with
  `outcome=unknown`; no automatic retry, the client replays the same
  `request_id`.
- Rate limiting (20 requests / 10 s / user) and CORS live only in the Order
  Worker.
- Deposits, withdrawals, admin approvals and balance adjustments never pass
  through the Order Worker.

## 4. Supabase boundary

- Prices are never written to Supabase.
- The Engine does not poll or lease `financial_events`; that table is the
  audit/result ledger of synchronous Supabase RPCs.
- Only the Engine (service role) and CI schema-sync touch trading tables; the
  Order Worker has no service-role key.
- No new table, column or RPC without a demonstrated need and explicit approval;
  schema changes ship as migrations in `supabase/migrations`, and the applied
  state is recorded in [`SUPABASE_APPLIED_STATE.md`](SUPABASE_APPLIED_STATE.md).

## 5. Shared conventions

- **Correlation:** every Order Worker request carries a correlation id; the
  Engine logs it. Structured logs never contain tokens or PII.
- **Errors:** a machine-readable code plus a human message; the Worker relays the
  Engine's status and body verbatim instead of reinterpreting them.
- **Money:** decimal strings on the wire, `Decimal` in Python. Never floats.
- **Time:** ISO-8601 with an explicit timezone, UTC on the wire.
- **Contract versioning:** the price stream carries `protocolVersion`; the order
  path is versioned by its path prefix (`/v1`, `/internal/v1`). Incompatible
  changes bump the version; there is no silent reinterpretation.
- **CI parity:** Engine runs `pytest`, `ruff`, `mypy`; both Workers run
  `npm ci`, `npm test`, `npm run typecheck` and a `wrangler deploy --dry-run`;
  every repository runs a dependency audit.

## 6. Conformance check (run after any frame change)

```bash
# trustmoney-price-feed
node --experimental-strip-types conformance/emit_frames.ts frames.json

# trustmoney_engine_v3
python conformance/check_engine.py ../trustmoney-price-feed/frames.json
# → CONFORMANCE_OK
```

This runs the Worker's real frame builders through the Engine's real
`PriceFeedClient`. It catches the class of bug that unit tests in either
repository alone cannot: a field one side renames.

## 7. Acceptance plan

### 7.1 Unit / static

- Engine: `pytest`, `ruff check .`, `mypy src`.
- Price Worker: `npm test` (protocol frames and resume planning), `npm run
  typecheck`, `wrangler deploy --dry-run`.
- Order Worker: `npm test` (JWT, allowlist, decimal, rate limit, timeout), `npm
  run typecheck`, `wrangler deploy --dry-run`.

### 7.2 Contract

- The conformance check in §6.
- Engine `pytest tests/test_price_feed.py` covers the rejection rules listed in
  §2.

### 7.3 Integration (staging, one host per Engine)

1. Worker `/health` shows `protocolVersion: 1`, seven symbols, `feed` healthy and
   `journal[s].recoveryReason = null`.
2. Engine `/ready` reaches `ready: true` with `protocol_ready: true`.
3. `highWatermark == acknowledgedSequence` on open symbols within seconds.
4. Engine restart: resume from SQLite cursors, replay of the retained window, no
   gap error and no duplicate order effect.
5. Worker redeploy: epoch increments, sequences continue, no recovery, Engine
   re-resumes.
6. Controlled upstream disconnect: `feed_status` invalidates all seven symbols,
   no protocol frame is emitted while unhealthy, reconnect re-establishes states,
   `recovery_required` blocks the symbols until the recovery drill.
7. Order path: `curl` the Order Worker for each operation, including insufficient
   margin, closed symbol, duplicate `request_id`, wrong payload under the same
   id, and an Engine timeout (`502`, `outcome=unknown`).

### 7.4 End-to-end

1. live prices on the client;
2. market order fills immediately and the balance updates;
3. pending order + SL/TP triggers on a later tick;
4. market closes → triggers deferred, new orders rejected, margin retained;
5. market reopens → first fresh tick is the first tradable price;
6. forced non-positive equity → one atomic liquidation Outbox record with
   per-symbol price provenance;
7. the same `request_id` replayed after a market close returns the original
   receipt and creates nothing new.

### 7.5 Exit criteria for "the system works"

- Every release gate in `PRODUCTION_MASTER_CHECKLIST.md` is closed with evidence.
- §6 passes on the exact commits that are deployed.
- §7.3 and §7.4 pass on staging with the real Supabase project.
- No symbol is left in `recoveryRequired` without a recorded operational
  decision.

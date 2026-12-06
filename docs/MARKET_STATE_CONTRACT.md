# Market State Contract — BiQuote Worker ↔ Engine

Status: Worker protocol and Engine consumer are merged to their respective main branches.  
Worker main: \`094df6f871ba5f8cb3149b3dbb171cdc0cb75e1a\`  
Engine main: \`d321dfff979abcb08a21c7074b48d43526abc82c\`

## Verified implementation and evidence

The Worker:
- polls BiQuote REST \`GET https://biquote.io/api/{symbol}\` for authoritative per-symbol open/closed state while upstream SignalR is healthy;
- sends a seven-symbol \`marketStates\` map in the connected handshake;
- broadcasts \`feed_status\` and \`market_state\` transitions;
- invalidates market states to unknown when upstream SignalR is unhealthy;
- accepts SignalR ticks only for symbols BiQuote REST currently reports open;
- never turns a retained closed-market quote into a fresh execution tick.

The Engine:
- consumes feed-status and per-symbol market-state messages;
- invalidates prior session assertions on disconnect/reconnect/handshake transitions;
- stores per-symbol last-known valuation quotes in SQLite;
- permits fresh open symbols to continue while unrelated symbols are closed/stale/unknown;
- defers pending triggers and SL/TP while a symbol is closed/unknown;
- executes on the first fresh live bid/ask after reopen;
- rejects market placement and manual close on closed/unknown markets;
- blocks account-wide liquidation if any open-position symbol lacks an allowed valuation quote; liquidation is atomic.

Evidence:
- Worker + Engine live mixed-market smoke: run \`47675679527\`; 120 BTCUSD and 48 ETHUSD ticks over 60 seconds, five other symbols closed, no Worker/Engine/BiQuote state mismatch, readiness remained healthy for 58.6 seconds.
- Controlled local Worker + Engine disconnect/reconnect: run \`47675679509\`; all seven symbols became unknown during disconnect, no market-state events were emitted while unhealthy, reconnect restored states, and new ticks arrived only for open symbols. The test used a local Worker/test token and did not interrupt the production feed.
- Engine CI for PR #21 head: run \`47675679534\`; 149 tests, Ruff and Mypy passed. PR #21 is merged as main commit \`d321dfff\`.
- Supabase PostgREST integration on main: run \`47676310905\`, success.

The GitHub Actions controlled-disconnect workflow still requires its configured \`PRICE_WORKER_TEST_TOKEN\` secret for unattended repeatability. That secret gate does not invalidate the completed local controlled test above.

## 1. Price path and symbols

\`BiQuote SignalR → Cloudflare Price Worker / Durable Object → Engine WebSocket\`

- Upstream SignalR: \`wss://biquote.io/hubs/tick\`
- Downstream Worker: \`wss://trustmoney-price-feed.amintrade2777.workers.dev/ws\`
- Market state: BiQuote REST endpoint, only while upstream SignalR is healthy.
- Symbols: XAUUSD, XAGUSD, BTCUSD, ETHUSD, UKOIL, USOIL, US30.
- Supabase is not in the price path and stores no market prices.

## 2. Worker → Engine message contract

### Connected handshake

The first downstream frame contains:
- \`type: "connected"\`
- \`service: "trustmoney-price-hub"\`
- \`provider: "BiQuote"\`
- \`feed\`: current feed state
- \`prices\`: retained last quote per symbol (not automatically fresh)
- \`marketStates\`: symbol-keyed \`{ marketState, source, checkedAt }\`

### Feed-session transitions

Allowed feed values: \`connecting\`, \`handshaking\`, \`subscribed\`, \`live\`, \`disconnected\`, \`error\`.

Only \`subscribed\` and \`live\` are healthy upstream states. While connecting, handshaking, disconnected or errored, the Worker invalidates all market states to \`unknown\`, does not refresh or broadcast authoritative market-state results, and retains cached prices only as historical context.

### Market-state event

\`\`\`json
{
  "type": "market_state",
  "symbol": "XAUUSD",
  "marketState": "closed",
  "source": "BiQuote",
  "checkedAt": "2026-12-06T12:00:00.000Z"
}
\`\`\`

Allowed values are \`open\`, \`closed\`, and \`unknown\`. A failed BiQuote status request is isolated to that symbol and reported as unknown.

### Live tick

Every tradable live tick contains numeric bid/ask/mid, exchange \`timestamp\`, Worker \`receivedAt\`, \`source=BiQuote\`, and \`marketState=open\`. Cached handshake prices and retained closed-market marks are never fresh execution quotes.

## 3. Engine behavior

- Connecting, handshaking, disconnected and error states invalidate market-session assertions while preserving quote history.
- A new subscribed session also invalidates prior state; authoritative market-state events re-establish symbol state.
- Feed \`live\` alone does not open a symbol; only a fresh live tick for that symbol does.
- Market orders require a fresh Engine-received quote and open market state.
- Manual close is rejected for closed/unknown markets.
- Pending orders may be registered while closed; their triggers wait for the first fresh live tick after reopen.
- SL/TP is deferred while closed, unknown or stale. On reopen, execute at the first fresh tradable bid/ask, not the historical crossed target.
- Fresh open symbols continue while unrelated symbols are closed, stale or unknown.
- Stale/unknown symbols may use a durable last-known SQLite mark for account valuation only; they cannot execute.
- Account liquidation is account-wide and atomic. Every open-position symbol needs a fresh open-market quote or an explicitly closed-market retained quote. A stale/unknown open symbol blocks the entire liquidation.

## 4. Liquidation provenance

The existing liquidation Outbox payload records per-symbol market state, price basis (\`live_market\` or \`last_known_closed_market\`), bid, ask, quote timestamp, Worker receive timestamp, Engine receive timestamp and source. No Supabase table or column was added for this metadata.

## 5. Remaining acceptance

- Keep the controlled disconnect/reconnect test repeatable in GitHub Actions by configuring \`PRICE_WORKER_TEST_TOKEN\`.
- Run sustained live observation of all seven symbols when their upstream markets are open.
- Include market-state loss/recovery in the broader network-chaos and Engine restart drills.
- Keep production Engine deployment gated on the remaining Single Engine release checklist.


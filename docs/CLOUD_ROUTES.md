# Cloud routes: what each API route costs on Vercel (N009)

SPEC §17.5 says a Vercel request makes at most ~50 SQL statements, never loads frames for more than a
few symbols, never touches the price store and never loops over `bar_symbols` in Python. Heavy work is
a job that runs in the cloud worker (the GitHub Actions drain, §17.3), and the UI reads its results.

**How the numbers were measured.** `backend/tests/test_route_weight.py` seeds a fixture DB (60
universe stocks with 300 days of bars, 40 on the watchlist, 30 open and 10 closed positions, 60
signals, 30 news items, 30 backtests). It switches to vercel mode, clears every cache before each call
(a cold instance), and counts every `execute`/`executemany` plus one per connection (Turso runs
`PRAGMA foreign_keys` on connect). On remote Turso each statement is a round trip (~20 ms or more).
The test fails if any GET route goes over 50, or if a GET route is missing from its list.

**Vercel-mode rules that apply to every route (§17.2):**
- The price store is off (`price_store.enabled()` is false: validating it reads every bar).
- Every price-derived cache (frames, breadth, industries, indicator memo, `frames.memo` answers, and
  `registry.ordered` source orders) is dropped once it is `frames.VERCEL_CACHE_TTL_S` = 300 s old, and
  at once by `frames.invalidate()`.
- Custom indicators are never loaded or run. Approving one is a job (see below).

Column guide. **Light**: within budget on the request path. **Job**: the request only enqueues; the
work runs in the worker. "Statements" is the measured count on the fixture (GET routes) or a spot
check (write routes). "Snapshot" means a value a job saved in an internal settings key; internal keys
never appear in `GET /api/settings`.

## GET routes

| Route | What it reads | Statements | Light/heavy | On Vercel |
|---|---|---:|---|---|
| `/api/health` | schema version | 3 | light | as local |
| `/api/me` | the session cookie only | 0 | light | as local |
| `/api/cloud/status` | queued/running counts, dispatch settings | 6 | light | as local |
| `/api/cloud/tick` | due `job_schedules`, one enqueue per due job | 1 + ~4 per due job | light | Vercel cron only (§17.4); `Authorization: Bearer $CRON_SECRET`, exempt from the password gate |
| `/api/jobs` | registry; schedules, newest run per job, running runs, source on/off | 19 | light (was 123: three queries per job) | batched: one query each for schedules, last runs and running runs; on/off read once per source |
| `/api/jobs/status` | runner status; newest bar day (key seek per source × symbol) | 6 | light | the newest-day answer is reused for up to 5 min (`frames.memo`): the header polls this every 5–60 s |
| `/api/jobs/runs`, `/runs/{id}`, `/runs/{id}/items`, `/runs/{id}/logs` | `job_runs`, `job_items`, `job_logs` | 4–5 | light | as local. Pages poll `/runs/{id}` while a job runs |
| `/api/sources` | registry, `source_state`, 7-day `source_fetch` counts per source | 31 | light | as local |
| `/api/sources/priority` | settings | 4 | light | as local |
| `/api/sources/coverage?capability=bars` | locally: a scan of every bar | 3 | **heavy locally**, light on Vercel | symbols, first and last day come from two key seeks per (source, symbol); `rows` comes from the housekeeping job's daily count (snapshot `bars_coverage`; 0 until the first run). Reused for 5 min |
| `/api/sources/coverage?capability=index\|fundamentals\|quarters` | `GROUP BY` over the small tables | 4 | light | as local |
| `/api/symbols/search` | `symbols` (LIKE, limit 20) | 4 | light | as local |
| `/api/symbols/{sym}` | one stock's frame, instrument, watchlist, open position, next results, NSE classification | 31 | light (one frame) | as local |
| `/api/symbols/{sym}/summary` | one `symbol_summary` row (written by `summaries_build`, N039), the symbol, watchlist, open position, stage queries, unseen-alert count | 8 | light | as local; `data` is null until the first build |
| `/api/symbols/{sym}/decision` | verdict, plan from the logged `signals` idea, holding mode (one frame for the exit check), past ideas (N062) | — | light (one frame) | as local |
| `/api/home` | the `home_snapshot` setting, watchlist symbols, stage queries, unseen-alert count (N039); N042 adds up to 15 `symbol_summary` rows for the plan cards, newest announcements for them, data freshness and the "since you were away" lists (the old `/api/dashboard` parts) | ~14 | light | as local; empty snapshot until the first build |
| `/api/prices/{sym}` | one stock's frame, benchmark if rel_strength, splits | 31 | light (one frame) | as local. A custom indicator in `indicators=` is unknown on Vercel (400) |
| `/api/prices/{sym}/smc` | one stock's frame → smart-money read (N022) | few | light (one frame) | as local |
| `/api/prices/{sym}/relative?vs=nifty500\|sector&interval=` | one stock's frame, then `index_bars` (Nifty 500) or `sector_lines` (N065) rows → stock ÷ comparison, rebased to 100 (SPEC §23.6) | few | light (one frame) | as local |
| `/api/prices/{sym}/strategy-trades?preset=` | the strategy row by key (N036), then one stock's frame (plus the index for relative-strength presets) → one-stock trade walk (N026) | few | light (one frame) | as local |
| `/api/fundamentals/fields`, `/api/indicators`, `/api/rules/ops` | code only | 0 | light | as local. `/indicators` lists no custom indicators on Vercel |
| `/api/fundamentals/{sym}` | one stock's fundamentals, quarters, snapshots | 7 | light | as local |
| `/api/research-note/{sym}` | symbol, merged fundamentals, last quarters, classification, peers (one query), `sector_snapshot` setting, one stock frame, the benchmark and three stored index series (INDIA VIX, BRENT, USDINR) → rule-based note (N032) | 44 | light (one frame) | as local. Computed on request, nothing saved |
| `/api/strategies` | strategies (one table, N036), result counts, last-run setting | 6 | light | as local |
| `/api/strategies/{id}` | one strategy plus its report card, built on the spot: its entry rule, the ids of its newest weekly backtests (no blobs), the first and last equity point of just those (`json_extract`) and its logged signals grouped by rule (N055) | 6 | light | as local |
| `/api/strategies/{id}/signals` | one strategy's logged and replayed signals with outcomes, paged by cursor (N037); `GET /api/strategies` also reads the `strategy_records` setting | 6 | light | as local; uses `signals_strategy` index |
| `/api/model/summary` | `model_equity` (one row per day, about 250 a year), open `model_trades` joined to strategy and symbol names, closed trades (for win rate), the `model_portfolio` and `cost_model` settings, latest closes of the open stocks (batched key seeks) (N046) | ~7 | light | as local; empty until the first `model_portfolio` run |
| `/api/model/trades` | closed `model_trades` joined to names, paged by cursor `"<exit_date>|<id>"` (N046) | 3 | light | as local; uses `model_trades_status` |
| `/api/trades/skipped` | every `star_log` row joined to strategy names, newest 200 returned (N049) | 1 | light | the log holds one row per star, a few hundred at most |
| `/api/review` | setting `weekly_review` plus every strategy's current `enabled` (N050) | 2 | light | the review is written by the Sunday `weekly_review` job |
| `/api/paper/summary` | paper `positions`, closed `model_trades` since the first paper trade, `cost_model`, latest closes of open paper stocks (N051) | 3 + 1 seek | light | a handful of own rows |
| `/api/ladder` | own `positions` that count (paper bought from an idea, real), `cost_model`; closed `model_trades` only once 15 paper trades are closed (N059) | 2 to 4 | light | a handful of own rows |
| `/api/watchlist` | watchlist rows (plan, star, stage) + latest close + close on the day added | 10 | light (was 65: one frame per stock) | `frames.latest_closes` / `frames.closes_on`: one key-seek statement for all stocks and all bars sources, adjusted for later splits |
| `/api/positions` (open) | positions, entry checklists, next results, latest closes | 13 | light (was 89) | entry checklists read in one query (was one per position); batched closes |
| `/api/positions?status=closed` | closed positions, their checklists | 4 | light | as local |
| `/api/positions/checklist/questions` | preset file | 0 | light | as local |
| `/api/positions/suggest` | one stock's frame (ATR), settings, next results | 28 | light (one frame) | as local |
| `/api/positions/{pid}/checklists` | that position's checklists | 5 | light | as local |
| `/api/journal/stats` | closed positions + their checklists | 4 | light | checklists read in one query (was three per position) |
| `/api/alerts`, `/alerts/count`, `/alerts/kinds`, `/alerts/modes` | `alerts` | 0–4 | light | as local |
| `/api/news/categories`, `/news/announcements` | categories file, `announcements` | 0–4 | light | as local |
| `/api/news/items` | `news_items` + their symbols; with `?symbol=` also one stock's frame (`move_pct`) | 5 / 26 | light (one frame) | symbols for all items in one query; tags computed at read time; the move uses one `load_frame` per request, not per item |
| `/api/research/reports` | `research_reports` + `symbols` + `classification` (sector, optional `?sector=`) | 2 | light | one indexed read, at most 2,000 rows |
| `/api/markets/macro` | one `settings` row (`markets_macro`, written by `summaries_build`; N045) | 1 | light | four tiles, empty (`last: null`) before the first build |
| `/api/data/health` | counts of small tables; per source: symbols with bars, newest day | 14 | light (was a scan of every bar) | the bars part is one key seek per (source, symbol) instead of a scan (same answer, both modes); the whole answer is reused for 5 min on Vercel |
| `/api/data/checks`, `/data/unparsed-actions`, `/data/event-factors`, `/data/symbol-changes` | small tables | 4–5 | light | as local |
| `/api/backtests`, `/backtests/exits`, `/backtests/{id}` | `backtests` rows (equity/trades only for one) | 0–5 | light | as local |
| `/api/backtests/batches` | one query: explore rows of `backtest_batch` runs joined to `job_runs` (metrics JSON only, no equity or trades), grouped in Python (N034) | 4 | light | as local |
| `/api/backtests/batch/{run_id}` | two queries: the batch's explore rows (metrics JSON only) and their `final` children (N034) | 5 | light | as local |
| `/api/backtests/batch/{run_id}/walk-forward` | one query: the batch's `backtests` rows (trades JSON, up to 25) | 2 | light | as local; pure arithmetic over stored trades, no frames (N028) |
| `/api/ideas` | one `settings` row (`swing_radar`; plus `home_snapshot` for the regime when there are forming rows) and one join of `symbol_summary` with `symbols` (flagged stocks plus forming radar symbols), filtered in Python (N043) | 4 | light | as local; no frames are loaded |
| `/api/sectors`, `/api/sectors/{name}` | one `settings` row (`sector_snapshot`, written by the job; N030) | 1 | light | as local; the name may hold spaces and `&` (URL-encoded) |
| `/api/signals` | signals page (limit 200) + latest close per stock | 7 | light (was 84: one frame per stock) | batched closes |
| `/api/signals/ideas` | every signal grouped into ideas, latest close for the page | 6 | light (was 73) | batched closes. Same whole-log note as above |
| `/api/settings` | one statement per setting | 22 | light | as local |
| `/api/custom-indicators` | `custom_indicators` | 4 | light | as local (static check only, never run) |
| `/api/ai/status`, `/ai/tasks`, `/ai/requests`, `/ai/requests/{id}` | settings, provider check, `ai_requests` | 0–8 | light | as local. The provider is copy-prompt on Vercel (N010) |
| `/api/ai/prompt` (GET and POST) | the task's context: one stock's frame, fundamentals, quarters, news | 41 / 37 | light (one frame) | as local. The closest to the limit; N010 builds on it |

## Write routes (POST / PUT / DELETE)

| Route | What it does | Statements | Light/heavy | On Vercel |
|---|---|---:|---|---|
| `POST /api/login`, `/logout` | cookie only | 0 | light | as local (N008) |
| `POST /api/strategies/preview` | locally it was a 20-second universe scan on the request | 5 | **heavy → job** | validates the rule (400 at once), then enqueues `strategy_preview` and returns `{run_id}`. The job writes one `ok` item per matching stock (key = symbol, detail = values JSON). The Screener shows "Waiting for the cloud worker…" / "Running in the cloud worker…", polls `GET /jobs/runs/{id}`, then reads `GET /jobs/runs/{id}/items?status=ok`. One code path: the local worker runs it too |
| `POST /api/custom-indicators/{id}/approve` | locally it ran the code (trial run) on the request | ~5 | **heavy → job** (custom code never runs on Vercel) | checks that need no execution answer at once (400); then enqueues `indicator_approve` and returns the indicator plus `run_id`. The job trial-runs, approves and registers it; its message carries the 5 sample values or the reason. The review modal polls the run, then re-reads the indicator: approved, or still pending with the reason |
| `POST /api/backup` | `sqlite3` file copy of `DB_PATH` | 0 | n/a on Vercel | **409** "Backups run weekly in the cloud worker" (N011 adds the weekly job). Locally unchanged |
| `POST /api/strategies/{id}/run`, `/strategies/{id}/backtest`, `/backtests`, `/backtests/batch`, `/backtests/{id}/final`, `/jobs/{name}/run`, `/jobs/runs/{id}/retry`, `/ai/requests` | insert rows and enqueue a job | 5–17 | light (job) | already enqueue-and-poll: the drain runs `strategies_run`, `backtest`, `backtest_batch`, `ai_request`… (`dispatch.kick` after commit, §17.4) |
| `POST /api/jobs/refresh` | enqueues every refresh job (~10) | 53 | light-ish (about 5 statements per job enqueued) | source on/off read in one transaction (was one per job). The rest is `runner.enqueue` per job; see the planner notes |
| `POST /api/jobs/runs/{id}/stop`, `/jobs/pause`, `PUT /jobs/{name}/schedule` | one or two row updates | ≤ 8 | light | as local |
| `POST /api/strategies`, `PUT /strategies/{id}`, `PATCH /strategies/{id}`, `DELETE /strategies/{id}`, `POST /rules/describe` | validate rule, write one row | 0–7 | light | as local. A rule naming a custom indicator fails validation on Vercel (not loaded) |
| `POST /api/watchlist`, `DELETE /watchlist/{sym}` | one row, `frames.invalidate()` | 4–6 | light | as local |
| `POST /api/positions`, `/positions/{id}/close`, `PUT /positions/{id}` | checklist + position rows, then the position view | ~18 | light | as local (batched close) |
| `POST /api/positions/quick`, `/positions/{id}/notes`, `PATCH /watchlist/{sym}` (N044) | one frame (ATR) for `suggest`, a few single-row writes, then the position view | ~20 | light | as local |
| `POST /api/alerts/seen`, `/home/visit` | one update | 4 | light | as local |
| `PUT /api/settings` | validate, write settings | ~23 | light | as local |
| `PUT /api/sources/priority`, `PUT /sources/{name}` | settings / `source_state`, `frames.invalidate()` | ~6 | light | as local (also clears the cached source orders) |
| `PUT /api/sources/{name}/secrets` | writes `data/secrets.json` | small | light | **fails on Vercel**: the function's file system is read-only. See the planner notes |
| `POST /api/data/checks/{id}`, `/data/manual-adjustment`, `/data/symbol-change` | one or two rows, `frames.invalidate()` | small | light | as local |
| `POST /api/custom-indicators`, `/custom-indicators/{id}/reject`, `DELETE /custom-indicators/{id}`, `DELETE /backtests/{id}` | one row (static check only) | ≤ 6 | light | as local |

## Snapshots written by jobs (internal settings keys)

| Key | Written by | Read by (Vercel) | Shape |
|---|---|---|---|
| `score_prices` | `strategies_run`, after every run (`score.save_prices`) | the ranking in `signals_track` (no route reads it now) | `{"at", "prices": {symbol: {close, rs63, rs126, sma50, sma200, sma_slope, pct_from_high}}}` |
| `strategy_records` | `signals_track`, `backtests_weekly`, `signals_replay` (`signals.track.save_records`) | `GET /api/strategies` (`record`) | `{"at", "records": {strategy_id: {live, bt12, bt4y, wf}}}` (SPEC §19.2) |
| `strategy_cards` | the same `save_records` (N055) | `GET /api/strategies` (`card`; up to 3 ids missing from it are built live, more read as null until the next `save_records`) | `{"at", "cards": {strategy_id: {verdict, test, live}}}` (SPEC §22.4). `summaries_build` also builds one card per switched-on strategy and writes it into each `symbol_summary` strategy entry (`card`), which Home, Ideas and the stock page read |
| `home_snapshot` | `summaries_build` (`analytics.summaries.save`, together with the `symbol_summary` table) | `GET /api/home` | `{at, as_of, regime, plan, leaders, laggards, sectors, changed_overnight}` (SPEC §19.4, §19.5) |
| `model_portfolio` | `model_portfolio` job (`signals_track` follow-up) | `GET /api/model/summary`, `/api/model/trades` | `{started, levels: {"SYMBOL|entry_date": {stop, target}}}` (SPEC §19.7); `started` = day of the first run, earlier trades read as replayed |
| `markets_macro` | `summaries_build` (`analytics.summaries.save`) | `GET /api/markets/macro` | `{at, as_of, tiles:[{key, label, last, change_1m_pct, spark, as_of}]}` for NIFTY 50, INDIA VIX, BRENT, USDINR (SPEC §19.8) |
| `bars_coverage` | `housekeeping`, daily (`bardb.COVERAGE_SQL`) | `/api/sources/coverage?capability=bars` | `{"at", "rows": {source: bar count}}` |

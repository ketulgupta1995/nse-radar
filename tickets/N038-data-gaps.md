# N038: Fill the data gaps: NSE from the laptop, macro series
Feature · Depends on: — · Model: Opus + owner

## Goal
The redesign needs data the cloud doesn't have: NSE classification (empty), and since 2026-12-03 NSE's website has refused the cloud worker (HTTP 403), which also stopped quarterly results and announcements. The macro series (N031) shipped after the last cloud index run. Fix all three.

## Read first
SPEC §3, §17.3, §17.4, §18 (N029, N031). nse-radar: `backend/app/sources/adapters/nse_api.py`, `backend/app/sources/jobs.py` (`INDEX_NAMES`), `backend/app/sources/registry.py`, the `source_state` table, `scripts/make_seed.py`, `docs/CLOUD_SETUP.md`.

## Facts (checked 2026-12-06)
- `source_state.nse_api`: enabled=0, error "NSE website data refused (HTTP 403 for https://www.nseindia.com/api/corporate-announcements)" since 2026-12-03 15:59. NSE blocks cloud IP ranges; the GitHub runner can't fix that by retrying.
- `classification`: 0 rows. `classification.nse_api` job: "source disabled".
- `index_bars`: only NIFTY 500 (4,193 rows to 2026-12-04). N031 code (`INDEX_NAMES` with NIFTY 50, INDIA VIX, BRENT, USDINR) is on main since 2026-12-05.
- The laptop's local app (`./start.sh`, local mode) reaches NSE from a home IP.

## Work (interactive)
0. **Try to fix it on GitHub first** (time-box: one session). Test from a drain run, in this order, and keep whatever works:
   - **Proxy rotation:** `backend/app/sources/proxies.py` already finds working free proxies for sources that refuse cloud IPs, but `nse_api` doesn't use it. Route `nse_api` requests through it (cookie warm-up on the NSE home page through the same proxy, then the API call), and measure the success rate over 20 calls.
   - **Archive host:** `nsearchives.nseindia.com` still serves the bhavcopy to GitHub. Check whether the quarterly XBRL files, the corporate-announcement attachments and an equity list with industry (e.g. the Nifty 500 constituents CSV) are reachable there without the blocked `www.nseindia.com/api/*` listing calls; if yes, add archive-based paths for those capabilities.
   - **Headers/session:** a browser-like header set and a fresh cookie session per run (some 403s are bot checks, not IP blocks).
   Record each result (works / doesn't / partial, with numbers) in the notes below. Whatever still fails on GitHub falls back to the relay.
1. **Laptop relay for NSE-only data** (always built, as the fallback and for anything step 0 can't fix): a script `scripts/nse_relay.py` that runs the `nse_api` capabilities (classification, quarters, announcements, events/actions) **locally** against a home IP, then writes only the new/changed rows to Turso in batches (`executemany`, §17.11), reading as little as possible (compare by key, not by scanning). Owner runs it from the laptop (manually or a cron/Task Scheduler entry, decide in session). Document it in `docs/CLOUD_SETUP.md`. If step 0 fixed some capabilities, re-enable `nse_api` for those only (per-capability switch if needed); the rest stay off on the cloud so the drain doesn't keep hitting 403.
2. First run: classification for all 502 symbols, quarters and announcements since 2026-12-03.
3. Queue `index.yfinance` / `index.nse_archives` once on the cloud so the four macro series backfill; check that all five names are in `index_bars`.
4. Mirror the same rows into the local `data/stock.db` so development has them.
5. Data health: the Settings → Sources card shows the relay's last run.

## Tests
- Relay: fake NSE responses → only changed rows are written (a second run writes nothing); Turso never touched in tests.
- All checks pass.

## Notes for the planner
- **Step 0 results (2026-12-06, session with the owner).**
  - From the laptop (home IP), plain requests work for announcements, the event calendar, corporate actions and both results lists + XBRL. `api/quote-equity` (classification) returned 403 even from home, also with a home-page cookie and browser headers: NSE retired it in its site redesign.
  - market-lab gets classification from `api/NextApi/apiClient/GetQuoteApi?functionName=getSymbolData` (home-page cookie + Referer/Origin). `nse_api.classification` now uses that endpoint (`parse_symbol_data`); `http` keeps cookies for the process so the warm-up cookie is sent back. The fixture `nse_symbol_data.json` is built from market-lab's parser, not a captured response: check the first live call.
  - Later the same day NSE answered 403 even for its home page from the laptop (probably a short block after the tests). The relay stops on a refusal and records it; try again hours later.
  - Proxy rotation and header tricks from GitHub were **not** tried: the owner's permission settings refused that kind of workaround, and the owner chose the relay instead. No probe branch was pushed. `nse_api` stays switched off on the cloud.
- **Relay:** `app/sources/relay.py` + `scripts/nse_relay.py`. Keys due follow `nse_api`'s own job variants (universe scope, `min_age_hours`, `max_items`), judged on Turso's `source_fetch`. Each key is fetched once and written to Turso and local `data/stock.db`, only rows a target lacks or holds with different values (one read of narrow key columns per capability per target, then `executemany` per batch of 50). Run summary in the internal setting `relay_runs` (not in `/api/settings`); `/api/sources` returns it as `relay` and the Sources card shows "Laptop relay: last run …". Schedule: WSL cron, documented in CLOUD_SETUP §8. Small core edits: `db.tx(connect_fn=None)`, `dbdriver.connect_turso(url, token)`.
- **Classification seeded** from market-lab's `data/classification.json` (fetched from NSE on 2026-12-04/05): 495 rows into Turso and local, with `source_fetch` stamped at the file's fetch time so the weekly relay refreshes them normally. 6 universe stocks have no row yet; the relay fetches them first once NSE answers.
- **Macro series:** `index.nse_archives` and `index.yfinance` queued on Turso and a drain started (2026-12-06). Locally the same jobs filled NIFTY 50, INDIA VIX, BRENT and USDINR from 2010.
- The relay writes Turso with the laptop's code, which is ahead of the cloud (schema 19 vs 17). The tables it touches (`classification`, `quarters`, `announcements`, `events`, `corp_actions`, `source_fetch`, `source_state`, `settings`) are the same in both, and it never migrates Turso. Keep it that way until N048.

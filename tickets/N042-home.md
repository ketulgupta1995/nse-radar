# N042: Home: regime strip, plan and check, alert cards, leaders
Feature · Depends on: N040, N041 · Model: sonnet (review: opus)

## Goal
Replace the Dashboard with **Home** (§19.8): the market regime strip, the evening "Plan for tomorrow" / morning "Check", by-stock alert cards, and the leaders board. It answers "what do I need to know and do right now" in one screen, twice a day (Q7a, Q7e).

## Read first
SPEC §19.4, §19.5, §19.8. nse-radar: `frontend/src/pages/Dashboard.tsx` (keep the "since you were away" and first-run panels), `frontend/src/components/FirstRunPanel.tsx`, `backend/app/api/dashboard.py`, N039's `/api/home`.

## Files and requirements
1. **`Home.tsx`** at `/` (Dashboard.tsx deleted; its first-run panel and freshness line move here), all data from `GET /api/home` + `/api/alerts?unseen=1` via `useApi`.
2. **Regime strip** (top): `Tile`s for Nifty vs 200-day, trendiness, India VIX, breadth; the label in words ("Trending up", "Choppy", "Falling", plus "High fear" flag) and "Suits: breakout, trend strategies" chips linking to `/ideas?style=`. `<Explain>` on each.
3. **Plan / Check section:** after 18:00 IST until 09:00 the heading is **"Plan for tomorrow"**, otherwise **"Today's check"**. Same list both times: starred watchlist stocks and today's top discovery stocks, each a card (symbol, agree count, `PlanBar`, sector chip, regime-fit badge, star toggle). In the morning, cards whose stock changed overnight (announcement, results date reached, gap > 3% vs plan entry once the open is known) show a "changed" line. Clicking opens the side panel.
4. **Alert cards:** unseen alerts grouped by symbol, one card each (discover and watchlist events together), "Mark seen" per card and "Mark all".
5. **Leaders board:** top 10 leaders and laggards by 1-month strength with 1w/3m alongside, sector chips to filter; "More" → `/markets`.
6. Phone: sections stack in the order regime → plan/check → alerts → leaders.
7. Delete `GET /api/dashboard` if nothing else uses it (keep `/dashboard/visit` behaviour as `/home/visit`).

## Tests
- Heading switches by time (freeze time at 19:00 and 10:00 IST).
- Regime tiles and suits chips from a fixture snapshot; alerts grouped by symbol; star toggle calls the API.
- Phone order.
- All checks pass.

## Notes for the planner

### Notes from the N042 implementation (Sonnet)
- **Backend:** `GET /api/home` now also returns `plan_cards` (starred watchlist stocks first, then the snapshot's plan, max 15; one join read of `symbol_summary`), `data` (freshness) and `since` (kept from the Dashboard, via `api/dashboard.py:extras()`). `GET /api/dashboard` is gone; `POST /api/dashboard/visit` is now `POST /api/home/visit`. `shortlist` and the positions KPI strip are no longer on Home (My trades, N044, owns positions).
- **"Changed" line (morning only):** `changed_overnight` reasons, plus "new announcement" (alert-category announcement after the snapshot's `as_of` day) and "results date reached". The ">3% gap vs plan entry" needs the day's open price, which we don't store; `changed_overnight` only has the previous-close move >= 3%.
- **N044 contract assumed:** star toggle calls `PATCH /api/watchlist/{symbol} {starred}` (added `api.patch` to `client.ts`), after `POST /api/watchlist {symbol, plan}` for stocks not yet on the list. Until N044's migration the backend `starred` is read only if the column exists (PRAGMA), so plan cards show no stars, and the PATCH route does not exist yet. N044 should add `strategy_id` handling and may fill `plan` from the card.
- Alert cards read `/alerts?unseen=1` (up to 100); "Mark seen" posts the group's ids. Leaders board shows the snapshot's 15 per side, filtered to 10 by sector chip.
- Route label is now "Home" (`routes.tsx` one line); `Layout.test.tsx` expectations and `NotFound` text updated. Layout tests currently also fail from other sessions' route changes (Screener/Watchlist gone).
- Moved `SinceStrip`/`sinceCount` into `Home.tsx`; `test_dashboard.py` now tests `/api/home`.

### Notes from the N042 review (Opus)
- N044's `PATCH /api/watchlist/{symbol} {starred}` exists and matches the Home star toggle (404 if not on the list, so the card POSTs `/watchlist` first). The `starred` column now exists (migration 021), so the review dropped the `PRAGMA table_info` probe: `/api/home` reads `symbol, starred` from the watchlist once and passes it to `plan_cards` (two fewer round trips on Vercel). Test now checks a starred card.
- No leftover `/api/dashboard` or `/dashboard/visit` callers; the old Dashboard's `<Link to="/positions">` went with `Dashboard.tsx`.
- **Follow-up (N043/Ideas):** the regime "Suits" chips link to `/ideas?style=<style>`, but `Ideas.tsx` keeps `style` in local state and ignores the URL, so the chip opens Ideas unfiltered. Ideas should seed `style` from `useSearchParams()`.
- **Follow-up:** "gap > 3% vs plan entry once the open is known" still needs the day's open (not stored); today the card only shows `changed_overnight`'s previous-close move.
- Minor: "new announcement" counts announcements after the `as_of` day (`ts > as_of T23:59:59`), so one filed on the snapshot day after the close is missed; `snap.at` would be the better cut-off once its time zone format is pinned.

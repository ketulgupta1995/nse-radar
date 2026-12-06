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

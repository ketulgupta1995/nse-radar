# N033: News tags and move since the headline
Feature · Depends on: — · Model: sonnet

## Goal
Every news item is tagged **Results**, **Policy** or **News**, and on a stock page each headline shows how far the stock has moved since that day.

## Read first
SPEC §18, §13 (news matching). market-lab (reference only): `sx/news.py` (`tag`), `app.py` (`since`). nse-radar: `backend/app/api/news.py`, `backend/app/sources/parsers/rss.py`, `frontend/src/components/stock/NewsList.tsx`, `frontend/src/pages/Stock.tsx`, and the dashboard news list if there is one.

## Files and requirements
1. **`backend/app/analytics/news_tags.py`** (new, pure): `tag(title: str) -> Literal["results", "policy", "news"]`, a port of market-lab's keyword rules (results: quarterly results, Q1–Q4, profit, revenue, earnings …; policy: RBI, SEBI, government, budget, tax, ministry, regulation …). Case-insensitive, whole words.
2. **`/api/news/items`** responses gain `"tag"` per item, computed at read time (no schema change, no backfill).
3. **Move since the headline:** for a stock's news (the list the stock page shows; find which route serves it), add `"move_pct"`: the stock's last close vs the close of the last bar **before** the headline's date, from **one** `load_frame` per request (not per item). It's null when there are no bars. That route stays in `LIGHT`.
4. **Frontend:** a small tag chip on each news row (neutral tokens, not pos/neg), and on the stock page the move since the headline as `<Num kind="pct" colored>` with an `<Explain>`: "How much the stock has moved from the close before this headline to the latest close." Add a tag filter (All / Results / Policy / News) to the stock news list.

## Tests
- `tag` on a table of sample headlines; the route includes tags; move_pct on a fixture frame (headline on a non-trading day uses the previous bar); the route stays light.
- Frontend: chips render and the filter works.
- All checks pass.

## Notes for the planner

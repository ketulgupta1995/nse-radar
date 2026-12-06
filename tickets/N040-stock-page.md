# N040: Stock decision page and side panel
Feature · Depends on: N039 · Model: sonnet (review: opus)

## Goal
The stock page becomes the one place to decide (Q8): a summary strip on top, then the chart with stop/target **boxes** (Q14), then fundamentals, research note and news, with one Ask Claude button (Q21). The same strip plus a mini chart opens as a **side panel** from anywhere (Q10).

## Read first
SPEC §19.4, §19.8, §11, §18 (N022, N026, N032). nse-radar: `frontend/src/pages/Stock.tsx`, `frontend/src/components/PriceChart.tsx` (and chart helpers), `frontend/src/components/stock/*`, `frontend/src/components/ai/AskClaude.tsx`, `frontend/src/components/checklist/EntryChecklist.tsx`, `frontend/src/components/Layout.tsx`, the lightweight-charts v5 docs for **series primitives** (custom drawing).

## Files and requirements
1. **`SummaryStrip`** component (`frontend/src/components/stock/SummaryStrip.tsx`) from `GET /api/symbols/{sym}/summary` via `useApi`: price and change; "N strategies say buy" with each strategy's name, `PlanBar` (entry/stop/target, risk:reward) and live record; sector (name, 1-month strength vs Nifty, rank); brokers (count, average target, upside); results date warning; your history (watch stage, open position, past ideas count); regime fit badge. Each line links to its detail (strategy → `/strategies/{id}`, sector → `/markets?sector=`). Actions: **Add to My trades** (copies the plan of the chosen strategy; plan columns arrive in N044, until then plain add), **I bought** placeholder hidden until N044, **Ask Claude**.
2. **Stop/target boxes** on `PriceChart`: a v5 series primitive drawing, per strategy trade, a green box entry→target and red box entry→stop, from entry date to exit date (or today for an open/planned trade), with the result label at the exit. Replaces the dashed lines; the simple/detailed toggle stays (simple = latest trade only). Smart-money layers unchanged.
3. **Stock page layout:** sticky header (symbol, name, price, watch toggle), `SummaryStrip`, chart (full width), then tabs: Fundamentals · Quarterly · Shareholding · Research note · News. Ask Claude moves into one button opening a panel with Brief and Draft thesis plus past responses; remove other AI entry points from the page. Convert the page's fetches to `useApi` (§19 rule).
4. **Side panel:** a global `StockPeek` mounted in `Layout`, driven by `?peek=SYM` in the URL; helper `usePeek()` returns `open(sym)`. Shows `SummaryStrip` + a 6-month mini chart + "Open full page". Every stock link inside lists (Ideas, Home cards, My trades, Markets) uses `open(sym)`; the full page stays reachable by "Open full page" or a modified click (Ctrl/Cmd/middle).
5. Phone: the panel is a bottom sheet; the strip stacks; boxes still readable at 400 px.

## Tests
- Strip renders every section from a fixture summary and hides empty ones; links go where they should.
- Chart: boxes are created for trades (lightweight-charts mocked; assert the primitive receives the trade list); simple mode shows only the latest.
- `?peek=TRENT` opens the panel; closing removes the param; a modified click navigates instead.
- All checks pass.

## Notes for the planner

### Notes from the N040 implementation (Sonnet)
- **Boxes:** `components/chart/tradeBoxes.ts` is a v5 series primitive (`TradeBoxesPrimitive`, attached to the candle series). It draws per trade a green box (entry to target) and a red box (entry to stop) from entry date to exit date and the result % at the exit; a missing `exit_date` falls back to the last bar. The dashed lines are gone. The Buy/Sell arrows stay, but the Sell marker now reads just "Sell" (the % is drawn by the primitive). Simple = boxes for the latest trade only, detailed = all. The canvas drawing is tested with a fake render target only; check it by eye once in a real browser.
- **`PriceChart` got a `mini` prop** (side panel): 220 px high, starts at 6M, no toolbar, key or markers note.
- **Strip data:** summary `data.*` plus `GET /signals?symbol=X&limit=1` (`total`) for "past ideas". Live record is the summary's `{n, win_rate}` (fewer than 20 trades reads "early days"). "I bought" is not rendered until N044; "Add to My trades" is a plain `POST /watchlist` and is hidden once the stock is already on the list or held. The strip's price line comes from the nightly row, the sticky header from `/symbols/{sym}` (live), so they can differ until the next build.
- **Stock page:** converted to `useApi` (the strategy picker still lists `origin === "swing"` strategies and the chart still takes one strategy's trades via `/prices/{sym}/strategy-trades`; it does not default to the strategies in the summary). Tabs: Fundamentals, Quarterly, Shareholding, Research note, News (same on a phone, tab list scrolls). The AI tab, the phone header's sparkle button and the old right-hand "Ask Claude" tab are removed; Ask Claude is the strip's button and opens a SidePanel (bottom sheet on a phone) with Brief, Draft thesis and past responses. The old "Checklist challenge" label is still in `ASK_LABELS` for past responses. `WatchlistToggle` still fetches on its own.
- **Peek:** `components/stock/peek.tsx` has `usePeek()` (`{symbol, open, close}`), `StockLink` (plain click opens the panel; Ctrl/Cmd/Shift/Alt or non-left clicks keep the normal link, so they open `/stock/SYM` in the browser's way) and the global `StockPeek` (mounted in both shells in `Layout`). The panel's "Ask Claude" goes to the full page. Opening a link inside the panel (strategy, sector) navigates and drops `?peek`.
- **Stock links now using `StockLink`:** Ideas, Dashboard (cards, shortlist table, row click), Watchlist, Portfolio, Sectors, SwingRadar and `ScreenResults`; the old pages go in N047, and the new Home/Ideas/My trades/Markets pages (N042-N045) must use `StockLink` / `usePeek` too. Not converted: links in Research, DataChecks, TradesTable (backtests) and TradeCard, which are not stock lists in the §19.8 sense.
- Dashboard's phone-card test now expects `?peek=AAA` instead of a navigation. `/strategies/{id}` and `/markets?sector=` do not exist yet (N046, N045), so those strip links 404 into the catch-all until then.
- Outside the ticket's list: `api/types.ts` (summary types), `Layout.tsx`, the seven list pages above, `PriceChart.tsx` is in the list; tests `Chart`, `StockPage`, `Dashboard` updated and `StockSummary.test.tsx` added.


### Notes from the N040 review (Opus)
- **Fixed:** the header's watch star and the strip's "Add to My trades" went out of step (the star kept its own state, the strip's summary was never refreshed after a star click, so a second add could be posted). The star is now keyed on `info.in_watchlist` and its change invalidates `/symbols/` and `/watchlist`; test added in `StockPage.test.tsx`.
- **Past ideas count** uses `GET /signals?symbol=X&limit=1`: two statements (COUNT + one row, with the outcomes/symbols joins) but `signals` has no index on `symbol`, so each page open and each peek scans the whole table (Turso rows read grow with the signal log). Follow-up: add `CREATE INDEX signals_symbol ON signals(symbol, as_of)` in a later migration, or put `past_ideas` into the nightly summary row.
- **Entry checklist** still has its own "Challenge me" AI button (`checklist_challenge`) inside the dialog. Left as is (it is part of the checklist flow, which §19.6 makes optional in N044); decide there whether it goes.
- The panel's "Ask Claude" opens the full page but not its Ask panel (a `?ask=1` param would do it). Minor.
- Boxes have no `autoscaleInfo`, so a target or stop outside the visible price range is clipped rather than widening the scale. Check by eye in a browser along with the canvas drawing.
- `/strategies/{id}` and `/markets?sector=` render the catch-all until N046/N045; no crash.

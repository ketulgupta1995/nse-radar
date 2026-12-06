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

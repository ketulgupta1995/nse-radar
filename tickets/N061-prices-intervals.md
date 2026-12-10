# N061: Full history, weekly and monthly candles, 6M default

SPEC §23.4 (Timeframes and candles, Loading). Depends on: N052 (order only: §23 is built after N052, owner decision 2026-12-11).

Backend: `GET /prices/{sym}` gains `interval=d|w|m` (default `d`); W/M built from daily bars (open first, high max, low min, close last, volume sum, dated by the period's first trading day); indicators computed on the resampled frame; `start` may go back to the first bar (2010). `actions` unchanged.

Frontend (`PriceChart.tsx`, `Stock.tsx`): timeframes 1M · 3M · 6M · 1Y · 5Y · Max with 6M the default; D/W/M control (auto: D up to 1Y, W at 5Y, M at Max; owner can override); Log toggle, off by default (`PriceScaleMode.Logarithmic`); staged loading: 1 year daily first, 5Y weekly / Max monthly fetched only when picked, each cached by TanStack Query. Drop `rsi:14` from `DEFAULT_INDICATORS` (a saved selection is kept).

Tests: resampling of a fixture week and month (incl. a holiday week), Max returns the first bar, unknown interval → 400 (`test_prices_api.py`); default 6M and D, auto W/M on 5Y/Max, override kept, Log off by default, only one extra request when Max is picked (`Chart.test.tsx`, `StockPage.test.tsx`).

## Notes for the planner
- Built (2026-12-11): backend `prices.py` (`interval`, `_resample`), `test_prices_api.py` (5 tests); frontend `PriceChart.tsx` (`useChartView` hook, `autoInterval`, controlled toolbar), `Stock.tsx` (staged query), `IndicatorPicker.tsx` (rsi removed from defaults), `Chart.test.tsx`, `StockPage.test.tsx`, `ChartPhone.test.tsx` (PriceScaleMode added to its mock), `IndicatorPicker.test.tsx` (default assertion).
- No `start` clamp existed in the route: it never limited `start`, so Max only needed the 2010 start from the page. Nothing was changed there.
- Price queries use `staleTime: Infinity` so going back to a cached view never refetches (page reload still refetches).
- Timeframe (last choice) is remembered in localStorage under `nr.chartRange`, as SPEC §23.4 says. It was not remembered before this ticket.
- Weekly/monthly indicators are computed on the resampled frame; `rel_strength` still takes the daily benchmark, so it is only approximate on W/M candles. Check when N062+ uses it.
- Phones: the toolbar wraps (flex-wrap). D/W/M and Log still sit in the toolbar; moving them into the Layers sheet is N063's job.
- `tickets/README.md` status is left as `todo` (the owner asked not to touch files outside scope). Set N061 to `done` on commit.

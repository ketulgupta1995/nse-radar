# N061: Full history, weekly and monthly candles, 6M default

SPEC §23.4 (Timeframes and candles, Loading). Depends on: N052 (order only: §23 is built after N052, owner decision 2026-12-11).

Backend: `GET /prices/{sym}` gains `interval=d|w|m` (default `d`); W/M built from daily bars (open first, high max, low min, close last, volume sum, dated by the period's first trading day); indicators computed on the resampled frame; `start` may go back to the first bar (2010). `actions` unchanged.

Frontend (`PriceChart.tsx`, `Stock.tsx`): timeframes 1M · 3M · 6M · 1Y · 5Y · Max with 6M the default; D/W/M control (auto: D up to 1Y, W at 5Y, M at Max; owner can override); Log toggle, off by default (`PriceScaleMode.Logarithmic`); staged loading: 1 year daily first, 5Y weekly / Max monthly fetched only when picked, each cached by TanStack Query. Drop `rsi:14` from `DEFAULT_INDICATORS` (a saved selection is kept).

Tests: resampling of a fixture week and month (incl. a holiday week), Max returns the first bar, unknown interval → 400 (`test_prices_api.py`); default 6M and D, auto W/M on 5Y/Max, override kept, Log off by default, only one extra request when Max is picked (`Chart.test.tsx`, `StockPage.test.tsx`).

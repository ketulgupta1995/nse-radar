# N022: Smart-money layers on the daily chart
Feature · Depends on: — · Model: sonnet

## Goal
On the stock chart, a "Smart money" toggle draws market structure on the daily candles: swing highs/lows labelled HH/HL/LH/LL, break of structure (BOS) and change of character (CHoCH), open order blocks, open fair-value gaps, and liquidity sweeps of recent swing highs/lows.

## Read first
SPEC §18, §17.5, §14. market-lab (reference only): `sx/structure.py` (`swings`, `label_swings`, `structure_events`, `zones`), `sx/smc.py` (`fvgs`, `order_blocks`, `read`). Ignore their intraday parts (VWAP, opening range, previous-day levels, IST session logic). nse-radar: `backend/app/api/prices.py`, `backend/app/analytics/frames.py` (`load_frame`), `frontend/src/components/chart/PriceChart.tsx`, `frontend/src/pages/Stock.tsx`.

## Files and requirements
1. **`backend/app/analytics/smc.py`** (new, pure pandas/numpy, no DB): `read(frame: pd.DataFrame, swing: int = 3, lookback: int = 250) -> dict` on a daily OHLC frame (DatetimeIndex, columns open/high/low/close). Returns:
   ```
   {"swings": [{"t": "YYYY-MM-DD", "price": float, "kind": "high"|"low", "label": "HH"|"HL"|"LH"|"LL"|null}],
    "events": [{"t", "kind": "BOS"|"CHoCH", "dir": "up"|"down", "level": float}],
    "order_blocks": [{"t_start", "top", "bottom", "dir": "bull"|"bear"}],   # still unmitigated at the last bar
    "fvgs": [{"t_start", "top", "bottom", "dir": "bull"|"bear"}],          # still unfilled at the last bar
    "sweeps": [{"t", "level": float, "side": "high"|"low"}],
    "trend": "up"|"down"|"range"}
   ```
   A swing at bar i needs `swing` bars on each side (no look-ahead beyond that confirmation). Only the last `lookback` bars are analysed. At most 6 order blocks and 6 FVGs (the nearest to the last close).
2. **`GET /api/prices/{sym}/smc`** in a new module `backend/app/api/smc.py` (auto-discovered router): one `frames.load_frame(sym)` → `smc.read`. 404 for an unknown symbol, empty lists when there are too few bars. Add the route to `LIGHT` in `tests/test_route_weight.py`.
3. **Types** in `frontend/src/api/types.ts` (`SmcRead`).
4. **`PriceChart.tsx`**: an optional prop `smc?: SmcRead | null`. When it's given, draw: swing labels and BOS/CHoCH as series markers (combined with the existing corporate-action markers); zones (order blocks, FVGs) as pairs of short horizontal line series from `t_start` to the last bar (bull = success token at low opacity, bear = danger token); sweeps as small markers. Colours come from `lib/chartTheme.ts`.
5. **`Stock.tsx`**: a "Smart money" toggle (off by default, remembered in `localStorage` key `nr.smc`) next to the indicator picker. When it's on, fetch `/prices/{sym}/smc` once and pass it to the chart. Add an `<Explain>` that says in plain words what BOS, CHoCH, order block, fair-value gap and sweep mean (one short sentence each).

## Tests
- `backend/tests/test_smc.py`: synthetic frames with a known uptrend → HH/HL labels and an up BOS; a gap-up bar → a bull FVG that disappears once price fills it; a wick above a swing high closing back below → a high sweep; too few bars → empty lists. No network.
- Frontend: the toggle fetches and passes `smc` (chart mocked), off by default.
- All checks pass.

## Notes for the planner

# N024: Swing strategies as backtest presets
Feature · Depends on: N023 · Model: sonnet

## Goal
market-lab's 23 swing strategies become ready-made backtest presets. In Backtests, "Run all swing strategies" starts one batch that tests all 23 with your normal settings.

## Read first
SPEC §18, §12 (backtesting), §8. market-lab (reference only): `lab/swing.py` (`s_*` functions, `follow`: the stop/target/time exits, `X`: the trend filter). nse-radar: `backend/app/backtest/engine.py` (`BacktestConfig`), `backend/app/backtest/exits.py`, `backend/app/api/backtests.py` (`POST /backtests/batch`), `frontend/src/lib/backtests.ts`, `frontend/src/components/backtests/BacktestForm.tsx`, `frontend/src/pages/Backtests.tsx`.

## Files and requirements
1. **`backend/app/presets/swing_strategies.json`** (new): a list of 23 objects `{"key": "breakout20", "name": "20-day breakout", "description": "<one plain sentence>", "entry_rule": <rule>, "exits": [<exit specs>]}`. One per market-lab `s_*` function: breakout20, breakout55, 52wk, pullback20, pullback50, rsi2, 3down, bb_low, squeeze, nr7, inside, flag, ema_cross, golden, macd, supertrend, adx, engulf, hammer, pocket, gap_go, vcp, rs_leader. Every entry rule includes market-lab's uptrend filter (close above the 200-day average, and the 50-day above the 200-day) expressed with existing indicators. Exits map market-lab's stop/target logic onto existing exit types (`stop_atr`, `target_atr`, `time_stop`, `stop_trail_atr`, `rule_exit`). If a market-lab rule can't be expressed exactly, use the closest version and say what's different in `description`.
2. **`backend/app/backtest/swing_presets.py`** (new): `load() -> list[dict]`, which validates every preset with `rules.validate_rule` and the exit catalogue when it's loaded (raises at import time, so a broken preset fails CI).
3. **`GET /api/backtests/swing-presets`** (new router module `backend/app/api/swing_presets.py`) → the list. Add it to `LIGHT`.
4. **Frontend:** in the Backtests page, add a "Swing strategies" card with a "Run all 23" button. It builds a batch (`POST /backtests/batch`, `names` = preset names), and each config is the user's current form defaults (universe, capital, max positions, dates) with that preset's `entry_rule` and `exits`. Add a per-preset "Load into form" action. Types go in `types.ts`. Add the §18 disclaimer.

## Tests
- Backend: every preset validates; the route returns 23 items; each preset produces at least one signal on a synthetic trending frame (with `rules.evaluate`).
- Frontend: the button posts a batch of 23 configs with the presets' names.
- All checks pass.

## Notes for the planner
- `POST /backtests/batch` capped a batch at 20 configs, so the 23-preset batch was refused. Raised `MAX_BATCH` to 25 in `api/backtests.py` and updated the over-limit test (21 -> 26). SPEC §12.4 line ~1246 still says "1-20 configs".
- `GET /backtests/{backtest_id}` would have swallowed `/backtests/swing-presets` (backtests router loads first); made it `{backtest_id:int}`.
- Presets differ from market-lab: see each `description`. All add the 200-day / 50-over-200 uptrend filter (market-lab's also needed 20-EMA above the 50-day; 52wk, golden, supertrend, gap_go, rsi2 etc. had weaker filters). Exits are the fixed `rr2_20` (stop k ATR, target 2k ATR, 20 days) for trend setups and `mr5` for rsi2/3down/bb_low; stops are flat ATR distances, not candle lows. squeeze uses width <= 8% (no 120-day-min indicator); adx drops +DI>-DI; rs_leader is vs Nifty 500.
- The card lives inside the New backtest form (needs the form's settings), not on the list view.

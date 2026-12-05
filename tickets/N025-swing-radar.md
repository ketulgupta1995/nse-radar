# N025: Swing radar
Feature · Depends on: N024 · Model: sonnet

## Goal
After each day's data, a job checks every universe stock against the 23 swing presets and lists which ones **triggered** at today's close, plus VCP-style setups that are **forming** (tight base near highs, waiting for a breakout trigger), with a stop and target for each. It's a new page, "Swing radar".

## Read first
SPEC §18, §6 (jobs), §17.5. market-lab (reference only): `lab/swing_live.py` (`setup_state`, `scan`). nse-radar: `backend/app/jobs/defs/screens_run.py` (a job pattern, `followups`), `backend/app/analytics/score.py` (`save_prices`: the precomputed-setting pattern), `backend/app/backtest/swing_presets.py` (N024), `frontend/src/routes.tsx`.

## Files and requirements
1. **`backend/app/analytics/swing_radar.py`** (new): `scan(symbols, ctx=None) -> dict` loads each frame once and evaluates every preset's `entry_rule` on the last bar (`rules.evaluate`). Rows:
   `{"symbol", "name", "state": "triggered"|"forming", "strategies": [keys], "close", "trigger": float|null, "stop", "target", "risk_pct", "dist_pct": float|null, "rs63": float|null, "industry": str|null}`.
   - triggered: one or more presets fired; stop/target come from the first preset's stop/target exits (ATR-based off today's close).
   - forming: market-lab's `setup_state` rule (uptrend, close ≥ 92% of the 52-week high, 10-day range < 3.6 × ATR). trigger = 10-day high + 0.05, stop = 10-day low − 0.3 × ATR, target = trigger + 3 × risk.
   Returns `{"at": iso, "as_of": last bar date, "rows": [...]}`, sorted triggered first, then by `rs63` descending.
2. **Job `swing_radar`** (`backend/app/jobs/defs/swing_radar.py`): runs `scan(frames.universe())`, stores the result in setting `swing_radar` (`db.set_setting`), and returns "N triggered, M forming". Don't edit `screens_run`. Give it its own daily schedule at 21:45 on weekdays (after screens_run at 21:30), stage 7. Honour `ctx.check_stop()`.
3. **`GET /api/swing/radar`** (new module `backend/app/api/swing.py`): reads the setting (one row); `{"at": null, "rows": []}` when it's missing. Add it to `LIGHT`.
4. **Page `frontend/src/pages/SwingRadar.tsx`**, route `/swing-radar`, label "Swing radar", group Research, icon `Radar`. A `DataTable` with columns symbol (links to /stock), state chip, strategies (preset names), close, trigger, stop, target, risk %, distance %, RS. Phone `meta` (title = symbol, subtitle = state). A filter for triggered / forming / all, the "as of" date, the §18 disclaimer, and `<Explain>` on every column.

## Tests
- Backend: `scan` on fixture frames gives one triggered and one forming row with the right levels; the job stores the setting; the route reads it and is light.
- Frontend: renders rows, the filter works, the phone card layout.
- All checks pass.

## Notes for the planner

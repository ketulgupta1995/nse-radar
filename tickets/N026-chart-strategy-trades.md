# N026: Strategy trades on the stock chart
Feature · Depends on: N024 · Model: sonnet

## Goal
On the stock chart, pick a swing preset and see every past trade it would have taken on this stock: entry and exit markers, stop and target lines for each trade, and a small summary (trades, win rate, average return).

## Read first
SPEC §18, §12.2, §17.5. market-lab (reference only): `lab/swing_live.py` (`trades_for`), `lab/swing.py` (`follow`). nse-radar: `backend/app/backtest/exits.py` (`setup`/`check` contract), `backend/app/backtest/costs.py`, `backend/app/backtest/swing_presets.py`, `backend/app/analytics/rules.py`, `frontend/src/components/chart/PriceChart.tsx`, `frontend/src/pages/Stock.tsx`.

## Files and requirements
1. **`backend/app/backtest/single.py`** (new): `trades_on(frame, entry_rule, exits, bench=None, cost_model=None) -> list[dict]` is a one-stock walk: signal at the close of t, entry at the open of t+1 (`fill_price`), then the same exit `setup`/`check` contract as the engine (stops before targets intraday, close exits fill at the next open), one position at a time. Each trade is `{"entry_date", "entry", "exit_date", "exit", "reason", "stop": float|null, "target": float|null, "pnl_pct" (after costs), "days"}`. Reuse `exits.py` and `costs.py`. Don't change `engine.py`.
2. **`GET /api/prices/{sym}/strategy-trades?preset=<key>`** (new module `backend/app/api/strategy_trades.py`): one `load_frame` (plus the benchmark, if a preset's rule needs it), then `trades_on`. Returns `{"preset", "trades": [...], "summary": {"trades", "win_rate", "avg_pct", "total_pct"}}`. 404 for an unknown preset or symbol. Add it to `LIGHT` with `preset=breakout20`.
3. **`PriceChart.tsx`**: an optional prop `trades?: StrategyTrade[]`. It draws entry (arrow up) and exit (arrow down, colour by profit or loss) markers, and for each trade a stop line and a target line from entry to exit (thin, dashed). It's combined with the other markers (N022's, if present).
4. **`Stock.tsx`**: a "Strategy" select (None + the 23 presets from `/backtests/swing-presets`), remembered in `localStorage` `nr.strategy`. When one is chosen, fetch and pass `trades`, and show the summary under the chart with `<Explain>` on each figure and the §18 disclaimer.

## Tests
- `backend/tests/test_single_trades.py`: a hand-built frame where the stop is hit, the target is hit, a gap goes through the stop (fills at the open), and the time stop fires; costs reduce pnl; no overlapping positions.
- Frontend: choosing a preset fetches and shows the summary.
- All checks pass.

## Notes for the planner
- Costs: pnl_pct uses a notional Rs 1,00,000 trade so the fixed charges (DP, brokerage cap) count the way they do in the engine. A trade still open at the last bar is shown with reason "still open", at the last close, no slippage (as the engine's "end of test").
- Trades carry the stop/target at entry; a trailing stop's later moves are not drawn. The benchmark is loaded only when a preset's rule uses `rel_strength` or `index_vs_sma`.

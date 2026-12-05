# N023: Swing-strategy indicators
Feature · Depends on: — · Model: sonnet

## Goal
Add the indicators market-lab's 23 swing strategies need, as ordinary built-in indicators, so the rule builder, screens and the backtester can use them.

## Read first
SPEC §18, §8 (indicators and rules). market-lab (reference only): `lab/swing.py` (`features` and every `s_*` function). nse-radar: `backend/app/analytics/indicators.py` (the `_BUILTINS` list, `Param`, `IndicatorDef`), `backend/tests/test_indicators.py`.

## Files and requirements
1. In `backend/app/analytics/indicators.py`, add these built-ins (skip any that already exist under another name and note it below). All use bars up to and including t only. `pane` in brackets.
   | name | params | value |
   |---|---|---|
   | `supertrend_dir` | n=10, mult(float)=3 | +1 when the close is above the supertrend line, −1 below [separate] |
   | `supertrend` | n=10, mult(float)=3 | the supertrend line [price] |
   | `macd_hist` | fast=12, slow=26, signal=9 | MACD histogram [separate] |
   | `bb_pctb` | n=20, k(float)=2 | Bollinger %B: 0 = lower band, 1 = upper band [separate] |
   | `bb_width_pct` | n=20, k(float)=2 | band width as % of the middle band [separate] |
   | `nr` | n=7 | 1 when today's high−low is the narrowest of the last n days, else 0 [none] |
   | `inside_bar` | — | 1 when today's high ≤ yesterday's high and low ≥ yesterday's low [none] |
   | `down_streak` | — | number of consecutive lower closes ending today [separate] |
   | `bull_engulf` | — | 1 when a green candle's body engulfs yesterday's red body [none] |
   | `hammer` | — | 1 when the lower wick ≥ 2× the body and the upper wick ≤ the body [none] |
   | `pocket_pivot` | n=10 | 1 when it's an up day whose volume beats the largest down-day volume of the last n days [none] |
   | `gap_pct` | — | (today's open ÷ yesterday's close − 1) × 100 [separate] |
   | `tightness_atr` | n=10 | (highest high − lowest low of the last n days) ÷ ATR(14) [separate] |
   | `keltner_upper` / `keltner_lower` | n=20, k(float)=2 | EMA(n) ± k × ATR(n) [price] |
2. Every indicator gets a plain-English `explain` of 140 characters or less (AGENTS.md: the owner isn't a maths person), and float params use `Param(..., "float", ...)` with sensible ranges.
3. The frontend reads `/api/indicators`, so no UI change is needed. Check that the rule builder lists them (a test exists for the catalogue).

## Tests
`backend/tests/test_swing_indicators.py`: a hand-checked value or flag for each new indicator on small synthetic frames, plus a no-look-ahead check (changing bars after t doesn't change the value at t). All checks pass.

## Notes for the planner

# N055: Report card on ideas

SPEC §22.4. Depends on: N054.

`summaries` adds `card` to each strategy entry of `symbol_summary` and to `GET /strategies/{id}`; the live part comes from `signal_outcomes` (non-replay, since `applied_at` or the strategy's first live signal). New `components/strategies/ReportCard.tsx` on idea cards (Home plan, Ideas), the stock page summary strip and strategy detail.

Tests: ₹1 lakh growth matches the final's CAGR over its dates; "Too early" below 30 closed; "Not tested yet" without a verdict; replay signals never count as live; phone layout.

## Notes for the planner
- 2026-12-14: built before N053/N054 (owner OK), so there are no verdicts and no clean final tests yet. These notes win over §22.4 where they differ:
  - `card.verdict` is always null for now; keep the field so N054 can fill it.
  - `card.test`: fill it from the latest existing weekly backtest of the strategy (backtests_weekly, §22.0), with its real dates, and add `kind: "weekly"`. Its line must say honestly that these years were not kept apart from tuning, e.g. "Backtest 2022–2026 (not kept apart from tuning): ₹1 lakh → ₹2.4 lakh; the market → ₹1.8 lakh. Worst fall 18%." No weekly backtest → `test: null` → "Not tested yet". When N054 lands it will write `kind: "final"` with the §22.4 wording.
  - `card.live`: from `signal_outcomes`, non-replay only, since the strategy's first live signal (no `applied_at` yet). Add `up` (closed ideas that ended above their entry) so the line can read "Live since 9 Nov: 12 ideas closed, 10 went up, +3.1 points vs Nifty. Too early to judge: needs 30." With 0 closed: "Live since 9 Nov: no idea has closed yet."
- Where it shows (priority order, owner never traded and needs to trust a single idea): the Home next-step card's place_order idea and Home plan cards (one short line + the full card behind an Explain or tap), Ideas Today rows, the stock page summary strip, strategy detail. Keep Home light: the card comes from data the nightly summaries already write, no extra queries per stock on a request.

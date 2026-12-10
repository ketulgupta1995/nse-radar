# N055: Report card on ideas

SPEC §22.4. Depends on: N054.

`summaries` adds `card` to each strategy entry of `symbol_summary` and to `GET /strategies/{id}`; the live part comes from `signal_outcomes` (non-replay, since `applied_at` or the strategy's first live signal). New `components/strategies/ReportCard.tsx` on idea cards (Home plan, Ideas), the stock page summary strip and strategy detail.

Tests: ₹1 lakh growth matches the final's CAGR over its dates; "Too early" below 30 closed; "Not tested yet" without a verdict; replay signals never count as live; phone layout.

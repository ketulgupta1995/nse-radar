# N059: Trust ladder

SPEC §22.8. Depends on: N058.

New `api/ladder.py` (`GET /ladder`), reusing `GET /paper/summary` logic for the paper-vs-model comparison. `LadderStrip` on Home under the next step card; a ladder section in the weekly review; Buy on idea cards from stage 2.

Tests: each stage's move-up rules at their boundaries; dropping back to stage 2 with the reason; paper and real never mixed; Buy visibility by stage.

## Notes for the planner
- 2026-12-14: built after N058, N056, N055 (owner OK); N053/N054 are not built, so "passing strategies" means switched-on strategies for now.
- Sizing by stage must be one source of truth: `size_position(..., stage)` (N058) is called with the ladder stage everywhere — order slip (`suggest`), Paper buy / quick buy, and Home's next step `place_order` (`_sizer` in api/summaries.py). Paper buys always size like the stage the owner is practising for (stage 1 → normal sizing).
- Stage 2+: idea cards (Home plan cards, Ideas rows, the next-step card) show **Buy** next to Paper buy; Buy opens the order slip (real), not BuyDialog directly. Held stocks keep the "You hold this" badge (7ac0b5e) instead.
- Paper trades must close themselves, or stage 1 never ends: the owner will not remember to log paper sells. In the evening build, a paper position whose close is at or below its stop, at or above its target, or past its time-stop date is closed at the next trading day's open (first bar after the trigger; if that bar is not in yet, wait), exit reason stop / target / time, exactly as planned. Real positions are never closed by the app. Home's exit step for paper trades then says what was closed instead of asking the owner to close it.
- "Exactly as planned" for the ladder: a paper trade counts when it was bought from an idea (source_strategy_id set). Real trades count from stage 2 when logged via the slip/BuyDialog.
- Ladder strip copy examples: "Stage 1 of 3 · Practice: 6 of 15 paper trades closed, 3 of 6 weeks. Next: real trades with at most ₹500 at risk." and the needs list in plain sentences.
- 2026-12-14 (built): stage is computed on request from own positions (no table, no migration); `GET /home` carries `ladder`. "Within N points" is one-sided (only trailing the comparison counts; being ahead never blocks). Paper counts only with `source_strategy_id`; every real trade counts. Paper auto-close is job `paper_close` (evening_build STEPS, before `alerts_scan`): trigger on a close, fill at the next bar's open, exit reasons `stop` / `target` / `time stop`. Stage 1 keeps an "Order slip" link on idea cards (Buy, real, only from stage 2).

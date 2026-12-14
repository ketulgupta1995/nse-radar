# N056: Home: one next step, top 3 ideas

SPEC §22.5. Depends on: N055.

`GET /home` adds `next_step` (rules 1–5 in order, IST clock from `timeutil`); `CARDS_MAX = 3` plus `plan_total`; agree counts only enabled strategies. Home: `NextStepCard` first, then the plan, alerts, one market sentence. `RegimeStrip` tiles and `LeadersBoard` move to Markets; `SinceStrip` folds into the next step card as a link.

Tests: each next-step rule wins over the later ones; morning vs evening at the IST boundaries; paper positions count for rule 1; "See all N in Ideas"; Markets shows the moved sections; phone layout.

## Notes for the planner
- 2026-12-14: built after N058 and before N055 (owner OK); no report card yet, so skip anything that needs `card`.
- Owner gets no notifications; they open the app in the evening. So the next-step rules change from §22.5 (these notes win):
  1. `exit` (was stop_hit / target_near): an open position, real or paper, closed at or below its stop, or within 1 ATR of its target → "TCS closed below its stop ₹3,410. Sell at tomorrow's open (AMO tonight)." → My trades.
  2. `place_order` (replaces buy_today and pick_one; no starring step): the latest build has a flagged idea from a switched-on strategy that the owner has not bought (real or paper) → the top idea (most strategies agree, then the plan order) with its numbers from the same sizing as the order slip (`suggest()`, 20% cap): "Tonight's idea: buy RELIANCE · 3 shares at ₹2,850 · stop ₹2,760 · ₹8,550 needed, at most ₹270 at risk." Buttons: **Paper buy** and **Order slip** (reuse N058's PaperBuy and slip link). Wording follows the slip's IST rule (AMO tonight / limit order now / AMO now).
  3. `hold`: open positions, none needing action → "Nothing to do today. Your 2 trades are inside their plans."
  4. `wait`: no ideas → "No ideas tonight. Doing nothing is a fine trade." plus when the next evening build is due.
- If the evening build has not finished yet today (after 15:30 IST on a weekday), say "Tonight's ideas are not ready yet" with the time the last build finished, instead of showing yesterday's idea as tonight's.
- 2026-12-14 review: ideas are "fresh" once the build for the due day (today from 15:30 on a weekday, else the last weekday) or a recorded holiday is in; until 21:00 on a weekday evening Home says "not ready yet, usually around 18:00"; from 21:00 (holiday tonight, NSE late, failed build) it shows the last idea as "Latest idea" with the day its prices are from. Paper trades are closed in the app, never "sell at the broker"; a close older than the buy never triggers a sell; a stock sold since the build is not suggested again; ideas too dear for the capital are named instead of "No ideas".

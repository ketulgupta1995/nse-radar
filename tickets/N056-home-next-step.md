# N056: Home: one next step, top 3 ideas

SPEC §22.5. Depends on: N055.

`GET /home` adds `next_step` (rules 1–5 in order, IST clock from `timeutil`); `CARDS_MAX = 3` plus `plan_total`; agree counts only enabled strategies. Home: `NextStepCard` first, then the plan, alerts, one market sentence. `RegimeStrip` tiles and `LeadersBoard` move to Markets; `SinceStrip` folds into the next step card as a link.

Tests: each next-step rule wins over the later ones; morning vs evening at the IST boundaries; paper positions count for rule 1; "See all N in Ideas"; Markets shows the moved sections; phone layout.

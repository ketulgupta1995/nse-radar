# N058: Paper buy in one tap and the order slip

SPEC §22.7. Depends on: N057.

Idea cards get Paper buy (one tap, quantity from `suggest()`, 20% capital cap) and, from ladder stage 2, Buy. New route `/trades/slip/:symbol` (sheet on phone): limit, quantity, stop, target, "Copy for your broker", "I placed it" → BuyDialog prefilled. Until N059 lands, Buy is hidden.

Tests: quantity and the cap; ₹500 risk cap at stage 2; copy text; paper buy creates a paper position and a star-log `bought`; the slip on phone.

## Notes for the planner
- 2026-12-14: built before N055–N057 (owner OK). Owner's capital is ₹50,000 (set `capital_inr` in Settings), so the 20% cap is ₹10,000 a trade.
- Ideas are ready in the evening (N060), so the slip is worded for an after-market order (AMO) placed tonight that fills at tomorrow's open: "AMO · Limit buy RELIANCE · 3 shares at ₹2,850 · stop-loss ₹2,760 · target ₹3,030". Before 09:00 IST or after 15:30 IST say "Place as AMO tonight"; during market hours say "Place as a limit order now".
- The slip also says the money at risk in rupees (quantity × (limit − stop)) and the money needed (quantity × limit).
- No ladder yet: stage is treated as 1, so Buy stays hidden and only Paper buy shows.
- 2026-12-14 review: the slip says "Place as AMO tonight" only on a weekday after 15:30; before 09:00 and at weekends it says "Place as AMO now" ("tonight" was wrong at 08:30 or on a Saturday). Market hours are weekdays 09:00 to before 15:30; exchange holidays are not known to the browser, so the hint mentions them.

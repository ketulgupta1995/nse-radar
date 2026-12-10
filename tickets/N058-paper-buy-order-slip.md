# N058: Paper buy in one tap and the order slip

SPEC §22.7. Depends on: N057.

Idea cards get Paper buy (one tap, quantity from `suggest()`, 20% capital cap) and, from ladder stage 2, Buy. New route `/trades/slip/:symbol` (sheet on phone): limit, quantity, stop, target, "Copy for your broker", "I placed it" → BuyDialog prefilled. Until N059 lands, Buy is hidden.

Tests: quantity and the cap; ₹500 risk cap at stage 2; copy text; paper buy creates a paper position and a star-log `bought`; the slip on phone.

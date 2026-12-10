# N064: Plan and trade lines on the chart, and the Layers menu

SPEC §23.4 (plan lines, trade lines and markers, drawing rules), §23.5. Depends on: N063.

`PriceChart` takes the decision and the selected past idea. Plan lines + tinted bands (or the position's buy/stop/target); today's idea: blue ▲ + dashed "Today's idea · flagged D Mon" line (holding: "Bought D Mon"); past ideas: grey ▲ entry, grey ▼ exit, dotted join, no result colours; selection: in/out lines, shaded held days, today's line faded, scrolled into view. A new series primitive (`chart/tradeLines.ts`) draws the label band with row stacking, the vertical lines, shading and connectors; price tags pushed ≥ 20 px apart with connectors and axis numbers hidden under them; visible range includes plan and SMA lines. Layers: popover on laptop, bottom sheet on phone, rows and defaults as §23.5, count on the button; the Smart money button and the Strategy dropdown leave the toolbar; the strategy for "Strategy trades" is picked by itself (decision's leading strategy, else first switched-on), switched-off behind "Show switched-off", not remembered across stocks.

Tests: label layout puts three close lines on separate rows and never overlaps (`tradeLines.test.ts`, pure function); tag push-apart keeps order and ≥ 20 px; Layers defaults (plan, past ideas, corporate actions on), count on the button, choices remembered; strategy auto-pick and switched-off hidden; selecting a past idea fades today's line (`Chart.test.tsx`).

- From N061 review: on W/M candles, strategy-trade, signal and SMC markers whose date is not a bar date are dropped. Snap them to the bar of their week/month here.

## Notes for the planner (implementation)
- N063 did not put the `/symbols/{sym}/decision` query in `Stock.tsx`; it lives in `DecisionCard`. Both now build the path with `decisionPath(sym, strategyId)` (same TanStack key, one request; tested). Review: the card's "Also flagged by" switch is lifted to the page (per stock), so the chart's plan follows the card's choice.
- **Spec deviation (§23.4 "a price-axis number within 16 px of a tag is hidden"):** lightweight-charts 5 cannot hide single axis numbers. The pushed-apart tags are drawn on the axis by the primitive (`priceAxisViews`) with an opaque background, so they cover the numbers under them; numbers merely near a tag stay visible. `hideAxisNumbers` was removed in review (dead code).
- Autoscale adds the plan prices only; the SMA lines already count because they are line series.
- Review: selecting a past idea no longer rebuilds the chart; it updates the trade lines primitive in place (`setState`) and scrolls only if the selection is out of view (tested). Layer toggles still rebuild the chart (markers are one set per series); acceptable for now.
- Review: the tag band grows with its rows by raising the candle scale's top margin (≥ 20%, ≤ 50% of the pane); the primitive is detached on unmount.
- Holding: today's line and blue ▲ sit on the entry day (not the flag day).
- "vs Nifty 500" and "vs sector" are no-op toggles (N065). Layers count: the seven switches plus one for indicators when any are picked.
- Not checked in a browser; screenshots belong to N066.

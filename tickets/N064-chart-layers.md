# N064: Plan and trade lines on the chart, and the Layers menu

SPEC §23.4 (plan lines, trade lines and markers, drawing rules), §23.5. Depends on: N063.

`PriceChart` takes the decision and the selected past idea. Plan lines + tinted bands (or the position's buy/stop/target); today's idea: blue ▲ + dashed "Today's idea · flagged D Mon" line (holding: "Bought D Mon"); past ideas: grey ▲ entry, grey ▼ exit, dotted join, no result colours; selection: in/out lines, shaded held days, today's line faded, scrolled into view. A new series primitive (`chart/tradeLines.ts`) draws the label band with row stacking, the vertical lines, shading and connectors; price tags pushed ≥ 20 px apart with connectors and axis numbers hidden under them; visible range includes plan and SMA lines. Layers: popover on laptop, bottom sheet on phone, rows and defaults as §23.5, count on the button; the Smart money button and the Strategy dropdown leave the toolbar; the strategy for "Strategy trades" is picked by itself (decision's leading strategy, else first switched-on), switched-off behind "Show switched-off", not remembered across stocks.

Tests: label layout puts three close lines on separate rows and never overlaps (`tradeLines.test.ts`, pure function); tag push-apart keeps order and ≥ 20 px; Layers defaults (plan, past ideas, corporate actions on), count on the button, choices remembered; strategy auto-pick and switched-off hidden; selecting a past idea fades today's line (`Chart.test.tsx`).

- From N061 review: on W/M candles, strategy-trade, signal and SMC markers whose date is not a bar date are dropped. Snap them to the bar of their week/month here.

# N063: Decision card and the new page layout

SPEC §23.1, §23.3. Depends on: N062.

`components/stock/DecisionCard.tsx` reading `/decision`: verdict, plan + stop→target bar, one main button (Add to My trades / Watch / Close position), Can I trust it?, past ideas (summary, 3 rows + "Show all", rows are `aria-pressed` buttons that report the selection up), also flagged by (refetch with `?strategy=`), disclaimer; holding mode; phone collapsed/expanded. `Stock.tsx`: laptop header in two rows, chart + sticky decision card side by side, tabs full width; phone order header → card → chart → tabs; `SummaryStrip` no longer on this page (still used by `peek.tsx`, Review, SkippedIdeas); tabs load data only when opened. Selected past idea lifted to the page state for N064.

Tests (`DecisionCard.test.tsx`, `StockPage.test.tsx`): every verdict and holding state renders its title, colour class and button; no plan without a strategy; "Show all" after 3; selecting a row twice clears it; also-flagged switches the request; phone collapsed by default and order header → card → chart → tabs; laptop card is beside the chart; a tab's request fires only on open.

# N047: Six-page navigation and cleanup
Feature · Depends on: N042, N043, N044, N045, N046 · Model: sonnet (review: opus)

## Goal
Switch the menu to the six §19.8 pages, delete everything the redesign replaced, and finish the TanStack Query conversion.

## Read first
SPEC §19.8, §17.9. nse-radar: `frontend/src/routes.tsx`, `frontend/src/components/Layout.tsx`, the phone shell (N012), `frontend/src/components/CommandPalette.tsx`, `frontend/src/pages/Settings.tsx`, `Jobs.tsx`, `Sources.tsx`.

## Files and requirements
1. `routes.tsx`: nav entries Home, Ideas, My trades, Markets, Strategies, Settings (drop the `NavGroup` sidebar sections or reduce them to none); phone tabs Home · Ideas · My trades · Markets with Strategies and Settings in More; bell icon → `/alerts`.
2. Settings gets tabs: General · Alerts (N041) · Jobs · Sources · Cloud (`/settings?tab=`); `Jobs.tsx` and `Sources.tsx` become those tabs.
3. **Rewrite stored links in the database, no redirects (owner decision):** migration 023 maps every old path in `alerts.link` (and any other stored path: query `settings` values and `job_runs.message` on the restored `data/stock.db` and list what you find in the notes) to its new page: `/screener*`, `/swing-radar` → `/ideas`; `/watchlist`, `/positions*`, `/journal` → `/trades`; `/sectors/{name}` → `/markets?sector={name}`; `/sectors`, `/research` → `/markets`; `/backtests/...` → `/strategies/backtests/...`; `/track-record` → `/strategies`; logged-ideas links → `/ideas?tab=history`; `/jobs` → `/settings?tab=jobs`; `/sources` → `/settings?tab=sources`; `/stock/{s}` unchanged. Unknown paths are left alone and listed. Run it on the local DB now; it reaches Turso through the drain at deploy (N048) like every migration. After it, an old path just shows the NotFound page.
4. Delete dead code: pages, components, API routes and types with no remaining users (backend routes too, removing them from `LIGHT` and `CLOUD_ROUTES.md`). `grep` for each before deleting.
5. Convert any remaining `useEffect` + `api.get` page fetches to `useApi`.
6. Command palette lists the six pages, strategies and stocks.

## Tests
- Layout renders six nav entries; phone tabs and More sheet.
- Migration 023 on a fixture with each old link form rewrites it correctly and leaves unknown ones alone.
- No route in `routes.tsx` points to a deleted page; backend route list matches `CLOUD_ROUTES.md`.
- All checks pass.

## Notes for the planner

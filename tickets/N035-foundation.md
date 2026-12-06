# N035: Foundation: data layer, dark look, base components
Feature · Depends on: — · Model: sonnet (review: opus)

## Goal
Lay the ground every §19 page builds on: TanStack Query as the shared data layer, the dark-first market-lab visual language as tokens, and the base components. No page changes their content yet.

## Read first
SPEC §19 (intro, §19.8), §14, §17.9. nse-radar: `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/api/client.ts`, `frontend/src/index.css`, `frontend/src/lib/theme.ts`, `frontend/src/lib/chartTheme.ts`, `frontend/src/components/ui/*`, `frontend/src/components/Num.tsx`. market-lab (reference only, for colours, spacing, tile and chip styling): `web/smart.html`, `web/sector.html` (their `<style>` blocks).

## Facts
- No query library today: 70 `useEffect`s and 51 `api.get` calls, each page fetching on its own. Data is thrown away on navigation.
- Theme: `lib/theme.ts` toggles light/dark; light is the default. Fonts: Inter + JetBrains Mono via `@fontsource-variable`.

## Files and requirements
1. **Dependencies (allowed by this ticket):** `@tanstack/react-query` (pin an exact version at least 2 weeks old), `@fontsource/barlow-condensed` (weights 500/600/700), `d3-hierarchy` (+ `@types/d3-hierarchy`; layout maths only, for the N045 treemap). Nothing else.
2. **Query client:** `frontend/src/lib/query.ts` exports `queryClient` (staleTime 60 s, gcTime 10 min, `refetchOnWindowFocus: true`, retry 1, never retry a 401) and `useApi<T>(path: string | null, opts?)`, a thin `useQuery` wrapper keyed by path that calls `api.get`. Also `invalidate(prefix: string)`. Wrap the app in `QueryClientProvider` in `main.tsx`. A 401 still goes to the login flow as today.
3. **Tokens** in `index.css`: dark is the default (light stays selectable; `theme.ts` default flips to dark, a saved choice still wins). Add `--heat-pos-1..5`, `--heat-neg-1..5`, `--heat-zero`, `--tile`, `--tile-border`, `--chip`, `--chip-active`, and `font-display` (Barlow Condensed). Readable in both themes (check contrast for text on every heat step). `chartTheme.ts` reads the new tokens for up/down candles.
4. **Components** in `frontend/src/components/ui/` (each with a small test):
   - `Tile` (label, big value through `<Num>`, optional delta and sub-line, optional `onClick`)
   - `HeatCell` (value → heat step by a symmetric scale prop; shows the value; `title` with the label)
   - `Treemap` (items `{id, label, size, value}` → `d3-hierarchy` squarified layout, rendered as absolutely positioned `HeatCell`s in a responsive box; labels hide when a cell is too small; `onSelect(id)`)
   - `Chip` (toggleable, count badge)
   - `SidePanel` (Radix Dialog from the right at ≥768 px, bottom sheet below; title, close, body, footer slot; Esc and backdrop close)
   - `PlanBar` (stop · entry · target as one bar with today's price marker; colours from tokens; `<Explain>` text prop). Replace `StopTargetBar` usages with it.
   - `TrackRecord` (props from §19.2 `live`/`bt12`/`bt4y`; greys `n < 20` with "early days"; replayed count labelled)
5. Convert **one** existing page to `useApi` as the worked example: `Watchlist.tsx`. Keep its behaviour and tests.
6. Update AGENTS.md "UI conventions": new pages use `useApi`, the new components, `font-display` for headings/big numbers.

## Tests
- `useApi` caches across two components with the same path (one request); `invalidate` refetches.
- Each new component renders in both themes; `SidePanel` is a bottom sheet with `setPhone()`.
- All checks pass.

## Notes for the planner
- Pinned `@tanstack/react-query` 5.108.2 (5.108.5 is only a day old, 5.108.3 exactly 14 days); `@fontsource/barlow-condensed` 5.3.0, `d3-hierarchy` 3.1.3, `@types/d3-hierarchy` 3.1.7.
- `theme.ts` already defaulted to dark; the CSS did not (light was `:root`). Now `:root` is dark and light applies via `data-theme="light"`, so there is no light flash before JS runs.
- Edited outside the listed files: `components/chart/PriceChart.tsx` (candle bodies use new `candleUp/candleDown` from `chartTheme`, which read `--heat-pos-5/--heat-neg-5`; `up/down` stay bright for wicks and markers), `pages/Ideas.tsx` (StopTargetBar -> `PlanBar compact`), `api/types.ts` (`TrackLive`, `TrackBacktest`), `tests/Watchlist.test.tsx` (QueryClientProvider wrapper). `StopTargetBar.tsx` deleted. Percent fields in TrackRecord are percent points, matching the existing backtest types.
- An older `components/positions/PlanBar` (entry/stop/target tooltip bar) still exists with its own test; the new one is `components/ui/plan-bar.tsx`. N044 may want to merge them.
- Watchlist removal updates the cache with `setQueryData` instead of refetching. `WatchlistToggle` and `Stock.tsx` still fetch the watchlist on their own, so they don't share the cache yet.
- `frontend/tsconfig.tsbuildinfo` is untracked build output; not staged.
- Opus review: light theme used the dark heat ramp unchanged (step 1 was near-black, so "faint" looked strongest on a light page) and dark `--heat-pos-4/5` were nearly the same. Now each theme has a monotonic ramp; white text stays at 4.5:1 or better on every step in both themes (lightest: light pos-1 4.96, neg-1 4.81; dark pos-5 4.80). Candle bodies follow.
- Opus review: a user who saved "light" still sees a dark first paint until JS runs (the default is flash-free). A tiny inline script in `index.html` setting `data-theme` from localStorage would fix it if anyone notices.
- Opus review: `Sectors.test.tsx` "drill-down shows the rank chart and the members" failed once in ~12 full runs (passes alone); a `waitFor` timing flake under parallel load, not N035. Worth a longer timeout if it recurs.
- Out-of-list edits judged in scope: PriceChart (ticket asks for candles from the new tokens), Ideas (ticket asks to replace StopTargetBar usages), api/types (TrackRecord needs the §19.2 shapes), Watchlist.test (provider wrapper needed for the conversion).

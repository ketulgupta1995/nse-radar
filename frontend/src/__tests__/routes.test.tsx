import { expect, test } from "vitest";

import { routes } from "../routes";

// every source file under src/ (vite resolves the globs at test time)
const FILES = Object.keys({
  ...import.meta.glob("../pages/*.tsx"),
  ...import.meta.glob("../components/positions/*.tsx"),
}).map((f) => f.replace("../", ""));
const OLD_PATHS = ["/screener", "/swing-radar", "/watchlist", "/positions", "/journal", "/sectors", "/research",
  "/backtests", "/track-record", "/jobs", "/sources", "/dashboard"];

test("the menu is the six pages of SPEC 19.8, in order, each with an icon", () => {
  const nav = routes.filter((r) => r.nav);
  expect(nav.map((r) => r.label)).toEqual(["Home", "Ideas", "My trades", "Markets", "Strategies", "Settings"]);
  expect(nav.map((r) => r.path)).toEqual(["/", "/ideas", "/trades", "/markets", "/strategies", "/settings"]);
  expect(nav.every((r) => r.icon)).toBe(true);
});

test("phone tabs are Home, Ideas, My trades, Markets; Strategies and Settings go in More", () => {
  const tabs = routes.filter((r) => r.nav && r.phoneTab).sort((a, b) => a.phoneTab! - b.phoneTab!);
  expect(tabs.map((r) => [r.phoneTab, r.label])).toEqual([[1, "Home"], [2, "Ideas"], [3, "My trades"], [4, "Markets"]]);
  expect(routes.filter((r) => r.nav && !r.phoneTab).map((r) => r.label)).toEqual(["Strategies", "Settings"]);
});

test("Alerts is behind the bell, not in the menu", () => {
  const alerts = routes.find((r) => r.path === "/alerts");
  expect(alerts?.nav).toBe(false);
});

test("no route points at a deleted page: old paths are gone and every route has an element", () => {
  for (const r of routes) {
    expect(r.element, r.path).toBeTruthy();
    for (const old of OLD_PATHS) expect(r.path === old || r.path.startsWith(`${old}/`), `${r.path} is an old path`).toBe(false);
  }
  expect(routes.at(-1)?.path).toBe("*"); // an old link ends on the NotFound page
});

test("the pages and components the redesign replaced are deleted", () => {
  for (const f of ["pages/Dashboard.tsx", "pages/Screener.tsx", "pages/SwingRadar.tsx", "pages/Watchlist.tsx",
    "pages/Portfolio.tsx", "pages/Journal.tsx", "pages/Sectors.tsx", "pages/Research.tsx", "pages/TrackRecord.tsx",
    "components/positions/PlanBar.tsx"])
    expect(FILES, f).not.toContain(f);
});

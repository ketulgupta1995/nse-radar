import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api, ApiError } from "../api/client";
import type { MarketsMacro, ResearchReport, SectorDetail, SectorList, SectorRange, SectorRow } from "../api/types";
import { makeQueryClient } from "@/lib/query";
import Markets from "../pages/Markets";
import { setPhone } from "./phone";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });

beforeEach(() => act(() => setPhone(false)));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const NAME = "Oil Gas & Consumable Fuels";

function sector(name: string, d1: number, m1: number, traded: number): SectorRow {
  const r = (a: number, b: number) => ({ d1: a, w1: a, m1: b, m3: b }) as Record<SectorRange, number | null>;
  return { name, n: 7, ret: r(d1, m1), vs_market: r(d1, m1), rank: r(1, 1), breadth: 60, rank_history: [], traded };
}
const sectors = [sector("Banks", 4.5, -0.5, 900), sector(NAME, -1, 2, 300)];

const board = (symbol: string, sec: string) => ({
  symbol, name: symbol, sector: sec, rs_5: 1, rs_21: 2, rs_63: 3, change_pct: 0.5,
});
const report = (id: string, stock: string, sec: string): ResearchReport => ({
  source: "s", report_id: id, date: "2026-11-27", symbol: stock.toUpperCase(), stock, author: "North Broker", type: "Buy",
  ltp: 1020, target: 1300, reco_price: 1000, change_pct: 2, upside_pct: 27.45, url: null,
  fetched_at: "2026-11-27T21:30:00+05:30", tracked: true, sector: sec,
});
const macro: MarketsMacro = {
  at: "x", as_of: "2026-11-27",
  tiles: [
    { key: "NIFTY 50", label: "NIFTY 50", last: 24000, change_1m_pct: 2.5, spark: [1, 2, 3], as_of: "2026-11-27" },
    { key: "INDIA VIX", label: "India VIX", last: null, change_1m_pct: null, spark: [], as_of: null },
    { key: "BRENT", label: "Brent crude", last: 80, change_1m_pct: -1, spark: [3, 2, 1], as_of: "2026-11-27" },
    { key: "USDINR", label: "USD/INR", last: null, change_1m_pct: null, spark: [], as_of: null },
  ],
};

function mock() {
  return vi.spyOn(api, "get").mockImplementation((path: string) => {
    if (path.startsWith("/sectors?range=")) {
      const range = path.split("=")[1] as SectorRange;
      const out: SectorList = {
        at: "x", as_of: "2026-11-27", range, market: { n: 50, ret: { d1: 0.5, w1: 0, m1: 1, m3: 0 } },
        sectors: sectors.map((s) => ({ ...s })), themes: [],
      };
      return Promise.resolve(out);
    }
    if (path === `/sectors/${encodeURIComponent(NAME)}`) {
      const out: SectorDetail = {
        at: "x", as_of: "2026-11-27", market: { n: 50, ret: { d1: 0.5, w1: 0, m1: 1, m3: 0 } }, sector: sectors[1],
        members: [
          { symbol: "ONGC", name: "Oil", ret1: 4.5, ret5: 2, ret21: 3, ret63: 4, rs63: 1, above50: true, pe: 8, traded: 100 },
          { symbol: "BPCL", name: "Bharat", ret1: -3.5, ret5: 2, ret21: 3, ret63: 4, rs63: 1, above50: true, pe: 8, traded: 50 },
        ],
      };
      return Promise.resolve(out);
    }
    if (path === "/home")
      return Promise.resolve({
        leaders: [board("AAA", "Banks"), board("OIL1", NAME)], laggards: [board("ZZZ", "Banks")],
        regime: { nifty_vs_200dma_pct: 7.1, trendiness: 0.36, vix: 15.1, breadth_pct: 48, label: "trending up",
          suits: ["breakout", "trend"], high_fear: true },
      });
    if (path.startsWith("/research/reports")) {
      const wanted = new URLSearchParams(path.split("?")[1]).get("sector"); // the server filters
      return Promise.resolve([report("1", "Alpha", "Banks"), report("2", "Beta", NAME)].filter((r) => !wanted || r.sector === wanted));
    }
    if (path === "/markets/macro") return Promise.resolve(macro);
    if (path.startsWith("/sectors/")) return Promise.reject(new ApiError(404, "Unknown sector"));
    return Promise.reject(new Error(`unexpected ${path}`));
  });
}

function Where() {
  const l = useLocation();
  return <span data-testid="where">{l.pathname + l.search}</span>;
}

function page(url = "/markets") {
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[url]}>
        <Markets />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const box = (title: string) => document.querySelector<HTMLElement>(`[title^="${title}:"]`);

test("treemap boxes take size from traded value and colour from the snapshot", async () => {
  mock();
  page();
  await waitFor(() => expect(box("Banks")).not.toBeNull());
  expect(box("Banks")?.dataset.heat).toBe("pos-5"); // +4.5 on a 3-point scale: the strongest step
  expect(box(NAME)?.dataset.heat).toBe("neg-2"); // -1 on the same scale
  const w = (el: HTMLElement | null) => parseFloat(el?.style.width ?? "0") * parseFloat(el?.style.height ?? "0");
  expect(w(box("Banks"))).toBeGreaterThan(w(box(NAME)) * 2); // 900 vs 300 traded
});

test("the market read moved here from Home: four tiles, fear flag and suits links", async () => {
  mock();
  page();
  expect(await screen.findByText("Market: Trending up")).toBeTruthy();
  expect(screen.getByText("High fear")).toBeTruthy();
  const strip = within(screen.getByTestId("regime-strip"));
  expect(strip.getByText("Nifty vs its 200-day average")).toBeTruthy();
  expect(strip.getByText("Trendiness")).toBeTruthy();
  expect(strip.getByText(/India VIX/)).toBeTruthy();
  expect(strip.getByText("Stocks above their 200-day average")).toBeTruthy();
  expect(strip.getByText("0.36")).toBeTruthy();
  expect(strip.getByText("breakout").closest("a")?.getAttribute("href")).toBe("/ideas?style=breakout");
  // the leaders and laggards boards are on this page too
  expect(await screen.findByText("Leaders")).toBeTruthy();
  expect(screen.getByText("Laggards")).toBeTruthy();
});

test("window switch asks for that window", async () => {
  const spy = mock();
  page();
  await waitFor(() => expect(box("Banks")).not.toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "1m" }));
  await waitFor(() => expect(spy).toHaveBeenCalledWith("/sectors?range=m1"));
  expect(screen.getByTestId("where").textContent).toBe("/markets?window=m1");
  await waitFor(() => expect(box("Banks")?.dataset.heat).toBe("neg-1")); // -0.5 on the 8-point scale
});

test("clicking a sector drills down through ?sector= and a stock opens the peek", async () => {
  mock();
  page();
  await waitFor(() => expect(box(NAME)).not.toBeNull());
  fireEvent.click(box(NAME) as HTMLElement);
  await waitFor(() => expect(box("ONGC")).not.toBeNull());
  expect(new URLSearchParams(screen.getByTestId("where").textContent?.split("?")[1]).get("sector")).toBe(NAME);
  expect(box("ONGC")?.dataset.heat).toBe("pos-5"); // 4.5 - market 0.5 = +4 on the 3-point scale
  fireEvent.click(box("ONGC") as HTMLElement);
  await waitFor(() => expect(screen.getByTestId("where").textContent).toContain("peek=ONGC"));
  fireEvent.click(screen.getByRole("button", { name: "← All sectors" }));
  await waitFor(() => expect(box("Banks")).not.toBeNull());
  expect(screen.getByTestId("where").textContent).not.toContain("sector=");
});

test("the window comes from the URL and 1d leaves it out", async () => {
  const spy = mock();
  page("/markets?window=w1");
  await waitFor(() => expect(spy).toHaveBeenCalledWith("/sectors?range=w1"));
  expect(screen.getByRole("button", { name: "1w" }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "1d" }));
  await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/markets"));
});

test("the drill-down comes from the URL (N040's strip links)", async () => {
  mock();
  page(`/markets?sector=${encodeURIComponent(NAME)}`);
  await waitFor(() => expect(box("BPCL")).not.toBeNull());
  expect(screen.getByRole("heading", { name: new RegExp(NAME) })).toBeTruthy();
});

test("leaders can be filtered by sector chip", async () => {
  mock();
  page();
  await waitFor(() => expect(screen.getAllByRole("link", { name: "AAA" }).length).toBeGreaterThan(0));
  expect(screen.getAllByRole("link", { name: "OIL1" }).length).toBeGreaterThan(0);
  const chips = within(screen.getAllByRole("group", { name: "Sector filter" })[0]);
  fireEvent.click(chips.getByRole("button", { name: "Banks" }));
  expect(screen.queryByRole("link", { name: "OIL1" })).toBeNull();
  expect(screen.getAllByRole("link", { name: "ZZZ" }).length).toBeGreaterThan(0);
});

test("broker feed filters by sector on the server and a stock opens the peek", async () => {
  const spy = mock();
  page();
  await waitFor(() => expect(screen.getAllByRole("link", { name: "Alpha" }).length).toBeGreaterThan(0));
  expect(screen.getAllByRole("link", { name: "Beta" }).length).toBeGreaterThan(0);
  const chips = within(screen.getAllByRole("group", { name: "Sector filter" })[1]);
  fireEvent.click(chips.getByRole("button", { name: NAME }));
  await waitFor(() => expect(spy).toHaveBeenCalledWith(`/research/reports?limit=200&sector=${encodeURIComponent(NAME)}`));
  await waitFor(() => expect(screen.queryByRole("link", { name: "Alpha" })).toBeNull());
  fireEvent.click(screen.getAllByRole("link", { name: "Beta" })[0]);
  await waitFor(() => expect(screen.getByTestId("where").textContent).toContain("peek=BETA"));
});

test("macro tiles show a change and a missing series says no data", async () => {
  mock();
  page();
  await waitFor(() => expect(screen.getByText("NIFTY 50")).toBeTruthy());
  expect(screen.getByText("+2.5%")).toBeTruthy();
  expect(screen.getAllByText("no data")).toHaveLength(2); // India VIX and USD/INR
});

test("India VIX rising is not green: it gets the warning colour, a rise in Nifty stays green", async () => {
  const spy = mock();
  const base = spy.getMockImplementation() as (path: string) => Promise<unknown>;
  spy.mockImplementation(((path: string) => {
    if (path === "/markets/macro")
      return Promise.resolve({
        ...macro,
        tiles: [
          { key: "NIFTY 50", label: "NIFTY 50", last: 24000, change_1m_pct: 2.5, spark: [1, 2], as_of: "x" },
          { key: "INDIA VIX", label: "India VIX", last: 18, change_1m_pct: 12, spark: [1, 2], as_of: "x" },
        ],
      });
    return base(path);
  }) as never);
  page();
  const vix = await screen.findByText("+12.0%");
  expect(vix.className).toContain("text-warning");
  expect(vix.className).not.toContain("pos");
  expect(screen.getByText("+2.5%").className).toContain("pos");
});

test("phone: four tabs, one section at a time", async () => {
  act(() => setPhone(true));
  mock();
  page();
  for (const name of ["Sectors", "Leaders", "Brokers", "Macro"]) expect(screen.getByRole("tab", { name })).toBeTruthy();
  await waitFor(() => expect(box("Banks")).not.toBeNull());
  expect(screen.queryByText("NIFTY 50")).toBeNull();
  expect(screen.queryByTestId("regime-strip")).toBeNull();
  fireEvent.mouseDown(screen.getByRole("tab", { name: "Macro" }));
  await waitFor(() => expect(screen.getByText("NIFTY 50")).toBeTruthy());
  expect(await screen.findByTestId("regime-strip")).toBeTruthy(); // the market read sits with the macro tiles on a phone
});

test("a sector too small for the map (linked from a stock) says so instead of an error", async () => {
  mock();
  page(`/markets?sector=${encodeURIComponent("Tiny Group")}`);
  expect(await screen.findByText("Not on the map", undefined, { timeout: 4000 })).toBeTruthy();
  expect(screen.queryByText("Unknown sector")).toBeNull();
});

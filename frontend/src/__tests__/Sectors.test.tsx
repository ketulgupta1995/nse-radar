import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { SectorDetail, SectorList, SectorRange, SectorRow } from "../api/types";
import Sectors from "../pages/Sectors";
import { setPhone } from "./phone";

const h = vi.hoisted(() => ({ data: [] as { time: string; value: number }[][] }));
vi.mock("lightweight-charts", () => ({
  LineSeries: "line",
  createChart: () => ({
    addSeries: () => ({ setData: (d: { time: string; value: number }[]) => h.data.push(d) }),
    timeScale: () => ({ fitContent: () => undefined }),
    remove: () => undefined,
  }),
}));
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });

beforeEach(() => act(() => setPhone(false)));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  h.data.length = 0;
});

const NAME = "Oil Gas & Consumable Fuels";

function sector(name: string, d1: number, m1: number): SectorRow {
  const r = (a: number, b: number) => ({ d1: a, w1: a, m1: b, m3: b }) as Record<SectorRange, number | null>;
  return {
    name, n: 7, ret: r(d1, m1), vs_market: r(d1, m1), rank: r(1, 1), breadth: 62.5,
    rank_history: [{ date: "2026-10-30", rank: 3 }, { date: "2026-11-06", rank: 2 }],
  };
}

const sectors = [sector("Banks", 1.5, -0.5), sector(NAME, -1, 2)];

function mock() {
  return vi.spyOn(api, "get").mockImplementation((path: string) => {
    if (path.startsWith("/sectors?range=")) {
      const range = path.split("=")[1] as SectorRange;
      const rows = [...sectors].sort((a, b) => (b.vs_market[range] ?? 0) - (a.vs_market[range] ?? 0));
      const out: SectorList = {
        at: "x", as_of: "2026-11-06", range, market: { n: 50, ret: { d1: 0.2, w1: 0, m1: 0, m3: 0 } }, sectors: rows,
        themes: [{ name: "Private Sector Bank", sector: "Banks", n: 6, beat: 5, pct: 1.8 }],
      };
      return Promise.resolve(out);
    }
    expect(path).toBe(`/sectors/${encodeURIComponent(NAME)}`);
    const out: SectorDetail = {
      at: "x", as_of: "2026-11-06", market: null, sector: sectors[1],
      members: [{ symbol: "ONGC", name: "Oil & Natural Gas", ret1: 1, ret5: 2, ret21: 3, ret63: 4, rs63: 1.5, above50: true, pe: 8.2 }],
    };
    return Promise.resolve(out);
  });
}

function names() {
  return within(screen.getByRole("list", { name: "Sectors" })).getAllByRole("link").map((a) => a.textContent ?? "");
}

test("range toggle re-sorts the sectors, and a click opens the encoded drill-down", async () => {
  const spy = mock();
  render(<MemoryRouter><Sectors /></MemoryRouter>);
  await waitFor(() => expect(names()[0]).toContain("Banks"));
  expect(screen.getByText("As of 2026-11-06")).toBeTruthy();
  expect(screen.getByText(/Private Sector Bank/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "1M" }));
  await waitFor(() => expect(names()[0]).toContain(NAME));
  expect(spy).toHaveBeenCalledWith("/sectors?range=m1");
  expect(screen.getAllByRole("link")[0].getAttribute("href")).toBe(`/sectors/${encodeURIComponent(NAME)}`);
});

function detail() {
  mock();
  render(
    <MemoryRouter initialEntries={[`/sectors/${encodeURIComponent(NAME)}`]}>
      <Routes><Route path="/sectors/:name" element={<Sectors />} /></Routes>
    </MemoryRouter>,
  );
}

test("drill-down shows the rank chart and the members", async () => {
  detail();
  await waitFor(() => expect(screen.getAllByText("ONGC").length).toBeGreaterThan(0));
  expect(screen.getByRole("heading", { name: NAME })).toBeTruthy();
  expect(screen.getAllByRole("link", { name: "ONGC" })[0].getAttribute("href")).toBe("/stock/ONGC");
  expect(h.data[0].map((p) => p.value)).toEqual([3, 2]);
});

test("drill-down works on a phone", async () => {
  act(() => setPhone(true));
  detail();
  await waitFor(() => expect(screen.getAllByText("ONGC").length).toBeGreaterThan(0));
});

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { SwingRadar as Radar } from "../api/types";
import SwingRadar from "../pages/SwingRadar";
import { setPhone } from "./phone";

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  act(() => setPhone(false));
});

const radar: Radar = {
  at: "2026-11-06T21:45:00",
  as_of: "2026-11-06",
  rows: [
    { symbol: "TCS", name: "Tata Consultancy", state: "triggered", strategies: ["breakout20"], close: 100, trigger: null,
      stop: 95, target: 110, risk_pct: 5, dist_pct: null, rs63: 12.3, industry: "IT" },
    { symbol: "INFY", name: "Infosys", state: "forming", strategies: [], close: 200, trigger: 204, stop: 196, target: 228,
      risk_pct: 3.9, dist_pct: 2, rs63: 8, industry: "IT" },
  ],
};

function mock() {
  return vi.spyOn(api, "get").mockImplementation((path: string) => {
    if (path === "/swing/radar") return Promise.resolve(radar);
    if (path === "/strategies") return Promise.resolve([{ key: "breakout20", name: "20-day breakout", origin: "swing" }]);
    return Promise.reject(new Error(path));
  });
}

function page() {
  return render(<MemoryRouter><SwingRadar /></MemoryRouter>);
}

test("renders rows, as-of date and disclaimer", async () => {
  mock();
  page();
  await waitFor(() => expect(screen.getByText("TCS")).toBeTruthy());
  expect(screen.getByText("INFY")).toBeTruthy();
  expect(screen.getByText("20-day breakout")).toBeTruthy();
  expect(screen.getByText(/As of 2026-11-06/)).toBeTruthy();
  expect(screen.getByText(/Not investment advice/)).toBeTruthy();
  expect(screen.getAllByLabelText("Explain").length).toBeGreaterThanOrEqual(10);
});

test("the filter narrows the list", async () => {
  mock();
  page();
  await waitFor(() => expect(screen.getByText("TCS")).toBeTruthy());
  fireEvent.change(screen.getByLabelText("Show"), { target: { value: "forming" } });
  expect(screen.queryByText("TCS")).toBeNull();
  expect(screen.getByText("INFY")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Show"), { target: { value: "triggered" } });
  expect(screen.getByText("TCS")).toBeTruthy();
  expect(screen.queryByText("INFY")).toBeNull();
});

test("phone shows cards with the symbol as title", async () => {
  act(() => setPhone(true));
  mock();
  page();
  await waitFor(() => expect(screen.getByText("TCS")).toBeTruthy());
  expect(document.querySelectorAll("span.rounded-full").length).toBe(2); // the two state chips
  expect(document.querySelector("table")).toBeNull();
});

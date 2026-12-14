import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api } from "../api/client";
import type { PlanCard, Position, Suggest } from "../api/types";
import IdeaBuyActions from "../components/trades/PaperBuy";
import { copyText, isMarketHours, slipAdvice } from "../lib/orderSlip";
import { makeQueryClient } from "../lib/query";
import OrderSlip from "../pages/OrderSlip";
import { setPhone } from "./phone";

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  act(() => setPhone(true));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// 2026-12-14 is a Monday. IST = UTC + 5:30.
const EVENING = new Date("2026-12-14T14:30:00Z"); // 20:00 IST
const MORNING_BEFORE_OPEN = new Date("2026-12-14T03:00:00Z"); // 08:30 IST
const MIDDAY = new Date("2026-12-14T06:30:00Z"); // 12:00 IST
const AFTER_CLOSE = new Date("2026-12-14T10:15:00Z"); // 15:45 IST
const LEVELS = { symbol: "RELIANCE", qty: 3, limit: 2850, stop: 2760, target: 3030 };

const suggest: Suggest = {
  last_close: 2840, atr14: 40, suggested_stop: 2760, suggested_target: 3030, risk_per_share: 90, qty: 3,
  money_needed: 8550, money_at_risk: 270, capped: false, capital: 50000, risk_pct: 1, rr: 2,
};

test("copy text uses the AMO wording in the evening and a plain limit order in market hours", () => {
  expect(copyText(LEVELS, EVENING)).toBe("AMO · Limit buy RELIANCE · 3 shares at ₹2,850 · stop-loss ₹2,760 · target ₹3,030");
  expect(copyText({ ...LEVELS, qty: 1 }, MORNING_BEFORE_OPEN)).toContain("AMO · Limit buy RELIANCE · 1 share at");
  expect(copyText(LEVELS, MIDDAY)).toBe("Limit buy RELIANCE · 3 shares at ₹2,850 · stop-loss ₹2,760 · target ₹3,030");
  expect(copyText({ ...LEVELS, limit: 2850.5 }, MIDDAY)).toContain("₹2,850.50");
});

test("advice flips at 09:00 and 15:30 India time", () => {
  expect(isMarketHours(MORNING_BEFORE_OPEN)).toBe(false);
  expect(isMarketHours(new Date("2026-12-14T03:30:00Z"))).toBe(true); // 09:00 IST
  expect(isMarketHours(new Date("2026-12-14T09:59:00Z"))).toBe(true); // 15:29 IST
  expect(isMarketHours(new Date("2026-12-14T10:00:00Z"))).toBe(false); // 15:30 IST: the market has closed
  expect(slipAdvice(AFTER_CLOSE).headline).toBe("Place as AMO tonight");
  expect(slipAdvice(MIDDAY).headline).toBe("Place as a limit order now");
  expect(slipAdvice(MORNING_BEFORE_OPEN).headline).toBe("Place as AMO now"); // not "tonight" at 08:30
});

test("at the weekend the slip never says the market is open", () => {
  const saturdayNoon = new Date("2026-12-19T06:30:00Z"); // Saturday 12:00 IST
  const sundayNight = new Date("2026-12-20T14:30:00Z"); // Sunday 20:00 IST
  expect(isMarketHours(saturdayNoon)).toBe(false);
  expect(slipAdvice(saturdayNoon).headline).toBe("Place as AMO now");
  expect(slipAdvice(sundayNight).amo).toBe(true);
  expect(copyText(LEVELS, saturdayNoon)).toMatch(/^AMO · /);
  // a Monday 02:00 IST is still Sunday evening in UTC: the India clock decides
  expect(isMarketHours(new Date("2026-12-20T20:30:00Z"))).toBe(false);
  expect(isMarketHours(new Date("2026-12-21T04:00:00Z"))).toBe(true); // Monday 09:30 IST
});

function renderSlip(path = "/trades/slip/reliance?entry=2850&stop=2760&target=3030") {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/trades/slip/:symbol" element={<OrderSlip />} />
          <Route path="/trades" element={<p>My trades page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("the slip is a full-screen sheet on a phone and shows every number with its label", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(EVENING);
  const get = vi.spyOn(api, "get").mockResolvedValue(suggest as never);
  renderSlip();
  await waitFor(() => expect(screen.getByText("Limit price")).toBeTruthy());
  expect(screen.getByRole("dialog").getAttribute("data-sheet")).toBe("full");
  for (const label of ["Number of shares", "Stop-loss", "Target", "Money needed", "Money at risk"]) {
    expect(screen.getByText(label)).toBeTruthy();
  }
  expect(screen.getByText("₹8,550")).toBeTruthy(); // 3 x 2,850
  expect(screen.getByText("₹270")).toBeTruthy(); // 3 x (2,850 - 2,760)
  expect(screen.getByTestId("slip-advice").textContent).toContain("Place as AMO tonight");
  expect(get.mock.calls[0][0]).toContain("symbol=RELIANCE");
  expect(screen.getByText("Copy for your broker").className).toContain("min-h-11");
});

test("the slip is a plain page on a laptop", async () => {
  act(() => setPhone(false));
  vi.spyOn(api, "get").mockResolvedValue(suggest as never);
  renderSlip();
  await waitFor(() => expect(screen.getByText("Limit price")).toBeTruthy());
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("Copy for your broker writes the plain text to the clipboard", async () => {
  vi.spyOn(api, "get").mockResolvedValue(suggest as never);
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  renderSlip();
  fireEvent.click(await screen.findByText("Copy for your broker"));
  await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
  expect(writeText.mock.calls[0][0]).toMatch(/^(AMO · )?Limit buy RELIANCE · 3 shares at ₹2,850 · stop-loss ₹2,760 · target ₹3,030$/);
});

test("I placed it opens the buy form with the slip's price", async () => {
  vi.spyOn(api, "get").mockResolvedValue(suggest as never);
  const post = vi.spyOn(api, "post").mockResolvedValue({ symbol: "RELIANCE", paper: false } as Position as never);
  renderSlip();
  fireEvent.click(await screen.findByText("I placed it"));
  expect(await screen.findByText("I bought RELIANCE")).toBeTruthy();
  const price = (await screen.findAllByRole("spinbutton")) as HTMLInputElement[];
  expect(price[0].value).toBe("2850");
  await waitFor(() => expect(price[1].value).toBe("3"));
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(post).toHaveBeenCalled());
  expect(post.mock.calls[0][1]).toMatchObject({
    symbol: "RELIANCE", entry_price: 2850, qty: 3, stop: 2760, target: 3030, paper: false,
  });
  expect(await screen.findByText("My trades page")).toBeTruthy();
});

test("Paper buy posts a paper position with the plan and Buy stays hidden", async () => {
  const post = vi.spyOn(api, "post").mockResolvedValue({ symbol: "AAA", qty: 40, paper: true } as Position as never);
  const plan: PlanCard["plan"] = { entry: 100, stop: 95, target: 112, rr: 2.4 };
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter>
        <IdeaBuyActions symbol="AAA" plan={plan!} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.queryByText("Buy")).toBeNull();
  fireEvent.click(screen.getByText("Paper buy"));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/positions/quick", { symbol: "AAA", entry_price: 100, stop: 95, target: 112, paper: true }));
  // with the idea's strategy, the paper trade is credited to it
  cleanup();
  post.mockClear();
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter>
        <IdeaBuyActions symbol="AAA" plan={plan!} strategyId={7} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByText("Paper buy"));
  await waitFor(() => expect(post.mock.calls[0][1]).toMatchObject({ strategy_id: 7, paper: true }));
  expect(screen.getByText("Order slip").closest("a")?.getAttribute("href")).toBe("/trades/slip/AAA?entry=100&stop=95&target=112");
});

test("a stop above the limit is not used: the slip shows the stop and money the server sized on", async () => {
  // the server ignores a stop at or above the entry and sizes on its suggested stop; the slip must agree
  const sized: Suggest = { ...suggest, suggested_stop: 2780, suggested_target: 2990, qty: 4, money_needed: 11400, money_at_risk: 280 };
  const get = vi.spyOn(api, "get").mockResolvedValue(sized as never);
  vi.spyOn(api, "post").mockResolvedValue({ symbol: "RELIANCE", paper: false } as Position as never);
  renderSlip("/trades/slip/RELIANCE?entry=2850&stop=2900&target=2800");
  await waitFor(() => expect(screen.getByText("Limit price")).toBeTruthy());
  expect(get.mock.calls[0][0]).not.toContain("stop=");
  expect(screen.getByText("₹2,780.00")).toBeTruthy(); // the suggested stop, not 2,900
  expect(screen.getByText("₹2,990.00")).toBeTruthy(); // the suggested target, not 2,800 (below the price)
  expect(screen.getByText("₹11,400")).toBeTruthy();
  expect(screen.getByText("₹280")).toBeTruthy();
});

test("a share dearer than 20% of capital says so plainly", async () => {
  vi.spyOn(api, "get").mockResolvedValue({ ...suggest, qty: 0, money_needed: 0, money_at_risk: 0, capital: 10000 } as never);
  renderSlip();
  expect(await screen.findByText(/costs more than 20% of your capital/)).toBeTruthy();
  expect(screen.queryByText("Copy for your broker")).toBeNull();
});

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { ResearchNote as Note } from "../api/types";
import ResearchNote from "../components/stock/ResearchNote";

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const note = (over: Partial<Note> = {}): Note => ({
  symbol: "ONGC",
  business: { name: "ONGC", macro: "Energy", sector: "Oil", industry: "Oil", basic_industry: "Exploration & Production", what: "Digs up crude oil and gas.", explainer_found: true, mcap_cr: 300000, size: "very large" },
  results: { rows: [{ period: "2026-09-30", revenue: 100, profit: 10, revenue_yoy: 5, profit_yoy: 8 }], ttm_revenue: 400, ttm_profit: 40, margin_pct: 10, revenue_growth_pct: 5, profit_growth_pct: 8, profit_quarters: 7, quarters: 7, text: "Against the same period a year earlier, sales are up 5% and profit is up 8%." },
  finances: { roe_pct: 15, roce_pct: null, debt_to_equity: 0.2, promoter_pct: null, dividend_yield_pct: null, financial_company: false, lines: ["It owes 0.2 for every 1 of shareholders' money (debt to equity)."] },
  valuation: { pe: 8, sector_pe: 12, peer_median_pe: 10, peer_count: 3, text: "At today's price you pay 8 times one year's profit, cheaper than its sector (12 times)." },
  peers: [{ symbol: "BPCL", name: "BPCL", mcap_cr: 90000, pe: 9, roe_pct: 14, debt_to_equity: 0.8, profit_growth_yoy_pct: 3 }],
  sector: { name: "Oil", rank: 2, of: 10, vs_market: { m3: 4 }, breadth: 60, text: "Its sector, Oil, has beaten the market by 4.0 points over 3 months (rank 2 of 10)." },
  economy: [{ factor: "oil", name: "Crude oil price", effect: 1, why: "sells crude", direction: "Does better if crude oil price rises.", series: "BRENT", value: 80, change_pct: 5, push: 1, verdict: "Crude oil price is up 5.0% over 3 months, which helps it." },
    { factor: "rates", name: "Interest rates", effect: 1, why: null, direction: "Does better when interest rates fall.", series: null, value: null, change_pct: null, push: null, verdict: null }],
  technical: { close: 100, sma50: 95, sma200: 90, above_50: true, above_200: true, rs63: 3, text: "The share is above its 50-day average." },
  scores: { growth: 6, profitability: 7, balance_sheet: 9, valuation: 7.5, sector: 7, economy: 6.5, technical: null },
  weights: { growth: 20, profitability: 20, balance_sheet: 15, valuation: 15, sector: 10, economy: 10, technical: 10 },
  total: 72, grade: "B",
  swot: { Strengths: ["Made a profit in every one of the last 7 quarters."], Weaknesses: [] },
  missing: ["Share price history"],
  ...over,
});

test("renders every section", async () => {
  vi.spyOn(api, "get").mockResolvedValue(note());
  render(<ResearchNote symbol="ONGC" />);
  await waitFor(() => expect(screen.getByTestId("research-note")).toBeTruthy());
  expect(screen.getByText("72")).toBeTruthy();
  expect(screen.getByText("Grade B")).toBeTruthy();
  expect(screen.getByText("Digs up crude oil and gas.")).toBeTruthy();
  expect(screen.getByText(/sales are up 5%/)).toBeTruthy();
  expect(screen.getAllByText("BPCL").length).toBeGreaterThan(0);
  expect(screen.getByText(/which helps it/)).toBeTruthy();
  expect(screen.getByText(/no number/)).toBeTruthy();
  expect(screen.getByText("Made a profit in every one of the last 7 quarters.")).toBeTruthy();
  expect(screen.getByText("Share price history")).toBeTruthy();
  expect(screen.getByText("no data")).toBeTruthy();
  expect(screen.getAllByRole("progressbar")).toHaveLength(6);
  expect(screen.getByText(/Not investment advice/)).toBeTruthy();
  expect(screen.getAllByRole("button", { name: "Explain" }).length).toBeGreaterThan(8);
});

test("a failed fetch shows the empty state", async () => {
  vi.spyOn(api, "get").mockRejectedValue(new Error("boom"));
  render(<ResearchNote symbol="ONGC" />);
  await waitFor(() => expect(screen.getByText("The note could not be built for this stock.")).toBeTruthy());
});

test("an empty note shows the missing list and no peers", async () => {
  vi.spyOn(api, "get").mockResolvedValue(
    note({ peers: [], total: null, grade: null, results: { ...note().results, rows: [], text: null, ttm_revenue: null, ttm_profit: null, quarters: 0 },
      scores: { growth: null, profitability: null, balance_sheet: null, valuation: null, sector: null, economy: null, technical: null },
      swot: { Strengths: [], Weaknesses: [] }, economy: [], missing: ["Fundamentals (ratios and market value)", "Quarterly results"] }),
  );
  render(<ResearchNote symbol="X" />);
  await waitFor(() => expect(screen.getByText("No peers found.")).toBeTruthy());
  expect(screen.getByText("No quarterly results stored yet.")).toBeTruthy();
  expect(screen.getByText("Quarterly results")).toBeTruthy();
  expect(screen.getAllByText("no data")).toHaveLength(7);
});

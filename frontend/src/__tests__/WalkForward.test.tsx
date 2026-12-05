import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { WalkForward } from "../api/types";
import WalkForwardPanel from "../components/backtests/WalkForwardPanel";

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO);
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const wf: WalkForward = {
  run_id: 5, look: 6, top: 3, configs: 4,
  months: [{ month: "2025-07", picked: ["Breakout", "Pullback"], ret_pct: 2.5 }],
  cagr_pct: 12, win_months_pct: 100, vs_best_single: { name: "Breakout", cagr_pct: 9 }, vs_average: 4,
};

test("panel renders and refetches when look changes", async () => {
  const get = vi.spyOn(api, "get").mockResolvedValue(wf);
  render(<WalkForwardPanel runId={5} />);
  expect(await screen.findByText("2025-07")).toBeTruthy();
  expect(screen.getByText("Breakout, Pullback")).toBeTruthy();
  expect(screen.getByText(/Not investment advice/)).toBeTruthy();
  expect(get).toHaveBeenCalledWith("/backtests/batch/5/walk-forward?look=6&top=3");
  fireEvent.change(screen.getByLabelText("Look back months"), { target: { value: "4" } });
  await waitFor(() => expect(get).toHaveBeenCalledWith("/backtests/batch/5/walk-forward?look=4&top=3"));
});

test("renders nothing for a lone backtest", async () => {
  vi.spyOn(api, "get").mockRejectedValue(new Error("404"));
  const { container } = render(<WalkForwardPanel runId={9} />);
  await waitFor(() => expect(container.querySelector("[data-testid=walk-forward]")).toBeNull());
});

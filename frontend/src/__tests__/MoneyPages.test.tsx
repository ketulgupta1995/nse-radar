import { cleanup, fireEvent, render as rtlRender, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import { toast } from "../components/ui/toaster";
import Alerts from "../pages/Alerts";
import { makeQueryClient } from "../lib/query";

/** Pages read through the shared query cache, so every render gets a fresh one. */
const render = (ui: React.ReactElement) => rtlRender(<QueryClientProvider client={makeQueryClient()}>{ui}</QueryClientProvider>);

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const wrap = (ui: React.ReactNode) => render(<MemoryRouter>{ui}</MemoryRouter>);

test("Alerts: marking all seen shows a toast", async () => {
  vi.spyOn(api, "get").mockImplementation(async (p: string) => (p.startsWith("/alerts/kinds") ? [] : []) as never);
  vi.spyOn(api, "post").mockResolvedValue({} as never);
  const ok = vi.spyOn(toast, "success").mockReturnValue(1);
  wrap(<Alerts />);
  expect(await screen.findByText(/No unseen alerts/)).toBeTruthy();
  fireEvent.click(screen.getByText("Mark all seen"));
  await waitFor(() => expect(ok).toHaveBeenCalledWith("All alerts marked as seen."));
});

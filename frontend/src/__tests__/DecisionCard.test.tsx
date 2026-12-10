import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { setPhone } from "./phone";

import { api } from "../api/client";
import type { Decision, PastIdea } from "../api/types";
import DecisionCard from "../components/stock/DecisionCard";
import { makeQueryClient } from "../lib/query";

const LIVE = { closed: 2, up_pct: 50, avg_excess_pct: 0.4, since: "2026-11-09" };

function past(n: number): PastIdea[] {
  return Array.from({ length: n }, (_, i) => ({
    signal_id: 100 + i, strategy_id: 1, strategy_name: "Breakout 20", as_of: `2026-12-0${i + 1}`, entry_date: null, exit_date: null,
    status: i === 0 ? "closed" : "open", exit_reason: i === 0 ? "target" : null, days_held: i + 1, excess_pct: i === 0 ? 2.1 : null,
  }));
}

function decision(over: Partial<Decision> = {}): Decision {
  return {
    symbol: "TCS", as_of: "2026-12-10", close: 4000, atr14: 50, mode: "idea",
    verdict: { key: "buy_zone", title: "In buy zone", reason: "Breakout 20 flagged this on 9 Dec." },
    strategy: { id: 1, name: "Breakout 20", live: LIVE },
    plan: { signal_id: 11, flagged: "2026-12-09", entry: 3990, stop: 3900, target: 4150, atr: 50, risk_inr: 90, risk_pct: 2.3, rr: 1.8, max_hold_days: 35 },
    also: [],
    position: null,
    past: { summary: { n: 1, closed: 1, beat: 1, avg_excess_pct: 2.1 }, rows: past(1) },
    ...over,
  };
}

const HOLD_POS = {
  id: 5, qty: 10, entry_date: "2026-12-01", entry_price: 3950, stop: 3900, target: 4150, pnl_inr: 500, pnl_pct: 1.3,
  to_stop_atr: 2, to_target_atr: 3, days_held: 4, max_hold_days: 35,
};

let served: Decision;
const requested = () => (api.get as unknown as ReturnType<typeof vi.fn>).mock.calls.map((c) => String(c[0]));

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  served = decision();
  vi.spyOn(api, "get").mockImplementation(async (p: string) => {
    if (p.startsWith("/symbols/TCS/decision")) return served as never;
    return null as never;
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  act(() => setPhone(false));
});

function renderCard(props: Partial<{ selectedIdeaId: number | null; onSelectIdea: (id: number | null) => void; onClosePosition: () => void; inWatchlist: boolean }> = {}) {
  const onSelectIdea = props.onSelectIdea ?? vi.fn();
  const onClosePosition = props.onClosePosition ?? vi.fn();
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter>
        <DecisionCard sym="TCS" inWatchlist={props.inWatchlist ?? false} selectedIdeaId={props.selectedIdeaId ?? null} onSelectIdea={onSelectIdea} onClosePosition={onClosePosition} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onSelectIdea, onClosePosition };
}

const VERDICTS: [string, string, string, string, string][] = [
  // key, title, colour class, button, reason
  ["buy_zone", "In buy zone", "text-pos", "Add to My trades", "idea"],
  ["wait", "Wait for a dip", "text-warning", "Watch", "idea"],
  ["extended", "Extended, skip", "text-orange", "Watch", "idea"],
  ["broken", "Plan broken", "text-neg", "Watch", "idea"],
  ["too_old", "Too old", "text-muted-foreground", "Watch", "idea"],
  ["none", "No idea today", "text-muted-foreground", "Watch", "none"],
];

describe("every idea verdict", () => {
  test.each(VERDICTS)("%s shows its title, colour and button", async (key, title, tone, button, mode) => {
    served = decision({
      mode: mode as Decision["mode"],
      verdict: { key: key as Decision["verdict"]["key"], title, reason: "A reason." },
      ...(mode === "none" ? { strategy: null, plan: null, past: { summary: { n: 0, closed: 0, beat: 0, avg_excess_pct: null }, rows: [] } } : {}),
    });
    renderCard();
    const h = await screen.findByRole("heading", { name: title });
    expect(h.className).toContain(tone);
    expect(screen.getByRole("button", { name: new RegExp(button) })).toBeTruthy();
  });
});

describe("every holding verdict", () => {
  test.each([
    ["hold", "Hold", "text-pos", "Close position"],
    ["exit_signal", "Exit signal", "text-warning", "Close position"],
    ["stop_hit", "Stop hit", "text-neg", "Close position"],
    ["target_hit", "Target reached", "text-pos", "Close position"],
  ])("%s shows its title, colour and the close button", async (key, title, tone, button) => {
    served = decision({ mode: "holding", verdict: { key: key as Decision["verdict"]["key"], title, reason: "r" }, position: HOLD_POS });
    const { onClosePosition } = renderCard();
    const h = await screen.findByRole("heading", { name: title });
    expect(h.className).toContain(tone);
    expect(document.body.textContent).toContain("10 shares bought at ₹3,950.00 on 1 Dec");
    fireEvent.click(screen.getByRole("button", { name: button }));
    expect(onClosePosition).toHaveBeenCalled();
  });
});

test("no plan is shown without a strategy", async () => {
  served = decision({ mode: "none", verdict: { key: "none", title: "No idea today", reason: "x" }, strategy: null, plan: null, past: { summary: { n: 0, closed: 0, beat: 0, avg_excess_pct: null }, rows: [] } });
  renderCard();
  expect(await screen.findByText("No plan is shown without a strategy.")).toBeTruthy();
  expect(screen.queryByRole("img", { name: /Stop/ })).toBeNull();
  expect(screen.getByText("No live ideas on this stock yet from your switched-on strategies.")).toBeTruthy();
});

test("the stop-to-target bar shows with a plan", async () => {
  renderCard();
  expect(await screen.findByRole("img", { name: /Stop 3900, entry 3990, target 4150/ })).toBeTruthy();
  expect(document.body.textContent).toMatch(/Risk ₹90\.00 a share · \+?2\.3%/);
});

test("Add to My trades posts with the leading strategy's id", async () => {
  const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
  renderCard();
  fireEvent.click(await screen.findByRole("button", { name: "Add to My trades" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/watchlist", { symbol: "TCS", strategy_id: 1 }));
});

test("past ideas show 3, then Show all reveals the rest", async () => {
  served = decision({ past: { summary: { n: 4, closed: 1, beat: 1, avg_excess_pct: 2.1 }, rows: past(4) } });
  renderCard();
  await screen.findByText(/4 live ideas since 4 Dec/);
  expect(document.body.textContent).toContain("4 live ideas since 4 Dec: 1 of 1 closed beat Nifty, average +2.1 pts");
  expect(screen.getAllByRole("button", { pressed: false }).filter((b) => b.textContent?.includes("Breakout 20"))).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: "Show all 4" }));
  expect(screen.getAllByRole("button").filter((b) => b.getAttribute("aria-pressed") !== null)).toHaveLength(4);
});

test("selecting a row twice clears the selection", async () => {
  const seen: (number | null)[] = [];
  function Host() {
    const [sel, setSel] = useState<number | null>(null);
    return (
      <DecisionCard
        sym="TCS"
        inWatchlist={false}
        selectedIdeaId={sel}
        onSelectIdea={(id) => {
          seen.push(id);
          setSel(id);
        }}
        onClosePosition={vi.fn()}
      />
    );
  }
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter>
        <Host />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const row = await screen.findByRole("button", { name: /Breakout 20/ });
  expect(row.getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(row);
  expect(screen.getByRole("button", { name: /Breakout 20/ }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: /Breakout 20/ }));
  expect(seen).toEqual([100, null]);
  expect(screen.getByRole("button", { name: /Breakout 20/ }).getAttribute("aria-pressed")).toBe("false");
});

test("a selected row is pressed, and clicking it again reports null", async () => {
  const onSelectIdea = vi.fn();
  renderCard({ onSelectIdea, selectedIdeaId: 100 });
  const row = await screen.findByRole("button", { name: /Breakout 20/ });
  expect(row.getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(row);
  expect(onSelectIdea).toHaveBeenLastCalledWith(null);
});

test("also flagged by switches the request to that strategy", async () => {
  served = decision({ also: [{ id: 7, name: "Quality trend riders", live: { ...LIVE, avg_excess_pct: 3.3 }, signal_id: 22 }] });
  renderCard();
  const also = await screen.findByRole("button", { name: /Quality trend riders/ });
  expect(also.textContent).toBe("Quality trend riders · +3.3 pts live · use this plan");
  fireEvent.click(also);
  await waitFor(() => expect(requested()).toContain("/symbols/TCS/decision?strategy=7"));
});

test("the trust block reads the strategy's live record", async () => {
  renderCard();
  const trust = await screen.findByLabelText("Can I trust it");
  expect(within(trust).getByText(/50% of this strategy's live ideas went up/)).toBeTruthy();
  expect(within(trust).getByText(/\+0\.4 pts vs Nifty 500, live since 9 Nov/)).toBeTruthy();
});

test("fewer than one closed live idea says so", async () => {
  served = decision({ strategy: { id: 1, name: "Breakout 20", live: { closed: 0, up_pct: null, avg_excess_pct: null, since: null } } });
  renderCard();
  expect(await screen.findByText("No closed live ideas yet.")).toBeTruthy();
});

test("the disclaimer is shown", async () => {
  renderCard();
  expect(await screen.findByText(/Not investment advice/)).toBeTruthy();
});

describe("on a phone", () => {
  beforeEach(() => act(() => setPhone(true)));

  test("collapsed by default: verdict, one plan line, main button, expand toggle", async () => {
    renderCard();
    expect(await screen.findByRole("heading", { name: "In buy zone" })).toBeTruthy();
    expect(screen.getByTestId("plan-line").textContent).toContain("Entry ₹3,990.00 · Stop ₹3,900.00 · Target ₹4,150.00 · R:R 1.8");
    expect(screen.getByRole("button", { name: "Add to My trades" })).toBeTruthy();
    expect(screen.queryByLabelText("Can I trust it")).toBeNull();
    expect(screen.queryByText(/Not investment advice/)).toBeNull();
    const toggle = screen.getByRole("button", { name: /Why, and past ideas/ });
    fireEvent.click(toggle);
    expect(await screen.findByLabelText("Can I trust it")).toBeTruthy();
    expect(screen.getByText(/Not investment advice/)).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Add to My trades" })).toHaveLength(1);
    expect(screen.getAllByRole("heading", { name: "In buy zone" })).toHaveLength(1);
  });
});

test("past rows word each backend exit reason", async () => {
  const rows = (["stop", "trailing stop", "target", "time stop", "exit rule"] as const).map((reason, i) => ({
    ...past(1)[0], signal_id: 200 + i, exit_reason: reason, days_held: 4,
  }));
  served = decision({ past: { summary: { n: 5, closed: 5, beat: 1, avg_excess_pct: 2.1 }, rows } });
  renderCard();
  fireEvent.click(await screen.findByRole("button", { name: "Show all 5" }));
  for (const t of ["Hit target · 4 days", "Time · 4 days", "Exit rule · 4 days"]) expect(screen.getByText(t)).toBeTruthy();
  expect(screen.getAllByText("Stopped out · 4 days")).toHaveLength(2);
});

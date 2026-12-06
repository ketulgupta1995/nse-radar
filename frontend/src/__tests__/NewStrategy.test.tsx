import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { EXIT_SETS } from "../lib/backtests";
import { makeQueryClient } from "../lib/query";
import NewStrategy, { fourYearConfig } from "../pages/NewStrategy";
import { setPhone } from "./phone";

const DEFS = [
  { type: "stop_atr", label: "Stop loss (ATR)", explain: "e", when: "intraday", params: [{ name: "k", kind: "float", default: 2, min: 1, max: 9, label: "ATRs" }] },
  { type: "target_atr", label: "Target (ATR)", explain: "e", when: "intraday", params: [{ name: "k", kind: "float", default: 4, min: 1, max: 9, label: "ATRs" }] },
  { type: "time_stop", label: "Time stop", explain: "e", when: "close", params: [{ name: "days", kind: "int", default: 40, min: 1, max: 400, label: "Days" }] },
];
const metrics = { is: { cagr: 18.5, bench_cagr: 12, excess: 6.5, max_drawdown: -14, volatility: 10, trades: 42, win_rate: 55, avg_win: 5, avg_loss: -3, profit_factor: 1.6, avg_days: 12, exposure: 50, best: null, worst: null } };

let calls: { method: string; url: string; body?: any }[];
beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, url, body });
    const ok = (b: unknown) => new Response(JSON.stringify(b), { status: 200 });
    if (url === "/api/health") return ok({ ok: true, time: "x", version: "x", runtime: "local" });
    if (url === "/api/backtests/exits") return ok(DEFS);
    if (url === "/api/indicators") return ok([]);
    if (url === "/api/fundamentals/fields") return ok([]);
    if (url === "/api/rules/ops") return ok([{ name: ">", words: "is above" }]);
    if (url === "/api/rules/describe") return ok({ text: "x" });
    if (url === "/api/strategies/preview") return ok({ run_id: 5 });
    if (url === "/api/jobs/runs/5") return ok({ id: 5, status: "done", ok: 1, message: null });
    if (url.startsWith("/api/jobs/runs/5/items")) return ok([{ key: "AAA", status: "ok", detail: JSON.stringify({ close: 123.4 }), at: "x" }]);
    if (url === "/api/strategies" && method === "POST") return ok({ id: 9, name: body.name });
    if (url === "/api/strategies/9/backtest") return ok({ id: 12, run_id: 6 });
    if (url === "/api/jobs/runs/6") return ok({ id: 6, status: "done", ok: 0, message: null });
    if (url === "/api/backtests/12") return ok({ id: 12, metrics });
    return new Response("{}", { status: 404 });
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  act(() => setPhone(false));
});

const page = () =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter><NewStrategy /></MemoryRouter>
    </QueryClientProvider>,
  );
const posts = () => calls.filter((c) => c.method === "POST" && c.url === "/api/strategies");

test("starts with the Swing sell plan selected and exits editable", async () => {
  page();
  expect(screen.getByRole("button", { name: "Swing (fixed target)" }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Trend (trailing 50-day)" }));
  expect(screen.getByRole("button", { name: "Trend (trailing 50-day)" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("button", { name: "Swing (fixed target)" }).getAttribute("aria-pressed")).toBe("false");
});

test("can't be saved without exits", async () => {
  page();
  await screen.findAllByText("Stop loss (ATR)");
  fireEvent.change(screen.getByRole("textbox", { name: /^Name/ }), { target: { value: "Mine" } });
  for (let i = 0; i < 3; i++) fireEvent.click(screen.getAllByRole("button", { name: "Remove" })[0]);
  expect(screen.getByText(/needs at least one exit/)).toBeTruthy();
  const save = screen.getByRole("button", { name: /Save and check/ }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  expect(posts().length).toBe(0);
});

test("a name is required", async () => {
  page();
  fireEvent.click(screen.getByRole("button", { name: /Save and check/ }));
  expect(await screen.findByText("Give the strategy a name first.")).toBeTruthy();
  expect(posts().length).toBe(0);
});

test("Try it now lists the matches and saves nothing", async () => {
  page();
  fireEvent.click(screen.getByRole("button", { name: "Try it now" }));
  expect(await screen.findByText("AAA")).toBeTruthy();
  expect(screen.getByText(/stock matches/)).toBeTruthy();
  expect(posts().length).toBe(0);
  expect(calls.some((c) => c.url === "/api/strategies/preview" && c.body?.entry_rule)).toBe(true);
});

test("Save posts the strategy, then runs and shows the 4-year check", async () => {
  page();
  fireEvent.change(screen.getByRole("textbox", { name: /^Name/ }), { target: { value: "My dip" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Style" }), { target: { value: "dip" } });
  fireEvent.click(screen.getByRole("button", { name: "Short dip (about a week)" }));
  fireEvent.click(screen.getByRole("button", { name: /Save and check/ }));
  expect(await screen.findByLabelText("Backtest result")).toBeTruthy();
  const [saved] = posts();
  expect(saved.body).toMatchObject({ name: "My dip", style: "dip", exits: EXIT_SETS[3].exits });
  expect(saved.body.entry_rule).toBeTruthy();
  const bt = calls.find((c) => c.url === "/api/strategies/9/backtest")!;
  expect(bt.body.config.exits).toEqual(EXIT_SETS[3].exits);
  expect(bt.body.config.end).toBeNull();
  expect(screen.getByText("+18.5%")).toBeTruthy();
  expect(screen.getByRole("link", { name: /full backtest/ }).getAttribute("href")).toBe("/strategies/backtests/12");
});

test("the 4-year window ends today and the test period starts tomorrow", () => {
  const c = fourYearConfig([], new Date("2026-11-10T12:00:00Z"));
  expect(c.start).toBe("2022-11-10");
  expect(c.oos_start).toBe("2026-11-11");
});

test("works on a phone", async () => {
  act(() => setPhone(true));
  page();
  expect(screen.getByRole("button", { name: /Save and check/ })).toBeTruthy();
});

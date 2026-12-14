import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api } from "../api/client";
import type { JournalStats, Position, WatchItem } from "../api/types";
import { makeQueryClient } from "../lib/query";
import MyTrades from "../pages/MyTrades";
import { setPhone } from "./phone";

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  act(() => setPhone(false));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const watch = (symbol: string, stage: WatchItem["stage"], over: Partial<WatchItem> = {}): WatchItem => ({
  symbol, name: `${symbol} Ltd`, added_at: "2026-11-01T10:00:00", note: null, last_close: 100, added_close: 95,
  strategy_id: 1, strategy_name: "Breakout", strategy_style: "breakout",
  plan: { entry: 100, stop: 92, target: 116 }, starred: false, stage, ...over,
});
const pos = (id: number, symbol: string, over: Partial<Position> = {}): Position =>
  ({
    id, symbol, qty: 10, entry_date: "2026-11-02", entry_price: 100, last_close: 110, stop: 90, target: 130,
    pnl_inr: 100, pnl_pct: 10, r_multiple: 1, days_held: 5, days_to_time_stop: 20, status: "open",
    exit_date: null, exit_price: null, exit_reason: null, ...over,
  }) as Position;
const today = new Date().toISOString().slice(0, 10);
const stats: JournalStats = {
  closed: 4, win_rate: 50, avg_r: 0.8, avg_win_pct: 9, avg_loss_pct: -4, thesis_right_pct: 50,
  by_exit_reason: { target: { n: 2, win_rate: 100, avg_r: 2 } }, by_emotion: {},
};

function serve(lists: { watch?: WatchItem[]; open?: Position[]; closed?: Position[] } = {}) {
  return vi.spyOn(api, "get").mockImplementation(async (p: string) => {
    if (p === "/watchlist") return (lists.watch ?? []) as never;
    if (p === "/positions?status=open") return (lists.open ?? []) as never;
    if (p === "/positions?status=closed") return (lists.closed ?? []) as never;
    if (p === "/journal/stats") return stats as never;
    if (p === "/trades/skipped") return { summary: {}, rows: [] } as never;
    if (p.startsWith("/positions/suggest")) {
      return { last_close: 100, qty: 625, capital: 500000, risk_pct: 1, atr14: 4, suggested_stop: 92, suggested_target: 116, risk_per_share: 8, rr: 2 } as never;
    }
    throw new Error(`unexpected ${p}`);
  });
}

const wrap = () =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter>
        <MyTrades />
      </MemoryRouter>
    </QueryClientProvider>,
  );

const board = {
  watch: [watch("WWW", "watching", { plan: { entry: 120, stop: 100, target: 140 } }), watch("RRR", "ready"), watch("SSS", "ready", { starred: true })],
  open: [pos(1, "BBB")],
  closed: [pos(2, "OLD", { status: "closed", exit_date: today, exit_price: 120, exit_reason: "target", pnl_pct: 20, r_multiple: 2 }),
    pos(3, "ANCIENT", { status: "closed", exit_date: "2020-01-01", exit_reason: "stop" })],
};

test("laptop: four stages, starred first, old sales left out, journal strip", async () => {
  serve(board);
  wrap();
  const sections = await screen.findAllByRole("region");
  expect(sections.map((s) => s.getAttribute("aria-label"))).toEqual(["Watching", "Ready to buy", "Bought", "Sold"]);
  const [watching, ready, bought, sold] = sections;
  expect(within(watching).getByText("WWW")).toBeTruthy();
  expect(within(ready).getAllByTestId("trade-card").map((c) => c.textContent?.slice(0, 3))).toEqual(["SSS", "RRR"]);
  expect(within(bought).getByText("BBB")).toBeTruthy();
  expect(within(sold).getByText("OLD")).toBeTruthy();
  expect(screen.queryByText("ANCIENT")).toBeNull();
  expect(await screen.findByTestId("journal-strip")).toBeTruthy();
  expect(screen.getByText(/target: 2 trades, won 100%/)).toBeTruthy();
});

test("I bought opens a prefilled dialog and saves a quick buy", async () => {
  serve(board);
  const post = vi.spyOn(api, "post").mockResolvedValue(pos(9, "RRR") as never);
  wrap();
  const card = (await screen.findAllByTestId("trade-card")).find((c) => c.textContent?.startsWith("RRR")) as HTMLElement;
  fireEvent.click(within(card).getByText("I bought"));
  const dialog = await screen.findByRole("dialog");
  await waitFor(() => expect((within(dialog).getAllByRole("spinbutton")[1] as HTMLInputElement).value).toBe("625"));
  expect((within(dialog).getAllByRole("spinbutton")[0] as HTMLInputElement).value).toBe("100");
  fireEvent.click(within(dialog).getByText("Save"));
  await waitFor(() => expect(post).toHaveBeenCalled());
  const [path, body] = post.mock.calls[0] as [string, Record<string, unknown>];
  expect(path).toBe("/positions/quick");
  expect(body).toMatchObject({ symbol: "RRR", entry_price: 100, qty: 625 });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

test("the Paper switch logs a practice buy, sized as practice", async () => {
  const get = serve(board);
  const post = vi.spyOn(api, "post").mockResolvedValue(pos(9, "RRR", { paper: true }) as never);
  wrap();
  const card = (await screen.findAllByTestId("trade-card")).find((c) => c.textContent?.startsWith("RRR")) as HTMLElement;
  fireEvent.click(within(card).getByText("I bought"));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("switch", { name: "Paper trade" }));
  expect(within(dialog).getByText("Paper buy: RRR")).toBeTruthy();
  // practice asks for practice sizing (a real buy before ladder stage 2 is capped at Rs 500 at risk)
  await waitFor(() => expect(get.mock.calls.some(([p]) => String(p).startsWith("/positions/suggest") && String(p).includes("paper=true"))).toBe(true));
  await waitFor(() => expect((within(dialog).getAllByRole("spinbutton")[1] as HTMLInputElement).value).toBe("625"));
  fireEvent.click(within(dialog).getByText("Save"));
  await waitFor(() => expect(post).toHaveBeenCalled());
  expect((post.mock.calls[0] as [string, Record<string, unknown>])[1]).toMatchObject({ symbol: "RRR", paper: true });
});

test("paper positions are tagged on the board", async () => {
  serve({ open: [pos(1, "PPP", { paper: true }), pos(2, "RRR")], closed: [pos(3, "OLD", { paper: true, status: "closed", exit_date: today, exit_price: 120, exit_reason: "target" })] });
  wrap();
  const cards = await screen.findAllByTestId("trade-card");
  const paper = cards.find((c) => c.textContent?.startsWith("PPP")) as HTMLElement;
  const real = cards.find((c) => c.textContent?.startsWith("RRR")) as HTMLElement;
  expect(within(paper).getByText("Paper")).toBeTruthy();
  expect(within(real).queryByText("Paper")).toBeNull();
  expect(screen.getAllByText("Paper")).toHaveLength(2); // the sold one too
});

test("after a split: what was paid, today's prices and a note; a jump asks for a check", async () => {
  const note = "A split, bonus or demerger since you bought changed this stock's price.";
  serve({ open: [
    pos(1, "SPL", { entry_price: 50, bought_price: 100, stop: 45, target: 65, last_close: 55, price_scale: 0.5, price_note: note }),
    pos(2, "JMP", { price_check: "2026-12-14" }),
  ] });
  wrap();
  const cards = await screen.findAllByTestId("trade-card");
  const spl = cards.find((c) => c.textContent?.startsWith("SPL")) as HTMLElement;
  const jmp = cards.find((c) => c.textContent?.startsWith("JMP")) as HTMLElement;
  expect(spl.textContent).toContain("10 × ₹100.00"); // what was paid, not 10 × ₹50
  expect(within(spl).getByTestId("split-note").textContent).toBe(note);
  expect(within(jmp).getByTestId("price-check").textContent).toContain("Check your number of shares at your broker");
  expect(within(jmp).queryByTestId("split-note")).toBeNull();
});

test("star toggle patches the watchlist", async () => {
  serve(board);
  const patch = vi.spyOn(api, "patch").mockResolvedValue({} as never);
  wrap();
  fireEvent.click(await screen.findByLabelText("Star WWW"));
  await waitFor(() => expect(patch).toHaveBeenCalledWith("/watchlist/WWW", { starred: true }));
});

test("add notes posts to the position", async () => {
  serve(board);
  const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
  wrap();
  fireEvent.click(await screen.findByText("Add notes"));
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getAllByRole("textbox")[0], { target: { value: "growth" } });
  fireEvent.click(within(dialog).getByText("Save notes"));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/positions/1/notes", { thesis: "growth", wrong_if: "" }));
});

test("empty board", async () => {
  serve();
  wrap();
  expect(await screen.findByText("Nothing here yet.")).toBeTruthy();
});

test("phone: a stage switcher shows one stage at a time", async () => {
  act(() => setPhone(true));
  serve(board);
  wrap();
  const group = await screen.findByRole("group", { name: "Stage" });
  expect(within(group).getAllByRole("button").map((b) => b.textContent)).toEqual(["Watching1", "Ready to buy2", "Bought1", "Sold1"]);
  expect(screen.getByText("RRR")).toBeTruthy(); // starts on Ready
  expect(screen.queryByText("BBB")).toBeNull();
  fireEvent.click(within(group).getByText("Bought"));
  expect(screen.getByText("BBB")).toBeTruthy();
  expect(screen.queryByText("RRR")).toBeNull();
});

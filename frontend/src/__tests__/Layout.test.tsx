import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useParams } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import Layout from "../components/Layout";
import { makeQueryClient } from "../lib/query";
import { setPhone } from "./phone";

beforeEach(() => {
  localStorage.clear();
  // cmdk needs these browser APIs, which jsdom lacks
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  Element.prototype.scrollIntoView = () => {};
  vi.spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.startsWith("/symbols/search"))
      return [{ symbol: "TCS", name: "Tata Consultancy Services", industry: "IT", in_universe: true }] as never;
    if (path.startsWith("/alerts/count")) return { unseen: 0 } as never;
    if (path === "/strategies")
      return [{ id: 7, name: "Momentum leaders", origin: "user" }, { id: 8, name: "Quiet dips", origin: "user" }] as never;
    return { updating: false, last_trading_date: null, background: { running: null } } as never;
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function Stock() {
  return <div>stock page {useParams().symbol}</div>;
}

function renderShell(at = "/") {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/stock/:symbol" element={<Stock />} />
            <Route path="*" element={<div>page body</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("sidebar shows the six pages in order and no group headings", () => {
  renderShell();
  const links = within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link");
  expect(links.map((l) => l.textContent)).toEqual(["Home", "Ideas", "My trades", "Markets", "Strategies", "Settings"]);
  for (const g of ["Research", "Money", "Validate", "System"]) expect(screen.queryByText(g)).toBeNull();
  // Alerts, Jobs and Sources are not menu entries: Alerts is the bell, the others are Settings tabs
  for (const name of ["Alerts", "Jobs", "Sources"]) expect(links.some((l) => l.textContent === name)).toBe(false);
  expect(screen.getByRole("link", { name: /alert/i }).getAttribute("href")).toBe("/alerts");
});

test("collapse keeps the six links (icons only) and is remembered", () => {
  const { unmount } = renderShell();
  fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  expect(localStorage.getItem("sidebar-collapsed")).toBe("1");
  expect(screen.getByRole("link", { name: "Strategies" })).toBeTruthy();
  unmount();
  renderShell();
  expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
});

test("Ctrl+K opens the palette; typing a symbol and selecting it navigates", async () => {
  renderShell();
  fireEvent.keyDown(window, { key: "k", ctrlKey: true });
  const box = await screen.findByLabelText("Find a stock or page");
  fireEvent.change(box, { target: { value: "tc" } });
  const item = await screen.findByText("Tata Consultancy Services");
  fireEvent.click(item);
  await waitFor(() => expect(screen.getByText("stock page TCS")).toBeTruthy());
});

test("the palette lists the six pages and finds a strategy by name", async () => {
  renderShell();
  fireEvent.keyDown(window, { key: "k", ctrlKey: true });
  const box = await screen.findByLabelText("Find a stock or page");
  const pages = (await screen.findAllByRole("option")).map((o) => o.textContent);
  for (const p of ["Home", "Ideas", "My trades", "Markets", "Strategies", "Settings"]) expect(pages).toContain(p);
  fireEvent.change(box, { target: { value: "quiet" } });
  expect(await screen.findByText("Quiet dips")).toBeTruthy();
  expect(screen.queryByText("Momentum leaders")).toBeNull();
});

test("laptop: sidebar present, no tab bar", () => {
  setPhone(false);
  renderShell();
  expect(screen.getByRole("navigation", { name: "Main" })).toBeTruthy();
  expect(screen.queryByRole("navigation", { name: "Tabs" })).toBeNull();
});

test("phone: no sidebar, four tabs plus More", () => {
  setPhone(true);
  renderShell();
  expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();
  const tabs = screen.getByRole("navigation", { name: "Tabs" });
  const links = within(tabs).getAllByRole("link");
  expect(links.map((l) => l.textContent)).toEqual(["Home", "Ideas", "My trades", "Markets"]);
  expect(within(tabs).getAllByRole("button").map((b) => b.textContent)).toEqual(["More"]);
  // home route "/" is a tab, so Home is active and More is not
  expect(links[0].getAttribute("aria-current")).toBe("page");
  expect(within(tabs).getByRole("button", { name: "More" }).getAttribute("aria-current")).toBeNull();
  expect(screen.getByRole("heading", { name: "Home" })).toBeTruthy();
  // the bell is in the top bar
  expect(screen.getByRole("link", { name: /alert/i }).getAttribute("href")).toBe("/alerts");
});

test("phone: More lists Strategies and Settings only; tapping one navigates and closes the sheet", async () => {
  setPhone(true);
  renderShell();
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  const sheet = await screen.findByRole("dialog");
  expect(within(sheet).getAllByRole("link").map((l) => l.textContent)).toEqual(["Strategies", "Settings"]);
  expect(within(sheet).getByRole("button", { name: /Theme/ })).toBeTruthy();
  fireEvent.click(within(sheet).getByRole("link", { name: "Settings" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByRole("heading", { name: "Settings" })).toBeTruthy();
  const tabs = screen.getByRole("navigation", { name: "Tabs" });
  expect(within(tabs).getByRole("button", { name: "More" }).getAttribute("aria-current")).toBe("page");
});

test("phone: Markets is a tab, not in More", async () => {
  setPhone(true);
  renderShell("/markets");
  const tabs = screen.getByRole("navigation", { name: "Tabs" });
  expect(within(tabs).getByRole("link", { name: "Markets" }).getAttribute("aria-current")).toBe("page");
  expect(within(tabs).getByRole("button", { name: "More" }).getAttribute("aria-current")).toBeNull();
});

test("phone: the search button opens the palette", async () => {
  setPhone(true);
  renderShell();
  fireEvent.click(screen.getByRole("button", { name: "Search stocks and pages" }));
  const box = await screen.findByLabelText("Find a stock or page");
  await waitFor(() => expect(document.activeElement).toBe(box));
  expect(screen.getByRole("button", { name: "Close search" })).toBeTruthy();
});

test("switching to a phone width swaps the shell live", () => {
  setPhone(false);
  renderShell();
  expect(screen.getByRole("navigation", { name: "Main" })).toBeTruthy();
  act(() => setPhone(true));
  expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();
  expect(screen.getByRole("navigation", { name: "Tabs" })).toBeTruthy();
});

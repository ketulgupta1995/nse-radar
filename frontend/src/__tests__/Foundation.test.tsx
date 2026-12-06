import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setPhone } from "./phone";
import { Chip } from "../components/ui/chip";
import { HeatCell, heatStep } from "../components/ui/heat-cell";
import { PlanBar, planPositions } from "../components/ui/plan-bar";
import { SidePanel } from "../components/ui/side-panel";
import { Tile } from "../components/ui/tile";
import { TrackRecord } from "../components/ui/track-record";
import { Treemap } from "../components/ui/treemap";

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  setPhone(false);
  vi.unstubAllGlobals();
  document.documentElement.classList.remove("dark");
});

const themes = ["light", "dark"] as const;
function inTheme(t: (typeof themes)[number]) {
  document.documentElement.classList.toggle("dark", t === "dark");
  document.documentElement.setAttribute("data-theme", t);
}

test.each(themes)("Tile renders label, value, change and click (%s)", (t) => {
  inTheme(t);
  const onClick = vi.fn();
  render(<Tile label="Nifty 50" value={24500} delta={1.2} sub="since yesterday" onClick={onClick} />);
  expect(screen.getByText("Nifty 50")).toBeTruthy();
  expect(screen.getByText("24,500")).toBeTruthy();
  expect(screen.getByText("+1.2%")).toBeTruthy();
  expect(screen.getByText("since yesterday")).toBeTruthy();
  fireEvent.click(screen.getByRole("button"));
  expect(onClick).toHaveBeenCalled();
});

test("heatStep is symmetric and steps up with size", () => {
  expect(heatStep(0.1, 5)).toEqual({ sign: "zero", step: 0 });
  expect(heatStep(1, 5)).toEqual({ sign: "pos", step: 1 });
  expect(heatStep(-1, 5)).toEqual({ sign: "neg", step: 1 });
  expect(heatStep(2.6, 5).step).toBe(3);
  expect(heatStep(50, 5)).toEqual({ sign: "pos", step: 5 });
  expect(heatStep(-50, 5)).toEqual({ sign: "neg", step: 5 });
  expect(heatStep(null, 5).step).toBe(0);
});

test.each(themes)("HeatCell shows the value and a title (%s)", (t) => {
  inTheme(t);
  render(<HeatCell value={-3} label="Banks" scale={5} />);
  const el = screen.getByTitle("Banks: -3.0%");
  expect(el.textContent).toContain("-3.0%");
  expect(el.getAttribute("data-heat")).toBe("neg-3");
  expect(el.style.backgroundColor).toContain("--heat-neg-3");
});

test.each(themes)("Treemap draws a cell per item, hides small labels, selects (%s)", (t) => {
  inTheme(t);
  const onSelect = vi.fn();
  render(
    <Treemap
      onSelect={onSelect}
      items={[
        { id: "big", label: "Banks", size: 1000, value: 2 },
        { id: "tiny", label: "Tinyname", size: 1, value: -2 },
        { id: "none", label: "Nothing", size: 0, value: 1 },
      ]}
    />,
  );
  expect(screen.getByText("Banks")).toBeTruthy();
  expect(screen.queryByText("Tinyname")).toBeNull();
  expect(screen.queryByTitle(/Nothing/)).toBeNull();
  fireEvent.click(screen.getByTitle("Tinyname: -2.0%"));
  expect(onSelect).toHaveBeenCalledWith("tiny");
});

test.each(themes)("Chip toggles and shows a count (%s)", (t) => {
  inTheme(t);
  const onClick = vi.fn();
  render(<Chip active count={7} onClick={onClick}>Swing</Chip>);
  const b = screen.getByRole("button", { name: /Swing/ });
  expect(b.getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByTestId("chip-count").textContent).toBe("7");
  fireEvent.click(b);
  expect(onClick).toHaveBeenCalled();
});

test.each(themes)("SidePanel opens from the right and closes with Esc and the backdrop (%s)", (t) => {
  inTheme(t);
  const onOpenChange = vi.fn();
  render(<SidePanel open onOpenChange={onOpenChange} title="TCS" footer={<span>foot</span>}>body</SidePanel>);
  expect(screen.getByRole("dialog").getAttribute("data-variant")).toBe("side");
  expect(screen.getByText("body")).toBeTruthy();
  expect(screen.getByText("foot")).toBeTruthy();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(onOpenChange).toHaveBeenCalledWith(false);
  onOpenChange.mockClear();
  fireEvent.click(screen.getByLabelText("Close"));
  expect(onOpenChange).toHaveBeenCalledWith(false);
});

test("SidePanel closes when the backdrop is pressed", async () => {
  const onOpenChange = vi.fn();
  render(<SidePanel open onOpenChange={onOpenChange} title="TCS">body</SidePanel>);
  await act(() => new Promise((r) => setTimeout(r, 0))); // Radix arms its outside-press listener on the next tick
  const bd = screen.getByTestId("side-panel-backdrop");
  fireEvent.pointerDown(bd, { button: 0, pointerType: "mouse" });
  fireEvent.pointerUp(bd);
  fireEvent.click(bd);
  expect(onOpenChange).toHaveBeenCalledWith(false);
});

test("SidePanel is a bottom sheet on a phone", () => {
  act(() => setPhone(true));
  render(<SidePanel open onOpenChange={() => {}} title="TCS">body</SidePanel>);
  expect(screen.getByRole("dialog").getAttribute("data-variant")).toBe("sheet");
});

test("planPositions spans all levels and the price", () => {
  const p = planPositions(90, 100, 120, 80);
  expect(p.current).toBe(0);
  expect(p.stop).toBeCloseTo(25);
  expect(p.target).toBe(100);
});

test.each(themes)("PlanBar shows the marker and the three prices (%s)", (t) => {
  inTheme(t);
  render(<PlanBar stop={90} entry={100} target={120} current={110} explain="help" />);
  expect(screen.getByTestId("plan-marker").style.left).toContain("66.6");
  expect(screen.getByText("₹90.00")).toBeTruthy();
  expect(screen.getByText("₹120.00")).toBeTruthy();
  expect(screen.getByLabelText("Explain")).toBeTruthy();
});

test("PlanBar without a plan says so", () => {
  render(<PlanBar stop={null} entry={null} target={null} current={null} />);
  expect(screen.getByText("Not entered yet")).toBeTruthy();
});

test.each(themes)("TrackRecord greys small samples and labels replayed ones (%s)", (t) => {
  inTheme(t);
  const { container } = render(
    <TrackRecord
      live={{ n: 8, wins: 5, win_rate: 62, avg_r: 0.4, replayed_n: 6 }}
      bt12={{ cagr: 18, excess: 4, win_rate: 55, trades: 120 }}
      bt4y={{ cagr: 14, excess: 2, win_rate: 52, trades: 12 }}
    />,
  );
  expect(screen.getByText(/8 trades \(6 replayed/)).toBeTruthy();
  expect(screen.getAllByText(/early days/)).toHaveLength(2);
  const rows = [...container.querySelectorAll("[data-early]")].map((r) => r.getAttribute("data-early"));
  expect(rows).toEqual(["true", "false", "true"]);
});

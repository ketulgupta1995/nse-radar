import { describe, expect, test } from "vitest";
import { layoutTags, pushApart, snapToBar } from "../components/chart/tradeLines";

describe("vertical line tags", () => {
  test("three close tags land on three different rows, and no two in a row overlap", () => {
    const tags = [
      { x: 100, width: 70 },
      { x: 104, width: 70 },
      { x: 110, width: 70 },
    ];
    const rows = layoutTags(tags);
    expect(new Set(rows).size).toBe(3);
    expect(rows).toEqual([0, 1, 2]);
  });

  test("a tag far from the others stays on the first row", () => {
    expect(layoutTags([{ x: 10, width: 60 }, { x: 200, width: 60 }, { x: 80, width: 60 }])).toEqual([0, 0, 0]);
  });

  test("tags in one row never overlap in a larger fixture", () => {
    const tags = Array.from({ length: 12 }, (_, i) => ({ x: 20 + (i * 37) % 90, width: 55 }));
    const rows = layoutTags(tags);
    for (let r = 0; r < Math.max(...rows) + 1; r++) {
      const inRow = tags.filter((_, i) => rows[i] === r).sort((a, b) => a.x - b.x);
      for (let i = 1; i < inRow.length; i++) expect(inRow[i].x).toBeGreaterThanOrEqual(inRow[i - 1].x + inRow[i - 1].width);
    }
  });
});

describe("price tags", () => {
  test("push-apart keeps the order and leaves at least 20 px between neighbours", () => {
    const out = pushApart([
      { y: 100, id: "entry" },
      { y: 104, id: "stop" },
      { y: 110, id: "now" },
      { y: 300, id: "target" },
    ]);
    expect(out.map((p) => p.id)).toEqual(["entry", "stop", "now", "target"]);
    for (let i = 1; i < out.length; i++) expect(out[i].y - out[i - 1].y).toBeGreaterThanOrEqual(19.99);
    expect(out[3]).toEqual({ id: "target", y: 300, trueY: 300 }); // far away: not moved
    expect(out[0].trueY).toBe(100);
  });

  test("a tag that is already apart is not moved", () => {
    expect(pushApart([{ y: 50, id: "a" }, { y: 90, id: "b" }]).map((p) => p.y)).toEqual([50, 90]);
  });
});

describe("weekly and monthly snapping", () => {
  const times = ["2026-10-01", "2026-10-08", "2026-11-06"];
  test("a mid-week date belongs to the bar on or before it", () => {
    expect(snapToBar("2026-10-04", times, "w")).toBe("2026-10-01");
    expect(snapToBar("2026-11-06", times, "m")).toBe("2026-11-06");
  });
  test("dates before the first bar, and non-bar dates on daily candles, give null", () => {
    expect(snapToBar("2026-09-30", times, "w")).toBeNull();
    expect(snapToBar("2026-10-04", times, "d")).toBeNull();
    expect(snapToBar("2026-10-01", times, "d")).toBe("2026-10-01");
  });
});

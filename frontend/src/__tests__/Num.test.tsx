import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import Num, { formatNum } from "../components/Num";

test("inr uses Indian grouping", () => {
  expect(formatNum(123456, "inr")).toBe("₹1,23,456");
});
test("pct has sign and digits", () => {
  expect(formatNum(12.345, "pct", 1)).toBe("+12.3%");
  expect(formatNum(-2, "pct", 1)).toBe("-2.0%");
});
test("cr", () => {
  expect(formatNum(12345, "cr")).toBe("₹12,345 Cr");
});
test("null shows dash", () => {
  expect(formatNum(null, "inr")).toBe("—");
});
test("colored", () => {
  render(<Num value={5} kind="pct" colored />);
  expect(screen.getByText("+5.0%").className).toContain("pos");
});
test("lakh picks its unit after rounding", () => {
  expect(formatNum(99999, "lakh")).toBe("₹99,999");
  expect(formatNum(99999.6, "lakh")).toBe("₹1 lakh");
  expect(formatNum(100000, "lakh")).toBe("₹1 lakh");
  expect(formatNum(240000, "lakh")).toBe("₹2.4 lakh");
  expect(formatNum(145244, "lakh")).toBe("₹1.45 lakh");
  expect(formatNum(-82000, "lakh")).toBe("-₹82,000");
  expect(formatNum(-250000, "lakh")).toBe("-₹2.5 lakh");
  expect(formatNum(9999999, "lakh")).toBe("₹1 crore");
  expect(formatNum(12000000, "lakh")).toBe("₹1.2 crore");
  expect(formatNum(-0.4, "lakh")).toBe("₹0");
});

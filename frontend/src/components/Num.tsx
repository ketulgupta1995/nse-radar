export type NumKind = "pct" | "inr" | "cr" | "lakh" | "plain";

export function formatNum(value: number | null | undefined, kind: NumKind, digits?: number): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  switch (kind) {
    case "inr": {
      const s = Math.abs(value).toLocaleString("en-IN", {
        minimumFractionDigits: digits ?? 0,
        maximumFractionDigits: digits ?? 0,
      });
      return `${value < 0 ? "-" : ""}₹${s}`;
    }
    case "cr": {
      const s = Math.abs(value).toLocaleString("en-IN", {
        minimumFractionDigits: digits ?? 0,
        maximumFractionDigits: digits ?? 0,
      });
      return `${value < 0 ? "-" : ""}₹${s} Cr`;
    }
    case "lakh": {
      // Rupees the way people say them: ₹90,000, ₹2.4 lakh, ₹1.2 crore. The unit is picked after rounding,
      // so ₹99,999.6 reads "₹1 lakh" and ₹99.999 lakh "₹1 crore", never "₹1,00,000" or "₹100 lakh".
      const d = digits ?? 2;
      const sign = value < 0 ? "-" : "";
      const round = (v: number) => Math.round(v * 10 ** d) / 10 ** d;
      const fmt = (v: number) => v.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: d });
      const a = Math.abs(value);
      const r = Math.round(a);
      if (r < 1e5) return `${r === 0 ? "" : sign}₹${r.toLocaleString("en-IN")}`;
      if (round(a / 1e5) >= 100) return `${sign}₹${fmt(round(a / 1e7))} crore`;
      return `${sign}₹${fmt(round(a / 1e5))} lakh`;
    }
    case "pct": {
      const d = digits ?? 1;
      const s = value.toFixed(d);
      return `${value > 0 ? "+" : ""}${s}%`;
    }
    default:
      return value.toLocaleString("en-IN", {
        minimumFractionDigits: digits ?? 0,
        maximumFractionDigits: digits ?? 2,
      });
  }
}

interface Props {
  value: number | null | undefined;
  kind?: NumKind;
  digits?: number;
  /** Colour by the sign of `value`. Gains green, losses red: use only for P&L and price direction. */
  colored?: boolean;
  /** Colour by the sign of this change instead (for a price shown next to its change). */
  delta?: number | null;
  /** Right-align (for table cells). */
  right?: boolean;
}

export default function Num({ value, kind = "plain", digits, colored, delta, right }: Props) {
  const sign = delta !== undefined ? delta : colored ? value : null;
  const tone = sign ? (sign > 0 ? "pos" : sign < 0 ? "neg" : "") : "";
  const cls = ["num", tone, right ? "block text-right" : ""].filter(Boolean).join(" ");
  return <span className={cls}>{formatNum(value, kind, digits)}</span>;
}

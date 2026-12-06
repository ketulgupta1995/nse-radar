import { LineSeries, createChart } from "lightweight-charts";
import type { Time } from "lightweight-charts";
import { useEffect, useRef } from "react";
import type { ModelSummary } from "../../api/types";
import { chartColors, useThemeVersion } from "@/lib/chartTheme";
import { useIsPhone } from "@/lib/useIsPhone";

interface Props {
  points: ModelSummary["equity"];
}

/** The model portfolio's value against the Nifty 500, both starting at the same amount. */
export default function ModelChart({ points }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const phone = useIsPhone();
  const theme = useThemeVersion();

  useEffect(() => {
    const el = ref.current;
    if (!el || points.length === 0) return;
    const c = chartColors();
    const height = () => (phone ? Math.max(220, Math.round(el.clientWidth * 0.6)) : 340);
    const chart = createChart(el, {
      layout: { background: { color: "transparent" }, textColor: c.text },
      grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
      rightPriceScale: { borderColor: c.grid },
      timeScale: { borderColor: c.grid },
      height: height(),
      width: el.clientWidth,
    });
    const model = chart.addSeries(LineSeries, { color: c.accent, lineWidth: 2, priceLineVisible: false, title: "Model portfolio" });
    model.setData(points.map((p) => ({ time: p.day as Time, value: p.equity })));
    const nifty = points.filter((p) => p.nifty !== null);
    if (nifty.length) {
      const b = chart.addSeries(LineSeries, { color: c.muted, lineWidth: 2, priceLineVisible: false, title: "Nifty 500" });
      b.setData(nifty.map((p) => ({ time: p.day as Time, value: p.nifty as number })));
    }
    chart.timeScale().fitContent();
    const onResize = () => chart.applyOptions({ width: el.clientWidth, height: height() });
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.remove();
    };
  }, [points, phone, theme]);

  return (
    <div
      ref={ref}
      className="w-full min-h-[220px] md:min-h-[340px]"
      aria-label="Model portfolio value over time against the Nifty 500"
    />
  );
}

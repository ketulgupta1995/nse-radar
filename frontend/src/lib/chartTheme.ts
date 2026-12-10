import { useEffect, useState } from "react";

export interface ChartColors {
  background: string;
  text: string;
  muted: string;
  grid: string;
  up: string;
  down: string;
  /** Candle body colours (heat step 5): deeper than up/down, which stay bright for wicks and markers. */
  candleUp: string;
  candleDown: string;
  accent: string;
  success: string;
  danger: string;
  crosshair: string;
  info: string;
}

/** Used only when a CSS token is missing (e.g. in tests). Mirrors the dark and light tokens in index.css. */
const FALLBACK: Record<"light" | "dark", ChartColors> = {
  light: { background: "#ffffff", text: "#1a1d24", muted: "#626b7c", grid: "#dfe2e8", up: "#12805c", down: "#c0392b", candleUp: "#0d5640", candleDown: "#85281f", accent: "#4f5fe0", success: "#12805c", danger: "#c0392b", crosshair: "#626b7c", info: "#3b6fd4" },
  dark: { background: "#171a21", text: "#e6e9ef", muted: "#98a1b3", grid: "#2a2f3a", up: "#3fbf93", down: "#ef6b5c", candleUp: "#16825a", candleDown: "#b02f26", accent: "#5b6cf0", success: "#3fbf93", danger: "#ef6b5c", crosshair: "#98a1b3", info: "#6c93f0" },
};

/** Reads the chart colours from the design tokens on <html>, so the chart follows the theme. */
export function chartColors(root: HTMLElement = document.documentElement): ChartColors {
  const fb = FALLBACK[root.classList.contains("dark") ? "dark" : "light"];
  const style = getComputedStyle(root);
  const t = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    background: t("--card", fb.background),
    text: t("--foreground", fb.text),
    muted: t("--muted-foreground", fb.muted),
    grid: t("--border", fb.grid),
    up: t("--pos", fb.up),
    down: t("--neg", fb.down),
    candleUp: t("--heat-pos-5", fb.candleUp),
    candleDown: t("--heat-neg-5", fb.candleDown),
    accent: t("--accent", fb.accent),
    success: t("--success", fb.success),
    danger: t("--danger", fb.danger),
    crosshair: t("--muted-foreground", fb.crosshair),
    info: t("--info", fb.info),
  };
}

/** Bumps whenever the theme changes (the `dark` class or `data-theme` on <html>), so a chart can re-theme itself live. */
export function useThemeVersion(): number {
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const obs = new MutationObserver(() => setVersion((v) => v + 1));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "data-theme"] });
    return () => obs.disconnect();
  }, []);
  return version;
}

/** A colour at low opacity (hex tokens only; anything else is returned as it is). */
export function withAlpha(color: string, alpha: number): string {
  if (!/^#[0-9a-f]{6}$/i.test(color)) return color;
  return color + Math.round(alpha * 255).toString(16).padStart(2, "0");
}

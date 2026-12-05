/** Polls pause while the tab is hidden: each poll is a Vercel call that reads Turso, billed per row read. */
export function tabHidden(): boolean {
  return typeof document !== "undefined" && document.visibilityState === "hidden";
}

/** Resolves at once if the tab is visible, else when it next becomes visible. */
export function whenVisible(): Promise<void> {
  if (!tabHidden()) return Promise.resolve();
  return new Promise((resolve) => {
    const on = () => {
      if (tabHidden()) return;
      document.removeEventListener("visibilitychange", on);
      resolve();
    };
    document.addEventListener("visibilitychange", on);
  });
}

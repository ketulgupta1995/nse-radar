import { dehydrate, hydrate, type DehydratedState, type QueryClient } from "@tanstack/react-query";

/**
 * Keep the last answers of every GET in this browser's localStorage, so a page paints at once with what
 * it showed last time and refreshes in the background (the restored answers are already stale).
 * Only this device keeps the copy; logging out or a 401 clears it.
 */

const KEY = "nse-radar:query-cache";
const MAX_AGE_MS = 24 * 60 * 60 * 1000; // older copies are dropped: a day-old screen is more confusing than a skeleton
const MAX_CHARS = 3_000_000; // localStorage allows ~5 MB per site; leave room for everything else
const SAVE_DELAY_MS = 1000;

/** Changes on every build, so a new deploy never shows answers shaped for the old code. */
const BUILD: string = typeof __BUILD_ID__ === "string" ? __BUILD_ID__ : "dev";

interface Saved {
  build: string;
  savedAt: number;
  state: DehydratedState;
}

function storage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null; // private mode or blocked storage: run without the copy
  }
}

/** Put the saved answers into `client`. Returns how many queries were restored. */
export function restoreCache(client: QueryClient, now: number = Date.now()): number {
  const store = storage();
  if (!store) return 0;
  try {
    const raw = store.getItem(KEY);
    if (!raw) return 0;
    const saved = JSON.parse(raw) as Saved;
    if (saved.build !== BUILD || now - saved.savedAt > MAX_AGE_MS) {
      store.removeItem(KEY);
      return 0;
    }
    hydrate(client, saved.state);
    return saved.state.queries.length;
  } catch {
    store.removeItem(KEY);
    return 0;
  }
}

/** The successful answers as JSON, dropping the biggest ones until the copy fits in MAX_CHARS. */
export function snapshot(client: QueryClient, now: number = Date.now()): string | null {
  const state = dehydrate(client, { shouldDehydrateQuery: (q) => q.state.status === "success" });
  let queries = state.queries;
  let text = JSON.stringify({ build: BUILD, savedAt: now, state: { ...state, queries } } satisfies Saved);
  if (text.length <= MAX_CHARS) return text;
  const sized = queries.map((q) => ({ q, n: JSON.stringify(q).length })).sort((a, b) => a.n - b.n);
  let total = text.length;
  while (sized.length && total > MAX_CHARS) total -= sized.pop()!.n;
  queries = sized.map((s) => s.q);
  if (!queries.length) return null;
  text = JSON.stringify({ build: BUILD, savedAt: now, state: { ...state, queries } } satisfies Saved);
  return text.length <= MAX_CHARS ? text : null;
}

/** Save the cache a second after it changes, for as long as the app runs. Returns an unsubscribe. */
export function persistCache(client: QueryClient): () => void {
  const store = storage();
  if (!store) return () => {};
  let timer: ReturnType<typeof setTimeout> | undefined;
  const save = () => {
    timer = undefined;
    try {
      const text = snapshot(client);
      if (text) store.setItem(KEY, text);
      else store.removeItem(KEY);
    } catch {
      try {
        store.removeItem(KEY); // over quota: better no copy than a half-written one
      } catch {
        /* storage gone */
      }
    }
  };
  const unsubscribe = client.getQueryCache().subscribe((event) => {
    if (event.type !== "updated" && event.type !== "removed") return;
    if (timer === undefined) timer = setTimeout(save, SAVE_DELAY_MS);
  });
  const flush = () => {
    if (document.visibilityState === "hidden" && timer !== undefined) {
      clearTimeout(timer);
      save();
    }
  };
  document.addEventListener("visibilitychange", flush);
  return () => {
    unsubscribe();
    document.removeEventListener("visibilitychange", flush);
    if (timer !== undefined) clearTimeout(timer);
  };
}

/** Forget the saved answers (logout, or the session expired). */
export function clearSavedCache(): void {
  try {
    storage()?.removeItem(KEY);
  } catch {
    /* storage gone */
  }
}

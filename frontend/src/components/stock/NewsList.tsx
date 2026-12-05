import { useEffect, useState } from "react";
import { ApiError, api } from "../../api/client";
import type { NewsItem } from "../../api/types";
import { shortDay } from "../../lib/dates";
import Explain from "../Explain";
import Num from "../Num";
import { Badge } from "../ui/badge";

type Tag = NewsItem["tag"];
const FILTERS: { id: "all" | Tag; label: string }[] = [
  { id: "all", label: "All" },
  { id: "results", label: "Results" },
  { id: "policy", label: "Policy" },
  { id: "news", label: "News" },
];
const TAG_LABEL: Record<Tag, string> = { results: "Results", policy: "Policy", news: "News" };

/** "2026-11-09T18:41:00+05:30" -> "9 Nov, 18:41" (the feed's own IST time). */
export function newsTime(ts: string): string {
  return `${shortDay(ts.slice(0, 10))}, ${ts.slice(11, 16)}`;
}

export default function NewsList({ symbol }: { symbol: string }) {
  const [items, setItems] = useState<NewsItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | Tag>("all");

  useEffect(() => {
    let stale = false;
    setItems(null);
    api
      .get<NewsItem[]>(`/news/items?symbol=${encodeURIComponent(symbol)}&limit=30`)
      .then((r) => {
        if (!stale) {
          setItems(r);
          setError(null);
        }
      })
      .catch((e) => !stale && setError(e instanceof ApiError ? e.message : String(e)));
    return () => {
      stale = true;
    };
  }, [symbol]);

  if (error) return <p className="neg">{error}</p>;
  if (items === null) return <p className="muted">Loading…</p>;
  if (items.length === 0) return <p className="muted">No news mentions this stock yet.</p>;
  const shown = filter === "all" ? items : items.filter((n) => n.tag === filter);
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-1" role="group" aria-label="Headline type">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}
            className={`cursor-pointer rounded-full border px-2 text-xs ${
              filter === f.id ? "border-accent text-accent" : "border-border text-muted-foreground"
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="muted">No {filter === "all" ? "" : `${TAG_LABEL[filter as Tag].toLowerCase()} `}headlines here.</p>
      ) : (
        <ul className="news-list">
          {shown.map((n) => (
            <li key={n.id}>
              <Badge data-tag={n.tag} className="mr-1">{TAG_LABEL[n.tag]}</Badge>
              <a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a>{" "}
              <span className="muted">
                {n.feed} · {newsTime(n.ts)}
              </span>
              {n.move_pct !== undefined && (
                <span className="ml-2 whitespace-nowrap">
                  <span className="muted">Since then: </span>
                  <Num value={n.move_pct} kind="pct" colored />
                  <Explain text="How much the stock has moved from the close before this headline to the latest close." />
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

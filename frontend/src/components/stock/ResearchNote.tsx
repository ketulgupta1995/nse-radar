import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { NoteScoreKey, NotePeer, ResearchNote as Note } from "../../api/types";
import Explain from "../Explain";
import Num from "../Num";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import type { ColumnDef } from "@tanstack/react-table";

const DISCLAIMER = "Educational, rules-based output from public data. Not investment advice.";

const SCORES: { key: NoteScoreKey; label: string; help: string }[] = [
  { key: "growth", label: "Growth", help: "How fast sales and profit are growing compared with a year earlier. 10 means very fast." },
  { key: "profitability", label: "Profitability", help: "How much of its sales the company keeps as profit, and what it earns on shareholders' money, compared with what is usual for its kind." },
  { key: "balance_sheet", label: "Balance sheet", help: "How much debt it carries and how steadily it has made a profit. 10 means little debt and no loss-making quarters." },
  { key: "valuation", label: "Valuation", help: "Whether the share is cheap or dear against its sector and peers, judged by price compared with yearly profit (P/E). Cheaper scores higher." },
  { key: "sector", label: "Sector strength", help: "How well the company's sector has done against the whole market over 3 months." },
  { key: "economy", label: "Economy", help: "Whether the things that move this kind of business (oil, the rupee and so on) are moving for it or against it. 5 is neutral." },
  { key: "technical", label: "Share price trend", help: "Whether the share is above its 50-day and 200-day average price and beating the market over 3 months." },
];

const GRADE_HELP = "A is the best, E the weakest. It is the weighted total of the seven scores below: 75 and up is A, 62 B, 48 C, 35 D, anything lower E.";

function Section({ title, help, children }: { title: string; help?: string; children: React.ReactNode }) {
  return (
    <Card className="p-3">
      <h3 className="m-0 mb-2 text-sm font-semibold">
        {title}
        {help && <Explain text={help} />}
      </h3>
      {children}
    </Card>
  );
}

function Line({ children }: { children: React.ReactNode }) {
  return <p className="m-0 mb-1 text-sm">{children}</p>;
}

export function ScoreDial({ total, grade }: { total: number | null; grade: string | null }) {
  return (
    <div className="flex items-center gap-3" data-testid="score-dial">
      <div className="flex h-20 w-20 flex-col items-center justify-center rounded-full border-4 border-accent">
        <span className="text-2xl font-bold">{total ?? "—"}</span>
        <span className="text-[10px] text-muted-foreground">out of 100</span>
      </div>
      <div>
        <div className="text-lg font-semibold">
          Grade {grade ?? "—"}
          <Explain text={GRADE_HELP} />
        </div>
        <div className="text-sm text-muted-foreground">Overall score<Explain text="A single number summing up growth, profit, debt, price, sector, economy and share-price trend. Parts we had no data for are left out, not counted as zero." /></div>
      </div>
    </div>
  );
}

function peerColumns(): ColumnDef<NotePeer>[] {
  return [
    { accessorKey: "symbol", header: "Stock", meta: { phone: "title" } },
    { accessorKey: "name", header: "Name", meta: { phone: "subtitle" } },
    { accessorKey: "mcap_cr", header: "Size (market value)", cell: (c) => <Num value={c.getValue<number | null>()} kind="cr" />, meta: { right: true } },
    { accessorKey: "pe", header: "Price vs profit (P/E)", cell: (c) => <Num value={c.getValue<number | null>()} digits={1} />, meta: { right: true } },
    { accessorKey: "roe_pct", header: "Return on equity %", cell: (c) => <Num value={c.getValue<number | null>()} digits={1} />, meta: { right: true } },
    { accessorKey: "debt_to_equity", header: "Debt to equity", cell: (c) => <Num value={c.getValue<number | null>()} digits={2} />, meta: { right: true } },
  ];
}

export function NoteView({ note }: { note: Note }) {
  const b = note.business;
  const r = note.results;
  return (
    <div className="flex min-w-0 flex-col gap-3" data-testid="research-note">
      <ScoreDial total={note.total} grade={note.grade} />
      <Section title="What kind of business" help="Plain-language description of the industry this company is in, from our own industry guide.">
        <Line>{b.what}</Line>
        {b.size && b.mcap_cr !== null && (
          <Line>
            It is a {b.size} company: the market values the whole business at about <Num value={b.mcap_cr} kind="cr" />.
          </Line>
        )}
        {!b.explainer_found && <Line><span className="text-muted-foreground">We have no detailed explainer for this exact business, so this is the general description for its area.</span></Line>}
      </Section>
      <Section title="How results are moving" help="Sales and profit from the company's quarterly results, compared with the same quarter a year earlier.">
        {r.rows.length === 0 ? (
          <Line><span className="text-muted-foreground">No quarterly results stored yet.</span></Line>
        ) : (
          <>
            {r.text && <Line>{r.text}</Line>}
            {r.ttm_revenue !== null && r.ttm_profit !== null && (
              <Line>
                Over the last 12 months it brought in <Num value={r.ttm_revenue} kind="cr" /> and kept <Num value={r.ttm_profit} kind="cr" /> as profit
                {r.margin_pct !== null && <>, about ₹{r.margin_pct.toFixed(1)} on every ₹100 of sales</>}.
              </Line>
            )}
            {r.quarters > 0 && <Line>It made a profit in {r.profit_quarters} of its last {r.quarters} quarters.</Line>}
          </>
        )}
      </Section>
      <Section title="Finances" help="Return on equity is the yearly profit earned on shareholders' money. Debt to equity is borrowings divided by shareholders' money; below 0.5 is comfortable.">
        {note.finances.lines.length === 0 ? (
          <Line><span className="text-muted-foreground">No ratios stored yet.</span></Line>
        ) : (
          note.finances.lines.map((l) => <Line key={l}>{l}</Line>)
        )}
      </Section>
      <Section title="Is the price fair?" help="Compares the price paid for one year of profit (P/E) with the sector's usual P/E and with the median of its peers.">
        {note.valuation.text ? <Line>{note.valuation.text}</Line> : <Line><span className="text-muted-foreground">No price-to-profit figure available.</span></Line>}
        {note.valuation.peer_median_pe !== null && (
          <Line>Median of {note.valuation.peer_count} peers: <Num value={note.valuation.peer_median_pe} digits={1} /> times.</Line>
        )}
      </Section>
      <Section title="Peers" help="Other companies in the same line of business, largest first.">
        <DataTable columns={peerColumns()} data={note.peers} getRowId={(p) => p.symbol} emptyTitle="No peers found." />
      </Section>
      <Section title="Sector" help="How this company's sector has done against the whole market, from the Sectors page.">
        {note.sector.text ? <Line>{note.sector.text}</Line> : <Line><span className="text-muted-foreground">No sector reading available.</span></Line>}
      </Section>
      <Section title="The economy around it" help="The outside things that move this kind of business, and whether each is helping or hurting right now.">
        {note.economy.length === 0 ? (
          <Line><span className="text-muted-foreground">No outside factors listed for this business.</span></Line>
        ) : (
          <ul className="m-0 list-disc pl-5 text-sm">
            {note.economy.map((e) => (
              <li key={e.factor} className="mb-1">
                <strong>{e.name}.</strong> {e.direction} {e.verdict ?? "We have no price series for this one, so there is no number."}
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title="Share price trend" help="Whether the share trades above its 50-day and 200-day average price, and how it did against the market over 3 months.">
        {note.technical.text ? <Line>{note.technical.text}</Line> : <Line><span className="text-muted-foreground">Not enough price history.</span></Line>}
      </Section>
      <Section title="Scores">
        <ul className="m-0 list-none p-0">
          {SCORES.map((s) => {
            const v = note.scores[s.key];
            return (
              <li key={s.key} className="mb-1 flex items-center gap-2 text-sm">
                <span className="w-36">
                  {s.label}
                  <Explain text={s.help} />
                </span>
                {v === null ? <span className="text-muted-foreground">no data</span> : <Progress value={v} max={10} label={v.toFixed(1)} />}
                <span className="text-xs text-muted-foreground">weight {note.weights[s.key]}%</span>
              </li>
            );
          })}
        </ul>
      </Section>
      <div className="grid gap-3 sm:grid-cols-2">
        <Section title="Strengths" help="Rule-based: each line appears only when a number crosses a fixed threshold.">
          {note.swot.Strengths.length === 0 ? <Line><span className="text-muted-foreground">Nothing stands out.</span></Line> : <ul className="m-0 pl-5 text-sm">{note.swot.Strengths.map((s) => <li key={s}>{s}</li>)}</ul>}
        </Section>
        <Section title="Weaknesses" help="Rule-based: each line appears only when a number crosses a fixed threshold.">
          {note.swot.Weaknesses.length === 0 ? <Line><span className="text-muted-foreground">No obvious weak spot in the numbers.</span></Line> : <ul className="m-0 pl-5 text-sm">{note.swot.Weaknesses.map((s) => <li key={s}>{s}</li>)}</ul>}
        </Section>
      </div>
      <Section title="What we had no data for">
        {note.missing.length === 0 ? <Line>Nothing: every part of the note had data.</Line> : <ul className="m-0 pl-5 text-sm">{note.missing.map((m) => <li key={m}>{m}</li>)}</ul>}
      </Section>
      <p className="disclaimer">{DISCLAIMER}</p>
    </div>
  );
}

/** The "Note" tab: fetched when the tab opens. */
export default function ResearchNote({ symbol }: { symbol: string }) {
  const [note, setNote] = useState<Note | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");
  useEffect(() => {
    let stale = false;
    setState("loading");
    api
      .get<Note>(`/research-note/${encodeURIComponent(symbol)}`)
      .then((n) => {
        if (stale) return;
        setNote(n);
        setState(n ? "ok" : "error");
      })
      .catch(() => !stale && setState("error"));
    return () => {
      stale = true;
    };
  }, [symbol]);
  if (state === "loading") return <Skeleton className="h-64" aria-label="Loading note" />;
  if (state === "error" || !note) return <EmptyState title="The note could not be built for this stock." />;
  return <NoteView note={note} />;
}

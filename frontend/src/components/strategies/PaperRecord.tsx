import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { PaperRecord as Side, PaperSummary } from "../../api/types";
import Explain from "../Explain";
import Num from "../Num";
import { Card } from "@/components/ui/card";
import { useApi } from "@/lib/query";

const HELP = {
  card: "Your paper trades (logged with the Paper switch on “I bought”) against the model portfolio's trades over the same dates, from your first paper trade on. Only finished trades count, and both sides have brokerage and taxes taken off.",
  win: "Share of finished trades that made money after costs.",
  avg: "The average gain or loss per finished trade, as a % of what it cost to buy, after costs.",
};

function Row({ label, explain, you, model }: { label: string; explain?: string; you: ReactNode; model: ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">
        {label}
        {explain && <Explain text={explain} />}
      </dt>
      <dd className="m-0 text-right">{you}</dd>
      <dd className="m-0 text-right">{model}</dd>
    </>
  );
}

const winRate = (s: Side | null) => (s?.win_rate != null ? `${Math.round(s.win_rate)}%` : "—");
const avg = (s: Side | null) => (s ? <Num value={s.avg_return_pct} kind="pct" digits={2} colored /> : "—");

/** SPEC §21: what you do with paper money, next to what the strategies do (N051). */
export default function PaperRecord() {
  const { data } = useApi<PaperSummary>("/paper/summary");
  if (!data) return null;
  return (
    <Card className="flex flex-col gap-2 p-3" data-testid="paper-record">
      <h2 className="m-0 text-base font-semibold">
        Your paper record against the model
        <Explain text={HELP.card} />
      </h2>
      {!data.since ? (
        <p className="m-0 text-sm text-muted-foreground">
          No paper trades yet. On <Link to="/trades">My trades</Link>, press “I bought” and switch on Paper to practise
          the whole loop with no money at risk. Your results will show here next to the model's.
        </p>
      ) : (
        <>
          <p className="m-0 text-sm text-muted-foreground">Since your first paper trade on {data.since}.</p>
          <dl className="m-0 grid grid-cols-[1fr_auto_auto] gap-x-6 gap-y-1 text-sm">
            <span />
            <span className="text-right text-xs font-medium">You (paper)</span>
            <span className="text-right text-xs font-medium">Model</span>
            <Row label="Finished trades" you={data.you.closed} model={data.model?.closed ?? "—"} />
            <Row label="Winning trades" explain={HELP.win} you={winRate(data.you)} model={winRate(data.model)} />
            <Row label="Average result per trade" explain={HELP.avg} you={avg(data.you)} model={avg(data.model)} />
          </dl>
          <p className="m-0 text-sm">
            Paper profit on finished trades: <Num value={data.you.pnl_inr} kind="inr" colored />
            {data.you.open > 0 && (
              <>
                {" "}· {data.you.open} still open
                {data.you.open_pnl_inr != null && <>, <Num value={data.you.open_pnl_inr} kind="inr" colored /> so far</>}
              </>
            )}
          </p>
        </>
      )}
    </Card>
  );
}

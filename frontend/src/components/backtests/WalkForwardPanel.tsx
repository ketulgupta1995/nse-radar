import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { WalkForward } from "../../api/types";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import Explain from "../Explain";
import Num from "../Num";

const NOTE =
  "This tests whether switching each month to the strategies that have been working beats sticking with one. Each month's picks use only the months before it.";

/** Walk-forward rotation over the batch a backtest belongs to. Renders nothing for a lone backtest. */
export default function WalkForwardPanel({ runId }: { runId: number }) {
  const [look, setLook] = useState(6);
  const [top, setTop] = useState(3);
  const [data, setData] = useState<WalkForward | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "none">("loading");
  useEffect(() => {
    let live = true;
    api
      .get<WalkForward>(`/backtests/batch/${runId}/walk-forward?look=${look}&top=${top}`)
      .then((d) => live && (Array.isArray(d?.months) ? (setData(d), setState("ok")) : setState("none")))
      .catch(() => live && setState("none"));
    return () => {
      live = false;
    };
  }, [runId, look, top]);
  if (state === "none" || (state === "loading" && !data)) return null;
  const num = (set: (n: number) => void) => (e: React.ChangeEvent<HTMLInputElement>) => {
    const n = Math.floor(Number(e.target.value));
    if (n >= 1) set(n);
  };
  return (
    <Card className="mb-4" data-testid="walk-forward">
      <h3>
        Walk-forward: switching to what's working
        <Explain text={NOTE} />
      </h3>
      <p className="text-muted-foreground">{NOTE}</p>
      <p>
        <label>
          Look back (months)
          <Explain text="How many past months are used to judge each strategy before choosing." />{" "}
          <Input type="number" min={1} max={36} className="w-20" aria-label="Look back months" value={look} onChange={num(setLook)} />
        </label>{" "}
        <label>
          Strategies to hold
          <Explain text="How many of the best-scoring strategies are held each month. Their results are averaged." />{" "}
          <Input type="number" min={1} max={25} className="w-20" aria-label="Strategies to hold" value={top} onChange={num(setTop)} />
        </label>
      </p>
      {data && data.months.length === 0 && (
        <p>Not enough months of trades in this batch for a {data.look}-month look back.</p>
      )}
      {data && data.months.length > 0 && (
        <>
          <div className="mb-3 flex flex-wrap gap-6">
            <div>
              Yearly return, rotating<Explain text="Yearly return if you had switched each month as described, chaining the monthly results." />
              <br /><Num value={data.cagr_pct} kind="pct" colored />
            </div>
            <div>
              Best single strategy<Explain text={`Yearly return of the one strategy that did best over the same months${data.vs_best_single ? ` (${data.vs_best_single.name})` : ""}. Picked with hindsight, so it is hard to beat.`} />
              <br /><Num value={data.vs_best_single?.cagr_pct} kind="pct" colored />
            </div>
            <div>
              Average of all strategies<Explain text="Yearly return of holding every strategy in the batch equally over the same months." />
              <br /><Num value={data.vs_average} kind="pct" colored />
            </div>
            <div>
              Winning months<Explain text="Share of months in which the rotation made money." />
              <br /><Num value={data.win_months_pct} kind="pct" digits={0} />
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th className="text-left">Month</th>
                  <th className="text-left">Strategies held<Explain text="The strategies that scored best over the previous months. Blank means none had enough trades, so the month is counted as 0%." /></th>
                  <th className="text-right">Return<Explain text="Average result of the held strategies' trades that closed this month, in percent." /></th>
                </tr>
              </thead>
              <tbody>
                {data.months.map((m) => (
                  <tr key={m.month}>
                    <td>{m.month}</td>
                    <td>{m.picked.join(", ")}</td>
                    <td className="text-right"><Num value={m.ret_pct} kind="pct" colored /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="disclaimer">Educational, rules-based output from public data. Not investment advice.</p>
    </Card>
  );
}

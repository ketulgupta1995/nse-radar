import type { BacktestProfile } from "../../api/types";
import { Card } from "@/components/ui/card";
import Explain from "../Explain";
import Num from "../Num";

const GROUPS: { key: string; title: string; explain: string }[] = [
  { key: "trend", title: "Stock trend when bought", explain: "Was the stock's price above or below its 200-day average on the day before it was bought? Above means it was already in an uptrend." },
  { key: "volatility", title: "How jumpy the stock was", explain: "Typical daily move as a share of price (ATR %), split into the calmest, middle and jumpiest third of this test's trades." },
  { key: "strength", title: "Stock vs the market (3 months)", explain: "How far the stock had beaten or lagged the Nifty 500 over the previous 63 trading days, split into thirds. High means it was a recent leader." },
  { key: "market", title: "Market trend when bought", explain: "Was the Nifty 500 above or below its 200-day average when the trade was taken? Below means a weak market." },
  { key: "price", title: "Share price (₹)", explain: "The price band the stock was in when bought." },
  { key: "industry", title: "Industry (top 10 by trades)", explain: "The ten industries this strategy traded most." },
];

const LABEL: Record<string, string> = { above: "Above average", below: "Below average", low: "Low", mid: "Middle", high: "High", unknown: "Not known" };
const COLS: [string, string][] = [
  ["Trades", "How many trades were taken in this kind of situation. Trust buckets with many trades; ones with only a few are mostly luck."],
  ["Winning", "Share of those trades that made money."],
  ["Average profit", "Average profit or loss per trade, after costs."],
  ["Total profit (₹)", "All profit and loss from these trades added together."],
];

export default function ProfileTab({ profile }: { profile: BacktestProfile }) {
  return (
    <div data-testid="profile-tab">
      <p className="text-muted-foreground">
        How the trades did, by the kind of stock and market they were bought in. Trust buckets with many trades; ones with only a few trades say very little.
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        {GROUPS.filter((g) => Object.keys(profile[g.key] ?? {}).length > 0).map((g) => (
          <Card key={g.key} className="min-w-0 overflow-x-auto">
            <h3>
              {g.title}
              <Explain text={g.explain} />
            </h3>
            <table className="w-full">
              <thead>
                <tr>
                  <th className="text-left">Group</th>
                  {COLS.map(([c, e]) => (
                    <th key={c} className="text-right">
                      {c}
                      <Explain text={e} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {Object.entries(profile[g.key]).map(([name, b]) => (
                  <tr key={name}>
                    <td>{LABEL[name] ?? name}</td>
                    <td className="text-right"><Num value={b.n} /></td>
                    <td className="text-right"><Num value={b.win_rate} kind="pct" digits={0} /></td>
                    <td className="text-right"><Num value={b.avg_pct} kind="pct" colored /></td>
                    <td className="text-right"><Num value={b.total_pnl} kind="inr" colored /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        ))}
      </div>
      <p className="disclaimer">Educational, rules-based output from public data. Not investment advice.</p>
    </div>
  );
}

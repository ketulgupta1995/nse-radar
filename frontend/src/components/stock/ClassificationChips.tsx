import type { Classification } from "../../api/types";
import Explain from "../Explain";
import { Badge } from "@/components/ui/badge";

const LEVELS = [
  ["macro", "Economy area"],
  ["sector", "Sector"],
  ["industry", "Industry"],
  ["basic_industry", "Business"],
] as const;

/** NSE's four-level grouping as small chips; renders nothing when there is no classification. */
export default function ClassificationChips({ value }: { value?: Classification | null }) {
  if (!value) return null;
  const chips = LEVELS.filter(([k]) => value[k]);
  if (chips.length === 0) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-testid="classification">
      {chips.map(([k, label]) => (
        <Badge key={k} title={label}>
          {value[k]}
        </Badge>
      ))}
      <Explain text="NSE's own grouping: from the broad economy area down to the exact business." />
    </span>
  );
}

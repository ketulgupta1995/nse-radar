import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api } from "../api/client";
import type { PriorityResponse, SourceInfo } from "../api/types";
import CoveragePanel from "../components/sources/CoveragePanel";
import PriorityPanel from "../components/sources/PriorityPanel";
import SourceCard from "../components/sources/SourceCard";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { invalidate, useApi } from "@/lib/query";
import { useIsPhone } from "@/lib/useIsPhone";

export default function Sources() {
  const srcQ = useApi<SourceInfo[]>("/sources");
  const priQ = useApi<PriorityResponse>("/sources/priority");
  const [actError, setActError] = useState<string | null>(null);
  const phone = useIsPhone();
  const [coverageKey, setCoverageKey] = useState(0);
  const sources = srcQ.data ?? [];
  const priority = priQ.data ?? null;
  const loadError = srcQ.error ?? priQ.error;
  const error = actError ?? (loadError ? (loadError instanceof ApiError ? loadError.message : String(loadError)) : null);
  const qc = useQueryClient();
  const load = () => invalidate("/sources", qc);

  async function act(fn: () => Promise<unknown>, done?: string) {
    try {
      await fn();
      setActError(null);
      if (done) toast.success(done);
    } catch (e) {
      setActError(e instanceof ApiError ? e.message : String(e));
    }
    setCoverageKey((k) => k + 1);
    await load();
  }

  const labels = Object.fromEntries(sources.map((s) => [s.name, s.label]));

  return (
    <div>
      <h2>Sources</h2>
      <p className="muted">
        Where the data comes from. Switch a source off to stop using it; set the order below to choose which one wins.
      </p>
      {error && <p className="neg">{error}</p>}
      <div className={phone ? "my-4 flex flex-col gap-4" : "my-4 grid grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-4"}>
        {sources.length === 0 && !error && <Skeleton className="h-32" />}
        {sources.map((s) => (
          <SourceCard
            key={s.name}
            source={s}
            onToggle={(enabled) => act(() => api.put(`/sources/${s.name}`, { enabled }), `${s.label} ${enabled ? "enabled" : "disabled"}.`)}
            onSecrets={(values) => act(() => api.put(`/sources/${s.name}/secrets`, values), `Saved settings for ${s.label}.`)}
          />
        ))}
      </div>
      {priority && (
        <PriorityPanel
          priority={priority}
          labels={labels}
          onSave={(cap, names) => act(() => api.put("/sources/priority", { [cap]: names }), "Source order saved.")}
        />
      )}
      <CoveragePanel labels={labels} refreshKey={coverageKey} />
    </div>
  );
}

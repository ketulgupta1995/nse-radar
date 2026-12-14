import { QueryClient, useQuery, type UseQueryOptions } from "@tanstack/react-query";
import { ApiError, api } from "../api/client";

/** Never retry a 401 (the login flow handles it); retry anything else once. */
function retry(failures: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status === 401) return false;
  return failures < 1;
}

/** A fresh client with the app's defaults (tests make their own so caches don't leak between them). */
export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { staleTime: 60_000, gcTime: 24 * 60 * 60_000, refetchOnWindowFocus: true, retry },
    },
  });
}

export const queryClient = makeQueryClient();

/** For lists that change only when you edit them (strategies, sources, indicator names): a write there
 * calls `invalidate`, which refetches regardless, so an hour of freshness costs nothing in accuracy. */
export const CATALOGUE = { staleTime: 60 * 60_000 } as const;

type Opts<T> = Omit<UseQueryOptions<T, Error, T, readonly [string]>, "queryKey" | "queryFn">;

/** GET `path` through the shared cache, keyed by the path. `null` waits (no request). */
export function useApi<T>(path: string | null, opts?: Opts<T>) {
  return useQuery<T, Error, T, readonly [string]>({
    ...opts,
    queryKey: [path ?? ""],
    queryFn: () => api.get<T>(path as string),
    enabled: path === null ? false : (opts?.enabled ?? true),
  });
}

/** Refetch every cached path that starts with `prefix` (e.g. "/watchlist" also matches "/watchlist/TCS"). */
export function invalidate(prefix: string, client: QueryClient = queryClient): Promise<void> {
  return client.invalidateQueries({
    predicate: (q) => typeof q.queryKey[0] === "string" && q.queryKey[0].startsWith(prefix),
  });
}

import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { ApiError, api } from "../api/client";
import { invalidate, makeQueryClient, queryClient, useApi } from "../lib/query";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function Show({ id }: { id: string }) {
  const { data } = useApi<{ n: number }>("/thing");
  return <span data-testid={id}>{data ? data.n : "…"}</span>;
}

test("two components with the same path share one request; invalidate refetches", async () => {
  const get = vi.spyOn(api, "get").mockResolvedValueOnce({ n: 1 } as never).mockResolvedValue({ n: 2 } as never);
  const client = makeQueryClient();
  render(
    <QueryClientProvider client={client}>
      <Show id="a" />
      <Show id="b" />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.getByTestId("a").textContent).toBe("1"));
  expect(screen.getByTestId("b").textContent).toBe("1");
  expect(get).toHaveBeenCalledTimes(1);
  await act(async () => {
    await invalidate("/thi", client);
  });
  await waitFor(() => expect(screen.getByTestId("a").textContent).toBe("2"));
  expect(get).toHaveBeenCalledTimes(2);
});

test("a null path makes no request", () => {
  const get = vi.spyOn(api, "get");
  function Wait() {
    useApi<unknown>(null);
    return null;
  }
  render(<QueryClientProvider client={makeQueryClient()}><Wait /></QueryClientProvider>);
  expect(get).not.toHaveBeenCalled();
});

test("defaults: 60 s fresh, kept a day (the saved copy lives as long), refetch on focus", () => {
  const d = queryClient.getDefaultOptions().queries!;
  expect(d.staleTime).toBe(60_000);
  expect(d.gcTime).toBe(86_400_000);
  expect(d.refetchOnWindowFocus).toBe(true);
});

test("a 401 is never retried; another error is retried once", async () => {
  const retry = queryClient.getDefaultOptions().queries!.retry as (n: number, e: unknown) => boolean;
  expect(retry(0, new ApiError(401, "login required"))).toBe(false);
  expect(retry(0, new ApiError(500, "boom"))).toBe(true);
  expect(retry(1, new ApiError(500, "boom"))).toBe(false);
});

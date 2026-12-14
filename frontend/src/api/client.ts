import { clearSavedCache } from "../lib/persist";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: { Accept: "application/json" } };
  if (body !== undefined) {
    init.headers = { ...init.headers, "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const res = await fetch(`/api${path}`, init);
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    let message = res.statusText || `HTTP ${res.status}`;
    if (data && typeof data === "object" && "detail" in data) {
      const d = (data as { detail: unknown }).detail;
      message = typeof d === "string" ? d : JSON.stringify(d);
    } else if (typeof data === "string" && data) {
      message = data;
    }
    if (res.status === 401 && message === "login required") goToLogin();
    throw new ApiError(res.status, message);
  }
  return data as T;
}

/** Full-page navigation; an object so tests can spy on it (jsdom's location can't be replaced). */
export const browser = { go: (url: string): void => window.location.assign(url) };

/** Send the browser to the login page, remembering where it was going (SPEC §17.5). */
function goToLogin(): void {
  clearSavedCache();
  const { pathname, search } = window.location;
  if (pathname === "/login") return;
  browser.go(`/login?next=${encodeURIComponent(pathname + search)}`);
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  del: <T>(path: string) => request<T>("DELETE", path),
};

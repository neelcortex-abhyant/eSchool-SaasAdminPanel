/**
 * Client for FastAPI `/api/v1/*` (Nitish's backend on HostDzire, shared Neon database).
 * Auth uses Bearer access tokens from localStorage — not legacy `/api/admin` cookies.
 */

/** The backend (Nitish's FastAPI on HostDzire since 29 Nov 2026; it was on Render before). */
export const BACKEND_ORIGIN = "https://api.instituteera.com";
export const DEFAULT_V1_API = `${BACKEND_ORIGIN}/api/v1`;

export const TOKEN_KEY = "v1_access_token";
export const SESSION_COOKIE = "v1_session";

/** Message for a request that never reached the server. */
export const NETWORK_ERROR = "Can't reach the server. Check your connection and try again.";

/** Message for a request the server didn't answer in time (Render can take over a minute to wake). */
export const TIMEOUT_ERROR = "The server is taking too long to answer. It may be starting up; please try again in a few seconds.";

/**
 * How long a request may wait before the panel gives up and says so. Longer than a Render cold
 * start (about 85 s); uploads have no limit. Sign-in passes a shorter one (see LoginForm).
 */
export const DEFAULT_TIMEOUT_MS = 90_000;

/** Extra per-request options for api(). */
export type ApiOptions = RequestInit & { timeoutMs?: number };

/** Fired on window when the API refuses the saved token (see fetchApi). */
export const SESSION_EXPIRED_EVENT = "v1:session-expired";

/** Visible on /login so we can confirm which build Netlify is serving. */
export const CLIENT_BUILD = "2026-10-06-netlify-direct-v2";

export type ApiResult<T> = {
  ok: boolean;
  status: number;
  data: T;
};

function resolveApiBase(): string {
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    // Always call the backend directly from Netlify — never the broken same-origin function proxy.
    if (host.endsWith("netlify.app") || host.endsWith("netlify.com")) {
      return DEFAULT_V1_API;
    }
  }
  const fromEnv = (process.env.NEXT_PUBLIC_ADMIN_API_URL || "/api/v1").replace(/\/$/, "");
  // A relative base keeps using the same-origin proxy (local `next start`).
  if (fromEnv === "/api/v1" && process.env.NODE_ENV === "production") {
    // Local `next start` keeps the relative proxy; only Netlify hosts above call the backend directly.
    return fromEnv;
  }
  return fromEnv;
}

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

/** Max-Age for the session cookie: until the token's expiry, else 7 days (the backend's default). */
export function sessionMaxAge(expiresAt?: string | null, now = Date.now()): number {
  const until = expiresAt ? Date.parse(expiresAt) : NaN;
  return Number.isFinite(until) ? Math.max(0, Math.floor((until - now) / 1000)) : 7 * 24 * 60 * 60;
}

export function setSession(accessToken: string, expiresAt?: string | null): void {
  window.localStorage.setItem(TOKEN_KEY, accessToken);
  // Middleware cannot read localStorage; set a presence cookie for route guards. It lasts as
  // long as the token, so a refresh, a new tab or a browser restart stays signed in.
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${SESSION_COOKIE}=1; Path=/; Max-Age=${sessionMaxAge(expiresAt)}; SameSite=Lax${secure}`;
}

/**
 * Starts waking the backend (Render sleeps when idle and can take over a minute to start), so
 * it's ready by the time someone has typed their password. Fire-and-forget; errors are ignored.
 */
export function warmUpServer(): void {
  if (typeof window === "undefined") return;
  const base = resolveApiBase();
  if (!/^https?:\/\//.test(base)) return;
  const origin = base.replace(/\/api\/v1$/, "");
  fetch(`${origin}/health/ready`, { method: "GET", mode: "no-cors", cache: "no-store" }).catch(() => undefined);
}

export function clearSession(): void {
  getCache.clear();
  window.localStorage.removeItem(TOKEN_KEY);
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${SESSION_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax${secure}`;
}

async function fetchApi<T>(url: string, { timeoutMs = DEFAULT_TIMEOUT_MS, ...options }: ApiOptions): Promise<ApiResult<T>> {
  const headers = new Headers(options.headers || {});

  // FormData sets its own multipart Content-Type with the boundary.
  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  const token = getAccessToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  // Every request ends: a slow server (a cold start) is cut off with a clear message.
  const controller = new AbortController();
  const limit = options.body instanceof FormData ? 0 : timeoutMs;
  const timer = limit > 0 ? setTimeout(() => controller.abort(), limit) : undefined;
  let response: Response;
  try {
    response = await fetch(url, {
      ...options,
      signal: options.signal ?? controller.signal,
      // Bearer auth only — avoid credentialed CORS failures against Render from Netlify.
      credentials: "same-origin",
      headers,
    });
  } catch {
    // Offline, DNS or CORS failure, or the timeout: answer like any other failed request
    // (status 0) so pages show their error state instead of waiting forever.
    return { ok: false, status: 0, data: { detail: controller.signal.aborted ? TIMEOUT_ERROR : NETWORK_ERROR } as T };
  } finally {
    if (timer) clearTimeout(timer);
  }

  // A signed-in request refused with 401 means the token expired or was revoked; the shell
  // listens for this and sends the user to sign in again. Sign-in itself answers 401 for a
  // wrong password, so /auth/ routes are left out.
  if (response.status === 401 && token && typeof window !== "undefined" && !/\/auth\/(login|register|forgot|reset)/.test(url)) {
    window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
  }

  if (response.status === 204) {
    return { ok: response.ok, status: response.status, data: {} as T };
  }

  const data = (await response.json().catch(() => ({}))) as T;
  return { ok: response.ok, status: response.status, data };
}

export function apiUrl(path: string): string {
  const suffix = path.startsWith("/") ? path : `/${path}`;
  return `${resolveApiBase()}${suffix}`;
}

/**
 * Short-lived cache for successful GETs, shared by every page and component. Lookups such as
 * sessions, classes, sections, subjects and teachers are read by many dropdowns and lists at
 * once; identical requests made at the same time share one network call, and repeats within
 * GET_CACHE_MS reuse the answer. Any POST, PATCH, PUT or DELETE (and sign-out) clears it, so a
 * page always reads fresh data after a change.
 */
const GET_CACHE_MS = 30_000;
const getCache = new Map<string, { at: number; promise: Promise<ApiResult<unknown>> }>();

export function invalidateApiCache(): void {
  getCache.clear();
}

function copy<T>(result: ApiResult<T>): ApiResult<T> {
  // Callers may change the objects they get back; each one gets its own copy.
  return { ...result, data: typeof structuredClone === "function" ? structuredClone(result.data) : JSON.parse(JSON.stringify(result.data)) };
}

export async function api<T = Record<string, unknown>>(
  path: string,
  options: ApiOptions = {},
): Promise<ApiResult<T>> {
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET" || options.body || typeof window === "undefined") {
    if (method !== "GET") invalidateApiCache();
    return send<T>(path, options);
  }
  const key = `${getAccessToken() ?? ""} ${path}`;
  const hit = getCache.get(key);
  if (hit && Date.now() - hit.at < GET_CACHE_MS) return copy((await hit.promise) as ApiResult<T>);
  const promise = send<T>(path, options);
  getCache.set(key, { at: Date.now(), promise: promise as Promise<ApiResult<unknown>> });
  const result = await promise;
  // Only successful answers are kept; errors are retried on the next call.
  if (!result.ok && getCache.get(key)?.promise === promise) getCache.delete(key);
  return copy(result);
}

async function send<T>(path: string, options: ApiOptions): Promise<ApiResult<T>> {
  const suffix = path.startsWith("/") ? path : `/${path}`;
  const base = resolveApiBase();
  const primary = await fetchApi<T>(`${base}${suffix}`, options);

  // If the same-origin proxy fails, retry once against the backend directly. The Docker image turns
  // this off: there, the retry would send QA requests (and their tokens) to the public API.
  if (
    process.env.NEXT_PUBLIC_DIRECT_API_FALLBACK !== "off" &&
    primary.status >= 500 &&
    base !== DEFAULT_V1_API &&
    typeof window !== "undefined"
  ) {
    return fetchApi<T>(`${DEFAULT_V1_API}${suffix}`, options);
  }

  return primary;
}

/**
 * Fetches a file the API serves only to signed-in users (photos, document downloads) and
 * returns a blob: URL the browser can show or open. Revoke it when it's no longer needed.
 */
export async function apiBlobUrl(path: string, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<string> {
  const headers = new Headers();
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const controller = new AbortController();
  const timer = timeoutMs > 0 ? setTimeout(() => controller.abort(), timeoutMs) : undefined;
  let response: Response;
  try {
    response = await fetch(apiUrl(path), { headers, credentials: "same-origin", signal: controller.signal });
  } catch {
    throw new Error(controller.signal.aborted ? TIMEOUT_ERROR : NETWORK_ERROR);
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (!response.ok) {
    let detail = `File request failed (${response.status})`;
    try {
      const data = (await response.clone().json()) as { detail?: unknown; message?: unknown };
      if (typeof data.detail === "string" && data.detail.trim()) detail = data.detail;
      else if (typeof data.message === "string" && data.message.trim()) detail = data.message;
    } catch {
      // Keep the status message when the error body isn't JSON.
    }
    throw new Error(detail);
  }
  const blob = await response.blob();
  const type = (response.headers.get("content-type") || blob.type || "").toLowerCase();
  if (type.includes("json") || type.includes("text/html")) {
    throw new Error("The server did not return a file.");
  }
  return URL.createObjectURL(blob);
}

let meRequest: { token: string | null; promise: Promise<ApiResult<unknown>> } | null = null;

/**
 * `/auth/me` shared by the shell and the page that mount together, so a page load makes
 * one profile request instead of two. The cached promise is dropped after it settles.
 */
export function getMe<T>(): Promise<ApiResult<T>> {
  const token = getAccessToken();
  if (!meRequest || meRequest.token !== token) {
    const promise = api<T>("/auth/me") as Promise<ApiResult<unknown>>;
    meRequest = { token, promise };
    const clear = () => {
      setTimeout(() => {
        if (meRequest?.promise === promise) meRequest = null;
      }, 2000);
    };
    promise.then(clear, clear);
  }
  return meRequest.promise as Promise<ApiResult<T>>;
}

export function apiErrorMessage(data: unknown, fallback = "Request failed."): string {
  if (!data || typeof data !== "object") return fallback;
  const record = data as Record<string, unknown>;
  if (typeof record.detail === "string") return record.detail;
  if (Array.isArray(record.detail)) {
    const first = record.detail.find((item) => item && typeof item === "object" && typeof (item as { msg?: unknown }).msg === "string") as
      | { msg: string }
      | undefined;
    if (first) return first.msg.replace(/^Value error,\s*/i, "");
  }
  if (typeof record.message === "string") return record.message;
  return fallback;
}

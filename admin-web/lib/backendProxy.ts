import { NextRequest, NextResponse } from "next/server";

/**
 * Forward browser same-origin /api/* calls to FastAPI (BACKEND_URL).
 * Used on Netlify where next.config rewrites to an external host are unreliable
 * and BACKEND_URL must be read at runtime (not only at build time).
 */
const PROXY_TIMEOUT_MS = 25_000;

export async function proxyToBackend(
  request: NextRequest,
  segments: string[],
  apiPrefix: "/api/v1" | "/api/admin" | "/api",
): Promise<NextResponse> {
  const backend = (
    process.env.BACKEND_URL ||
    process.env.NEXT_PUBLIC_BACKEND_URL ||
    (process.env.NODE_ENV === "production"
      ? "https://eschool-backend-8322.onrender.com"
      : "http://127.0.0.1:8001")
  ).replace(/\/$/, "");
  const path = segments.map(encodeURIComponent).join("/");
  const target = `${backend}${apiPrefix}/${path}${request.nextUrl.search}`;

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  const authorization = request.headers.get("authorization");
  if (authorization) headers.set("authorization", authorization);
  const cookie = request.headers.get("cookie");
  if (cookie) headers.set("cookie", cookie);
  // The student/parent (mobile) API identifies the school by this header.
  const schoolCode = request.headers.get("school-code");
  if (schoolCode) headers.set("school-code", schoolCode);
  const accept = request.headers.get("accept");
  if (accept) headers.set("accept", accept);
  // The visitor's address, so the backend limits sign-in attempts per person, not per proxy.
  const forwarded = [request.headers.get("x-forwarded-for"), request.headers.get("x-nf-client-connection-ip")].filter(Boolean).join(", ");
  if (forwarded) headers.set("x-forwarded-for", forwarded);

  const init: RequestInit = {
    method: request.method,
    headers,
    redirect: "manual",
  };

  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = await request.arrayBuffer();
  }

  // Answer before the platform kills the function (Netlify allows about 26 s), so the browser
  // never waits on a request that will never finish.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROXY_TIMEOUT_MS);
  let upstream: Response;
  try {
    upstream = await fetch(target, { ...init, signal: controller.signal });
  } catch (error) {
    if (controller.signal.aborted) {
      return NextResponse.json({ detail: "The server is starting up. Please try again in a few seconds." }, { status: 504 });
    }
    const message = error instanceof Error ? error.message : String(error);
    return NextResponse.json(
      {
        detail: `Cannot reach backend at ${backend}${apiPrefix}. Set BACKEND_URL on Netlify. (${message})`,
      },
      { status: 502 },
    );
  } finally {
    clearTimeout(timer);
  }

  const out = new Headers();
  const upstreamType = upstream.headers.get("content-type");
  if (upstreamType) out.set("content-type", upstreamType);

  // Node fetch may expose getSetCookie(); fall back to header when present.
  const anyHeaders = upstream.headers as Headers & { getSetCookie?: () => string[] };
  if (typeof anyHeaders.getSetCookie === "function") {
    for (const value of anyHeaders.getSetCookie()) {
      out.append("set-cookie", value);
    }
  } else {
    const setCookie = upstream.headers.get("set-cookie");
    if (setCookie) out.set("set-cookie", setCookie);
  }

  const body = await upstream.arrayBuffer();
  return new NextResponse(body, { status: upstream.status, headers: out });
}

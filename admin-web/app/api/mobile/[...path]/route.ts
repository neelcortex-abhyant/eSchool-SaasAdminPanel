import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/backendProxy";

/** Same-origin pass-through to the backend's mobile API (/api/...), used by the student portal when
 * NEXT_PUBLIC_PORTAL_API_URL=/api/mobile (hosts the backend's CORS doesn't list, such as localhost). */
type Ctx = { params: Promise<{ path: string[] }> };

async function handle(request: NextRequest, ctx: Ctx) {
  const { path } = await ctx.params;
  return proxyToBackend(request, path ?? [], "/api");
}

export const GET = handle;
export const POST = handle;

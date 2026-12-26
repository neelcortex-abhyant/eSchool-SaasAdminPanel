import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

/** The commit this frontend image was built from. Deployments check it, as they check /health on the backend. */
export function GET() {
  return NextResponse.json(
    { status: "ok", release_git_sha: process.env.RELEASE_GIT_SHA || null },
    { headers: { "Cache-Control": "no-store" } },
  );
}

import { NextResponse } from "next/server";
import { contentTypeFor, readLogo } from "@/lib/schoolLogoStore";

type Ctx = { params: Promise<{ name: string }> };

export async function GET(_request: Request, ctx: Ctx) {
  const { name } = await ctx.params;
  let bytes = await readLogo(name);
  if (!bytes) {
    const backend = (process.env.BACKEND_URL || process.env.NEXT_PUBLIC_BACKEND_URL || "").replace(/\/$/, "");
    if (backend) {
      try {
        const upstream = await fetch(`${backend}/api/v1/public/schools/logos/${encodeURIComponent(name)}`);
        if (upstream.ok) bytes = Buffer.from(await upstream.arrayBuffer());
      } catch {
        bytes = null;
      }
    }
  }
  if (!bytes) {
    return NextResponse.json({ detail: "Logo not found" }, { status: 404 });
  }
  return new NextResponse(new Uint8Array(bytes), {
    status: 200,
    headers: {
      "Content-Type": contentTypeFor(name),
      "Cache-Control": "public, max-age=86400",
    },
  });
}

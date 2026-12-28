import { NextRequest, NextResponse } from "next/server";
import { MAX_LOGO_BYTES, saveLogo, sniffImage } from "@/lib/schoolLogoStore";

const WINDOW_MS = 60 * 60 * 1000;
const MAX_UPLOADS = 20;
const uploads = new Map<string, number[]>();

function tooMany(request: NextRequest): boolean {
  const forwarded = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  const ip = forwarded || "local";
  const now = Date.now();
  const recent = (uploads.get(ip) || []).filter((at) => now - at < WINDOW_MS);
  if (recent.length >= MAX_UPLOADS) {
    uploads.set(ip, recent);
    return true;
  }
  recent.push(now);
  uploads.set(ip, recent);
  return false;
}

export async function POST(request: NextRequest) {
  if (tooMany(request)) {
    return NextResponse.json({ detail: "Too many logo uploads. Try again later." }, { status: 429 });
  }

  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return NextResponse.json({ detail: "Choose an image file." }, { status: 422 });
  }

  const file = form.get("file");
  if (!(file instanceof File)) {
    return NextResponse.json({ detail: "Choose an image file." }, { status: 422 });
  }
  if (file.size <= 0 || file.size > MAX_LOGO_BYTES) {
    return NextResponse.json({ detail: "Logo image must be 2 MB or smaller." }, { status: 422 });
  }

  const bytes = Buffer.from(await file.arrayBuffer());
  if (!sniffImage(bytes)) {
    return NextResponse.json({ detail: "Logo must be a PNG, JPEG, WEBP, or GIF image." }, { status: 422 });
  }
  const backend = (process.env.BACKEND_URL || process.env.NEXT_PUBLIC_BACKEND_URL || "").replace(/\/$/, "");
  const auth = request.headers.get("authorization");
  if (backend) {
    try {
      const forwarded = new FormData();
      forwarded.set("file", file);
      const headers = new Headers();
      const visitor = [request.headers.get("x-forwarded-for"), request.headers.get("x-nf-client-connection-ip")].filter(Boolean).join(", ");
      if (visitor) headers.set("x-forwarded-for", visitor);
      const upstream = await fetch(`${backend}/api/school-logos`, {
        method: "POST",
        headers,
        body: forwarded,
        cache: "no-store",
        signal: AbortSignal.timeout(25_000),
      });
      const data = (await upstream.json().catch(() => ({}))) as { logo?: string; detail?: unknown };
      if (upstream.ok && data.logo) return NextResponse.json({ logo: data.logo }, { status: 201 });
      if (upstream.status === 429) {
        return NextResponse.json({ detail: "Too many logo uploads. Try again later." }, { status: 429 });
      }
      if (upstream.status === 413 || upstream.status === 422) {
        return NextResponse.json(
          { detail: typeof data.detail === "string" ? data.detail : "The logo couldn't be uploaded. Choose a PNG, JPEG, WEBP, or GIF image up to 2 MB." },
          { status: upstream.status },
        );
      }
    } catch {
      // Use the existing storage when the new backend route is unavailable.
    }
    if (auth) {
      try {
        const forwarded = new FormData();
        forwarded.set("file", file);
        const upstream = await fetch(`${backend}/api/v1/school-admin/logos`, { method: "POST", headers: { Authorization: auth }, body: forwarded });
        const data = (await upstream.json().catch(() => ({}))) as { logo?: string; detail?: string };
        if (upstream.ok && data.logo) return NextResponse.json({ logo: data.logo }, { status: 201 });
      } catch {
        // Fall back to local disk when the API host is unreachable.
      }
    }
  }
  const saved = await saveLogo(bytes);
  if (!saved) {
    return NextResponse.json({ detail: "Logo must be a PNG, JPEG, WEBP, or GIF image." }, { status: 422 });
  }
  return NextResponse.json({ logo: saved.logo }, { status: 201 });
}

/** Turns a certificate verify path or token into the public page people can open. */
export function certificateVerifyToken(url: string | null | undefined): string | null {
  const text = (url ?? "").trim();
  if (!text) return null;
  const match = text.match(/\/(?:api\/v1\/public\/certificates\/verify|verify\/certificate)\/([^/?#]+)/i);
  if (match?.[1]) {
    try {
      return decodeURIComponent(match[1]);
    } catch {
      return match[1];
    }
  }
  return /^[A-Za-z0-9._-]{8,128}$/.test(text) ? text : null;
}

export function certificateVerifyPath(url: string | null | undefined): string | null {
  const token = certificateVerifyToken(url);
  return token ? `/verify/certificate/${encodeURIComponent(token)}` : null;
}

export function certificateVerifyHref(url: string | null | undefined, origin?: string): string | null {
  const path = certificateVerifyPath(url);
  if (!path) return url?.trim() || null;
  const base = (origin ?? (typeof window !== "undefined" ? window.location.origin : "")).replace(/\/$/, "");
  return base ? `${base}${path}` : path;
}

/**
 * NEXT_PUBLIC_DOMAINS_API_MODE:
 *   unset (default)  Live domain routes and public school lookup.
 *   "live"           Same as the default.
 *   "pending"        Hide custom-domain save until the platform turns sites on.
 *   "mock"           Sample schools (lib/domains/mock-sites.json) and browser-only registrations.
 */
export type DomainsMode = "live" | "mock" | "pending";

export function domainsMode(): DomainsMode {
  const value = (process.env.NEXT_PUBLIC_DOMAINS_API_MODE || "").trim().toLowerCase();
  return value === "mock" ? "mock" : value === "pending" ? "pending" : "live";
}

export function domainsLive(): boolean {
  return domainsMode() === "live";
}

export function domainsMock(): boolean {
  return domainsMode() === "mock";
}

import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function failingServer() {
  const calls: string[] = [];
  vi.stubGlobal("fetch", async (url: string) => {
    calls.push(String(url));
    return new Response("{}", { status: 500 });
  });
  return calls;
}

it("never resends a failed request to another server when the fallback is off", async () => {
  vi.stubEnv("NEXT_PUBLIC_DIRECT_API_FALLBACK", "off");
  const calls = failingServer();
  await api("/fallback-off", { method: "POST", body: "{}" });
  expect(calls).toEqual(["/api/v1/fallback-off"]);
});

it("keeps the fallback where it isn't turned off", async () => {
  const calls = failingServer();
  await api("/fallback-on", { method: "POST", body: "{}" });
  expect(calls).toEqual(["/api/v1/fallback-on", "https://api.instituteera.com/api/v1/fallback-on"]);
});

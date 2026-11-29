import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import LoginForm, { loginErrorMessage } from "@/app/login/LoginForm";
import AdminShell from "@/components/AdminShell";
import { api, invalidateApiCache, sessionMaxAge, setSession, TIMEOUT_ERROR, TOKEN_KEY } from "@/lib/api";
import { classAssignmentMessage, feeAssignmentCopy } from "@/lib/ops/feeCopy";
import { OPS_LIVE_NOTE } from "@/components/ops/notes";

const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => "/login",
  useRouter: () => ({ replace, push, refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/ops/lookups", async (original) => ({
  ...(await original<typeof import("@/lib/ops/lookups")>()),
  studentRef: async (id: number) => ({ student_id: id, student_name: "Diya Patel", admission_no: "ADM100", class_section_id: 1, class_name: "Class 5", section_name: "A", class_id: 5, session_year_id: 1 }),
}));

afterEach(cleanup);
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
beforeEach(() => {
  invalidateApiCache();
  window.localStorage.clear();
  document.cookie = "v1_session=; Path=/; Max-Age=0";
  push.mockReset();
  replace.mockReset();
});

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function fillAndSubmit() {
  fireEvent.change(screen.getByLabelText("Email address"), { target: { value: " qa@example.test " } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "not-a-real-password" } });
  fireEvent.click(screen.getByRole("button", { name: /Sign in/ }));
}

describe("P0: sign-in errors", () => {
  it("names each failure in words", () => {
    expect(loginErrorMessage(401, { detail: "Invalid credentials" })).toBe("Invalid email or password.");
    expect(loginErrorMessage(0, { detail: TIMEOUT_ERROR })).toBe(TIMEOUT_ERROR);
    expect(loginErrorMessage(422, { detail: [{ msg: "bad" }] })).toBe("Enter a valid email address and your password.");
    expect(loginErrorMessage(503, {})).toMatch(/sign-in service had a problem/);
    expect(loginErrorMessage(403, { detail: "Your school is awaiting approval." })).toBe("Your school is awaiting approval.");
    expect(loginErrorMessage(429, { detail: "Too many attempts. Try again in a minute." })).toMatch(/Too many attempts/);
  });
});

describe("P0: requests can't hang", () => {
  it("gives up after the time limit with the server-starting message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) => new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError"))))),
    );
    const result = await api("/auth/login", { method: "POST", body: "{}", timeoutMs: 20 });
    expect(result).toMatchObject({ ok: false, status: 0, data: { detail: TIMEOUT_ERROR } });
  });
});

describe("P0: the session survives a new tab and a refresh", () => {
  it("keeps the presence cookie until the token expires, or 7 days", () => {
    const now = Date.parse("2026-11-19T10:00:00Z");
    expect(sessionMaxAge("2026-11-19T12:00:00Z", now)).toBe(7200);
    expect(sessionMaxAge(null, now)).toBe(7 * 24 * 3600);
  });

  it("stores the token and sets the cookie the sign-in guard reads", () => {
    setSession("token-abc", new Date(Date.now() + 3_600_000).toISOString());
    expect(window.localStorage.getItem(TOKEN_KEY)).toBe("token-abc");
    expect(document.cookie).toContain("v1_session=1");
  });
});

describe("P0: no redirect loop", () => {
  it("sends a cookie-only session (no saved token) back to sign in, keeping the page", async () => {
    document.cookie = "v1_session=1; Path=/";
    vi.stubGlobal("fetch", vi.fn(async () => json(401, { detail: "Not authenticated" })));
    render(<AdminShell>page</AdminShell>);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login?expired=1&next=%2F"));
    expect(document.cookie).not.toContain("v1_session=1");
  });
});

describe("P0: the sign-in form", () => {
  it("sends one request however often Sign in is pressed, and opens the school panel", async () => {
    let finish: (response: Response) => void = () => undefined;
    const fetchMock = vi.fn((url: string) => (String(url).includes("/auth/login") ? new Promise<Response>((resolve) => { finish = resolve; }) : Promise.resolve(json(200, {}))));
    vi.stubGlobal("fetch", fetchMock);
    render(<LoginForm />);
    fillAndSubmit();
    fireEvent.submit(screen.getByRole("button", { name: /Signing in/ }).closest("form") as HTMLFormElement);
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/auth/login"))).toHaveLength(1);
    expect(JSON.parse(String((fetchMock.mock.calls.find(([url]) => String(url).includes("/auth/login")) as unknown as [string, RequestInit])[1].body)).email).toBe("qa@example.test");
    finish(json(200, { access_token: "t1", expires_at: new Date(Date.now() + 3_600_000).toISOString(), user: { role: "school_admin" } }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/school"));
    expect(window.localStorage.getItem(TOKEN_KEY)).toBe("t1");
  });

  it("stops the spinner and shows the reason when sign-in fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => (String(url).includes("/auth/login") ? json(401, { detail: "Invalid credentials" }) : json(200, {}))));
    render(<LoginForm />);
    fillAndSubmit();
    expect((await screen.findByRole("alert")).textContent).toContain("Invalid email or password.");
    expect(screen.getByRole("button", { name: "Sign in →" }).hasAttribute("disabled")).toBe(false);
    expect(screen.queryByText("Signing in…")).toBeNull();
  });

  it("stops the spinner when the server is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    render(<LoginForm />);
    fillAndSubmit();
    expect((await screen.findByRole("alert")).textContent).toContain("Can't reach the server");
    expect(screen.getByRole("button", { name: "Sign in →" }).hasAttribute("disabled")).toBe(false);
  });
});

describe("Fees: class structures reach enrolled students", () => {
  it("describes the server's rule (auto-assign on create, whole-class assign for later admissions)", () => {
    const copy = feeAssignmentCopy(true);
    expect(copy.page).toMatch(/assigned to every enrolled student/);
    expect(copy.classButton).toBe("Assign to whole class");
    expect(Object.values(copy).join(" ")).not.toMatch(/owe nothing until|only after it's assigned/);
    expect(OPS_LIVE_NOTE.fees).not.toMatch(/assign each class's structure/);
  });

  it("reports the server's counts after assigning to a class", () => {
    expect(classAssignmentMessage({ eligible_students: 30, created: 4, already_assigned: 26 })).toBe("Assigned to 4 students. 26 students already had it.");
    expect(classAssignmentMessage({ eligible_students: 1, created: 1, already_assigned: 0 })).toBe("Assigned to 1 student.");
    expect(classAssignmentMessage({ eligible_students: 12, created: 0, already_assigned: 12 })).toBe("All 12 students in the class already have this fee structure.");
    expect(classAssignmentMessage({ eligible_students: 0, created: 0, already_assigned: 0 })).toMatch(/No enrolled students/);
  });
});

describe("Round 5: Nitish's new routes (ae930c3)", () => {
  const demo = { name: "Asha", school_name: "Green Valley", email: "asha@school.example", phone: "+91 98765 43210", city: "", students: "", message: "" };

  it("treats a demo route that isn't set up yet (503) as unavailable, never as sent", async () => {
    const { submitDemoRequest } = await import("@/lib/marketing/demo");
    vi.stubGlobal("fetch", vi.fn(async () => json(503, { detail: "Demo requests are not available yet" })));
    expect(await submitDemoRequest(demo)).toEqual({ state: "unavailable" });
    vi.stubGlobal("fetch", vi.fn(async () => json(201, { id: 9 })));
    expect(await submitDemoRequest(demo)).toEqual({ state: "sent" });
  });

  it("edits a concession on the server with PATCH (kind, value, reason only)", async () => {
    const { liveFees } = await import("@/lib/ops/fees");
    window.localStorage.setItem(TOKEN_KEY, "t");
    const calls: { url: string; method: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const method = (init?.method || "GET").toUpperCase();
        calls.push({ url: String(url), method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
        if (method === "PATCH") return json(200, { id: 5, student_id: 200, structure_id: 7, kind: "amount", value: 500, reason: "Sibling" });
        if (String(url).includes("/fee-structures/7")) return json(200, { id: 7, name: "Class 5 annual fees", class_id: 5, session_year_id: 1, status: 1, amounts: [] });
        return json(200, { items: [], total: 0, page: 1, page_size: 50, id: 200, first_name: "Diya", last_name: "Patel" });
      }),
    );
    const saved = await liveFees.saveConcession({ student_id: 200, structure_id: 7, kind: "amount", value: 500, reason: " Sibling " }, 5);
    const patch = calls.find((c) => c.method === "PATCH");
    expect(patch?.url).toMatch(/\/school-admin\/fee-concessions\/5$/);
    expect(patch?.body).toEqual({ kind: "amount", value: 500, reason: "Sibling" });
    expect(saved).toMatchObject({ id: 5, structure_id: 7, kind: "amount", value: 500, reason: "Sibling" });
  });
});

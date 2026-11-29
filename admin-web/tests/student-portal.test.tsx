import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import PortalLogin from "@/components/portal/PortalLogin";
import {
  PORTAL_EXPIRED_EVENT,
  PORTAL_SESSION_KEY,
  TIMEOUT_MESSAGE,
  attendanceSummary,
  currentStudent,
  loadPortalSession,
  loginProblems,
  portalGet,
  portalLogin,
  savePortalSession,
  type PortalSession,
} from "@/lib/portal/api";

const push = vi.fn();
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => "/student/home",
  useRouter: () => ({ push, replace, refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const STUDENT = { id: 11, first_name: "Diya", last_name: "Patel", admission_no: "GR100", class_section: { id: 3, class: { id: 5, name: "Class 5" }, section: { id: 1, name: "A" } }, school: { id: 1, name: "QA Sunrise School", code: "QASUNRISE1" } };

function studentSession(): PortalSession {
  return { role: "student", token: "tok", schoolCode: "QASUNRISE1", student: STUDENT, parent: null, childId: null, signedInAt: "2026-11-28T00:00:00Z" };
}

afterEach(cleanup);
afterEach(() => vi.unstubAllGlobals());
beforeEach(() => {
  window.localStorage.clear();
  push.mockReset();
  replace.mockReset();
});

describe("portal sign-in (Nitish's /api/student/login and /api/parent/login)", () => {
  it("sends the form fields the backend reads, with the school code in capitals", async () => {
    const fetchMock = vi.fn(async () => json(200, { error: false, message: "User logged-in!", data: STUDENT, code: 200, token: "tok-1" }));
    vi.stubGlobal("fetch", fetchMock);
    const outcome = await portalLogin({ role: "student", schoolCode: " qasunrise1 ", login: " GR100 ", password: "secret-1" });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/api\/student\/login$/);
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/x-www-form-urlencoded");
    expect(Object.fromEntries(new URLSearchParams(String(init.body)))).toEqual({ school_code: "QASUNRISE1", gr_number: "GR100", password: "secret-1" });
    expect(outcome).toMatchObject({ ok: true, session: { role: "student", token: "tok-1", schoolCode: "QASUNRISE1" } });
  });

  it("signs a parent in with email and opens their first child", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { error: false, data: { id: 2, first_name: "Ravi", last_name: "Patel", children: [STUDENT, { ...STUDENT, id: 12, first_name: "Arjun" }] }, code: 200, token: "tok-p" })));
    const outcome = await portalLogin({ role: "parent", schoolCode: "QASUNRISE1", login: "ravi@example.com", password: "secret-1" });
    expect(outcome.ok).toBe(true);
    if (!outcome.ok) return;
    expect(outcome.session.childId).toBe(11);
    expect(currentStudent({ ...outcome.session, childId: 12 })?.first_name).toBe("Arjun");
  });

  it("turns the backend's refusals into plain messages", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { error: true, message: "Invalid Login Credentials", code: 101 })));
    expect(await portalLogin({ role: "student", schoolCode: "X1", login: "GR1", password: "p" })).toEqual({ ok: false, message: "Wrong school code, GR number/email or password." });
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { error: true, message: "your_account_has_been_deactivated_please_contact_admin", code: 103 })));
    expect(await portalLogin({ role: "parent", schoolCode: "X1", login: "a@b.co", password: "p" })).toEqual({ ok: false, message: "This account has been deactivated. Contact your school." });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    expect(await portalLogin({ role: "parent", schoolCode: "X1", login: "a@b.co", password: "p" })).toMatchObject({ ok: false, message: expect.stringMatching(/Can't reach the server/) });
  });

  it("checks the form before sending", () => {
    expect(loginProblems({ role: "student", schoolCode: "", login: "", password: "" })).toEqual({ schoolCode: "Enter your school code.", login: "Enter your GR number or email.", password: "Enter your password." });
    expect(loginProblems({ role: "student", schoolCode: "SCH-12", login: "GR1", password: "x" }).schoolCode).toMatch(/without spaces or dashes/);
    expect(loginProblems({ role: "parent", schoolCode: "SCH12", login: "ravi", password: "x" }).login).toBe("Enter a valid email address.");
  });

  it("sends one request however often Sign in is pressed, then opens the portal", async () => {
    let finish: (r: Response) => void = () => undefined;
    const fetchMock = vi.fn(() => new Promise<Response>((resolve) => { finish = resolve; }));
    vi.stubGlobal("fetch", fetchMock);
    render(<PortalLogin />);
    fireEvent.change(screen.getByLabelText("School code"), { target: { value: "qasunrise1" } });
    fireEvent.change(screen.getByLabelText("GR number or email"), { target: { value: "GR100" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret-1" } });
    const form = screen.getByRole("button", { name: /Sign in/ }).closest("form") as HTMLFormElement;
    fireEvent.submit(form);
    fireEvent.submit(form);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    finish(json(200, { error: false, data: STUDENT, code: 200, token: "tok-1" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/student/home"));
    expect(loadPortalSession()?.token).toBe("tok-1");
  });

  it("stops the spinner and shows why when sign-in fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { error: true, message: "Invalid Login Credentials", code: 101 })));
    render(<PortalLogin />);
    fireEvent.change(screen.getByLabelText("School code"), { target: { value: "QASUNRISE1" } });
    fireEvent.change(screen.getByLabelText("GR number or email"), { target: { value: "GR100" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign in/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("Wrong school code");
    expect(screen.getByRole("button", { name: "Sign in →" }).hasAttribute("disabled")).toBe(false);
  });
});

describe("portal requests", () => {
  it("sends the token and school code, and unwraps the backend's envelope", async () => {
    savePortalSession(studentSession());
    const fetchMock = vi.fn(async () => json(200, { error: false, message: "", data: [{ id: 1, name: "Unit test" }], code: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const result = await portalGet("/student/get-exam-list");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/api\/student\/get-exam-list$/);
    expect(init.headers).toMatchObject({ Authorization: "Bearer tok", "school-code": "QASUNRISE1" });
    expect(result).toEqual({ ok: true, data: [{ id: 1, name: "Unit test" }] });
  });

  it("passes plain JSON routes through (fees, homework)", async () => {
    savePortalSession(studentSession());
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { payable: 1200, paid: 600, outstanding: 600, assignments: [] })));
    expect(await portalGet("/student/fees/balance")).toEqual({ ok: true, data: { payable: 1200, paid: 600, outstanding: 600, assignments: [] } });
  });

  it("shows routes the backend hasn't ported yet as coming soon", async () => {
    savePortalSession(studentSession());
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { error: true, message: "Route not yet ported: GET /api/parent/timetable", data: null, code: 501, details: "contract-stub" })));
    expect(await portalGet("/parent/timetable")).toMatchObject({ ok: false, comingSoon: true });
  });

  it("ends the session when the server refuses the token", async () => {
    savePortalSession(studentSession());
    const heard = vi.fn();
    window.addEventListener(PORTAL_EXPIRED_EVENT, heard);
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { error: true, message: "Unauthenticated.", code: 401 })));
    const result = await portalGet("/student/subjects");
    window.removeEventListener(PORTAL_EXPIRED_EVENT, heard);
    expect(result).toMatchObject({ ok: false, status: 401 });
    expect(heard).toHaveBeenCalledTimes(1);
    expect(window.localStorage.getItem(PORTAL_SESSION_KEY)).toBeNull();
  });

  it("gives up on a server that never answers", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn((_u: string, init: RequestInit) => new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError"))))));
    const pending = portalLogin({ role: "student", schoolCode: "X1", login: "GR1", password: "p" });
    await vi.advanceTimersByTimeAsync(46_000);
    expect(await pending).toEqual({ ok: false, message: TIMEOUT_MESSAGE });
    vi.useRealTimers();
  });

  it("summarises attendance (1 present, 0 absent)", () => {
    expect(attendanceSummary([{ id: 1, date: "2026-11-02", type: 1 }, { id: 2, date: "2026-11-03", type: 0 }, { id: 3, date: "2026-11-04", type: 1 }, { id: 4, date: "2026-11-05", type: 1 }])).toEqual({ present: 3, absent: 1, marked: 4, percent: 75 });
    expect(attendanceSummary([]).percent).toBeNull();
  });
});

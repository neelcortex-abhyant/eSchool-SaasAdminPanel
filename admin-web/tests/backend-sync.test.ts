import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { invalidateApiCache } from "@/lib/api";
import { liveAttendance } from "@/lib/teaching/attendance";
import { liveHomework } from "@/lib/teaching/homework";
import { liveOffline } from "@/lib/teaching/offline";
import { listNotifications, sendNotification } from "@/lib/operations/notices";

vi.mock("@/lib/teaching/lookups", () => ({
  sectionMap: async () => new Map(),
  placementOf: async () => ({}),
  subjectName: async () => "",
  teacherName: async () => "",
}));

type Call = { path: string; search: URLSearchParams; method: string; body: unknown };
let calls: Call[] = [];
let handler: (call: Call) => { body: unknown; status?: number };

beforeEach(() => {
  calls = [];
  invalidateApiCache();
  window.localStorage.setItem("v1_access_token", "test-token");
  handler = () => ({ body: { items: [], total: 0 } });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const parsed = new URL(String(url), "http://localhost");
      const call = {
        path: parsed.pathname.replace(/^.*\/api\/v1/, ""),
        search: parsed.searchParams,
        method: init.method ?? "GET",
        body: typeof init.body === "string" ? JSON.parse(init.body) : undefined,
      };
      calls.push(call);
      const result = handler(call);
      return new Response(JSON.stringify(result.body), {
        status: result.status ?? 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const page = (items: unknown[]) => ({ body: { items, total: items.length, page: 1, page_size: 50 } });

describe("frontend integration with updated backend", () => {
  it("locks and unlocks attendance through the current lock routes", async () => {
    handler = (call) => {
      if (call.method === "GET" && call.path === "/school-admin/attendance-locks") {
        return page([{ id: 7, class_section_id: 3, date: "2026-12-01", locked: true }]);
      }
      return { body: { id: 7 } };
    };
    await liveAttendance.setLock(3, "2026-12-01", true, 2);
    expect(calls[0]).toMatchObject({
      method: "POST",
      path: "/school-admin/attendance-locks",
      body: { class_section_id: 3, date: "2026-12-01", session_year_id: 2 },
    });
    expect(await liveAttendance.locks(3, "2026-12-01")).toEqual([
      { id: 7, class_section_id: 3, date: "2026-12-01", locked: true },
    ]);
    await liveAttendance.setLock(3, "2026-12-01", false, 2);
    expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "/school-admin/attendance-locks/7" });
  });

  it("uses the previous lock routes on an older server", async () => {
    handler = (call) =>
      call.path === "/school-admin/attendance-locks"
        ? { body: { detail: "Not Found" }, status: 404 }
        : page([]);
    await liveAttendance.setLock(3, "2026-12-01", true, 2);
    expect(calls.at(-1)).toMatchObject({
      method: "POST",
      path: "/school-admin/academics/attendance-locks",
      body: { class_section_id: 3, date: "2026-12-01", locked: 1, session_year_id: 2 },
    });
  });

  it("filters attendance on the server and keeps the recorded class", async () => {
    handler = (call) =>
      call.path === "/school-admin/academics/attendances"
        ? page([{ id: 1, student_id: 8, student_name: "Asha", admission_no: "A8", class_section_id: 3, session_year_id: 2, type: 2, date: "2026-12-01" }])
        : page([]);
    const rows = await liveAttendance.records({ classId: 4, from: "2026-12-01", to: "2026-12-02" });
    const call = calls.find((item) => item.path === "/school-admin/academics/attendances")!;
    expect(call.search.get("class_id")).toBe("4");
    expect(call.search.get("from_date")).toBe("2026-12-01");
    expect(call.search.get("to_date")).toBe("2026-12-02");
    expect(rows[0]).toMatchObject({ student_name: "Asha", class_section_id: 3, status: "late" });
  });

  it("downloads only stored homework files using their original index", async () => {
    handler = () => ({
      body: {
        id: 5,
        attachments: [
          { original_filename: "missing.pdf", stored: false },
          { original_filename: "work.pdf", stored: true },
        ],
      },
    });
    const homework = await liveHomework.get(5);
    expect(homework.attachments.map((file) => file.url)).toEqual([null, "auth:/school-admin/homework/5/attachments/1"]);
    const submission = await liveHomework.evaluate(6, { marks: 5, grade: null, feedback: null });
    expect(submission.attachments[1].url).toBe("auth:/school-admin/homework-submissions/5/attachments/1");
  });

  it("sends notifications only to selected classes and refuses empty selections", async () => {
    handler = (call) =>
      call.path === "/school-admin/academics/summary"
        ? { body: { attendance_today: { present: 1, absent: 0, late: 0 } } }
        : { body: { id: 1 } };
    await expect(sendNotification({ title: "Test", body: "Hello", audience: ["parents"], class_section_ids: [] })).rejects.toBeTruthy();
    expect(calls).toHaveLength(0);
    await sendNotification({ title: "Test", body: "Hello", audience: ["parents"], class_section_ids: [3, 4] });
    expect(calls.at(-1)).toMatchObject({
      method: "POST",
      path: "/school-admin/notifications",
      body: { title: "Test", body: "Hello", status: 1, audience: ["parents"], class_section_ids: [3, 4] },
    });
    await sendNotification({ title: "Test", body: "Hello", audience: ["all"], user_ids: [11, 12] });
    expect(calls.at(-1)?.body).toEqual({ title: "Test", body: "Hello", status: 1, user_ids: [11, 12] });
  });

  it("does not send targeted notifications to an older server", async () => {
    handler = () => ({ body: { attendance_today: { present: 0, absent: 0 } } });
    await expect(sendNotification({ title: "Test", body: "Hello", audience: ["parents"], class_section_ids: [3] })).rejects.toThrow(/updated/);
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(0);
  });

  it("identifies notifications sent to specific recipients", async () => {
    handler = () => page([{ id: 1, title: "Fee reminder", audience: ["users"] }]);
    expect((await listNotifications())[0].specific_recipients).toBe(true);
  });

  it("reads withheld exam results", async () => {
    handler = (call) =>
      call.path.endsWith("/summary")
        ? { body: { passed_count: 1, failed_count: 0, withheld_count: 1 } }
        : page([{ id: 1, passed: false, result_status: "withheld" }]);
    expect((await liveOffline.results(1))[0].result_status).toBe("withheld");
    expect((await liveOffline.summary(1)).withheld_count).toBe(1);
  });
});

/**
 * Extra details for the school dashboard, from routes the admin pages already use:
 * who is on leave today (GET /school-admin/academics/leaves + students + staff directory), and the
 * latest announcements (GET /school-admin/announcements).
 */
import { listRows, staffDirectory } from "@/lib/extras/api";
import { listAnnouncements } from "@/lib/operations/notices";
import type { Announcement } from "@/lib/operations/types";
import { studentRefs } from "@/lib/ops/lookups";
import { num, optStr, str } from "@/lib/teaching/client";

export type DashboardLeave = {
  id: number;
  name: string;
  /** GR (admission) number for students, employee code for staff. */
  code: string;
  kind: "student" | "staff";
  /** Class and section for students, designation for staff. */
  group: string;
  type: string;
  reason: string;
  from_date: string;
  to_date: string;
  status: number;
};

/** Today's leaves (ids from the dashboard summary) with the person's name and ID. */
export async function dashboardLeaves(summaryItems: { id: number; reason: string | null; user_id?: number | null }[]): Promise<DashboardLeave[]> {
  if (summaryItems.length === 0) return [];
  const wanted = new Set(summaryItems.map((item) => item.id));
  const [rows, staff] = await Promise.all([listRows("/academics/leaves").catch(() => []), staffDirectory().catch(() => [])]);
  const mine = rows.filter((row) => wanted.has(num(row.id)));
  const studentIds = mine.map((row) => num(row.student_id)).filter((id) => id > 0);
  const students = await studentRefs(studentIds).catch(() => new Map());
  const byId = new Map(mine.map((row) => [num(row.id), row]));
  return summaryItems.map((item): DashboardLeave => {
    const row = byId.get(item.id);
    const studentId = row ? num(row.student_id) : 0;
    const userId = row ? num(row.user_id) : num(item.user_id);
    const student = studentId ? students.get(studentId) : undefined;
    const person = staff.find((entry) => entry.user_id === userId);
    const kind = studentId ? "student" : "staff";
    return {
      id: item.id,
      name: student?.student_name || person?.name || optStr(row?.student_name) || optStr(row?.user_name) || (studentId ? `Student #${studentId}` : `User #${userId}`),
      code: student?.admission_no ? `GR ${student.admission_no}` : person?.employee_code ? `Emp ${person.employee_code}` : studentId ? `ID ${studentId}` : userId ? `ID ${userId}` : "",
      kind,
      group: student ? [student.class_name, student.section_name].filter(Boolean).join(" ") : person?.designation ?? "",
      type: str(row?.leave_type) || "Leave",
      reason: str(row?.reason ?? item.reason) || "—",
      from_date: str(row?.from_date).slice(0, 10),
      to_date: str(row?.to_date).slice(0, 10),
      status: num(row?.status),
    };
  });
}

/** The newest published announcements for the dashboard. */
export async function dashboardAnnouncements(limit = 5): Promise<Announcement[]> {
  const rows = await listAnnouncements();
  return rows.filter((row) => row.status !== "draft").slice(0, limit);
}

export const LEAVE_STATUS_LABEL: Record<number, string> = { 0: "Pending", 1: "Approved", 2: "Rejected", 3: "Cancelled" };

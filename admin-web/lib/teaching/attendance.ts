/**
 * Student attendance.
 * Live: /school-admin/academics/attendances list, create, and PATCH corrections.
 * Types: 1 present, 0 absent, 2 late, 3 leave. Locks use /attendance-locks.
 */
import { listAll } from "@/lib/academics";
import { AcademicApiError } from "@/lib/academics/errors";
import { peopleService, type StudentRow } from "@/lib/people";
import { allPages, get, notAvailable, num, optStr, send, settleLimited, str } from "@/lib/teaching/client";
import { isLive } from "@/lib/teaching/mode";
import { conflict, db, delay, invalid, nextId, notFound, nowIso, save } from "@/lib/teaching/store";
import type { AttendanceLock, AttendanceMark, AttendanceQuery, AttendanceRecord, AttendanceStatus } from "@/lib/teaching/types";

export type MarkResult = { student_id: number; ok: boolean; skipped?: boolean; message?: string };

export interface AttendanceService {
  records(query?: AttendanceQuery): Promise<AttendanceRecord[]>;
  mark(sessionYearId: number, classSectionId: number, date: string, marks: AttendanceMark[]): Promise<MarkResult[]>;
  correct(id: number, status: AttendanceStatus, remark: string | null): Promise<AttendanceRecord>;
  locks(classSectionId: number, date?: string): Promise<AttendanceLock[]>;
  setLock(classSectionId: number, date: string, locked: boolean, sessionYearId?: number): Promise<void>;
}

export type AttendanceSupport = { leave: boolean; correction: boolean; locks: boolean };

export function attendanceSupport(): AttendanceSupport {
  return { leave: true, correction: true, locks: true };
}

export const STATUS_LABEL: Record<AttendanceStatus, string> = { present: "Present", absent: "Absent", late: "Late", leave: "Leave" };

function missingRoute(error: unknown): boolean {
  return error instanceof AcademicApiError && (error.status === 404 || error.status === 405 || error.status === 501);
}

const LIVE_TYPE: Record<AttendanceStatus, number> = { present: 1, absent: 0, late: 2, leave: 3 };

function statusFromType(type: unknown): AttendanceStatus {
  const value = num(type);
  return value === 1 ? "present" : value === 2 ? "late" : value === 3 ? "leave" : "absent";
}

async function students(sessionYearId?: number | "", classSectionId?: number | ""): Promise<StudentRow[]> {
  return listAll((page) => peopleService("students").listStudents({ page, pageSize: 50, sessionYearId, classSectionId }));
}

function inRange(record: { date: string }, query: AttendanceQuery) {
  return (!query.from || record.date >= query.from) && (!query.to || record.date <= query.to);
}

export const liveAttendance: AttendanceService = {
  async records(query = {}) {
    const [rows, roster] = await Promise.all([
      allPages(
        "/school-admin/academics/attendances",
        {
          class_section_id: query.classSectionId || undefined,
          class_id: query.classId || undefined,
          session_year_id: query.sessionYearId || undefined,
          student_id: query.studentId || undefined,
          from_date: query.from || undefined,
          to_date: query.to || undefined,
        },
        "Unable to load attendance.",
      ),
      students(query.sessionYearId, query.classSectionId),
    ]);
    const byId = new Map(roster.map((student) => [student.id, student]));
    return rows
      .map((row): AttendanceRecord | null => {
        const student = byId.get(num(row.student_id));
        if (!student && !optStr(row.student_name)) return null;
        return {
          id: num(row.id),
          student_id: num(row.student_id),
          student_name: optStr(row.student_name) ?? student?.name ?? "",
          admission_no: optStr(row.admission_no) ?? student?.admission_no ?? "",
          class_section_id: num(row.class_section_id) || student?.class_section_id || 0,
          session_year_id: num(row.session_year_id) || student?.session_year_id || 0,
          date: str(row.date).slice(0, 10),
          status: statusFromType(row.type),
          remark: optStr(row.remark),
          history: [],
        };
      })
      .filter((record): record is AttendanceRecord => record !== null)
      .filter((record) => (!query.studentId || record.student_id === query.studentId) && inRange(record, query));
  },
  async mark(sessionYearId, classSectionId, date, marks) {
    const existing = new Set((await liveAttendance.records({ sessionYearId, classSectionId, from: date, to: date })).map((record) => record.student_id));
    const tasks = marks.map((mark) => async (): Promise<MarkResult> => {
      if (existing.has(mark.student_id)) return { student_id: mark.student_id, ok: false, skipped: true, message: "Already marked for this date" };
      await send(
        "POST",
        "/school-admin/academics/attendances",
        { student_id: mark.student_id, class_section_id: classSectionId, session_year_id: sessionYearId, date, type: String(LIVE_TYPE[mark.status]), remark: mark.remark?.trim() || null },
        "Unable to save attendance.",
      );
      return { student_id: mark.student_id, ok: true };
    });
    const settled = await settleLimited(tasks, 4);
    return settled.map((result, index) =>
      result.ok ? result.value : { student_id: marks[index].student_id, ok: false, message: (result.error as Error)?.message ?? "Failed" },
    );
  },
  async correct(id, status, remark) {
    const row = await send<Record<string, unknown>>(
      "PATCH",
      `/school-admin/academics/attendances/${id}`,
      { type: LIVE_TYPE[status], remark: remark?.trim() || null },
      "Unable to correct attendance.",
    );
    return {
      id: num(row.id) || id,
      student_id: num(row.student_id),
      student_name: "",
      admission_no: "",
      class_section_id: num(row.class_section_id),
      session_year_id: num(row.session_year_id),
      date: str(row.date).slice(0, 10),
      status: statusFromType(row.type ?? LIVE_TYPE[status]),
      remark: optStr(row.remark) ?? remark,
      history: [],
    };
  },
  async locks(classSectionId, date) {
    try {
      const rows = await allPages(
        "/school-admin/attendance-locks",
        { class_section_id: classSectionId, from_date: date, to_date: date },
        "Unable to load attendance locks.",
      );
      return rows
        .filter((row) => row.locked !== false)
        .map((row) => ({
          id: num(row.id),
          class_section_id: num(row.class_section_id),
          date: str(row.date).slice(0, 10),
          locked: true,
        }));
    } catch (error) {
      if (missingRoute(error)) {
        try {
          const data = await get<{ items?: Record<string, unknown>[] }>(
            "/school-admin/academics/attendance-locks",
            { class_section_id: classSectionId },
            "Unable to load attendance locks.",
          );
          return (data.items ?? [])
            .filter((row) => row.locked !== false && (!date || str(row.date).slice(0, 10) === date))
            .map((row) => ({
              id: num(row.id),
              class_section_id: num(row.class_section_id),
              date: str(row.date).slice(0, 10),
              locked: true,
            }));
        } catch (legacy) {
          if (missingRoute(legacy)) return [];
          throw legacy;
        }
      }
      throw error;
    }
  },
  async setLock(classSectionId, date, locked, sessionYearId) {
    const failure = "Unable to change the attendance lock.";
    try {
      if (locked) {
        await send(
          "POST",
          "/school-admin/attendance-locks",
          { class_section_id: classSectionId, date, ...(sessionYearId ? { session_year_id: sessionYearId } : {}) },
          failure,
        );
        return;
      }
      const rows = await allPages(
        "/school-admin/attendance-locks",
        { class_section_id: classSectionId, from_date: date, to_date: date },
        failure,
      );
      for (const row of rows) {
        if (row.locked !== false && num(row.class_section_id) === classSectionId && str(row.date).slice(0, 10) === date) {
          await send("DELETE", `/school-admin/attendance-locks/${num(row.id)}`, undefined, failure);
        }
      }
    } catch (error) {
      if (!missingRoute(error)) throw error;
      await send(
        "POST",
        "/school-admin/academics/attendance-locks",
        { class_section_id: classSectionId, date, locked: locked ? 1 : 0, ...(sessionYearId ? { session_year_id: sessionYearId } : {}) },
        failure,
      );
    }
  },
};

// ---------- sample data ----------

function rows(): AttendanceRecord[] {
  return db().attendance as AttendanceRecord[];
}

function lockRows(): AttendanceLock[] {
  return db().locks as AttendanceLock[];
}

function isLocked(classSectionId: number, date: string) {
  return lockRows().some((lock) => lock.class_section_id === classSectionId && lock.date === date && lock.locked);
}

export const mockAttendance: AttendanceService = {
  async records(query = {}) {
    return delay(
      rows()
        .filter((row) => !query.sessionYearId || row.session_year_id === query.sessionYearId)
        .filter((row) => !query.classSectionId || row.class_section_id === query.classSectionId)
        .filter((row) => !query.studentId || row.student_id === query.studentId)
        .filter((row) => inRange(row, query)),
    );
  },
  async mark(sessionYearId, classSectionId, date, marks) {
    if (!date) invalid({ date: "Choose a date." });
    if (date > new Date().toISOString().slice(0, 10)) invalid({ date: "Attendance can't be marked for a future date." });
    if (isLocked(classSectionId, date)) conflict("Attendance for this section and date is locked. Unlock it before making changes.");
    const roster = new Map((await students(sessionYearId, classSectionId)).map((student) => [student.id, student]));
    const results: MarkResult[] = [];
    for (const mark of marks) {
      const student = roster.get(mark.student_id);
      const existing = rows().find((row) => row.student_id === mark.student_id && row.date === date);
      if (existing) {
        if (existing.status !== mark.status || (existing.remark ?? null) !== (mark.remark?.trim() || null)) {
          existing.history.unshift({ status: existing.status, remark: existing.remark, changed_at: nowIso() });
          existing.status = mark.status;
          existing.remark = mark.remark?.trim() || null;
        }
        results.push({ student_id: mark.student_id, ok: true });
        continue;
      }
      rows().push({
        id: nextId(rows()),
        student_id: mark.student_id,
        student_name: student?.name ?? `Student #${mark.student_id}`,
        admission_no: student?.admission_no ?? "",
        class_section_id: classSectionId,
        session_year_id: sessionYearId,
        date,
        status: mark.status,
        remark: mark.remark?.trim() || null,
        history: [],
      });
      results.push({ student_id: mark.student_id, ok: true });
    }
    save();
    return delay(results);
  },
  async correct(id, status, remark) {
    const row = rows().find((item) => item.id === id) ?? notFound("Attendance record");
    if (isLocked(row.class_section_id, row.date)) conflict("Attendance for this section and date is locked. Unlock it before making changes.");
    row.history.unshift({ status: row.status, remark: row.remark, changed_at: nowIso() });
    row.status = status;
    row.remark = remark?.trim() || null;
    save();
    return delay(row);
  },
  async locks(classSectionId) {
    return delay(lockRows().filter((lock) => lock.class_section_id === classSectionId));
  },
  async setLock(classSectionId, date, locked) {
    const existing = lockRows().find((lock) => lock.class_section_id === classSectionId && lock.date === date);
    if (existing) existing.locked = locked;
    else lockRows().push({ class_section_id: classSectionId, date, locked });
    save();
    await delay(null);
  },
};

export function attendanceService(): AttendanceService {
  return isLive("attendance") ? liveAttendance : mockAttendance;
}

/** Counts by status and the attendance percentage (present + late over all marked). */
export function tally(records: { status: AttendanceStatus }[]) {
  const counts: Record<AttendanceStatus, number> = { present: 0, absent: 0, late: 0, leave: 0 };
  for (const record of records) counts[record.status] += 1;
  const marked = records.length;
  const percent = marked ? Math.round(((counts.present + counts.late) / marked) * 1000) / 10 : 0;
  return { ...counts, marked, percent };
}

export { students as attendanceRoster };

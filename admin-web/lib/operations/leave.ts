/**
 * Staff leave on the server's routes:
 *   GET/POST /school-admin/academics/leaves (new leave is always pending), DELETE /{id}, and
 *   POST /academics/leaves/{id}/approve | reject | cancel for pending leave only (status 1, 2, 3;
 *   PATCH refuses a status change). The server records who decided.
 *   GET/PUT  /school-admin/leave-settings {policy, notes}
 *   GET/POST/PATCH/DELETE /school-admin/leave-types, GET /school-admin/leave-balances
 * Leaves carry `leave_type_id`. Older leaves kept the type at the start of the reason
 * ("Casual leave: fever"); those are still read back.
 */
import { listRows, getOne, replace, staffDirectory, type StaffRef } from "@/lib/extras/api";
import type { LeaveRequest, LeaveStatus, LeaveType } from "@/lib/operations/types";
import { peopleService, type Employee, type Student, type StudentRow, type StoredFile } from "@/lib/people";
import { num, optStr, send, settleLimited, str, type Raw } from "@/lib/teaching/client";
import { invalid } from "@/lib/ops/store";

export const LEAVE_STATUS: Record<LeaveStatus, string> = { 0: "Pending", 1: "Approved", 2: "Rejected", 3: "Cancelled" };

/**
 * The server's applies_to (student(s), teacher(s), staff, all); teachers count as staff here.
 * No value means everyone on the server's leave types, but staff in the old leave settings.
 */
function appliesTo(value: unknown, unset: LeaveType["applies_to"]): LeaveType["applies_to"] {
  const text = str(value).toLowerCase();
  return text.startsWith("student") ? "student" : text === "all" ? "all" : text === "" ? unset : "staff";
}

export const DEFAULT_LEAVE_TYPES: LeaveType[] = [
  { key: "casual", name: "Casual leave", days_per_year: 12, applies_to: "staff" },
  { key: "sick", name: "Sick leave", days_per_year: 10, applies_to: "staff" },
  { key: "earned", name: "Earned leave", days_per_year: 15, applies_to: "staff" },
  { key: "unpaid", name: "Unpaid leave", days_per_year: 0, applies_to: "staff" },
];

/** Leave types from the settings policy; older settings (day counts only) become types too. */
export function typesFromPolicy(policy: unknown): LeaveType[] {
  const value = (policy && typeof policy === "object" ? policy : {}) as Record<string, unknown>;
  if (Array.isArray(value.types)) {
    return (value.types as Raw[])
      .map((row) => ({
        key: str(row.key) || str(row.name).toLowerCase().replace(/[^a-z0-9]+/g, "_"),
        name: str(row.name),
        days_per_year: Math.max(0, num(row.days_per_year)),
        applies_to: appliesTo(row.applies_to, "staff"),
      }))
      .filter((row) => row.name);
  }
  const types = DEFAULT_LEAVE_TYPES.map((type) => ({ ...type }));
  if (typeof value.staff_casual_days === "number") types[0].days_per_year = value.staff_casual_days;
  if (typeof value.staff_sick_days === "number") types[1].days_per_year = value.staff_sick_days;
  return types;
}

/** "Casual leave: fever" → {type: "Casual leave", reason: "fever"} when the prefix is a known type. */
export function splitReason(text: string, types: LeaveType[]): { type: string | null; reason: string } {
  const at = text.indexOf(":");
  if (at > 0) {
    const name = text.slice(0, at).trim();
    if (types.some((type) => type.name.toLowerCase() === name.toLowerCase())) return { type: name, reason: text.slice(at + 1).trim() };
  }
  return { type: null, reason: text };
}

export function joinReason(type: string | null, reason: string): string {
  return type ? `${type}: ${reason.trim()}` : reason.trim();
}

/** Calendar days from `from` to `to`, both included. */
export function leaveDays(from: string, to: string): number {
  const start = new Date(`${from}T00:00:00`).getTime();
  const end = new Date(`${to}T00:00:00`).getTime();
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return 0;
  return Math.round((end - start) / 86_400_000) + 1;
}

export type LeaveBalance = { type: LeaveType; allowed: number; used: number; pending: number; remaining: number };

/** Approved days of each type in a year against what the policy allows. Pending days are shown apart. */
export function balances(requests: LeaveRequest[], userId: number, types: LeaveType[], year: number): LeaveBalance[] {
  const mine = requests.filter((row) => row.user_id === userId && row.from_date.startsWith(String(year)));
  return types
    .filter((type) => type.applies_to !== "student")
    .map((type) => {
      const ofType = mine.filter((row) => (row.leave_type ?? "").toLowerCase() === type.name.toLowerCase());
      const used = ofType.filter((row) => row.status === 1).reduce((sum, row) => sum + row.days, 0);
      const pending = ofType.filter((row) => row.status === 0).reduce((sum, row) => sum + row.days, 0);
      return { type, allowed: type.days_per_year, used, pending, remaining: Math.max(type.days_per_year - used, 0) };
    });
}

export type LeaveSettings = { types: LeaveType[]; approval: string; notes: string; policy: Record<string, unknown> };

export async function loadLeaveSettings(): Promise<LeaveSettings> {
  const row = await getOne("/leave-settings");
  const policy = (row.policy && typeof row.policy === "object" && !Array.isArray(row.policy) ? row.policy : {}) as Record<string, unknown>;
  return { types: typesFromPolicy(policy), approval: str(policy.approval, "admin"), notes: str(row.notes), policy };
}

export function leaveTypeProblems(types: LeaveType[]): Record<string, string> {
  const errors: Record<string, string> = {};
  const names = new Set<string>();
  types.forEach((type, index) => {
    const name = type.name.trim().toLowerCase();
    if (!name) errors[`types.${index}`] = "Give the leave type a name.";
    else if (name.includes(":")) errors[`types.${index}`] = "A name can't contain “:”.";
    else if (names.has(name)) errors[`types.${index}`] = "Two leave types have this name.";
    else if (!(type.days_per_year >= 0) || type.days_per_year > 365) errors[`types.${index}`] = "Days per year must be 0–365.";
    names.add(name);
  });
  if (!types.length) errors.types = "Keep at least one leave type.";
  return errors;
}

/** Saves the types into the policy, keeping any other settings already there. */
export async function saveLeaveSettings(settings: Pick<LeaveSettings, "types" | "approval" | "notes" | "policy">): Promise<void> {
  const problems = leaveTypeProblems(settings.types);
  if (Object.keys(problems).length) invalid(problems);
  const types = settings.types.map((type) => ({ ...type, name: type.name.trim(), key: type.key || type.name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_") }));
  const casual = types.find((type) => type.key === "casual");
  const sick = types.find((type) => type.key === "sick");
  await replace("/leave-settings", {
    policy: {
      ...settings.policy,
      types,
      approval: settings.approval,
      // The older day-count settings stay in step for anything that still reads them.
      ...(casual ? { staff_casual_days: casual.days_per_year } : {}),
      ...(sick ? { staff_sick_days: sick.days_per_year } : {}),
    },
    notes: settings.notes.trim() || null,
  });
}

function kindOf(userId: number, people: StaffRef[]): LeaveRequest["kind"] {
  const person = people.find((row) => row.user_id === userId);
  return person ? person.kind : "unknown";
}

/** The school's leave types (server route /leave-types). */
export async function loadLeaveTypes(): Promise<LeaveType[]> {
  const rows = await listRows("/leave-types");
  return rows
    .map((row) => ({
      id: num(row.id),
      key: str(row.code) || str(row.name).toLowerCase().replace(/[^a-z0-9]+/g, "_"),
      name: str(row.name),
      days_per_year: num(row.days_per_year),
      applies_to: appliesTo(row.applies_to, "all"),
      active: row.is_active !== false,
    }))
    .filter((row) => row.name && row.active)
    .map(({ active: _active, ...row }) => row);
}

/** One person's balances for a year, as the server works them out. */
export async function serverBalances(userId: number, year: number): Promise<{ type: string; allowed: number | null; used: number; pending: number; remaining: number | null }[]> {
  const data = await getOne("/leave-balances", { user_id: userId, year });
  return (Array.isArray(data.items) ? (data.items as Raw[]) : []).map((row) => ({
    type: str(row.leave_type) || str(row.code) || "Leave",
    allowed: row.allowed === null || row.allowed === undefined ? null : num(row.allowed),
    used: num(row.used),
    pending: num(row.pending),
    remaining: row.remaining === null || row.remaining === undefined ? null : num(row.remaining),
  }));
}

const LEAVE_DOCUMENT = /leave|medical|sick|application|supporting/i;

function leaveDocument(files: StoredFile[] | undefined): StoredFile | null {
  return files?.find((file) => LEAVE_DOCUMENT.test(`${file.title} ${file.file_name}`)) ?? null;
}

/** Names, class, employee id and similar details the leave list may leave out. */
export async function enrichLeaveRows(rows: Raw[]): Promise<Raw[]> {
  const [people, types] = await Promise.all([staffDirectory(), loadLeaveTypes().catch(() => [] as LeaveType[])]);
  const studentIds = [...new Set(rows.map((row) => num(row.student_id)).filter(Boolean))];
  const loaded = await settleLimited(
    studentIds.map((id) => () => peopleService("students").getStudent(id).catch(() => null)),
    4,
  );
  const students = new Map<number, Student>();
  loaded.forEach((result, index) => {
    if (result.ok && result.value) students.set(studentIds[index], result.value);
  });
  const staffNeeded = [...new Set(rows.filter((row) => !num(row.student_id)).map((row) => num(row.user_id)).filter(Boolean))];
  const staffLoaded = await settleLimited(
    staffNeeded.map((userId) => async () => {
      const person = people.find((item) => item.user_id === userId);
      if (!person) return null;
      return peopleService(person.kind === "teacher" ? "teachers" : "staff").getEmployee(person.kind === "teacher" ? "teachers" : "staff", person.user_id).catch(() => null);
    }),
    4,
  );
  const employees = new Map<number, Employee>();
  staffLoaded.forEach((result, index) => {
    if (result.ok && result.value) employees.set(staffNeeded[index], result.value);
  });
  return rows.map((row) => {
    const person = people.find((item) => item.user_id === num(row.user_id));
    const student = students.get(num(row.student_id));
    const employee = employees.get(num(row.user_id));
    const document = Array.isArray(row.documents) ? null : leaveDocument(student?.documents ?? employee?.documents);
    const from = str(row.from_date).slice(0, 10);
    const to = str(row.to_date).slice(0, 10);
    const legacy = splitReason(str(row.reason ?? row.name), types);
    const type = optStr(row.leave_type) ?? legacy.type;
    const kindRaw = optStr(row.kind);
    const kind = kindRaw === "student" || kindRaw === "teacher" || kindRaw === "staff" ? kindRaw : num(row.student_id) ? "student" : kindOf(num(row.user_id), people);
    return {
      ...row,
      person_name: optStr(row.person_name) ?? student?.name ?? person?.name ?? row.person_name,
      admission_no: optStr(row.admission_no) ?? student?.admission_no ?? row.admission_no,
      class_name: optStr(row.class_name) ?? student?.class_name ?? row.class_name,
      section_name: optStr(row.section_name) ?? student?.section_name ?? row.section_name,
      employee_id: optStr(row.employee_id) ?? person?.employee_code ?? row.employee_id,
      designation: optStr(row.designation) ?? person?.designation ?? row.designation,
      department: optStr(row.department) ?? person?.department ?? row.department,
      document_title: optStr(row.document_title) ?? document?.title ?? null,
      document_url: optStr(row.document_url) ?? document?.url ?? null,
      kind,
      days: num(row.days) || leaveDays(from, to),
      leave_type: type,
      reason: optStr(row.leave_type) ? str(row.reason ?? row.name) : legacy.type ? legacy.reason : str(row.reason ?? row.name),
      from_date: from || row.from_date,
      to_date: to || row.to_date,
    };
  });
}

export async function loadLeaves(types: LeaveType[]): Promise<LeaveRequest[]> {
  const [raw, people] = await Promise.all([listRows("/academics/leaves"), staffDirectory()]);
  const rows = await enrichLeaveRows(raw);
  return rows
    .map((row): LeaveRequest => {
      const userId = num(row.user_id);
      const legacy = splitReason(str(row.reason ?? row.name), types);
      const type = optStr(row.leave_type) ?? legacy.type;
      const reason = optStr(row.leave_type) ? str(row.reason ?? row.name) : legacy.reason;
      const from = str(row.from_date).slice(0, 10);
      const to = str(row.to_date).slice(0, 10);
      const kind = optStr(row.kind);
      return {
        id: num(row.id),
        user_id: userId,
        person_name: optStr(row.person_name) ?? people.find((person) => person.user_id === userId)?.name ?? `User #${userId}`,
        kind: kind === "student" || kind === "teacher" || kind === "staff" ? kind : row.student_id !== null && row.student_id !== undefined ? "student" : kindOf(userId, people),
        leave_type: type,
        reason,
        from_date: from,
        to_date: to,
        days: num(row.days) || leaveDays(from, to),
        status: ([1, 2, 3].includes(num(row.status)) ? num(row.status) : 0) as LeaveStatus,
        remarks: optStr(row.remarks),
        admission_no: optStr(row.admission_no),
        employee_id: optStr(row.employee_id),
        class_name: optStr(row.class_name),
        section_name: optStr(row.section_name),
        designation: optStr(row.designation),
        department: optStr(row.department),
        document_title: optStr(row.document_title),
        document_url: optStr(row.document_url),
        documents: Array.isArray(row.documents) ? row.documents as LeaveRequest["documents"] : undefined,
      };
    })
    .sort((a, b) => a.status - b.status || b.from_date.localeCompare(a.from_date));
}

export type LeaveDecision = "approve" | "reject" | "cancel";

const DECISION_ERROR: Record<LeaveDecision, string> = { approve: "Unable to approve the leave.", reject: "Unable to reject the leave.", cancel: "Unable to cancel the leave." };

/** Approve, reject or cancel a pending leave. */
export async function decideLeave(id: number, decision: LeaveDecision, remarks?: string): Promise<void> {
  const body = remarks?.trim() ? { remarks: remarks.trim() } : {};
  await send("POST", `/school-admin/academics/leaves/${id}/${decision}`, body, DECISION_ERROR[decision]);
}

export type LeaveInput = { user_id: number; leave_type: string; leave_type_id?: number; reason: string; from_date: string; to_date: string; session_year_id: number };

export function leaveProblems(input: LeaveInput): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!input.user_id) errors.user_id = "Choose the person.";
  if (!input.leave_type) errors.leave_type = "Choose the leave type.";
  if (!input.reason.trim()) errors.reason = "Enter the reason.";
  if (!input.from_date) errors.from_date = "Choose the first day.";
  if (!input.to_date) errors.to_date = "Choose the last day.";
  else if (input.from_date && input.to_date < input.from_date) errors.to_date = "The last day can't be before the first.";
  if (!input.session_year_id) errors.session_year_id = "Choose the academic session.";
  return errors;
}

export async function encodeLeaveAttachments(files: File[]): Promise<{ filename: string; content: string }[]> {
  if (files.length > 5) throw new Error("Attach at most 5 supporting documents.");
  if (files.reduce((total, file) => total + file.size, 0) > 4 * 1024 * 1024) {
    throw new Error("Supporting documents must total 4 MB or less.");
  }
  return Promise.all(files.map((file) => new Promise<{ filename: string; content: string }>((resolve, reject) => {
    if (!file.size) {
      reject(new Error(`${file.name} is empty.`));
      return;
    }
    if (!/\.(pdf|jpe?g|png|webp)$/i.test(file.name)) {
      reject(new Error("Choose PDF, JPG, PNG or WebP documents."));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(`Unable to read ${file.name}.`));
    reader.onload = () => {
      const result = String(reader.result ?? "");
      resolve({ filename: file.name, content: result.slice(result.indexOf(",") + 1) });
    };
    reader.readAsDataURL(file);
  })));
}

export async function createLeave(input: LeaveInput, files: File[] = []): Promise<void> {
  const problems = leaveProblems(input);
  if (Object.keys(problems).length) invalid(problems);
  const attachments = files.length ? { leave_attachments: await encodeLeaveAttachments(files) } : {};
  await send(
    "POST",
    "/school-admin/academics/leaves",
    {
      ...(input.leave_type_id
        ? { user_id: input.user_id, leave_type_id: input.leave_type_id, reason: input.reason.trim(), from_date: input.from_date, to_date: input.to_date, session_year_id: input.session_year_id, status: 0 }
        : { user_id: input.user_id, reason: joinReason(input.leave_type, input.reason), from_date: input.from_date, to_date: input.to_date, session_year_id: input.session_year_id, status: 0 }),
      ...attachments,
    },
    "Unable to add the leave.",
  );
}

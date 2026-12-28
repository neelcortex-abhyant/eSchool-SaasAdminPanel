/**
 * Student and parent portal (instituteera.com/student): the browser side of Nitish's mobile API.
 *
 * Same routes the InstituteEra Student app uses (backend/app/api/mobile.py, student_reads.py,
 * student_homework.py, student_erp_reads.py), so no new API:
 *   POST /api/student/login  {school_code, gr_number, password}   (form fields)
 *   POST /api/parent/login   {school_code, email, password}
 *   then every call sends `Authorization: Bearer <token>` and `school-code: <code>`.
 *
 * Most of these routes answer HTTP 200 with a Laravel-style envelope
 * `{error, message, data, code}`; the newer ones (homework, fees) answer plain JSON and use
 * HTTP status codes. Both are handled here. Routes the backend hasn't ported yet answer
 * `code: 501` ("Route not yet ported"): screens show them as coming soon.
 *
 * The portal keeps its own session (separate from the admin panel's) in localStorage.
 */

export const PORTAL_SESSION_KEY = "v1_portal_session";
export const PORTAL_EXPIRED_EVENT = "portal:session-expired";
export const BACKEND_ROOT = "https://api.instituteera.com";
export const LOGIN_TIMEOUT_MS = 45_000;
export const REQUEST_TIMEOUT_MS = 60_000;

export const TIMEOUT_MESSAGE = "The server is taking too long to answer. It may be starting up; please try again in a few seconds.";
export const OFFLINE_MESSAGE = "Can't reach the server. Check your connection and try again.";

export type PortalRole = "student" | "parent";

export type PortalClassSection = {
  id: number;
  class?: { id: number; name: string } | null;
  section?: { id: number; name: string } | null;
} | null;

export type PortalSchool = { id: number; name: string; code?: string | null; logo?: string | null; tagline?: string | null; support_email?: string | null; support_phone?: string | null } | null;

export type PortalStudent = {
  id: number;
  first_name: string | null;
  last_name: string | null;
  admission_no?: string | null;
  roll_number?: string | number | null;
  image?: string | null;
  class_section?: PortalClassSection;
  school?: PortalSchool;
};

export type PortalParent = {
  id: number;
  first_name: string | null;
  last_name: string | null;
  email?: string | null;
  children: PortalStudent[];
  school?: PortalSchool;
};

export type PortalSession = {
  role: PortalRole;
  token: string;
  schoolCode: string;
  /** The signed-in student, or the parent's child currently shown. */
  student: PortalStudent | null;
  parent: PortalParent | null;
  /** Parent only: the child whose data the screens show. */
  childId: number | null;
  signedInAt: string;
};

/** What a portal call returned: data, a "not built yet" answer, or an error message. */
export type PortalResult<T> = { ok: true; data: T } | { ok: false; comingSoon: boolean; message: string; status: number };

/**
 * The mobile API base. NEXT_PUBLIC_PORTAL_API_URL is the full base (e.g. "/api/mobile", the
 * same-origin proxy, for hosts the backend's CORS doesn't allow, such as localhost); otherwise the backend's
 * /api directly (its CORS allows instituteera.com and *.netlify.app).
 */
export function portalApiRoot(): string {
  const base = (process.env.NEXT_PUBLIC_PORTAL_API_URL || "").trim().replace(/\/$/, "");
  if (base) return base;
  const root = (process.env.NEXT_PUBLIC_BACKEND_URL || "").trim().replace(/\/$/, "");
  return `${root || BACKEND_ROOT}/api`;
}

// ---------- session ----------

export function loadPortalSession(): PortalSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(PORTAL_SESSION_KEY);
    if (!raw) return null;
    const session = JSON.parse(raw) as PortalSession;
    return session && typeof session.token === "string" && session.token && (session.role === "student" || session.role === "parent") ? session : null;
  } catch {
    return null;
  }
}

export function savePortalSession(session: PortalSession): void {
  window.localStorage.setItem(PORTAL_SESSION_KEY, JSON.stringify(session));
}

export function clearPortalSession(): void {
  try {
    window.localStorage.removeItem(PORTAL_SESSION_KEY);
  } catch {
    // storage blocked: nothing to clear
  }
}

/** The student the screens are about: the signed-in student, or the parent's chosen child. */
export function currentStudent(session: PortalSession | null): PortalStudent | null {
  if (!session) return null;
  if (session.role === "student") return session.student;
  const children = session.parent?.children ?? [];
  return children.find((child) => child.id === session.childId) ?? children[0] ?? null;
}

export function personName(person: { first_name?: string | null; last_name?: string | null } | null | undefined): string {
  return [person?.first_name, person?.last_name].filter(Boolean).join(" ").trim() || "—";
}

export function classLabel(student: PortalStudent | null): string {
  const cs = student?.class_section;
  return [cs?.class?.name, cs?.section?.name].filter(Boolean).join(" · ");
}

// ---------- requests ----------

type Envelope = { error?: boolean; message?: string; data?: unknown; code?: number; token?: string; detail?: unknown };

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0] && typeof detail[0] === "object" && "msg" in detail[0]) return String((detail[0] as { msg: unknown }).msg);
  return "";
}

async function timedFetch(url: string, init: RequestInit, timeoutMs: number): Promise<{ response: Response | null; error: string }> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return { response: await fetch(url, { ...init, signal: controller.signal }), error: "" };
  } catch (caught) {
    return { response: null, error: controller.signal.aborted || (caught instanceof DOMException && caught.name === "AbortError") ? TIMEOUT_MESSAGE : OFFLINE_MESSAGE };
  } finally {
    clearTimeout(timer);
  }
}

function isUnauthenticated(status: number, body: Envelope): boolean {
  return status === 401 || body.code === 401 || body.message === "Unauthenticated.";
}

/** Reads a portal route with the saved session. A refused token ends the session. */
export async function portalGet<T>(path: string, query: Record<string, string | number | null | undefined> = {}): Promise<PortalResult<T>> {
  const session = loadPortalSession();
  if (!session) return { ok: false, comingSoon: false, message: "Your session has ended. Sign in again.", status: 401 };
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) if (value !== null && value !== undefined && value !== "") params.set(key, String(value));
  const url = `${portalApiRoot()}${path}${params.size ? `?${params}` : ""}`;
  const { response, error } = await timedFetch(url, { headers: { Accept: "application/json", Authorization: `Bearer ${session.token}`, "school-code": session.schoolCode } }, REQUEST_TIMEOUT_MS);
  if (!response) return { ok: false, comingSoon: false, message: error, status: 0 };
  let body: Envelope = {};
  try {
    body = (await response.json()) as Envelope;
  } catch {
    body = {};
  }
  if (isUnauthenticated(response.status, body)) {
    clearPortalSession();
    if (typeof window !== "undefined") window.dispatchEvent(new Event(PORTAL_EXPIRED_EVENT));
    return { ok: false, comingSoon: false, message: "Your session has ended. Sign in again.", status: 401 };
  }
  if (body.code === 501 || response.status === 501 || response.status === 404 && detailText(body.detail) === "Not Found") {
    return { ok: false, comingSoon: true, message: "This section is coming soon.", status: 501 };
  }
  if (!response.ok) return { ok: false, comingSoon: false, message: detailText(body.detail) || body.message || "Something went wrong. Please try again.", status: response.status };
  // Envelope routes: {error, message, data}; plain routes: the object itself.
  if (typeof body.error === "boolean") {
    if (body.error) return { ok: false, comingSoon: false, message: body.message || "Something went wrong. Please try again.", status: response.status };
    return { ok: true, data: body.data as T };
  }
  return { ok: true, data: body as unknown as T };
}

async function portalSend<T>(path: string, init: RequestInit): Promise<PortalResult<T>> {
  const session = loadPortalSession();
  if (!session) return { ok: false, comingSoon: false, message: "Your session has ended. Sign in again.", status: 401 };
  const headers = new Headers(init.headers);
  headers.set("Accept", headers.get("Accept") || "application/json");
  headers.set("Authorization", `Bearer ${session.token}`);
  headers.set("school-code", session.schoolCode);
  const { response, error } = await timedFetch(`${portalApiRoot()}${path}`, { ...init, headers }, REQUEST_TIMEOUT_MS);
  if (!response) return { ok: false, comingSoon: false, message: error, status: 0 };
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("text/html")) {
    const html = await response.text();
    if (!response.ok) return { ok: false, comingSoon: false, message: "Unable to open this certificate.", status: response.status };
    return { ok: true, data: html as T };
  }
  let body: Envelope = {};
  try {
    body = (await response.json()) as Envelope;
  } catch {
    body = {};
  }
  if (isUnauthenticated(response.status, body)) {
    clearPortalSession();
    if (typeof window !== "undefined") window.dispatchEvent(new Event(PORTAL_EXPIRED_EVENT));
    return { ok: false, comingSoon: false, message: "Your session has ended. Sign in again.", status: 401 };
  }
  if (body.code === 501 || response.status === 501 || (response.status === 404 && detailText(body.detail) === "Not Found")) {
    return { ok: false, comingSoon: true, message: "This section is coming soon.", status: 501 };
  }
  if (!response.ok) return { ok: false, comingSoon: false, message: detailText(body.detail) || body.message || "Something went wrong. Please try again.", status: response.status };
  if (typeof body.error === "boolean") {
    if (body.error) return { ok: false, comingSoon: false, message: body.message || "Something went wrong. Please try again.", status: response.status };
    return { ok: true, data: body.data as T };
  }
  return { ok: true, data: body as unknown as T };
}

export async function portalPostForm<T>(path: string, fields: Record<string, string | number | null | undefined> = {}): Promise<PortalResult<T>> {
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) if (value !== null && value !== undefined && value !== "") form.set(key, String(value));
  return portalSend<T>(path, { method: "POST", body: form });
}

export async function portalPostFiles<T>(path: string, fields: Record<string, string | number | null | undefined> = {}, files: File[] = []): Promise<PortalResult<T>> {
  const form = new FormData();
  for (const [key, value] of Object.entries(fields)) if (value !== null && value !== undefined && value !== "") form.set(key, String(value));
  for (const file of files) form.append("files[]", file);
  return portalSend<T>(path, { method: "POST", body: form });
}

export async function portalPostJson<T>(path: string, body: Record<string, unknown> = {}): Promise<PortalResult<T>> {
  return portalSend<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export type LoginInput = { role: PortalRole; schoolCode: string; login: string; password: string };

export type LoginOutcome = { ok: true; session: PortalSession } | { ok: false; message: string };

/** Problems with the form before anything is sent (empty fields, a school code the server would refuse). */
export function loginProblems(input: LoginInput): Partial<Record<"schoolCode" | "login" | "password", string>> {
  const problems: Partial<Record<"schoolCode" | "login" | "password", string>> = {};
  const code = input.schoolCode.trim();
  if (!code) problems.schoolCode = "Enter your school code.";
  else if (!/^[A-Za-z0-9_-]+$/.test(code)) problems.schoolCode = "Use only the letters, numbers, - and _ of the school code, without spaces.";
  if (!input.login.trim()) problems.login = input.role === "student" ? "Enter your admission (GR) number or email." : "Enter your email address.";
  else if (input.role === "parent" && !input.login.includes("@")) problems.login = "Enter a valid email address.";
  if (!input.password) problems.password = "Enter your password.";
  return problems;
}

/** School codes are stored in capitals (backend _normalize_code) and matched exactly. */
export function normalizeSchoolCode(code: string): string {
  return code.trim().toUpperCase();
}

export async function portalLogin(input: LoginInput): Promise<LoginOutcome> {
  const schoolCode = normalizeSchoolCode(input.schoolCode);
  const form = new URLSearchParams();
  form.set("school_code", schoolCode);
  form.set(input.role === "student" ? "gr_number" : "email", input.login.trim());
  form.set("password", input.password);
  const { response, error } = await timedFetch(
    `${portalApiRoot()}/${input.role}/login`,
    { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" }, body: form.toString() },
    LOGIN_TIMEOUT_MS,
  );
  if (!response) return { ok: false, message: error };
  let body: Envelope = {};
  try {
    body = (await response.json()) as Envelope;
  } catch {
    return { ok: false, message: "The sign-in service had a problem. Please try again in a moment." };
  }
  if (response.status >= 500) return { ok: false, message: "The sign-in service had a problem. Please try again in a moment." };
  if (!response.ok) return { ok: false, message: detailText(body.detail) || "Sign-in failed. Please try again." };
  if (body.error || !body.token || !body.data) {
    const message = body.message || "";
    if (/invalid login/i.test(message)) {
      return { ok: false, message: input.role === "student" ? "Wrong school code, admission number/email or password." : "Wrong school code, email or password." };
    }
    if (/deactivated/i.test(message)) return { ok: false, message: "This account has been deactivated. Contact your school." };
    return { ok: false, message: message.replace(/_/g, " ") || "Sign-in failed. Please try again." };
  }
  const data = body.data as PortalStudent & PortalParent;
  const session: PortalSession =
    input.role === "student"
      ? { role: "student", token: body.token, schoolCode, student: data, parent: null, childId: null, signedInAt: new Date().toISOString() }
      : {
          role: "parent",
          token: body.token,
          schoolCode,
          student: null,
          parent: { ...data, children: Array.isArray(data.children) ? data.children : [] },
          childId: Array.isArray(data.children) && data.children[0] ? data.children[0].id : null,
          signedInAt: new Date().toISOString(),
        };
  return { ok: true, session };
}

/** Signs out on the server (best effort) and forgets the session here. */
export async function portalLogout(): Promise<void> {
  const session = loadPortalSession();
  clearPortalSession();
  if (!session) return;
  await timedFetch(`${portalApiRoot()}/logout`, { method: "POST", headers: { Authorization: `Bearer ${session.token}`, "school-code": session.schoolCode } }, 10_000);
}

/** The route for the signed-in role, e.g. ("attendance") → /student/attendance or /parent/attendance. */
export function rolePath(session: PortalSession, name: string): string {
  return `/${session.role}/${name}`;
}

/** Parent routes need the child; student routes need nothing. */
export function childQuery(session: PortalSession): Record<string, number | null> {
  return session.role === "parent" ? { child_id: currentStudent(session)?.id ?? null } : {};
}

// ---------- data shapes (mobile API) ----------

export type AttendanceRow = { id: number; date: string | null; type: number | string | null; remark?: string | null };
export type AttendanceBundle = { attendance: AttendanceRow[]; holidays: unknown[]; session_year: { name: string } | null };

/**
 * Attendance types: 1 present, 2 late, 0 absent, 3 leave. Late counts as present in the percentage
 * (school rule, 11 Dec 2026); leave is shown on its own and is not counted as present.
 */
export function attendanceSummary(rows: AttendanceRow[]) {
  let present = 0;
  let late = 0;
  let absent = 0;
  let leave = 0;
  for (const row of rows) {
    const type = Number(row.type);
    if (type === 1) present += 1;
    else if (type === 2) late += 1;
    else if (type === 0) absent += 1;
    else if (type === 3) leave += 1;
  }
  const marked = present + late + absent;
  return { present, late, absent, leave, marked, percent: marked ? Math.round(((present + late) / marked) * 100) : null };
}

export type Subject = { id: number; name: string; code?: string | null; type?: string | null; bg_color?: string | null };
export type SubjectBundle = { core_subject: Subject[]; elective_subject: Subject[] };
export type Exam = { id: number; name: string; description?: string | null; publish?: number | null; session_year?: string | null; exam_starting_date?: string | null; exam_ending_date?: string | null };
export type Announcement = { id: number; title: string; description?: string | null; created_at?: string | null };
export type AnnouncementPage = { data: Announcement[]; current_page: number; last_page: number; total: number };
export type Homework = {
  id: number;
  title: string;
  instructions?: string | null;
  subject_name?: string | null;
  teacher_name?: string | null;
  deadline_at?: string | null;
  max_marks?: number | null;
  my_submission_status?: "pending" | "submitted" | "late" | "graded" | string;
};
export type HomeworkPage = { items: Homework[]; total: number };
export type FeeInstallment = { id: number; name: string; due_date: string; amount: number; allocated: number; outstanding: number };
export type FeeBalance = { payable: number; paid: number; outstanding: number; assignments: { assignment_id: number; structure_id: number; payable: number; paid: number; outstanding: number; installments: FeeInstallment[] }[] };
export type FeePayment = { id: number; receipt_no?: string | null; amount: number; method?: string | null; paid_on?: string | null; status?: string | null };
export type FeePayments = { items: FeePayment[]; total: number };

export function rupees(value: number | null | undefined): string {
  return `₹${Number(value ?? 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value.length <= 10 ? `${value}T00:00:00` : value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

// ---------- routes Nitish ported on 3 Dec 2026 (backend a095331..5f077df) ----------

/** GET /student/timetable, /parent/timetable?child_id: one row per period. */
export type TimetableSlot = {
  id: number;
  day: string;
  start_time: string;
  end_time: string;
  subject?: { name?: string | null; code?: string | null } | null;
  teacher_first_name?: string | null;
  teacher_last_name?: string | null;
  note?: string | null;
};

export const WEEK_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** Periods grouped by weekday (Monday first), each day sorted by start time. */
export function timetableByDay(slots: TimetableSlot[]): { day: string; slots: TimetableSlot[] }[] {
  const groups = new Map<string, TimetableSlot[]>();
  for (const slot of slots) {
    const day = slot.day || "Other";
    groups.set(day, [...(groups.get(day) ?? []), slot]);
  }
  const rank = (day: string) => {
    const i = WEEK_DAYS.indexOf(day);
    return i < 0 ? 99 : i;
  };
  return [...groups.entries()]
    .sort((a, b) => rank(a[0]) - rank(b[0]))
    .map(([day, list]) => ({ day, slots: [...list].sort((a, b) => a.start_time.localeCompare(b.start_time)) }));
}

/** "09:00:00" → "9:00 AM". */
export function clockTime(value: string | null | undefined): string {
  const match = /^(\d{1,2}):(\d{2})/.exec(value ?? "");
  if (!match) return value || "";
  const h = Number(match[1]);
  return `${h % 12 || 12}:${match[2]} ${h < 12 ? "AM" : "PM"}`;
}

/** GET /parent/assignments?child_id (Laravel shape) → the portal's Homework rows. */
export type LaravelAssignment = {
  id: number;
  name?: string | null;
  instructions?: string | null;
  due_date?: string | null;
  points?: number | null;
  class_subject?: { subject?: { name?: string | null } | null } | null;
  submission?: { id?: number; status?: number } | Record<string, never> | null;
};

export function homeworkFromAssignments(page: { data?: LaravelAssignment[] } | null | undefined): HomeworkPage {
  const items = (page?.data ?? []).map((row): Homework => {
    const sub = (row.submission ?? {}) as { id?: number; status?: number };
    const status = !sub.id ? "pending" : sub.status === 2 ? "graded" : "submitted";
    return {
      id: row.id,
      title: row.name || "Homework",
      instructions: row.instructions,
      subject_name: row.class_subject?.subject?.name ?? null,
      deadline_at: row.due_date ?? null,
      max_marks: row.points ?? null,
      my_submission_status: status,
    };
  });
  return { items, total: items.length };
}

/** GET /parent/fees?child_id (Laravel shape) → the same totals the student's fee screen shows. */
export type LaravelFee = {
  id: number;
  name?: string | null;
  net_payable_amount?: number | null;
  total_compulsory_fees?: number | null;
  installments?: { id: number; name: string; due_date?: string | null; amount: number; paid?: number | null }[];
  fees_paid?: { id: number; amount: number; mode?: string | null; status?: string | null; date?: string | null; cheque_no?: string | null }[];
};

export function feesFromParentList(page: { data?: LaravelFee[] } | null | undefined): { balance: FeeBalance; payments: FeePayments } {
  const fees = page?.data ?? [];
  let payable = 0;
  let paid = 0;
  const payments: FeePayment[] = [];
  const assignments = fees.map((fee) => {
    const feePayable = Number(fee.net_payable_amount ?? fee.total_compulsory_fees ?? 0);
    const feePaid = (fee.fees_paid ?? []).filter((p) => (p.status ?? "Success") === "Success").reduce((sum, p) => sum + Number(p.amount || 0), 0);
    payable += feePayable;
    paid += feePaid;
    for (const p of fee.fees_paid ?? []) payments.push({ id: p.id, amount: Number(p.amount || 0), method: p.mode ?? null, paid_on: p.date ?? null, receipt_no: p.cheque_no || null, status: (p.status ?? "Success") === "Success" ? "success" : String(p.status).toLowerCase() });
    const installments: FeeInstallment[] = (fee.installments ?? []).map((inst) => ({
      id: inst.id,
      name: inst.name,
      due_date: (inst.due_date ?? "").slice(0, 10),
      amount: Number(inst.amount || 0),
      allocated: Number(inst.paid || 0),
      outstanding: Math.max(0, Number(inst.amount || 0) - Number(inst.paid || 0)),
    }));
    return { assignment_id: fee.id, structure_id: fee.id, payable: feePayable, paid: feePaid, outstanding: Math.max(0, feePayable - feePaid), installments };
  });
  payments.sort((a, b) => String(b.paid_on).localeCompare(String(a.paid_on)));
  return { balance: { payable, paid, outstanding: Math.max(0, payable - paid), assignments }, payments: { items: payments, total: payments.length } };
}

/** GET /student/exam-marks, /parent/exam-marks?child_id: published exams with the student's result. */
export type ExamMarks = {
  id: number;
  name: string;
  exam_date?: string | null;
  result?: {
    total_max_marks?: number | null;
    total_obtained?: number | null;
    percentage?: number | null;
    passed?: boolean | null;
    subjects?: { subject_name?: string | null; marks_obtained?: number | null; max_marks?: number | null; status?: string | null; passed?: boolean | null; included?: boolean | null }[];
  } | null;
};

/**
 * The exam result for the portal. An absent paper scores 0 but is shown as Absent, not as a
 * fail (school rule, 11 Dec 2026): the exam is "absent" unless a paper the student sat failed.
 */
export function portalExamOutcome(result: NonNullable<ExamMarks["result"]>): { outcome: "pass" | "fail" | "absent"; absent: string[]; below: string[] } {
  const counted = (result.subjects ?? []).filter((subject) => subject.included !== false && subject.status !== "withheld");
  const absent = counted.filter((subject) => subject.status === "absent").map((subject) => subject.subject_name ?? "Subject");
  const below = counted.filter((subject) => subject.status !== "absent" && subject.passed === false).map((subject) => subject.subject_name ?? "Subject");
  if (below.length) return { outcome: "fail", absent, below };
  if (absent.length) return { outcome: "absent", absent, below };
  return { outcome: result.passed ? "pass" : "fail", absent, below };
}

export type Holiday = { id: number; title: string; date?: string | null; end_date?: string | null; description?: string | null };
export type PortalNotification = { id: number; title: string; message?: string | null; created_at?: string | null };
export type SubjectTeacher = { id: number; teacher?: { full_name?: string | null; first_name?: string | null; last_name?: string | null; email?: string | null; mobile?: string | null } | null; subject?: { name?: string | null; name_with_type?: string | null } | null };
export type Guardian = { id: number; first_name?: string | null; last_name?: string | null; email?: string | null; mobile?: string | null; occupation?: string | null };

/** The /teachers route takes the student's own profile id, or the parent's child id. */
export function teachersQuery(session: PortalSession): Record<string, number | null> {
  const student = currentStudent(session);
  return session.role === "parent" ? { child_id: student?.id ?? null } : { student_id: student?.id ?? null };
}

/** Days of a month laid out Monday-first for a calendar grid: null for the blanks before day 1. */
export function monthGrid(year: number, month: number): (number | null)[] {
  const first = new Date(year, month - 1, 1).getDay(); // 0 = Sunday
  const lead = (first + 6) % 7;
  const days = new Date(year, month, 0).getDate();
  return [...Array.from({ length: lead }, () => null), ...Array.from({ length: days }, (_, i) => i + 1)];
}

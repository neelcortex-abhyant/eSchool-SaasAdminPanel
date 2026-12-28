"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { Chip, Stat } from "@/components/ui/Badge";
import { usePortalSession } from "@/components/portal/PortalShell";
import {
  attendanceSummary,
  portalExamOutcome,
  childQuery,
  classLabel,
  currentStudent,
  personName,
  portalGet,
  rolePath,
  rupees,
  shortDate,
  type AnnouncementPage,
  type AttendanceBundle,
  type Exam,
  type FeeBalance,
  type FeePayments,
  type HomeworkPage,
  type PortalResult,
  type SubjectBundle,
  type ExamMarks,
  type Guardian,
  type Holiday,
  type PortalNotification,
  type SubjectTeacher,
  monthGrid,
  teachersQuery,
  type LaravelAssignment,
  type LaravelFee,
  type TimetableSlot,
  clockTime,
  feesFromParentList,
  homeworkFromAssignments,
  timetableByDay,
} from "@/lib/portal/api";

type Load<T> = { state: "loading" } | { state: "ok"; data: T } | { state: "soon"; message: string } | { state: "error"; message: string };

/** Loads one portal route; "soon" when the backend hasn't ported it yet. */
export function usePortalData<T>(load: () => Promise<PortalResult<T>>, deps: unknown[]): Load<T> & { reload: () => void } {
  const [result, setResult] = useState<Load<T>>({ state: "loading" });
  const [tick, setTick] = useState(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(load, deps);
  useEffect(() => {
    let cancelled = false;
    setResult({ state: "loading" });
    run().then((r) => {
      if (cancelled) return;
      if (r.ok) setResult({ state: "ok", data: r.data });
      else if (r.comingSoon) setResult({ state: "soon", message: r.message });
      else if (r.status !== 401) setResult({ state: "error", message: r.message });
    });
    return () => {
      cancelled = true;
    };
  }, [run, tick]);
  return { ...result, reload: () => setTick((t) => t + 1) };
}

/** The same load, with its data converted (for parent routes that answer in another shape). */
function mapLoad<T, U>(load: Load<T> & { reload: () => void }, convert: (data: T) => U): Load<U> & { reload: () => void } {
  return load.state === "ok" ? { state: "ok", data: convert(load.data), reload: load.reload } : (load as Load<U> & { reload: () => void });
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="resource-card portal-section">
      <div className="portal-section-head">
        <h2>{title}</h2>
        {description ? <p className="muted">{description}</p> : null}
      </div>
      {children}
    </section>
  );
}

export function ComingSoon({ what }: { what: string }) {
  return (
    <div className="portal-empty portal-soon" role="status">
      <Chip tone="blue">Coming soon</Chip>
      <p>{what} isn&apos;t available online yet. Your school is setting it up; please check again later or ask the school office.</p>
    </div>
  );
}

function Loaded<T>({ load, what, empty, children }: { load: Load<T> & { reload: () => void }; what: string; empty?: (data: T) => boolean; children: (data: T) => ReactNode }) {
  if (load.state === "loading") return <div className="skeleton" style={{ height: 120 }} aria-label={`Loading ${what}`} />;
  if (load.state === "soon") return <ComingSoon what={what} />;
  if (load.state === "error")
    return (
      <div className="alert alert-danger portal-error" role="alert">
        {load.message}{" "}
        <button type="button" className="link-btn" onClick={load.reload}>
          Try again
        </button>
      </div>
    );
  if (empty?.(load.data)) return <div className="portal-empty">Nothing to show yet.</div>;
  return <>{children(load.data)}</>;
}

// ---------- Home ----------

export function HomeSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const now = new Date();
  const [year, month] = [now.getFullYear(), now.getMonth() + 1];
  const attendance = usePortalData(() => portalGet<AttendanceBundle>(rolePath(session, "attendance"), { ...childQuery(session), month, year }), [session.role, student?.id]);
  const today = now.toLocaleDateString("en-US", { weekday: "long" });
  const timetable = usePortalData(() => portalGet<TimetableSlot[]>(rolePath(session, "timetable"), { ...childQuery(session), day: today }), [session.role, student?.id]);
  const announcements = usePortalData(() => portalGet<AnnouncementPage>(rolePath(session, "announcements"), childQuery(session)), [session.role, student?.id]);
  const summary = attendance.state === "ok" ? attendanceSummary(attendance.data.attendance) : null;
  const byDay = new Map<number, number>();
  if (attendance.state === "ok") for (const row of attendance.data.attendance) if (row.date) byDay.set(Number(row.date.slice(8, 10)), Number(row.type));
  return (
    <div className="portal-dashboard">
      <section className="portal-banner" aria-label="Profile">
        <div className="portal-banner-avatar" aria-hidden>
          {personName(student).slice(0, 1)}
        </div>
        <div className="portal-banner-text">
          <p className="portal-banner-hello">{session.role === "parent" ? `Hello, ${personName(session.parent)}` : `Welcome back, ${student?.first_name || "there"}!`}</p>
          <h2>{personName(student)}</h2>
          <p>
            {[classLabel(student), student?.admission_no ? `GR ${student.admission_no}` : "", student?.roll_number ? `Roll ${student.roll_number}` : ""].filter(Boolean).join(" · ")}
          </p>
        </div>
        <div className="portal-banner-stat">
          <strong>{summary?.percent === null || !summary ? "—" : `${summary.percent}%`}</strong>
          <span>attendance this month</span>
        </div>
      </section>

      <div className="portal-dash-grid">
        <section className="resource-card portal-section" aria-label="Attendance calendar">
          <div className="portal-section-head portal-head-row">
            <h2>Attendance</h2>
            <span className="muted">{now.toLocaleDateString("en-IN", { month: "long", year: "numeric" })}</span>
          </div>
          <Loaded load={attendance} what="Attendance">
            {() => (
              <>
                <div className="portal-calendar" role="grid" aria-label="This month's attendance">
                  {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => (
                    <span key={`h${i}`} className="portal-cal-head" aria-hidden>
                      {d}
                    </span>
                  ))}
                  {monthGrid(year, month).map((day, i) => {
                    const mark = day ? byDay.get(day) : undefined;
                    const cls = mark === 1 ? " is-present" : mark === 2 ? " is-late" : mark === 3 ? " is-leave" : mark === 0 ? " is-absent" : day === now.getDate() ? " is-today" : "";
                    return (
                      <span key={i} className={`portal-cal-day${cls}`} aria-label={day ? `${day}${mark === 1 ? " present" : mark === 2 ? " late" : mark === 3 ? " leave" : mark === 0 ? " absent" : ""}` : undefined}>
                        {day ?? ""}
                      </span>
                    );
                  })}
                </div>
                <p className="portal-cal-legend">
                  <span className="dot is-present" /> Present {summary?.present ?? 0}
                  {summary?.late ? (
                    <>
                      {" "}<span className="dot is-late" /> Late {summary.late}
                    </>
                  ) : null}{" "}
                  <span className="dot is-absent" /> Absent {summary?.absent ?? 0}
                  {summary?.leave ? (
                    <>
                      {" "}<span className="dot is-leave" /> Leave {summary.leave}
                    </>
                  ) : null}
                </p>
              </>
            )}
          </Loaded>
        </section>

        <section className="resource-card portal-section" aria-label="Today's classes">
          <div className="portal-section-head portal-head-row">
            <h2>Today&apos;s classes</h2>
            <span className="muted">{today}</span>
          </div>
          <Loaded load={timetable} what="The class timetable" empty={(rows) => !rows?.some((slot) => !slot.day || slot.day.toLowerCase() === today.toLowerCase())}>
            {(rows) => (
              <ul className="portal-list">
                {[...rows]
                  .filter((slot) => !slot.day || slot.day.toLowerCase() === today.toLowerCase())
                  .sort((a, b) => a.start_time.localeCompare(b.start_time))
                  .map((slot) => (
                  <li key={slot.id}>
                    <span>
                      {clockTime(slot.start_time)} – {clockTime(slot.end_time)}
                    </span>
                    <strong>{slot.subject?.name || slot.note || "Break"}</strong>
                    <span className="muted">{[slot.teacher_first_name, slot.teacher_last_name].filter(Boolean).join(" ")}</span>
                  </li>
                ))}
              </ul>
            )}
          </Loaded>
          <Link className="link-btn" href="/student/timetable">
            Full timetable →
          </Link>
        </section>
      </div>

      <section className="resource-card portal-section" aria-label="Latest notices">
        <div className="portal-section-head portal-head-row">
          <h2>Latest notices</h2>
          <Link className="link-btn" href="/student/announcements">
            All notices →
          </Link>
        </div>
        <Loaded load={announcements} what="Announcements" empty={(page) => !page.data?.length}>
          {(page) => <AnnouncementList items={page.data.slice(0, 4)} />}
        </Loaded>
      </section>
    </div>
  );
}

// ---------- Attendance ----------

export function AttendanceSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const today = new Date();
  const [month, setMonth] = useState(`${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`);
  const [year, mon] = month.split("-").map(Number);
  const load = usePortalData(() => portalGet<AttendanceBundle>(rolePath(session, "attendance"), { ...childQuery(session), month: mon, year }), [session.role, student?.id, month]);
  return (
    <Section title="Attendance" description="Days marked by the class teacher.">
      <label className="portal-filter">
        <span>Month</span>
        <input type="month" value={month} max={`${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`} onChange={(event) => event.target.value && setMonth(event.target.value)} />
      </label>
      <Loaded load={load} what="Attendance">
        {(data) => {
          const summary = attendanceSummary(data.attendance);
          if (!data.attendance.length) return <div className="portal-empty">No attendance has been marked for this month yet.</div>;
          const rows = [...data.attendance].sort((a, b) => String(b.date).localeCompare(String(a.date)));
          return (
            <>
              <div className="portal-stats">
                <Stat label="Present" value={summary.present} tone="green" />
                {summary.late ? <Stat label="Late (counted as present)" value={summary.late} tone="amber" /> : null}
                {summary.leave ? <Stat label="Leave" value={summary.leave} /> : null}
                <Stat label="Absent" value={summary.absent} tone={summary.absent ? "red" : undefined} />
                <Stat label="Attendance" value={summary.percent === null ? "—" : `${summary.percent}%`} />
              </div>
              <ul className="portal-list">
                {rows.map((row) => (
                  <li key={row.id}>
                    <span>{shortDate(row.date)}</span>
                    {Number(row.type) === 1 ? <Chip tone="green">Present</Chip> : Number(row.type) === 2 ? <Chip tone="amber">Late</Chip> : Number(row.type) === 3 ? <Chip tone="blue">Leave</Chip> : Number(row.type) === 0 ? <Chip tone="red">Absent</Chip> : <Chip tone="grey">Not marked</Chip>}
                    {row.remark ? <span className="muted">{row.remark}</span> : null}
                  </li>
                ))}
              </ul>
            </>
          );
        }}
      </Loaded>
    </Section>
  );
}

// ---------- Timetable ----------

export function TimetableSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const load = usePortalData(() => portalGet<TimetableSlot[]>(rolePath(session, "timetable"), childQuery(session)), [session.role, student?.id]);
  const today = new Date().toLocaleDateString("en-US", { weekday: "long" });
  return (
    <Section title="Timetable" description="The class timetable for this week.">
      <Loaded load={load} what="The class timetable" empty={(rows) => !rows?.length}>
        {(rows) => (
          <div className="portal-timetable">
            {timetableByDay(rows).map(({ day, slots }) => (
              <section key={day} className={`portal-day${day === today ? " is-today" : ""}`} aria-label={day}>
                <h2>
                  {day}
                  {day === today ? <Chip tone="amber">Today</Chip> : null}
                </h2>
                <ul className="portal-list">
                  {slots.map((slot) => (
                    <li key={slot.id}>
                      <span>
                        {clockTime(slot.start_time)} – {clockTime(slot.end_time)}
                      </span>
                      <strong>{slot.subject?.name || slot.note || "Break"}</strong>
                      <span className="muted">{[slot.teacher_first_name, slot.teacher_last_name].filter(Boolean).join(" ")}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </Loaded>
    </Section>
  );
}

// ---------- Homework ----------

export function HomeworkSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const load = usePortalData(
    async (): Promise<PortalResult<HomeworkPage>> => {
      if (session.role === "student") return portalGet<HomeworkPage>("/student/homework", { page_size: 50 });
      const result = await portalGet<{ data?: LaravelAssignment[] }>("/parent/assignments", childQuery(session));
      return result.ok ? { ok: true, data: homeworkFromAssignments(result.data) } : result;
    },
    [session.role, student?.id],
  );
  const tones: Record<string, "amber" | "green" | "blue" | "red"> = { pending: "amber", submitted: "blue", late: "red", graded: "green" };
  return (
    <Section title="Homework" description={session.role === "student" ? "Set by your teachers, newest deadline first." : "Homework set for your child, newest deadline first."}>
      <Loaded load={load} what={session.role === "parent" ? "Your child's homework" : "Homework"} empty={(page) => !page.items?.length}>
        {(page) => (
          <ul className="portal-cards">
            {page.items.map((item) => (
              <li key={item.id} className="portal-card">
                <div className="portal-card-head">
                  <strong>{item.title}</strong>
                  <Chip tone={tones[item.my_submission_status ?? "pending"] ?? "grey"}>{(item.my_submission_status ?? "pending").replace(/^\w/, (c) => c.toUpperCase())}</Chip>
                </div>
                <p className="muted">
                  {[item.subject_name, item.teacher_name].filter(Boolean).join(" · ")}
                  {item.deadline_at ? ` · Due ${shortDate(item.deadline_at)}` : ""}
                </p>
                {item.instructions ? <p>{item.instructions}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

// ---------- Exams ----------

export function ExamsSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const load = usePortalData(() => portalGet<Exam[]>(rolePath(session, "get-exam-list"), childQuery(session)), [session.role, student?.id]);
  return (
    <Section title="Exams" description="Exams for your class this session. Results appear here once the school publishes them.">
      <Loaded load={load} what="Exams" empty={(rows) => !rows?.length}>
        {(rows) => (
          <ul className="portal-cards">
            {rows.map((exam) => (
              <li key={exam.id} className="portal-card">
                <div className="portal-card-head">
                  <strong>{exam.name}</strong>
                  {Number(exam.publish) === 1 ? <Chip tone="green">Results published</Chip> : <Chip tone="grey">Upcoming / in progress</Chip>}
                </div>
                <p className="muted">
                  {[exam.session_year, exam.exam_starting_date ? `${shortDate(exam.exam_starting_date)} – ${shortDate(exam.exam_ending_date)}` : ""].filter(Boolean).join(" · ")}
                </p>
                {exam.description ? <p>{exam.description}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

// ---------- Subjects ----------

export function SubjectsSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const load = usePortalData(() => portalGet<SubjectBundle>(rolePath(session, "subjects"), childQuery(session)), [session.role, student?.id]);
  return (
    <Section title="Subjects">
      <Loaded load={load} what="Subjects" empty={(data) => !data.core_subject?.length && !data.elective_subject?.length}>
        {(data) => (
          <ul className="portal-chips">
            {[...data.core_subject, ...data.elective_subject].map((subject) => (
              <li key={subject.id} style={subject.bg_color ? { borderColor: subject.bg_color } : undefined}>
                <strong>{subject.name}</strong>
                {subject.code ? <span className="muted"> {subject.code}</span> : null}
                {subject.type ? <span className="muted"> · {subject.type}</span> : null}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

// ---------- Announcements ----------

function AnnouncementList({ items }: { items: AnnouncementPage["data"] }) {
  return (
    <ul className="portal-cards">
      {items.map((item) => (
        <li key={item.id} className="portal-card">
          <div className="portal-card-head">
            <strong>{item.title}</strong>
            <span className="muted">{shortDate(item.created_at)}</span>
          </div>
          {item.description ? <p>{item.description}</p> : null}
        </li>
      ))}
    </ul>
  );
}

export function AnnouncementsSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const [page, setPage] = useState(1);
  const load = usePortalData(() => portalGet<AnnouncementPage>(rolePath(session, "announcements"), { ...childQuery(session), page }), [session.role, student?.id, page]);
  return (
    <Section title="Announcements" description="Notices from the school.">
      <Loaded load={load} what="Announcements" empty={(data) => !data.data?.length}>
        {(data) => (
          <>
            <AnnouncementList items={data.data} />
            {data.last_page > 1 ? (
              <div className="portal-pager">
                <button type="button" className="btn-pill" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  ← Newer
                </button>
                <span className="muted">
                  Page {data.current_page} of {data.last_page}
                </span>
                <button type="button" className="btn-pill" disabled={page >= data.last_page} onClick={() => setPage((p) => p + 1)}>
                  Older →
                </button>
              </div>
            ) : null}
          </>
        )}
      </Loaded>
    </Section>
  );
}

// ---------- Fees ----------

export function FeesSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  // Students: /student/fees/balance + /payments. Parents: /parent/fees?child_id, converted to the same shape.
  const parentFees = usePortalData(
    async (): Promise<PortalResult<ReturnType<typeof feesFromParentList>>> => {
      if (session.role !== "parent") return { ok: false, comingSoon: false, message: "", status: 0 };
      const result = await portalGet<{ data?: LaravelFee[] }>("/parent/fees", childQuery(session));
      return result.ok ? { ok: true, data: feesFromParentList(result.data) } : result;
    },
    [session.role, student?.id],
  );
  const studentBalance = usePortalData(() => (session.role === "student" ? portalGet<FeeBalance>("/student/fees/balance") : Promise.resolve<PortalResult<FeeBalance>>({ ok: false, comingSoon: false, message: "", status: 0 })), [session.role, student?.id]);
  const studentPayments = usePortalData(() => (session.role === "student" ? portalGet<FeePayments>("/student/fees/payments") : Promise.resolve<PortalResult<FeePayments>>({ ok: false, comingSoon: false, message: "", status: 0 })), [session.role, student?.id]);
  const balance = session.role === "student" ? studentBalance : mapLoad(parentFees, (d) => d.balance);
  const payments = session.role === "student" ? studentPayments : mapLoad(parentFees, (d) => d.payments);
  return (
    <>
      <Section title="Fees" description="What's due, by installment. Pay at the school office; online payment isn't available here yet.">
        <Loaded load={balance} what="Fees">
          {(data) => (
            <>
              <div className="portal-stats">
                <Stat label="Total fees" value={rupees(data.payable)} />
                <Stat label="Paid" value={rupees(data.paid)} tone="green" />
                <Stat label="Outstanding" value={rupees(data.outstanding)} tone={data.outstanding > 0 ? "amber" : "green"} />
              </div>
              {data.assignments.flatMap((a) => a.installments).length ? (
                <table className="portal-table">
                  <thead>
                    <tr>
                      <th>Installment</th>
                      <th>Due</th>
                      <th>Amount</th>
                      <th>Outstanding</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.assignments.flatMap((a) =>
                      a.installments.map((inst) => (
                        <tr key={`${a.assignment_id}-${inst.id}`}>
                          <td data-label="Installment">{inst.name}</td>
                          <td data-label="Due">{shortDate(inst.due_date)}</td>
                          <td data-label="Amount">{rupees(inst.amount)}</td>
                          <td data-label="Outstanding">{inst.outstanding > 0 ? rupees(inst.outstanding) : <Chip tone="green">Paid</Chip>}</td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              ) : (
                <div className="portal-empty">No fees have been assigned yet.</div>
              )}
            </>
          )}
        </Loaded>
      </Section>
      {balance.state === "ok" ? (
        <Section title="Payments">
          <Loaded load={payments} what="Payment history" empty={(data) => !data.items?.length}>
            {(data) => (
              <ul className="portal-list">
                {data.items.map((p) => (
                  <li key={p.id}>
                    <span>{shortDate(p.paid_on)}</span>
                    <strong>{rupees(p.amount)}</strong>
                    <span className="muted">{[p.method, p.receipt_no ? `Receipt ${p.receipt_no}` : ""].filter(Boolean).join(" · ")}</span>
                    {p.status && p.status !== "success" ? <Chip tone="grey">{p.status}</Chip> : null}
                  </li>
                ))}
              </ul>
            )}
          </Loaded>
        </Section>
      ) : null}
    </>
  );
}

// ---------- Results ----------

export function ResultsSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const load = usePortalData(() => portalGet<{ data?: ExamMarks[] }>(rolePath(session, "exam-marks"), childQuery(session)), [session.role, student?.id]);
  return (
    <Section title="Results" description="Exams whose results the school has published.">
      <Loaded load={load} what="Results" empty={(page) => !page?.data?.length}>
        {(page) => (
          <ul className="portal-cards">
            {(page.data ?? []).map((exam) => (
              <li key={exam.id} className="portal-card">
                <div className="portal-card-head">
                  <strong>{exam.name}</strong>
                  {exam.result ? (
                    (() => {
                      const outcome = portalExamOutcome(exam.result).outcome;
                      return outcome === "pass" ? <Chip tone="green">Passed</Chip> : outcome === "absent" ? <Chip tone="amber">Absent</Chip> : <Chip tone="red">Not passed</Chip>;
                    })()
                  ) : (
                    <Chip tone="grey">Result not ready</Chip>
                  )}
                </div>
                {exam.result ? (
                  <p>
                    <strong>
                      {exam.result.total_obtained ?? "—"} / {exam.result.total_max_marks ?? "—"}
                    </strong>
                    {exam.result.percentage !== null && exam.result.percentage !== undefined ? <span className="muted"> · {Number(exam.result.percentage).toFixed(1)}%</span> : null}
                  </p>
                ) : null}
                {exam.result?.subjects?.length ? (
                  <ul className="portal-subject-marks">
                    {exam.result.subjects
                      .filter((subject) => subject.status !== "withheld")
                      .map((subject, index) => (
                        <li key={`${subject.subject_name}-${index}`}>
                          {subject.subject_name ?? "Subject"}:{" "}
                          {subject.status === "absent" ? <strong className="ops-absent">AB (0 / {subject.max_marks ?? "—"})</strong> : `${subject.marks_obtained ?? "—"} / ${subject.max_marks ?? "—"}`}
                        </li>
                      ))}
                  </ul>
                ) : null}
                {exam.result && portalExamOutcome(exam.result).absent.length ? <p className="muted">Absent in {portalExamOutcome(exam.result).absent.join(", ")} (counted as 0).</p> : null}
                {exam.exam_date ? <p className="muted">{shortDate(exam.exam_date)}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

// ---------- Teachers, holidays, guardian, notifications ----------

export function TeachersSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const load = usePortalData(() => portalGet<SubjectTeacher[]>("/teachers", teachersQuery(session)), [session.role, student?.id]);
  return (
    <Section title="Teachers" description="Who teaches each subject in this class.">
      <Loaded load={load} what="Teachers" empty={(rows) => !rows?.length}>
        {(rows) => (
          <ul className="portal-cards portal-cards-grid">
            {rows.map((row) => {
              const name = row.teacher?.full_name || [row.teacher?.first_name, row.teacher?.last_name].filter(Boolean).join(" ") || "Teacher";
              return (
                <li key={row.id} className="portal-card">
                  <div className="portal-card-head">
                    <strong>{name}</strong>
                  </div>
                  <p className="muted">{row.subject?.name_with_type || row.subject?.name || "—"}</p>
                </li>
              );
            })}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

export function HolidaysSection() {
  const load = usePortalData(() => portalGet<Holiday[]>("/holidays"), []);
  return (
    <Section title="Holidays" description="School holidays this session.">
      <Loaded load={load} what="Holidays" empty={(rows) => !rows?.length}>
        {(rows) => (
          <ul className="portal-list">
            {[...rows].sort((a, b) => String(a.date).localeCompare(String(b.date))).map((h) => (
              <li key={h.id}>
                <span>
                  {shortDate(h.date)}
                  {h.end_date && h.end_date !== h.date ? ` – ${shortDate(h.end_date)}` : ""}
                </span>
                <strong>{h.title}</strong>
                {h.description ? <span className="muted">{h.description}</span> : null}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}

export function GuardianSection() {
  const load = usePortalData(() => portalGet<{ guardian?: Guardian | null }>("/student/guradian-details"), []);
  return (
    <Section title="Guardian details">
      <Loaded load={load} what="Guardian details" empty={(data) => !data?.guardian?.id}>
        {(data) => (
          <dl className="people-info">
            <div>
              <dt>Name</dt>
              <dd>{personName(data.guardian)}</dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd>{data.guardian?.email || "—"}</dd>
            </div>
            <div>
              <dt>Phone</dt>
              <dd>{data.guardian?.mobile || "—"}</dd>
            </div>
            <div>
              <dt>Occupation</dt>
              <dd>{data.guardian?.occupation || "—"}</dd>
            </div>
          </dl>
        )}
      </Loaded>
    </Section>
  );
}

export function NotificationsSection() {
  const load = usePortalData(() => portalGet<PortalNotification[] | { data?: PortalNotification[] }>("/notifications"), []);
  return (
    <Section title="Notifications">
      <Loaded load={load} what="Notifications" empty={(data) => !(Array.isArray(data) ? data : data?.data ?? []).length}>
        {(data) => (
          <ul className="portal-cards">
            {(Array.isArray(data) ? data : data?.data ?? []).map((n) => (
              <li key={n.id} className="portal-card">
                <div className="portal-card-head">
                  <strong>{n.title}</strong>
                  <span className="muted">{shortDate(n.created_at)}</span>
                </div>
                {n.message ? <p>{n.message}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Section>
  );
}


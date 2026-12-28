"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, apiErrorMessage, invalidateApiCache } from "@/lib/api";
import type { Announcement } from "@/lib/operations/types";
import { dashboardAnnouncements, dashboardLeaves, LEAVE_STATUS_LABEL, type DashboardLeave } from "@/lib/schoolDashboard";
import { readWorkspace } from "@/lib/workspace";
import { IconCalendar, IconExam, IconFees, IconHome, IconPlus, IconTeacher, IconUsers } from "@/lib/icons";
import type { SchoolRecord } from "@/lib/school";
import { CopyText } from "@/components/ui/CopyText";
import { STUDENT_LOGIN_BY_ADMISSION_NO } from "@/components/school/appSignIn";

type SchoolAdminMe = {
  id?: string;
  email?: string;
  first_name?: string;
  last_name?: string;
  mobile?: string | null;
  role?: string;
  school_id?: number | null;
  status?: number;
};

export default function SchoolAdminPage() {
  const [school, setSchool] = useState<SchoolRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const load = useCallback(async (fresh = false) => {
    if (fresh) invalidateApiCache();
    setLoading(true);
    setError("");
    setNotFound(false);
    const [me, schoolResult] = await Promise.all([
      api<SchoolAdminMe>("/school-admin/me"),
      api<SchoolRecord>("/school-admin/school"),
    ]);
    if (me.status === 403 || schoolResult.status === 403) {
      setError("This account is not a school admin.");
      setLoading(false);
      return;
    }
    if (!me.ok) {
      setError(apiErrorMessage(me.data, "Unable to load your school admin profile."));
      setLoading(false);
      return;
    }
    if (schoolResult.status === 404) {
      setNotFound(true);
      setSchool(null);
      setLoading(false);
      return;
    }
    if (!schoolResult.ok || !schoolResult.data?.id) {
      setError(apiErrorMessage(schoolResult.data, "Unable to load your school."));
      setLoading(false);
      return;
    }
    setSchool(schoolResult.data);
    setReloadKey((value) => value + 1);
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="inst-dash">
      <header className="inst-dash-head">
        <div>
          <h1>
            <span className="inst-dash-head-icon" aria-hidden>
              <IconHome width={20} height={20} />
            </span>
            Dashboard
          </h1>
          <p>Students, attendance, fees and today&apos;s school activity.</p>
        </div>
        <div className="inst-dash-actions">
          <Link className="inst-dash-btn" href="/school/teachers/new">
            <IconPlus width={14} height={14} />
            Add teacher
          </Link>
          <button className="inst-dash-btn" type="button" onClick={() => void load(true)} disabled={loading}>
            Refresh
          </button>
        </div>
      </header>

      {loading && !school ? <ProfileSkeleton /> : null}

      {error ? (
        <section className="inst-dash-card">
          <div className="alert alert-danger">{error}</div>
          <div className="page-actions">
            <button className="btn-pill btn-pill-green" type="button" onClick={() => void load(true)}>
              Retry
            </button>
          </div>
        </section>
      ) : null}

      {!loading && notFound ? (
        <section className="inst-dash-card inst-dash-empty">
          <span className="inst-dash-empty-icon" aria-hidden>
            <IconHome width={22} height={22} />
          </span>
          <h2>No school assigned</h2>
          <p>This account does not have a school yet. Ask the platform admin to assign one.</p>
        </section>
      ) : null}

      {school ? <SchoolProfile school={school} /> : null}
      {school ? <SchoolDashboard schoolId={school.id} reloadKey={reloadKey} /> : null}
    </div>
  );
}

function schoolLogo(value: string | null | undefined): string | null {
  const logo = (value || "").trim();
  if (!logo) return null;
  return /^https?:\/\//i.test(logo) || logo.startsWith("/") ? logo : null;
}

function schoolPlace(school: SchoolRecord): string {
  const address = (school.address || "").trim();
  if (address) return address;
  return [school.city, school.state, school.country].filter(Boolean).join(", ");
}

function SchoolProfile({ school }: { school: SchoolRecord }) {
  const logo = schoolLogo(school.logo);
  const place = schoolPlace(school);
  const website = (school.website || school.domain || "").trim();
  const websiteHref = website ? (website.startsWith("http://") || website.startsWith("https://") ? website : `https://${website}`) : "";

  return (
    <section className="inst-dash-card inst-dash-profile" aria-label="School profile">
      <div className="inst-dash-profile-main">
        {logo ? (
          <img className="inst-dash-logo" src={logo} alt="" />
        ) : (
          <span className="inst-dash-logo is-fallback" aria-hidden>
            {(school.name || "S").charAt(0).toUpperCase()}
          </span>
        )}
        <div>
          <div className="inst-dash-profile-title">
            <h2>{school.name || "Your school"}</h2>
            {school.code ? <span className="inst-dash-code">{school.code}</span> : null}
            <span className={`inst-dash-status ${school.status === 1 ? "is-on" : ""}`}>{school.status === 1 ? "Active" : "Inactive"}</span>
          </div>
          <p className="inst-dash-profile-meta">{place || "Campus details can be updated in Settings."}</p>
          {websiteHref ? (
            <a className="inst-dash-link" href={websiteHref} target="_blank" rel="noreferrer">
              {website.replace(/^https?:\/\//, "")}
            </a>
          ) : null}
        </div>
      </div>
      <div className="inst-dash-profile-code">
        <p>School code for apps and the student website</p>
        <CopyText value={school.code} className="school-code-big" />
        <small>
          Students, parents and staff type this code to sign in
          {STUDENT_LOGIN_BY_ADMISSION_NO ? ". Students then use their admission number." : "."}
        </small>
      </div>
    </section>
  );
}

type Summary = {
  students?: number;
  classes?: number;
  subjects?: number;
  exams?: number;
  fees?: number;
  teachers?: number;
  attendance_today?: { present?: number; absent?: number; late?: number };
  announcements?: number;
  leaves_today?: { count?: number; items?: { id: number; reason: string | null; user_id?: number | null }[] };
  finance_months?: { month: string; expenses: number; fee_charges: number }[];
};

type ActivityItem = {
  id: string;
  href: string;
  badge: string;
  title: string;
  detail: string;
  when: string;
};

/**
 * Counts, today's attendance and leaves, and fee totals come from the school-admin APIs
 * for this school only.
 */
function SchoolDashboard({ schoolId, reloadKey }: { schoolId: number; reloadKey: number }) {
  const [counts, setCounts] = useState<Record<string, number> | null>(null);
  const [attendance, setAttendance] = useState<{ present: number; absent: number; late?: number } | null>(null);
  const [leaves, setLeaves] = useState<{ count: number; items: DashboardLeave[] } | null>(null);
  const [notices, setNotices] = useState<Announcement[] | null>(null);
  const [noticeError, setNoticeError] = useState("");
  const [months, setMonths] = useState<{ month: string; expenses: number; fee_charges: number }[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [fees, setFees] = useState<{ collected: number; payments: number; pending: number } | null>(null);

  useEffect(() => {
    setSessionId(readWorkspace());
    function onWorkspace(event: Event) {
      setSessionId((event as CustomEvent<string>).detail || "");
    }
    window.addEventListener("school-workspace-change", onWorkspace);
    return () => window.removeEventListener("school-workspace-change", onWorkspace);
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function loadCounts() {
      setLoading(true);
      setError("");
      const session = /^\d+$/.test(sessionId) ? `?session_year_id=${sessionId}` : "";
      const result = await api<Summary>(`/school-admin/academics/summary${session}`);
      if (cancelled) return;
      if (!result.ok) {
        setError(apiErrorMessage(result.data, "Unable to load dashboard counts."));
        setLoading(false);
        return;
      }
      const data = result.data;
      setCounts({
        students: Number(data.students ?? 0),
        classes: Number(data.classes ?? 0),
        subjects: Number(data.subjects ?? 0),
        teachers: Number(data.teachers ?? 0),
        exams: Number(data.exams ?? 0),
        fees: Number(data.fees ?? 0),
      });
      setAttendance({
        present: Number(data.attendance_today?.present ?? 0),
        absent: Number(data.attendance_today?.absent ?? 0),
        late: data.attendance_today?.late === undefined ? undefined : Number(data.attendance_today.late),
      });
      const leaveItems = data.leaves_today?.items ?? [];
      setLeaves({
        count: Number(data.leaves_today?.count ?? 0),
        items: leaveItems.map((row) => ({ id: row.id, name: "", code: "", kind: "student", group: "", type: "Leave", reason: row.reason || "Leave", from_date: "", to_date: "", status: 0 })),
      });
      void dashboardLeaves(leaveItems).then((items) => {
        if (!cancelled) setLeaves({ count: Number(data.leaves_today?.count ?? 0), items });
      });
      setMonths((data.finance_months ?? []).map((row) => ({ month: row.month, expenses: Number(row.expenses || 0), fee_charges: Number(row.fee_charges || 0) })));
      setLoading(false);
    }
    void loadCounts();
    return () => {
      cancelled = true;
    };
  }, [schoolId, sessionId, reloadKey]);

  useEffect(() => {
    let cancelled = false;
    const now = new Date();
    const pad = (n: number) => String(n).padStart(2, "0");
    const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
    const monthStart = `${today.slice(0, 8)}01`;
    void Promise.all([
      api<{ total_collected?: number; payment_count?: number }>(`/school-admin/fees/collection-report?from_date=${monthStart}&to_date=${today}`),
      api<{ summary?: { outstanding?: number } }>("/school-admin/fees/outstanding?page=1&page_size=1"),
    ]).then(([collection, outstanding]) => {
      if (cancelled || !collection.ok || !outstanding.ok) return;
      setFees({ collected: Number(collection.data.total_collected ?? 0), payments: Number(collection.data.payment_count ?? 0), pending: Number(outstanding.data.summary?.outstanding ?? 0) });
    });
    return () => {
      cancelled = true;
    };
  }, [schoolId, reloadKey]);

  useEffect(() => {
    let cancelled = false;
    dashboardAnnouncements()
      .then((rows) => {
        if (!cancelled) {
          setNotices(rows);
          setNoticeError("");
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) setNoticeError(caught instanceof Error ? caught.message : "Unable to load announcements.");
      });
    return () => {
      cancelled = true;
    };
  }, [schoolId, reloadKey]);

  const marked = (attendance?.present ?? 0) + (attendance?.absent ?? 0);
  const attendancePct = marked > 0 ? Math.round(((attendance?.present ?? 0) / marked) * 1000) / 10 : null;
  const peak = Math.max(1, ...months.flatMap((month) => [month.expenses, month.fee_charges]));

  const activity = useMemo(() => {
    const items: ActivityItem[] = [];
    for (const leave of leaves?.items ?? []) {
      items.push({
        id: `leave-${leave.id}`,
        href: "/school/student-leave",
        badge: "Leave",
        title: leave.name || "Leave request",
        detail: [leave.group, leave.reason, LEAVE_STATUS_LABEL[leave.status]].filter(Boolean).join(" · "),
        when: leave.from_date || "Today",
      });
    }
    for (const notice of notices ?? []) {
      items.push({
        id: `notice-${notice.id}`,
        href: "/school/announcement",
        badge: notice.status === "scheduled" ? "Scheduled" : "Notice",
        title: notice.title,
        detail: notice.description || "Announcement",
        when: (notice.publish_at ?? notice.created_at ?? "").slice(0, 10),
      });
    }
    return items.slice(0, 8);
  }, [leaves, notices]);

  return (
    <>
      {error ? <div className="alert alert-danger">{error}</div> : null}

      <section className="inst-dash-kpis" aria-label="Key metrics">
        <Kpi href="/school/students" label="Total students" value={counts ? counts.students.toLocaleString("en-IN") : undefined} hint={counts ? `${counts.classes} classes` : "Loading"} icon={<IconUsers width={18} height={18} />} tone="indigo" />
        <Kpi href="/school/teachers" label="Total teachers" value={counts ? String(counts.teachers) : undefined} hint={counts ? `${counts.subjects} subjects` : "Loading"} icon={<IconTeacher width={18} height={18} />} tone="green" />
        <Kpi
          href="/school/attendance"
          label="Today's attendance"
          value={attendance ? (attendancePct === null ? "—" : `${attendancePct}%`) : undefined}
          hint={attendance ? (marked === 0 ? "Not marked yet" : `${attendance.present} present${attendance.late ? ` (including ${attendance.late} late)` : ""}, ${attendance.absent} absent`) : "Loading"}
          icon={<IconCalendar width={18} height={18} />}
          tone="amber"
        />
        <Kpi
          href="/school/fees/outstanding"
          label="Pending fees"
          value={fees ? rupees(fees.pending) : undefined}
          hint={fees ? `${rupees(fees.collected)} collected this month` : "Loading"}
          icon={<IconFees width={18} height={18} />}
          tone="rose"
        />
      </section>

      <section className="inst-dash-split">
        <article className="inst-dash-card">
          <div className="inst-dash-card-head">
            <h2>Quick actions</h2>
          </div>
          <div className="inst-dash-quick">
            <Quick href="/school/students/new" title="New student admission" subtitle="Register a student profile" icon={<IconUsers width={16} height={16} />} tone="indigo" />
            <Quick href="/school/attendance/mark" title="Mark class attendance" subtitle="Daily present and absent log" icon={<IconCalendar width={16} height={16} />} tone="green" />
            <Quick href="/school/fees/collect" title="Collect fee" subtitle="Record a payment and receipt" icon={<IconFees width={16} height={16} />} tone="amber" />
            <Quick href="/school/offline-exams" title="Exams and results" subtitle="Schedules, marks and report cards" icon={<IconExam width={16} height={16} />} tone="violet" />
          </div>
        </article>

        <article className="inst-dash-card">
          <div className="inst-dash-card-head">
            <h2>Recent activity</h2>
            <Link className="inst-dash-link" href="/school/announcement">View notices</Link>
          </div>
          {noticeError ? <p className="inst-dash-note">{noticeError}</p> : null}
          {loading && !leaves && notices === null ? <div className="skeleton" style={{ height: 160 }} /> : null}
          {!loading && activity.length === 0 && !noticeError ? (
            <div className="inst-dash-empty is-compact">
              <h3>No activity yet</h3>
              <p>Leave requests and published announcements will show here.</p>
            </div>
          ) : (
            <ul className="inst-dash-activity">
              {activity.map((item) => (
                <li key={item.id}>
                  <Link href={item.href}>
                    <span className="inst-dash-badge">{item.badge}</span>
                    <span>
                      <strong>{item.title}</strong>
                      <small>{item.detail}</small>
                    </span>
                    <time>{item.when}</time>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </article>
      </section>

      <section className="inst-dash-card inst-dash-finance">
        <div className="inst-dash-card-head">
          <h2>Fee charges and expenses</h2>
          <Link className="inst-dash-link" href="/school/fees/collection">Collection report</Link>
        </div>
        {months.length === 0 ? (
          <p className="inst-dash-note">No fee charges or expenses are recorded for this session.</p>
        ) : (
          <div className="school-bars" role="img" aria-label="Fee charges and expenses by month">
            {months.map((month) => (
              <div key={`${month.month}-${month.expenses}-${month.fee_charges}`} className="school-bar-col">
                <div className="school-bar-pair">
                  <span style={{ height: `${(month.fee_charges / peak) * 100}%` }} className="is-fee" title={`Fee charges ${month.fee_charges}`} />
                  <span style={{ height: `${(month.expenses / peak) * 100}%` }} className="is-expense" title={`Expenses ${month.expenses}`} />
                </div>
                <small>{month.month}</small>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}

function rupees(value: number): string {
  return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function Kpi({ href, label, value, hint, icon, tone }: { href: string; label: string; value?: string; hint: string; icon: ReactNode; tone: string }) {
  return (
    <Link className="inst-dash-kpi" href={href}>
      <div>
        <p>{label}</p>
        <strong>{value ?? "—"}</strong>
        <small>{hint}</small>
      </div>
      <span className={`inst-dash-kpi-icon is-${tone}`} aria-hidden>
        {icon}
      </span>
    </Link>
  );
}

function Quick({ href, title, subtitle, icon, tone }: { href: string; title: string; subtitle: string; icon: ReactNode; tone: string }) {
  return (
    <Link className="inst-dash-quick-item" href={href}>
      <span className={`inst-dash-kpi-icon is-${tone}`} aria-hidden>
        {icon}
      </span>
      <span>
        <strong>{title}</strong>
        <small>{subtitle}</small>
      </span>
    </Link>
  );
}

function ProfileSkeleton() {
  return (
    <section className="inst-dash-card">
      <div className="skeleton" style={{ height: 96 }} />
    </section>
  );
}

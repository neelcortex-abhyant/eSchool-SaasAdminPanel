"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  PORTAL_EXPIRED_EVENT,
  classLabel,
  currentStudent,
  loadPortalSession,
  personName,
  portalLogout,
  savePortalSession,
  type PortalSession,
} from "@/lib/portal/api";

export type PortalNavItem = { href: string; label: string; icon: string; soon?: boolean; studentOnly?: boolean };

/**
 * The portal's menu, in the order of the student web that came with the eSchool package
 * (Home, Subjects, Assignments, Timetable, Noticeboard, Exams, Result, …). Items whose backend
 * routes aren't usable from the web yet are marked soon and open a "coming soon" page.
 */
export const PORTAL_NAV: PortalNavItem[] = [
  { href: "/student/home", label: "Home", icon: "⌂" },
  { href: "/student/subjects", label: "My subjects", icon: "📘" },
  { href: "/student/homework", label: "Homework", icon: "✎" },
  { href: "/student/timetable", label: "Timetable", icon: "🗓" },
  { href: "/student/announcements", label: "Noticeboard", icon: "📣" },
  { href: "/student/attendance", label: "Attendance", icon: "✓" },
  { href: "/student/exams", label: "Exams", icon: "📝" },
  { href: "/student/results", label: "Results", icon: "🏅" },
  { href: "/student/fees", label: "Fees", icon: "₹" },
  { href: "/student/teachers", label: "Teachers", icon: "👩‍🏫" },
  { href: "/student/holidays", label: "Holidays", icon: "🏖" },
  { href: "/student/guardian", label: "Guardian details", icon: "👪", studentOnly: true },
  { href: "/student/notifications", label: "Notifications", icon: "🔔" },
  { href: "/student/more/chats", label: "Chats", icon: "💬", soon: true },
  { href: "/student/more/diary", label: "Diary", icon: "📔", soon: true },
  { href: "/student/more/transport", label: "Transportation", icon: "🚌", soon: true },
  { href: "/student/more/gallery", label: "Gallery", icon: "🖼", soon: true },
  { href: "/student/more/certificates", label: "Certificates", icon: "📜", soon: true },
];

const SessionContext = createContext<PortalSession | null>(null);

/** The signed-in portal session (always set inside PortalShell). */
export function usePortalSession(): PortalSession {
  const session = useContext(SessionContext);
  if (!session) throw new Error("usePortalSession is used outside PortalShell");
  return session;
}

/**
 * Frame for every signed-in portal page: a sidebar menu (a drawer on phones), a header with the
 * page title, child picker and sign-out, then the page. With no saved session it opens the
 * sign-in page (keeping this page as ?next=); a session the server refuses does the same with
 * ?expired=1.
 */
export default function PortalShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState<PortalSession | null>(null);
  const [checked, setChecked] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const saved = loadPortalSession();
    if (!saved) {
      router.replace(`/student?next=${encodeURIComponent(pathname)}`);
      return;
    }
    setSession(saved);
    setChecked(true);
  }, [router, pathname]);

  useEffect(() => {
    function onExpired() {
      router.replace(`/student?expired=1&next=${encodeURIComponent(window.location.pathname)}`);
    }
    window.addEventListener(PORTAL_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(PORTAL_EXPIRED_EVENT, onExpired);
  }, [router]);

  useEffect(() => setMenuOpen(false), [pathname]);

  const pickChild = useCallback(
    (childId: number) => {
      if (!session) return;
      const next = { ...session, childId };
      savePortalSession(next);
      setSession(next);
    },
    [session],
  );

  if (!checked || !session) {
    return (
      <main className="portal-loading" aria-busy>
        <span className="login-spinner is-dark" aria-hidden /> Opening your portal…
      </main>
    );
  }

  const student = currentStudent(session);
  const school = student?.school ?? session.parent?.school ?? null;
  const kids = session.parent?.children ?? [];
  const nav = PORTAL_NAV.filter((item) => !(item.studentOnly && session.role !== "student"));
  const title = nav.find((item) => pathname === item.href || pathname.startsWith(`${item.href}/`))?.label ?? "Home";
  const userName = session.role === "parent" ? personName(session.parent) : personName(student);

  return (
    <SessionContext.Provider value={session}>
      <div className={`portal-app${menuOpen ? " menu-open" : ""}`}>
        <aside className="portal-sidebar" aria-label="Portal menu">
          <div className="portal-brand">
            <span className="portal-brand-mark" aria-hidden>
              I
            </span>
            <div>
              <strong>{school?.name || "InstituteEra"}</strong>
              <small>{session.role === "student" ? "Student portal" : "Parent portal"}</small>
            </div>
          </div>
          <nav className="portal-side-nav" aria-label="Portal">
            {nav.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link key={item.href} href={item.href} className={active ? "is-active" : ""} aria-current={active ? "page" : undefined}>
                  <span className="portal-nav-icon" aria-hidden>
                    {item.icon}
                  </span>
                  <span>{item.label}</span>
                  {item.soon ? <span className="portal-soon-tag">Soon</span> : null}
                </Link>
              );
            })}
          </nav>
          <div className="portal-side-foot">
            <Link href="/privacy">Privacy</Link>
            <Link href="/terms">Terms</Link>
          </div>
        </aside>
        {menuOpen ? <button type="button" className="portal-scrim" aria-label="Close menu" onClick={() => setMenuOpen(false)} /> : null}

        <div className="portal-body">
          <header className="portal-topbar">
            <button type="button" className="portal-menu-btn" aria-label="Open menu" aria-expanded={menuOpen} onClick={() => setMenuOpen((open) => !open)}>
              ☰
            </button>
            <h1 className="portal-page-title">{title}</h1>
            <div className="portal-header-actions">
              {session.role === "parent" && kids.length > 1 ? (
                <label className="portal-child">
                  <span>Child</span>
                  <select value={student?.id ?? ""} onChange={(event) => pickChild(Number(event.target.value))} aria-label="Choose a child">
                    {kids.map((child) => (
                      <option key={child.id} value={child.id}>
                        {personName(child)}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
              <span className="portal-user" title={userName}>
                <span className="portal-avatar" aria-hidden>
                  {userName.slice(0, 1)}
                </span>
                <span className="portal-user-name">{userName}</span>
              </span>
              <button
                type="button"
                className="btn-pill"
                onClick={async () => {
                  await portalLogout();
                  router.replace("/student");
                }}
              >
                Sign out
              </button>
            </div>
          </header>

          <div className="portal-who">
            <strong>{userName}</strong>
            <span className="muted">
              {session.role === "parent"
                ? student
                  ? `Viewing ${personName(student)}${classLabel(student) ? ` · ${classLabel(student)}` : ""}`
                  : "No children are linked to this account yet."
                : [classLabel(student), student?.admission_no ? `GR ${student.admission_no}` : ""].filter(Boolean).join(" · ")}
            </span>
          </div>

          {/* key: switching child reloads every section for that child */}
          <main className="portal-main" key={`${session.role}-${student?.id ?? 0}`}>
            {session.role === "parent" && !student ? (
              <div className="resource-card portal-empty">Ask the school to link your child to this parent account, then sign in again.</div>
            ) : (
              children
            )}
          </main>
        </div>
      </div>
    </SessionContext.Provider>
  );
}

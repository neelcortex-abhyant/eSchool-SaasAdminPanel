"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { IconLogoMark } from "@/lib/icons";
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
  { href: "/student/home", label: "Home", icon: "home" },
  { href: "/student/subjects", label: "My subjects", icon: "book" },
  { href: "/student/homework", label: "Homework", icon: "pencil" },
  { href: "/student/timetable", label: "Timetable", icon: "calendar" },
  { href: "/student/announcements", label: "Noticeboard", icon: "megaphone" },
  { href: "/student/attendance", label: "Attendance", icon: "check" },
  { href: "/student/exams", label: "Exams", icon: "clipboard" },
  { href: "/student/results", label: "Results", icon: "award" },
  { href: "/student/fees", label: "Fees", icon: "rupee" },
  { href: "/student/teachers", label: "Teachers", icon: "users" },
  { href: "/student/holidays", label: "Holidays", icon: "sun" },
  { href: "/student/guardian", label: "Guardian details", icon: "user", studentOnly: true },
  { href: "/student/notifications", label: "Notifications", icon: "bell" },
  { href: "/student/more/leave", label: "Leave", icon: "calendar" },
  { href: "/student/more/chats", label: "Chats", icon: "chat" },
  { href: "/student/more/diary", label: "Diary", icon: "notebook" },
  { href: "/student/more/transport", label: "Transportation", icon: "bus" },
  { href: "/student/more/gallery", label: "Gallery", icon: "image" },
  { href: "/student/more/certificates", label: "Certificates", icon: "file" },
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
              <IconLogoMark />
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
                    <NavIcon name={item.icon} />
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

/** Simple line icons for the portal menu (same stroke style as the admin panel). */
const NAV_ICON_PATHS: Record<string, string> = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z",
  book: "M4 4.5A2.5 2.5 0 0 1 6.5 2H20v17H6.5A2.5 2.5 0 0 0 4 21.5zM4 19.5A2.5 2.5 0 0 1 6.5 17H20",
  pencil: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
  calendar: "M3 5h18v16H3zM16 3v4M8 3v4M3 10h18",
  megaphone: "M3 11v2a1 1 0 0 0 1 1h3l5 4V6L7 10H4a1 1 0 0 0-1 1zM16 8a5 5 0 0 1 0 8M19 5a9 9 0 0 1 0 14",
  check: "M9 11l3 3 8-8M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9",
  clipboard: "M9 3h6v3H9zM8 5H5v16h14V5h-3M9 12h6M9 16h4",
  award: "M12 15a6 6 0 1 0 0-12 6 6 0 0 0 0 12zM8.2 13.9 7 22l5-3 5 3-1.2-8.1",
  rupee: "M6 3h12M6 8h12M14 21 6 13h3a5 5 0 0 0 0-10",
  users: "M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  sun: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4",
  user: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  bell: "M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0",
  chat: "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z",
  notebook: "M4 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H4zM8 3v18M12 8h4M12 12h4",
  bus: "M4 17V6a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v11zM4 11h16M7 21v-4M17 21v-4M7.5 14h.01M16.5 14h.01",
  image: "M3 3h18v18H3zM8.5 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM21 15l-5-5L5 21",
  file: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5",
};

function NavIcon({ name }: { name: string }) {
  const path = NAV_ICON_PATHS[name];
  if (!path) return <>{name}</>;
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d={path} />
    </svg>
  );
}

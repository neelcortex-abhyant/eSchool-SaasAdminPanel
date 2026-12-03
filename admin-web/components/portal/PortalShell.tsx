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

export const PORTAL_NAV = [
  { href: "/student/home", label: "Home" },
  { href: "/student/attendance", label: "Attendance" },
  { href: "/student/timetable", label: "Timetable" },
  { href: "/student/homework", label: "Homework" },
  { href: "/student/exams", label: "Exams" },
  { href: "/student/results", label: "Results" },
  { href: "/student/subjects", label: "Subjects" },
  { href: "/student/announcements", label: "Announcements" },
  { href: "/student/fees", label: "Fees" },
];

const SessionContext = createContext<PortalSession | null>(null);

/** The signed-in portal session (always set inside PortalShell). */
export function usePortalSession(): PortalSession {
  const session = useContext(SessionContext);
  if (!session) throw new Error("usePortalSession is used outside PortalShell");
  return session;
}

/**
 * Frame for every signed-in portal page. With no saved session it opens the sign-in page
 * (keeping this page as ?next=); a session the server refuses does the same with ?expired=1.
 */
export default function PortalShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState<PortalSession | null>(null);
  const [checked, setChecked] = useState(false);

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

  return (
    <SessionContext.Provider value={session}>
      <div className="portal">
        <header className="portal-header">
          <div className="portal-brand">
            <span className="portal-brand-mark" aria-hidden>
              I
            </span>
            <div>
              <strong>{school?.name || "InstituteEra"}</strong>
              <small>{session.role === "student" ? "Student portal" : "Parent portal"}</small>
            </div>
          </div>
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
          <strong>{session.role === "parent" ? personName(session.parent) : personName(student)}</strong>
          <span className="muted">
            {session.role === "parent"
              ? student
                ? `Viewing ${personName(student)}${classLabel(student) ? ` · ${classLabel(student)}` : ""}`
                : "No children are linked to this account yet."
              : [classLabel(student), student?.admission_no ? `GR ${student.admission_no}` : ""].filter(Boolean).join(" · ")}
          </span>
        </div>

        <nav className="portal-nav" aria-label="Portal">
          {PORTAL_NAV.map((item) => (
            <Link key={item.href} href={item.href} className={pathname === item.href ? "is-active" : ""} aria-current={pathname === item.href ? "page" : undefined}>
              {item.label}
            </Link>
          ))}
        </nav>

        {/* key: switching child reloads every section for that child */}
        <main className="portal-main" key={`${session.role}-${student?.id ?? 0}`}>
          {session.role === "parent" && !student ? (
            <div className="resource-card portal-empty">Ask the school to link your child to this parent account, then sign in again.</div>
          ) : (
            children
          )}
        </main>
      </div>
    </SessionContext.Provider>
  );
}

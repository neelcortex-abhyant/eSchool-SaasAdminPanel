"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { loadPortalSession, loginProblems, portalLogin, savePortalSession, type PortalRole } from "@/lib/portal/api";

type Field = "schoolCode" | "login" | "password";

/** Sign-in for students (school code + GR number/email + password) and parents (school code + email + password). */
export default function PortalLogin() {
  const router = useRouter();
  const [role, setRole] = useState<PortalRole>("student");
  const [schoolCode, setSchoolCode] = useState("");
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  // State updates land after a re-render, so two quick submits could both see pending=false.
  const inFlight = useRef(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("as") === "parent") setRole("parent");
    if (params.get("school")) setSchoolCode(params.get("school") ?? "");
    if (params.get("expired") === "1") setNotice("Your session has ended. Sign in again to continue.");
    // Already signed in (a refresh, or a new tab): straight to the portal.
    if (loadPortalSession() && params.get("expired") !== "1") router.replace("/student/home");
  }, [router]);

  function switchRole(next: PortalRole) {
    setRole(next);
    setLogin("");
    setErrors({});
    setError("");
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current) return;
    const input = { role, schoolCode, login, password };
    const problems = loginProblems(input);
    setErrors(problems);
    setError("");
    setNotice("");
    if (Object.keys(problems).length) return;
    inFlight.current = true;
    setPending(true);
    let signedIn = false;
    try {
      const outcome = await portalLogin(input);
      if (!outcome.ok) {
        setError(outcome.message);
        return;
      }
      signedIn = true;
      savePortalSession(outcome.session);
      const next = new URLSearchParams(window.location.search).get("next");
      router.push(next && /^\/student\/[a-z-]+$/.test(next) ? next : "/student/home");
    } finally {
      if (!signedIn) {
        inFlight.current = false;
        setPending(false);
      }
    }
  }

  const isStudent = role === "student";

  return (
    <main className="portal-login">
      <section className="portal-login-card">
        <Link href="/" className="login-home">
          ← Home
        </Link>
        <h1>{isStudent ? "Student sign in" : "Parent sign in"}</h1>
        <p className="login-lead">
          {isStudent ? "See your timetable, attendance, homework, exams and fees." : "Follow your child's attendance, exams, announcements and more."}
        </p>

        <div className="portal-role" role="tablist" aria-label="Who is signing in">
          <button type="button" role="tab" aria-selected={isStudent} className={isStudent ? "is-active" : ""} onClick={() => switchRole("student")} disabled={pending}>
            Student
          </button>
          <button type="button" role="tab" aria-selected={!isStudent} className={!isStudent ? "is-active" : ""} onClick={() => switchRole("parent")} disabled={pending}>
            Parent
          </button>
        </div>

        <form className="login-form" onSubmit={onSubmit} aria-busy={pending} noValidate>
          {pending ? (
            <div className="alert alert-info login-status" role="status">
              <span className="login-spinner is-dark" aria-hidden />
              Signing in…
            </div>
          ) : null}
          {error ? (
            <div className="alert alert-danger" role="alert">
              {error}
            </div>
          ) : null}
          {notice ? <div className="alert alert-info">{notice}</div> : null}

          <div className="form-field">
            <label htmlFor="portal-school">School code</label>
            <input
              id="portal-school"
              value={schoolCode}
              onChange={(event) => {
                setSchoolCode(event.target.value.toUpperCase());
                setErrors((current) => ({ ...current, schoolCode: undefined }));
              }}
              placeholder="e.g. GREENVALLEY3F2A"
              autoComplete="organization"
              autoCapitalize="characters"
              spellCheck={false}
              disabled={pending}
              aria-invalid={Boolean(errors.schoolCode)}
            />
            {errors.schoolCode ? <p className="field-error">{errors.schoolCode}</p> : <p className="field-hint">Your school gives you this code.</p>}
          </div>

          <div className="form-field">
            <label htmlFor="portal-login">{isStudent ? "GR number or email" : "Email address"}</label>
            <input
              id="portal-login"
              type={isStudent ? "text" : "email"}
              value={login}
              onChange={(event) => {
                setLogin(event.target.value);
                setErrors((current) => ({ ...current, login: undefined }));
              }}
              placeholder={isStudent ? "The GR number or email your school registered" : "name@example.com"}
              autoComplete="username"
              spellCheck={false}
              disabled={pending}
              aria-invalid={Boolean(errors.login)}
            />
            {errors.login ? <p className="field-error">{errors.login}</p> : null}
          </div>

          <div className="form-field">
            <label htmlFor="portal-password">Password</label>
            <div className="login-input">
              <input
                id="portal-password"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                  setErrors((current) => ({ ...current, password: undefined }));
                }}
                autoComplete="current-password"
                disabled={pending}
                aria-invalid={Boolean(errors.password)}
              />
              <button className="password-toggle login-eye" type="button" aria-label={showPassword ? "Hide password" : "Show password"} aria-pressed={showPassword} onClick={() => setShowPassword((v) => !v)}>
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            {errors.password ? <p className="field-error">{errors.password}</p> : null}
          </div>

          <button className="login-submit" type="submit" disabled={pending}>
            {pending ? <span className="login-spinner" aria-hidden /> : null}
            {pending ? "Signing in…" : "Sign in →"}
          </button>
          <p className="field-hint portal-login-help">
            Forgot your password? Ask your school office to reset it. School staff sign in at <Link href="/login">the staff login</Link>.
          </p>
        </form>
      </section>
    </main>
  );
}

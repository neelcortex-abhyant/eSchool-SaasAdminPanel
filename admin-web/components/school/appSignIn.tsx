"use client";

import { useEffect, useState } from "react";
import { CopyText } from "@/components/ui/CopyText";
import { api } from "@/lib/api";

/**
 * Whether the server's student sign-in (POST /api/student/login, field gr_number) accepts the
 * admission number. Today it matches the student's email only; flip this once Nitish's backend
 * also matches admission_no, and every screen below switches its wording.
 */
export const STUDENT_LOGIN_BY_ADMISSION_NO = false;

/** The signed-in school admin's school code (GET /school-admin/school, cached with the header's call). */
export function useSchoolCode(): string | null {
  const [code, setCode] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    void api<{ code?: string | null }>("/school-admin/school").then((result) => {
      if (!cancelled && result.ok) setCode(result.data.code || null);
    });
    return () => {
      cancelled = true;
    };
  }, []);
  return code;
}

/** What a student types into the app or /student portal: school code, then admission number or email. */
export function StudentSignInDetails({ schoolCode, admissionNo, email }: { schoolCode: string | null; admissionNo: string | null | undefined; email: string | null | undefined }) {
  const loginId = STUDENT_LOGIN_BY_ADMISSION_NO ? admissionNo : email;
  return (
    <div className="app-signin">
      <dl className="people-info">
        <div>
          <dt>School code</dt>
          <dd>
            <CopyText value={schoolCode} label="School code" />
          </dd>
        </div>
        <div>
          <dt>{STUDENT_LOGIN_BY_ADMISSION_NO ? "Admission number (login ID)" : "Login ID (email)"}</dt>
          <dd>{loginId ? <CopyText value={loginId} label="Login ID" /> : "—"}</dd>
        </div>
      </dl>
      <p className="field-hint">
        {STUDENT_LOGIN_BY_ADMISSION_NO
          ? "The student signs in to the InstituteEra Student app or instituteera.com/student with the school code, this admission number and their password (set it under Students → Reset password)."
          : loginId
            ? "The student signs in to the InstituteEra Student app or instituteera.com/student with the school code, this email and their password (set it under Students → Reset password). Sign-in with the admission number is coming."
            : "This student has no email, so they can't sign in to the app yet. Add an email (Edit student), or wait for sign-in with the admission number, which is coming."}
      </p>
    </div>
  );
}

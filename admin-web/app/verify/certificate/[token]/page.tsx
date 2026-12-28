"use client";

import { use, useEffect, useState } from "react";
import { PublicShell } from "@/components/marketing/PublicShell";

type VerifyResult = {
  valid?: boolean;
  status?: string;
  certificate_no?: string;
  issued_at?: string | null;
  revoked_at?: string | null;
  subject_type?: string;
};

type State =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; message: string }
  | { kind: "found"; result: VerifyResult };

function statusLabel(result: VerifyResult): { title: string; tone: "ok" | "bad" | "warn" } {
  const status = String(result.status || "").toLowerCase();
  if (result.valid === true || status === "issued") return { title: "This certificate is valid.", tone: "ok" };
  if (status === "revoked") return { title: "This certificate has been revoked.", tone: "bad" };
  return { title: "This certificate is not currently valid.", tone: "warn" };
}

function when(value: string | null | undefined): string {
  if (!value) return "—";
  return value.slice(0, 10);
}

/** Public check for an issued certificate. Shows number and status only. */
export default function VerifyCertificatePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    document.title = "Check a certificate — InstituteEra";
    const key = decodeURIComponent(token || "").trim();
    if (!key) {
      setState({ kind: "missing" });
      return;
    }
    let live = true;
    fetch(`/api/v1/public/certificates/verify/${encodeURIComponent(key)}`, { cache: "no-store" })
      .then(async (response) => {
        if (response.status === 404) {
          if (live) setState({ kind: "missing" });
          return;
        }
        if (!response.ok) throw new Error("Unable to check this certificate right now.");
        const result = (await response.json()) as VerifyResult;
        if (live) setState({ kind: "found", result });
      })
      .catch((caught: Error) => {
        if (live) setState({ kind: "error", message: caught.message || "Unable to check this certificate right now." });
      });
    return () => {
      live = false;
    };
  }, [token]);

  return (
    <PublicShell>
      <article className="panel-card legal-doc">
        <h1>Certificate check</h1>
        {state.kind === "loading" ? <p>Checking this certificate…</p> : null}
        {state.kind === "missing" ? <p className="alert alert-error">No certificate matches this link.</p> : null}
        {state.kind === "error" ? <p className="alert alert-error">{state.message}</p> : null}
        {state.kind === "found" ? (
          <>
            <p className={statusLabel(state.result).tone === "ok" ? "alert alert-success" : "alert alert-error"}>{statusLabel(state.result).title}</p>
            <dl className="record-fields">
              <div>
                <dt>Certificate number</dt>
                <dd>{state.result.certificate_no || "—"}</dd>
              </div>
              <div>
                <dt>Issued</dt>
                <dd>{when(state.result.issued_at)}</dd>
              </div>
              <div>
                <dt>Status</dt>
                <dd>{state.result.status || "—"}</dd>
              </div>
              {state.result.revoked_at ? (
                <div>
                  <dt>Revoked</dt>
                  <dd>{when(state.result.revoked_at)}</dd>
                </div>
              ) : null}
              <div>
                <dt>Issued to</dt>
                <dd>{state.result.subject_type === "staff" ? "A staff member" : "A student"}</dd>
              </div>
            </dl>
          </>
        ) : null}
      </article>
    </PublicShell>
  );
}

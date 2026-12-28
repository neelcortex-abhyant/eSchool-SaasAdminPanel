"use client";

import { FormEvent, useState, type ReactNode } from "react";
import { Chip } from "@/components/ui/Badge";
import { usePortalSession } from "@/components/portal/PortalShell";
import { ComingSoon, usePortalData } from "@/components/portal/sections";
import {
  childQuery,
  currentStudent,
  personName,
  portalGet,
  portalPostFiles,
  portalPostForm,
  shortDate,
} from "@/lib/portal/api";

type GalleryItem = { id: number; title: string; thumbnail?: string | null; image?: string | null };
type DiaryPage = { data?: DiaryItem[]; current_page?: number; last_page?: number } | DiaryItem[];
type DiaryItem = { id: number; title?: string | null; description?: string | null; date?: string | null };
type CertItem = { id: number; certificate_no?: string | null; status?: string | null; issued_at?: string | null };
type LeaveItem = { id: number; from_date?: string | null; to_date?: string | null; reason?: string | null; status?: number | string | null };
type TeacherRow = { teacher_id?: number; teacher?: { id?: number; full_name?: string | null; first_name?: string | null; last_name?: string | null } };
type ChatFile = { original_filename?: string | null; name?: string | null; file?: string | null; storage_key?: string | null };
type ChatMessage = { id: number; message?: string | null; created_at?: string | null; from?: number; files?: ChatFile[]; attachment?: ChatFile[] };
type TransportDash = {
  status?: string;
  assignment?: { route_name?: string | null; stop_id?: number | null } | null;
  latest_gps?: { lat?: number; lng?: number; recorded_at?: string | null } | null;
  gps?: { lat?: number; lng?: number; recorded_at?: string | null } | null;
};
type FeeRow = { id: number; route_name?: string | null; amount?: number | null };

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

function ErrorBox({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="alert alert-danger portal-error" role="alert">
      {message}{" "}
      <button type="button" className="link-btn" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}

function GallerySection() {
  const load = usePortalData(() => portalGet<GalleryItem[]>("/gallery"), []);
  if (load.state === "loading") return <div className="skeleton" style={{ height: 120 }} />;
  if (load.state === "soon") return <ComingSoon what="Gallery" />;
  if (load.state === "error") return <ErrorBox message={load.message} onRetry={load.reload} />;
  if (!load.data.length) return <div className="portal-empty">No gallery photos yet.</div>;
  return (
    <ul className="portal-list" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))", gap: 12 }}>
      {load.data.map((item) => (
        <li key={item.id}>
          {item.image || item.thumbnail ? <img src={item.image || item.thumbnail || ""} alt={item.title} style={{ width: "100%", borderRadius: 8 }} /> : null}
          <strong>{item.title}</strong>
        </li>
      ))}
    </ul>
  );
}

function DiarySection() {
  const session = usePortalSession();
  const load = usePortalData(() => portalGet<DiaryPage>("/diaries", childQuery(session)), [session.childId, session.role]);
  if (load.state === "loading") return <div className="skeleton" style={{ height: 120 }} />;
  if (load.state === "soon") return <ComingSoon what="Diary" />;
  if (load.state === "error") return <ErrorBox message={load.message} onRetry={load.reload} />;
  const rows = Array.isArray(load.data) ? load.data : load.data.data ?? [];
  if (!rows.length) return <div className="portal-empty">No diary notes yet.</div>;
  return (
    <ul className="portal-list">
      {rows.map((item) => (
        <li key={item.id}>
          <strong>{item.title || "Diary"}</strong>
          <span className="muted">{shortDate(item.date)}</span>
          {item.description ? <p>{item.description}</p> : null}
        </li>
      ))}
    </ul>
  );
}

function CertificatesSection() {
  const session = usePortalSession();
  const student = currentStudent(session);
  const load = usePortalData(
    () => portalPostForm<CertItem[]>("/certificate/assign", session.role === "parent" ? { user_id: student?.id ?? null } : {}),
    [session.childId, session.role],
  );
  const [html, setHtml] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (load.state === "loading") return <div className="skeleton" style={{ height: 120 }} />;
  if (load.state === "soon") return <ComingSoon what="Certificates" />;
  if (load.state === "error") return <ErrorBox message={load.message} onRetry={load.reload} />;
  if (!load.data.length) return <div className="portal-empty">No certificates issued yet.</div>;
  return (
    <>
      {error ? <ErrorBox message={error} onRetry={() => setError("")} /> : null}
      <ul className="portal-list">
        {load.data.map((item) => (
          <li key={item.id}>
            <strong>{item.certificate_no || `Certificate ${item.id}`}</strong>
            <Chip tone={item.status === "issued" ? "green" : "grey"}>{item.status || "issued"}</Chip>
            <span className="muted">{shortDate(item.issued_at)}</span>
            <button
              type="button"
              className="btn-pill"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                setError("");
                const result = await portalPostForm<string>("/certificate/generate", { id: item.id });
                setBusy(false);
                if (!result.ok) setError(result.message);
                else setHtml(result.data);
              }}
            >
              Open
            </button>
          </li>
        ))}
      </ul>
      {html ? (
        <iframe title="Certificate" srcDoc={html} style={{ width: "100%", minHeight: 420, border: "1px solid #e5e7eb", borderRadius: 8 }} />
      ) : null}
    </>
  );
}

function TransportSection() {
  const session = usePortalSession();
  const dash = usePortalData(() => portalGet<TransportDash>("/transport/dashboard", childQuery(session)), [session.childId, session.role]);
  const fees = usePortalData(() => portalGet<FeeRow[]>("/transportation-fees", childQuery(session)), [session.childId, session.role]);
  if (dash.state === "loading" || fees.state === "loading") return <div className="skeleton" style={{ height: 120 }} />;
  if (dash.state === "soon") return <ComingSoon what="Transportation" />;
  if (dash.state === "error") return <ErrorBox message={dash.message} onRetry={dash.reload} />;
  const gps = dash.data.latest_gps || dash.data.gps;
  return (
    <>
      <p>
        {dash.data.assignment?.route_name
          ? `Assigned to ${dash.data.assignment.route_name}.`
          : dash.data.status === "assigned"
            ? "Transport is assigned."
            : "No transport assignment yet."}
      </p>
      {gps?.lat != null && gps?.lng != null ? (
        <p>
          Live bus location: {gps.lat.toFixed(5)}, {gps.lng.toFixed(5)}
          {gps.recorded_at ? ` · ${shortDate(gps.recorded_at)}` : ""}
        </p>
      ) : (
        <p className="muted">No live GPS fix right now.</p>
      )}
      {fees.state === "ok" && fees.data.length ? (
        <ul className="portal-list">
          {fees.data.map((row) => (
            <li key={row.id}>
              {row.route_name || "Route"} · {row.amount != null ? `₹${row.amount}` : "Fee"}
            </li>
          ))}
        </ul>
      ) : null}
    </>
  );
}

function LeaveSection() {
  const session = usePortalSession();
  const path = session.role === "parent" ? "/parent/student/leave" : "/student/leave";
  const load = usePortalData(() => portalGet<LeaveItem[] | { data?: LeaveItem[] }>(path, childQuery(session)), [session.childId, session.role]);
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  async function apply(event: FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    const result = await portalPostForm(session.role === "parent" ? "/parent/student/leave" : "/student/leave", {
      child_id: session.role === "parent" ? currentStudent(session)?.id ?? null : null,
      from_date: fromDate,
      to_date: toDate,
      reason,
    });
    if (!result.ok) setError(result.message);
    else {
      setNotice("Leave request sent.");
      setReason("");
      load.reload();
    }
  }
  if (load.state === "loading") return <div className="skeleton" style={{ height: 120 }} />;
  if (load.state === "soon") return <ComingSoon what="Leave" />;
  if (load.state === "error") return <ErrorBox message={load.message} onRetry={load.reload} />;
  const rows = Array.isArray(load.data) ? load.data : load.data.data ?? [];
  return (
    <>
      <form className="resource-fields" onSubmit={(event) => void apply(event)}>
        <label>
          From
          <input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} required />
        </label>
        <label>
          To
          <input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} required />
        </label>
        <label className="field-span">
          Reason
          <input value={reason} onChange={(event) => setReason(event.target.value)} required />
        </label>
        <button className="btn-pill btn-pill-green" type="submit">
          Apply for leave
        </button>
      </form>
      {error ? <ErrorBox message={error} onRetry={() => setError("")} /> : null}
      {notice ? <p className="alert alert-info">{notice}</p> : null}
      {!rows.length ? <div className="portal-empty">No leave requests yet.</div> : null}
      <ul className="portal-list">
        {rows.map((item) => (
          <li key={item.id}>
            <strong>
              {item.from_date} – {item.to_date}
            </strong>
            <span>{item.reason}</span>
            {Number(item.status) === 0 ? (
              <button
                type="button"
                className="link-btn"
                onClick={async () => {
                  const result = await portalPostForm(session.role === "parent" ? "/parent/student/leave/cancel" : "/student/leave/cancel", { leave_id: item.id });
                  if (!result.ok) setError(result.message);
                  else load.reload();
                }}
              >
                Cancel
              </button>
            ) : (
              <Chip tone="grey">{String(item.status)}</Chip>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

function ChatsSection() {
  const session = usePortalSession();
  const teachers = usePortalData(() => portalGet<TeacherRow[]>("/teachers", childQuery(session)), [session.childId, session.role]);
  const [teacherId, setTeacherId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState("");
  async function openChat(id: number) {
    setTeacherId(id);
    setError("");
    const result = await portalGet<ChatMessage[] | { data?: ChatMessage[] }>("/message", { receiver_id: id });
    if (!result.ok) setError(result.message);
    else setMessages(Array.isArray(result.data) ? result.data : result.data.data ?? []);
  }
  async function send(event: FormEvent) {
    event.preventDefault();
    if (!teacherId || (!text.trim() && !files.length)) return;
    const result = await portalPostFiles("/message", { to: teacherId, receiver_id: teacherId, message: text.trim() }, files);
    if (!result.ok) setError(result.message);
    else {
      setText("");
      setFiles([]);
      await openChat(teacherId);
    }
  }
  if (teachers.state === "loading") return <div className="skeleton" style={{ height: 120 }} />;
  if (teachers.state === "soon") return <ComingSoon what="Chats" />;
  if (teachers.state === "error") return <ErrorBox message={teachers.message} onRetry={teachers.reload} />;
  return (
    <>
      {error ? <ErrorBox message={error} onRetry={() => setError("")} /> : null}
      <div style={{ display: "grid", gridTemplateColumns: "minmax(160px, 220px) 1fr", gap: 16 }}>
        <ul className="portal-list">
          {teachers.data.map((row, index) => {
            const id = row.teacher?.id || row.teacher_id;
            if (!id) return null;
            const name = row.teacher?.full_name || personName(row.teacher) || `Teacher ${id}`;
            return (
              <li key={`${id}-${index}`}>
                <button type="button" className="link-btn" onClick={() => void openChat(id)}>
                  {name}
                </button>
              </li>
            );
          })}
        </ul>
        <div>
          {!teacherId ? <p className="muted">Choose a teacher to read or send a message.</p> : null}
          <ul className="portal-list">
            {messages.map((item) => {
              const attachments = item.files?.length ? item.files : item.attachment ?? [];
              return (
                <li key={item.id}>
                  <p>{item.message}</p>
                  {attachments.map((file, index) => (
                    <p key={`${item.id}-${index}`}>
                      {file.file ? <a href={file.file} target="_blank" rel="noreferrer">{file.original_filename || file.name || "Attachment"}</a> : <span>{file.original_filename || file.name || "Attachment"}</span>}
                    </p>
                  ))}
                  <span className="muted">{shortDate(item.created_at)}</span>
                </li>
              );
            })}
          </ul>
          {teacherId ? (
            <form onSubmit={(event) => void send(event)}>
              <input value={text} onChange={(event) => setText(event.target.value)} placeholder="Write a message" />
              <input type="file" multiple onChange={(event) => setFiles(Array.from(event.target.files || []))} />
              <button className="btn-pill btn-pill-green" type="submit">
                Send
              </button>
            </form>
          ) : null}
        </div>
      </div>
    </>
  );
}

const TITLES: Record<string, string> = {
  chats: "Chats",
  diary: "Diary",
  transport: "Transportation",
  gallery: "Gallery",
  certificates: "Certificates",
  leave: "Leave",
};

export function MoreSection({ slug }: { slug: string }) {
  const title = TITLES[slug] ?? "This section";
  return (
    <Section title={title}>
      {slug === "gallery" ? <GallerySection /> : null}
      {slug === "diary" ? <DiarySection /> : null}
      {slug === "certificates" ? <CertificatesSection /> : null}
      {slug === "transport" ? <TransportSection /> : null}
      {slug === "leave" ? <LeaveSection /> : null}
      {slug === "chats" ? <ChatsSection /> : null}
      {!TITLES[slug] ? <ComingSoon what={title} /> : null}
    </Section>
  );
}

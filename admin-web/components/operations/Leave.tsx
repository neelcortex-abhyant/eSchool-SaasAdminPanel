"use client";

import { useCallback, useMemo, useState } from "react";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { ErrorAlert } from "@/components/ui/ErrorAlert";
import { SelectField, TextAreaField, TextField } from "@/components/ui/Fields";
import { FormModal } from "@/components/ui/FormModal";
import { useFormErrors, useOptions } from "@/components/ui/hooks";
import { useToast } from "@/components/ui/Toasts";
import { ExtrasPage } from "@/components/extras/Frame";
import { LeaveAttachmentInput, LeaveDocument } from "@/components/operations/LeaveDocument";
import { Chip, Stat, type ChipTone } from "@/components/ui/Badge";
import { useCurrentSessionId } from "@/components/teaching/Pickers";
import { errorMessage } from "@/lib/academics";
import { staffDirectory } from "@/lib/extras/api";
import { balances, createLeave, LEAVE_STATUS, leaveDays, loadLeaves, loadLeaveTypes, serverBalances, decideLeave, type LeaveDecision } from "@/lib/operations/leave";
import type { LeaveRequest, LeaveStatus, LeaveType } from "@/lib/operations/types";
import { IconCalendar } from "@/lib/icons";

const STATUS_TONE: Record<LeaveStatus, ChipTone> = { 0: "amber", 1: "green", 2: "red", 3: "grey" };
const PAGE_SIZE = 20;

export const LEAVE_TABS = [
  { href: "/school/staff-leave", label: "Leave requests" },
  { href: "/school/leave-settings", label: "Leave types" },
  { href: "/school/leave-report", label: "Leave report" },
];

const DECISION_COPY: Record<LeaveDecision, { title: string; label: string; done: string }> = {
  approve: { title: "Approve this leave?", label: "Approve", done: "Leave approved." },
  reject: { title: "Reject this leave?", label: "Reject", done: "Leave rejected." },
  cancel: { title: "Cancel this leave request?", label: "Cancel leave", done: "Leave cancelled." },
};

function statusChip(status: LeaveStatus) {
  return <Chip tone={STATUS_TONE[status]}>{LEAVE_STATUS[status]}</Chip>;
}

/** Leaves matching the page's filters. */
export function filterLeaves(rows: LeaveRequest[], filter: { status: string; userId: string; type: string; q: string; from: string; to: string }): LeaveRequest[] {
  const needle = filter.q.trim().toLowerCase();
  return rows.filter(
    (row) =>
      (filter.status === "" || String(row.status) === filter.status) &&
      (!filter.userId || String(row.user_id) === filter.userId) &&
      (!filter.type || (row.leave_type ?? "") === filter.type) &&
      (!filter.from || row.to_date >= filter.from) &&
      (!filter.to || row.from_date <= filter.to) &&
      (!needle || `${row.person_name} ${row.reason}`.toLowerCase().includes(needle)),
  );
}

export function StaffLeavePage() {
  const [adding, setAdding] = useState(false);
  return (
    <ExtrasPage
      title="Staff leave"
      description="Leave requests from teachers and staff: approve or reject them, and see what each person has left."
      icon={<IconCalendar width={18} height={18} />}
      tabs={LEAVE_TABS}
      actions={
        <button className="btn-pill btn-pill-green" type="button" onClick={() => setAdding(true)}>
          Add leave
        </button>
      }
    >
      <LeaveBody adding={adding} setAdding={setAdding} />
    </ExtrasPage>
  );
}

function LeaveBody({ adding, setAdding }: { adding: boolean; setAdding: (value: boolean) => void }) {
  const toast = useToast();
  const settings = useOptions(useCallback(() => loadLeaveTypes().then((rows) => [rows]), []));
  const types = settings.options[0];
  const leaves = useOptions(useCallback(() => (types ? loadLeaves(types) : Promise.resolve([] as LeaveRequest[])), [types]));
  const people = useOptions(useCallback(() => staffDirectory(), []));
  const [filter, setFilter] = useState({ status: "0", userId: "", type: "", q: "", from: "", to: "" });
  const [page, setPage] = useState(1);
  const [deciding, setDeciding] = useState<{ row: LeaveRequest; decision: LeaveDecision } | null>(null);
  const [remarks, setRemarks] = useState("");
  const [pending, setPending] = useState(false);
  const [history, setHistory] = useState<number | null>(null);

  // Only teachers' and staff members' leave belongs here; students have their own page.
  const staffLeaves = useMemo(() => leaves.options.filter((row) => row.kind !== "student"), [leaves.options]);
  const rows = filterLeaves(staffLeaves, filter);
  const shown = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const set = (patch: Partial<typeof filter>) => {
    setFilter((current) => ({ ...current, ...patch }));
    setPage(1);
  };

  const columns: Column<LeaveRequest>[] = [
    { key: "person", label: "Employee", render: (row) => <div><button className="link-btn" type="button" onClick={() => setHistory(row.user_id)}><strong>{row.person_name}</strong></button><div className="muted">{row.employee_id || row.kind}{row.designation ? ` · ${row.designation}` : ""}{row.department ? ` · ${row.department}` : ""}</div></div> },
    { key: "type", label: "Leave type", render: (row) => row.leave_type ?? <span className="muted">Not set</span> },
    { key: "dates", label: "Dates", render: (row) => <div>{row.from_date}{row.to_date !== row.from_date ? ` → ${row.to_date}` : ""}<div className="muted">{row.days} day{row.days === 1 ? "" : "s"}</div></div> },
    { key: "reason", label: "Reason", render: (row) => <div>{row.reason}{row.remarks ? <div className="muted">Decision: {row.remarks}</div> : null}</div> },
    { key: "document", label: "Document", render: (row) => row.document_url ? <LeaveDocument url={row.document_url} title={row.document_title} documents={row.documents} /> : <span className="muted">None attached</span> },
    { key: "status", label: "Status", render: (row) => statusChip(row.status) },
  ];

  return (
    <>
      <div className="school-filters">
        <select aria-label="Status" value={filter.status} onChange={(event) => set({ status: event.target.value })}>
          <option value="">All requests</option>
          <option value="0">Pending</option>
          <option value="1">Approved</option>
          <option value="2">Rejected</option>
          <option value="3">Cancelled</option>
        </select>
        <select aria-label="Employee" value={filter.userId} onChange={(event) => set({ userId: event.target.value })}>
          <option value="">All employees</option>
          {people.options.filter((row) => row.user_id).map((row) => <option key={row.user_id} value={row.user_id}>{row.name}</option>)}
        </select>
        <select aria-label="Leave type" value={filter.type} onChange={(event) => set({ type: event.target.value })}>
          <option value="">All types</option>
          {(types ?? []).map((type) => <option key={type.key} value={type.name}>{type.name}</option>)}
        </select>
        <label className="ops-filter-label">From <input type="date" value={filter.from} onChange={(event) => set({ from: event.target.value })} /></label>
        <label className="ops-filter-label">To <input type="date" value={filter.to} onChange={(event) => set({ to: event.target.value })} /></label>
        <input type="search" aria-label="Search leave" placeholder="Name or reason" value={filter.q} onChange={(event) => set({ q: event.target.value })} />
      </div>
      <div className="teach-stats">
        <Stat label="Waiting for a decision" value={staffLeaves.filter((row) => row.status === 0).length} tone="amber" />
        <Stat label="Approved" value={staffLeaves.filter((row) => row.status === 1).length} tone="green" />
        <Stat label="Rejected" value={staffLeaves.filter((row) => row.status === 2).length} tone="red" />
      </div>
      <ErrorAlert error={settings.error ?? leaves.error} onRetry={() => void leaves.reload()} />
      <div className="resource-card">
        <DataTable
          columns={columns}
          rows={shown}
          loading={leaves.loading || settings.loading}
          emptyText={filter.status === "0" ? "No leave is waiting for a decision." : "No leave matches these filters."}
          actions={(row) =>
            // The server decides pending leave only; a decision can't be changed afterwards.
            row.status === 0 ? (
              <>
                <button className="link-btn" type="button" onClick={() => { setRemarks(""); setDeciding({ row, decision: "approve" }); }}>Approve</button>
                <button className="link-btn danger" type="button" onClick={() => { setRemarks(""); setDeciding({ row, decision: "reject" }); }}>Reject</button>
                <button className="link-btn" type="button" onClick={() => { setRemarks(""); setDeciding({ row, decision: "cancel" }); }}>Cancel</button>
              </>
            ) : null
          }
        />
        <Pagination page={page} pageSize={PAGE_SIZE} total={rows.length} onPage={setPage} />
      </div>
      {deciding ? (
        <ConfirmDialog
          title={DECISION_COPY[deciding.decision].title}
          body={
            <>
              <dl className="people-info">
                <div><dt>Employee</dt><dd>{deciding.row.person_name}</dd></div>
                <div><dt>Employee ID</dt><dd>{deciding.row.employee_id || "—"}</dd></div>
                <div><dt>Role</dt><dd>{[deciding.row.designation, deciding.row.department].filter(Boolean).join(" · ") || deciding.row.kind}</dd></div>
                <div><dt>Leave type</dt><dd>{deciding.row.leave_type ?? "Not set"}</dd></div>
                <div><dt>Dates</dt><dd>{deciding.row.from_date}{deciding.row.to_date !== deciding.row.from_date ? ` to ${deciding.row.to_date}` : ""} ({deciding.row.days} day{deciding.row.days === 1 ? "" : "s"})</dd></div>
                <div><dt>Reason</dt><dd>{deciding.row.reason || "—"}</dd></div>
                <div><dt>Document</dt><dd>{deciding.row.document_url ? <LeaveDocument url={deciding.row.document_url} title={deciding.row.document_title} documents={deciding.row.documents} /> : "None attached"}</dd></div>
                <div><dt>Status</dt><dd>{LEAVE_STATUS[deciding.row.status]}</dd></div>
              </dl>
              <label className="form-field" htmlFor="lv-remarks">
                <span className="field-label">Remarks (optional)</span>
                <textarea id="lv-remarks" rows={2} maxLength={255} value={remarks} onChange={(event) => setRemarks(event.target.value)} />
              </label>
            </>
          }
          confirmLabel={DECISION_COPY[deciding.decision].label}
          tone={deciding.decision === "approve" ? "default" : "danger"}
          pending={pending}
          onCancel={() => setDeciding(null)}
          onConfirm={async () => {
            if (pending) return;
            setPending(true);
            try {
              await decideLeave(deciding.row.id, deciding.decision, remarks);
              toast("success", DECISION_COPY[deciding.decision].done);
              void leaves.reload();
            } catch (caught) {
              toast("error", errorMessage(caught, "Unable to change the leave."));
            } finally {
              setPending(false);
              setDeciding(null);
            }
          }}
        />
      ) : null}
      {adding && types ? (
        <LeaveForm
          types={types}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            toast("success", "Leave added as pending.");
            void leaves.reload();
          }}
        />
      ) : null}
      {history !== null && types ? <HistoryDialog userId={history} leaves={staffLeaves} types={types} onClose={() => setHistory(null)} /> : null}
    </>
  );
}

function LeaveForm({ types, onClose, onSaved }: { types: LeaveType[]; onClose: () => void; onSaved: () => void }) {
  const people = useOptions(useCallback(() => staffDirectory(), []));
  const session = useCurrentSessionId();
  const [userId, setUserId] = useState("");
  const [type, setType] = useState(types[0]?.name ?? "");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [reason, setReason] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [saving, setSaving] = useState(false);
  const errors = useFormErrors();
  async function submit() {
    errors.clear();
    setSaving(true);
    try {
      await createLeave({ user_id: Number(userId), leave_type: type, leave_type_id: types.find((row) => row.name === type)?.id, reason, from_date: from, to_date: to, session_year_id: Number(session) }, files);
      onSaved();
    } catch (caught) {
      errors.fromError(caught, "Unable to add the leave.");
      setSaving(false);
    }
  }
  return (
    <FormModal title="Add leave" description="Recorded as pending; approve it from the list." error={errors.formError} saving={saving} submitLabel="Add leave" onSubmit={() => void submit()} onClose={onClose}>
      <SelectField id="lv-user" label="Employee" required placeholder="Choose someone" loading={people.loading} value={userId} onChange={setUserId} options={people.options.filter((row) => row.user_id).map((row) => ({ value: String(row.user_id), label: `${row.name}${row.designation ? ` · ${row.designation}` : ""}` }))} error={errors.fieldErrors.user_id} />
      <SelectField id="lv-type" label="Leave type" required value={type} onChange={setType} options={types.filter((row) => row.applies_to !== "student").map((row) => ({ value: row.name, label: row.name }))} error={errors.fieldErrors.leave_type ?? errors.fieldErrors.leave_type_id} hint={types.length ? undefined : "Add leave types under Leave types first."} />
      <TextField id="lv-from" label="First day" type="date" required value={from} onChange={setFrom} error={errors.fieldErrors.from_date} />
      <TextField id="lv-to" label="Last day" type="date" required value={to} onChange={setTo} error={errors.fieldErrors.to_date} hint={from && to && to >= from ? `${leaveDays(from, to)} day(s)` : undefined} />
      <TextAreaField id="lv-reason" label="Reason" required value={reason} onChange={setReason} error={errors.fieldErrors.reason ?? errors.fieldErrors.session_year_id} span />
      <LeaveAttachmentInput files={files} onChange={setFiles} />
    </FormModal>
  );
}

function HistoryDialog({ userId, leaves, types, onClose }: { userId: number; leaves: LeaveRequest[]; types: LeaveType[]; onClose: () => void }) {
  const mine = leaves.filter((row) => row.user_id === userId);
  const name = mine[0]?.person_name ?? "Employee";
  const year = new Date().getFullYear();
  const server = useOptions(useCallback(() => serverBalances(userId, year), [userId, year]));
  const left = server.options.length
    ? server.options.map((row) => ({ type: { key: row.type, name: row.type }, allowed: row.allowed ?? 0, used: row.used, pending: row.pending, remaining: row.remaining ?? 0 }))
    : balances(leaves, userId, types, year);
  return (
    <div className="modal-backdrop" role="presentation" onClick={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal-card acad-modal" role="dialog" aria-modal="true" aria-labelledby="lh-title">
        <h2 id="lh-title">{name}</h2>
        <p className="muted">Leave balance for {year} and full history.</p>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th scope="col">Type</th><th scope="col">Allowed</th><th scope="col">Used</th><th scope="col">Pending</th><th scope="col">Left</th></tr>
            </thead>
            <tbody>
              {left.map((row) => (
                <tr key={row.type.key}>
                  <td>{row.type.name}</td>
                  <td>{row.allowed}</td>
                  <td>{row.used}</td>
                  <td>{row.pending}</td>
                  <td><strong>{row.remaining}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <h3>History</h3>
        {mine.length ? (
          <ul className="teach-list">
            {mine.map((row) => (
              <li key={row.id}>
                {row.from_date}{row.to_date !== row.from_date ? ` → ${row.to_date}` : ""} · {row.leave_type ?? "Leave"} · {row.reason}{row.remarks ? ` · ${row.remarks}` : ""} · {statusChip(row.status)}
                {row.document_url ? <LeaveDocument url={row.document_url} title={row.document_title} documents={row.documents} /> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No leave on record.</p>
        )}
        <div className="resource-actions acad-modal-actions">
          <button className="btn-pill btn-pill-green-soft" type="button" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}

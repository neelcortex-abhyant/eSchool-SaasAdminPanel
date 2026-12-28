"use client";

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { ErrorAlert } from "@/components/ui/ErrorAlert";
import { FormModal } from "@/components/ui/FormModal";
import { useDebounced, useFormErrors, useOptions } from "@/components/ui/hooks";
import { LinkActions } from "@/components/ui/LinkActions";
import { FamilyMessage } from "@/components/ui/FamilyMessage";
import { NotifyDialog, type NotifyDraft } from "@/components/ui/NotifyDialog";
import { useToast } from "@/components/ui/Toasts";
import { ExtrasPage, FieldInput, type Tab } from "@/components/extras/Frame";
import { LeaveAttachmentInput, LeaveDocument } from "@/components/operations/LeaveDocument";
import { encodeLeaveAttachments } from "@/lib/operations/leave";
import { errorMessage } from "@/lib/academics";
import { create, displayValue, listRows, remove, update, type Raw } from "@/lib/extras/api";
import { initialValues, problems, toBody, type Values } from "@/lib/extras/form";
import { refKey, refNames, type RefKind } from "@/lib/extras/refs";
import type { ResourceConfig, RowAction } from "@/lib/extras/types";
import type { StudentRow } from "@/lib/people";
import { num } from "@/lib/teaching/client";

const PAGE_SIZE = 20;

type Row = Raw & { id: number };

/** Names for every id column in the rows, loaded together. */
function useRefNames(config: ResourceConfig, rows: Row[]) {
  const [names, setNames] = useState<Record<string, Map<number, string>>>({});
  const refs = useMemo(() => config.columns.filter((column) => column.ref).map((column) => ({ key: column.key, ref: column.ref as RefKind })), [config]);
  useEffect(() => {
    let live = true;
    if (!rows.length || !refs.length) return;
    void Promise.all(
      refs.map(async ({ key, ref }) => [refKey(ref), await refNames(ref, rows.map((row) => num(row[key])).filter(Boolean)).catch(() => new Map<number, string>())] as const),
    ).then((entries) => {
      if (live) setNames(Object.fromEntries(entries));
    });
    return () => {
      live = false;
    };
  }, [rows, refs]);
  return names;
}

export function ResourcePage({ config, icon, tabs, extraActions }: { config: ResourceConfig; icon: ReactNode; tabs?: Tab[]; extraActions?: (row: Row, reload: () => void) => ReactNode }) {
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  return (
    <ExtrasPage
      title={config.title}
      description={config.description}
      icon={icon}
      tabs={tabs}
      note={config.note}
      actions={
        config.canCreate === false ? undefined : (
          <button className="btn-pill btn-pill-green" type="button" onClick={() => setEditing("new")}>
            Add {config.noun}
          </button>
        )
      }
    >
      <ResourceBody config={config} editing={editing} setEditing={setEditing} extraActions={extraActions} />
    </ExtrasPage>
  );
}

function ResourceBody({
  config,
  editing,
  setEditing,
  extraActions,
}: {
  config: ResourceConfig;
  editing: Row | "new" | null;
  setEditing: (row: Row | "new" | null) => void;
  extraActions?: (row: Row, reload: () => void) => ReactNode;
}) {
  const toast = useToast();
  const state = useOptions(
    useCallback(async () => {
      const rows = (await listRows(config.path, config.listParams)) as Row[];
      return (config.mapRows ? ((await config.mapRows(rows)) as Row[]) : rows);
    }, [config]),
  );
  const [searchInput, setSearchInput] = useState("");
  const search = useDebounced(searchInput.trim().toLowerCase());
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [page, setPage] = useState(1);
  const [removing, setRemoving] = useState<Row | null>(null);
  const [acting, setActing] = useState<{ row: Row; action: RowAction } | null>(null);
  const [pending, setPending] = useState(false);
  const [remarks, setRemarks] = useState("");
  const [notifying, setNotifying] = useState<NotifyDraft | null>(null);
  const names = useRefNames(config, state.options);

  const cell = useCallback(
    (row: Row, key: string, ref?: RefKind, format?: (value: unknown, row: Raw) => string) => {
      const value = row[key];
      if (format) return format(value, row);
      if (ref && value !== null && value !== undefined) return names[refKey(ref)]?.get(num(value)) ?? `#${num(value)}`;
      return displayValue(value);
    },
    [names],
  );

  const rows = useMemo(() => {
    const sorted = config.rowFilter ? state.options.filter(config.rowFilter) : [...state.options];
    if (config.sort) {
      const { key, desc } = config.sort;
      sorted.sort((a, b) => String(a[key] ?? "").localeCompare(String(b[key] ?? ""), undefined, { numeric: true }) * (desc ? -1 : 1));
    }
    const filtered = (config.filters ?? []).reduce((list, filter) => {
      const value = (filters[filter.key] ?? "").trim();
      if (!value) return list;
      const field = filter.field ?? filter.key;
      if (filter.match === "from") return list.filter((row) => String(row[field] ?? "") >= value);
      if (filter.match === "to") return list.filter((row) => String(row[field] ?? "") <= value);
      return list.filter((row) => String(row[filter.key] ?? "") === value);
    }, sorted);
    if (!search) return filtered;
    const keys = config.searchKeys ?? config.columns.map((column) => column.key);
    return filtered.filter((row) => keys.some((key) => cell(row, key, config.columns.find((c) => c.key === key)?.ref).toLowerCase().includes(search)));
  }, [state.options, search, filters, config, cell]);

  const filterChoices = useCallback(
    (key: string, listed?: { value: string; label: string }[]) => {
      if (listed?.length) return listed;
      return [...new Set(state.options.map((row) => String(row[key] ?? "").trim()).filter(Boolean))]
        .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }))
        .map((value) => ({ value, label: value }));
    },
    [state.options],
  );
  const shown = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  const columns: Column<Row>[] = config.columns.map((column) => ({
    key: column.key,
    label: column.label,
    render: (row) =>
      column.key === "document_title" && typeof row.document_url === "string" && row.document_url ? (
        <LeaveDocument url={row.document_url} title={typeof row.document_title === "string" ? row.document_title : null} documents={row.documents} />
      ) : (
        cell(row, column.key, column.ref, column.format)
      ),
  }));

  return (
    <>
      <div className="school-filters">
        {(config.filters ?? []).map((filter) =>
          filter.type === "date" ? (
            <label key={filter.key} className="ops-filter-label">
              {filter.label}{" "}
              <input
                type="date"
                value={filters[filter.key] ?? ""}
                onChange={(event) => {
                  setFilters((current) => ({ ...current, [filter.key]: event.target.value }));
                  setPage(1);
                }}
              />
            </label>
          ) : (
            <select
              key={filter.key}
              aria-label={filter.label}
              value={filters[filter.key] ?? ""}
              onChange={(event) => {
                setFilters((current) => ({ ...current, [filter.key]: event.target.value }));
                setPage(1);
              }}
            >
              <option value="">All {filter.label.toLowerCase()}</option>
              {filterChoices(filter.key, filter.options).map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          ),
        )}
        <input type="search" aria-label={`Search ${config.title.toLowerCase()}`} placeholder="Search" value={searchInput} onChange={(event) => { setSearchInput(event.target.value); setPage(1); }} />
      </div>
      <ErrorAlert error={state.error} onRetry={() => void state.reload()} />
      <div className="resource-card">
        <DataTable
          columns={columns}
          rows={shown}
          allRows={rows}
          loading={state.loading}
          emptyText={state.error ? "The list couldn't be loaded." : search || Object.values(filters).some(Boolean) ? "Nothing matches these filters." : config.canCreate === false ? "Nothing to show yet." : `No ${config.noun} added yet.`}
          actions={
            config.canEdit || config.canDelete || extraActions || config.rowActions?.length || config.notify || config.linkKey || config.familyMessage
              ? (row) => (
                  <>
                    {config.linkKey && typeof row[config.linkKey] === "string" ? (
                      <LinkActions url={String(row[config.linkKey])} title={String(row.title ?? row.name ?? config.title)} />
                    ) : null}
                    {config.notify ? (
                      <button
                        className="link-btn"
                        type="button"
                        onClick={() => {
                          const column = (key: string) => config.columns.find((c) => c.key === key);
                          setNotifying(config.notify!(row, (key) => cell(row, key, column(key)?.ref, column(key)?.format)));
                        }}
                      >
                        Notify
                      </button>
                    ) : null}
                    {config.familyMessage
                      ? (() => {
                          const column = (key: string) => config.columns.find((c) => c.key === key);
                          const draft = config.familyMessage!(row, (key) => cell(row, key, column(key)?.ref, column(key)?.format));
                          return draft ? <FamilyMessage studentId={draft.studentId} subject={draft.subject} text={draft.text} /> : null;
                        })()
                      : null}
                    {extraActions?.(row, () => void state.reload())}
                    {(config.rowActions ?? [])
                      .filter((action) => action.show(row))
                      .map((action) => (
                        <button key={action.label} className={`link-btn${action.danger ? " danger" : ""}`} type="button" onClick={() => { setRemarks(""); setActing({ row, action }); }}>
                          {action.label}
                        </button>
                      ))}
                    {config.canEdit && (!config.canEditRow || config.canEditRow(row)) ? (
                      <button className="link-btn" type="button" onClick={() => setEditing(row)}>
                        Edit
                      </button>
                    ) : null}
                    {config.canDelete ? (
                      <button className="link-btn danger" type="button" onClick={() => setRemoving(row)}>
                        Delete
                      </button>
                    ) : null}
                  </>
                )
              : undefined
          }
        />
        <Pagination page={page} pageSize={PAGE_SIZE} total={rows.length} onPage={setPage} />
      </div>
      {notifying ? <NotifyDialog draft={notifying} onClose={() => setNotifying(null)} /> : null}
      {editing ? (
        <RecordForm
          config={config}
          row={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(created) => {
            setEditing(null);
            toast("success", created ? `${capital(config.noun)} added.` : "Changes saved.");
            void state.reload();
          }}
        />
      ) : null}
      {acting ? (
        <ConfirmDialog
          title={acting.action.confirm}
          body={
            acting.action.path(acting.row).includes("/leaves/") ? (
              <>
                <dl className="people-info">
                  <div><dt>Student</dt><dd>{cell(acting.row, "person_name")}</dd></div>
                  <div><dt>Admission no.</dt><dd>{cell(acting.row, "admission_no")}</dd></div>
                  <div><dt>Class</dt><dd>{cell(acting.row, "class_name", undefined, config.columns.find((column) => column.key === "class_name")?.format)}</dd></div>
                  <div><dt>Leave type</dt><dd>{cell(acting.row, "leave_type")}</dd></div>
                  <div><dt>Dates</dt><dd>{cell(acting.row, "from_date")} to {cell(acting.row, "to_date")} ({cell(acting.row, "days")} day{String(acting.row.days) === "1" ? "" : "s"})</dd></div>
                  <div><dt>Reason</dt><dd>{cell(acting.row, "reason")}</dd></div>
                  <div><dt>Document</dt><dd>{typeof acting.row.document_url === "string" && acting.row.document_url ? <LeaveDocument url={acting.row.document_url} title={typeof acting.row.document_title === "string" ? acting.row.document_title : null} documents={acting.row.documents} /> : "None attached"}</dd></div>
                  <div><dt>Status</dt><dd>{cell(acting.row, "status", undefined, config.columns.find((column) => column.key === "status")?.format)}</dd></div>
                </dl>
                <p>The server records who made the change.</p>
                <label className="form-field" htmlFor="leave-remarks">
                  <span className="field-label">Remarks (optional)</span>
                  <textarea id="leave-remarks" rows={2} maxLength={255} value={remarks} onChange={(event) => setRemarks(event.target.value)} />
                </label>
              </>
            ) : (
              "The server records who made the change."
            )
          }
          confirmLabel={acting.action.label}
          tone={acting.action.danger ? "danger" : "default"}
          pending={pending}
          onCancel={() => setActing(null)}
          onConfirm={async () => {
            if (pending) return;
            setPending(true);
            try {
              await create(acting.action.path(acting.row), remarks.trim() ? { remarks: remarks.trim() } : {});
              toast("success", acting.action.done);
              void state.reload();
            } catch (caught) {
              toast("error", errorMessage(caught, "Unable to save."));
            } finally {
              setPending(false);
              setActing(null);
            }
          }}
        />
      ) : null}
      {removing ? (
        <ConfirmDialog
          title={`Delete this ${config.noun}?`}
          body={config.deleteBody ?? "It will be removed from the list. This can't be undone here."}
          confirmLabel="Delete"
          tone="danger"
          pending={pending}
          onCancel={() => setRemoving(null)}
          onConfirm={async () => {
            setPending(true);
            try {
              await remove(`${config.path}/${removing.id}`);
              toast("success", `${capital(config.noun)} deleted.`);
              void state.reload();
            } catch (caught) {
              toast("error", errorMessage(caught, "Unable to delete."));
            } finally {
              setPending(false);
              setRemoving(null);
            }
          }}
        />
      ) : null}
    </>
  );
}

function capital(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function RecordForm({ config, row, onClose, onSaved }: { config: ResourceConfig; row: Row | null; onClose: () => void; onSaved: (created: boolean) => void }) {
  const [values, setValues] = useState<Values>(() => initialValues(config.fields, row));
  const [students, setStudents] = useState<Record<string, StudentRow | null>>({});
  const [saving, setSaving] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const errors = useFormErrors();
  const editing = Boolean(row);
  const supportsAttachments = config.path === "/academics/leaves";

  async function submit() {
    const invalid = problems(config.fields, values, editing);
    if (config.path === "/user-form-fields" && values.field_type === "select" && !(values.options ?? "").trim()) {
      invalid.options = "Enter the choices, separated by commas.";
    }
    if (Object.keys(invalid).length) {
      errors.setFieldErrors(invalid);
      errors.setFormError("");
      return;
    }
    errors.clear();
    setSaving(true);
    try {
      const body = toBody(config.fields, values, editing);
      if (supportsAttachments && files.length) body.leave_attachments = await encodeLeaveAttachments(files);
      if (row) await update(`${config.path}/${row.id}`, body);
      else await create(config.path, body);
      onSaved(!row);
    } catch (caught) {
      errors.fromError(caught, "Unable to save.");
      setSaving(false);
    }
  }

  return (
    <FormModal title={`${editing ? "Edit" : "Add"} ${config.noun}`} description={editing ? config.editNote : undefined} error={errors.formError} saving={saving} submitLabel={editing ? "Save changes" : `Add ${config.noun}`} wide={config.fields.length > 4} onSubmit={() => void submit()} onClose={onClose}>
      {config.fields.map((field) => (
        <FieldInput
          key={field.key}
          field={field}
          value={values[field.key] ?? ""}
          disabled={editing && field.createOnly}
          error={errors.fieldErrors[field.key]}
          onChange={(value) => setValues((current) => ({ ...current, [field.key]: value }))}
          student={students[field.key]}
          onStudent={(student) => setStudents((current) => ({ ...current, [field.key]: student }))}
        />
      ))}
      {supportsAttachments ? (
        <>
          {row && typeof row.document_url === "string" && row.document_url ? (
            <div className="form-field">
              <span className="field-label">Current documents</span>
              <LeaveDocument url={row.document_url} title={typeof row.document_title === "string" ? row.document_title : null} documents={row.documents} />
            </div>
          ) : null}
          <LeaveAttachmentInput files={files} onChange={setFiles} editing={editing} />
        </>
      ) : null}
    </FormModal>
  );
}

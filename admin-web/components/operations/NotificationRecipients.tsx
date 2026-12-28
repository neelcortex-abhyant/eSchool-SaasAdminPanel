"use client";

import { useCallback, useState } from "react";
import { ErrorAlert } from "@/components/ui/ErrorAlert";
import { useDebounced, useOptions } from "@/components/ui/hooks";
import { refOptions } from "@/lib/extras/refs";
import { staffDirectory } from "@/lib/extras/api";
import { get, num, str, type Raw } from "@/lib/teaching/client";

type Recipient = { id: number; name: string; detail: string };
type PersonKind = "parents" | "staff";

function personName(row: Raw): string {
  return str(row.name) || `${str(row.first_name)} ${str(row.last_name)}`.trim() || `#${num(row.id)}`;
}

export function NotificationRecipients({
  kind,
  value,
  onChange,
  error,
}: {
  kind: "classes" | "people";
  value: number[];
  onChange: (value: number[]) => void;
  error?: string;
}) {
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim());
  const [peopleKind, setPeopleKind] = useState<PersonKind>("parents");
  const [selectedNames, setSelectedNames] = useState<Record<number, string>>({});
  const limit = kind === "classes" ? 100 : 1000;

  const list = useOptions(
    useCallback(async (): Promise<Recipient[]> => {
      if (kind === "classes") {
        return (await refOptions("section")).map((row) => ({ id: Number(row.value), name: row.label, detail: "" }));
      }
      if (peopleKind === "staff") {
        const rows = await staffDirectory();
        return rows
          .map((row) => ({ id: row.user_id, name: row.name, detail: row.designation || "Staff" }))
          .filter((row) => row.id > 0);
      }
      const data = await get<Raw>("/school-admin/parents", { q, page: 1, page_size: 50 }, "Unable to load recipients.");
      const rows = Array.isArray(data.items) ? (data.items as Raw[]) : [];
      return rows.map((row) => ({ id: num(row.id), name: personName(row), detail: "Parent" })).filter((row) => row.id > 0);
    }, [kind, peopleKind, q]),
  );

  const needle = search.trim().toLowerCase();
  const shown = list.options.filter((row) => {
    if (!needle || (kind === "people" && peopleKind !== "staff")) return true;
    return `${row.name} ${row.detail}`.toLowerCase().includes(needle);
  });

  function toggle(row: Recipient, checked: boolean) {
    if (checked) {
      if (value.length >= limit || value.includes(row.id)) return;
      setSelectedNames((current) => ({ ...current, [row.id]: row.name }));
      onChange([...value, row.id]);
    } else {
      onChange(value.filter((id) => id !== row.id));
    }
  }

  const label = kind === "classes" ? "Class sections" : "Recipients";
  return (
    <fieldset className="form-field field-span">
      <legend>{label} *</legend>
      {kind === "people" ? (
        <select aria-label="Recipient type" value={peopleKind} onChange={(event) => setPeopleKind(event.target.value as PersonKind)}>
          <option value="parents">Parents</option>
          <option value="staff">Teachers and staff</option>
        </select>
      ) : null}
      <input
        type="search"
        aria-label={`Search ${label.toLowerCase()}`}
        placeholder={`Search ${label.toLowerCase()}`}
        value={search}
        onChange={(event) => setSearch(event.target.value)}
      />
      <ErrorAlert error={list.error} onRetry={() => void list.reload()} />
      <div style={{ maxHeight: 220, overflowY: "auto", display: "grid", gap: 8, padding: "8px 0" }}>
        {list.loading ? (
          <span className="muted">Loading…</span>
        ) : shown.length ? (
          shown.map((row) => (
            <label key={row.id} className="acad-check">
              <input
                type="checkbox"
                checked={value.includes(row.id)}
                disabled={!value.includes(row.id) && value.length >= limit}
                onChange={(event) => toggle(row, event.target.checked)}
              />
              <span>
                {row.name}
                {row.detail ? <span className="muted"> · {row.detail}</span> : null}
              </span>
            </label>
          ))
        ) : (
          <span className="muted">Nothing found.</span>
        )}
      </div>
      <div className="muted">
        {value.length} selected
        {value.length ? (
          <>
            {" "}
            <button className="link-btn" type="button" onClick={() => onChange([])}>
              Clear selection
            </button>
          </>
        ) : null}
      </div>
      {value.length ? (
        <div className="muted" style={{ overflowWrap: "anywhere" }}>
          {value.slice(0, 10).map((id) => selectedNames[id] ?? `#${id}`).join(", ")}
          {value.length > 10 ? ` and ${value.length - 10} more` : ""}
        </div>
      ) : null}
      {error ? <p className="field-error">{error}</p> : null}
    </fieldset>
  );
}

"use client";

import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { useToast } from "@/components/ui/Toasts";
import {
  downloadRecordCsv,
  downloadTableCsv,
  printHtml,
  readRecord,
  readTable,
  recordPrintHtml,
  recordText,
  shareText,
  tablePrintHtml,
  tableText,
  whatsappUrl,
  type RecordField,
} from "@/lib/tableExport";

/** The page's own title (its h1), used to name exports. */
function pageTitle(fallback: string): string {
  if (typeof document === "undefined") return fallback;
  const heading = document.querySelector(".admin-main h1, main h1, h1");
  return heading?.textContent?.trim() || fallback;
}

function findTable(scope: RefObject<HTMLElement | null>): HTMLTableElement | null {
  const node = scope.current;
  if (!node) return null;
  if (node instanceof HTMLTableElement) return node;
  // A hidden copy with every filtered row (all pages) wins over the visible page.
  return node.querySelector<HTMLTableElement>("table[data-export-source]") ?? node.querySelector("table");
}

/**
 * Download (CSV), PDF (print view) and Share/WhatsApp for the list in `scope`. Exports exactly the
 * rows on screen, after filters and search.
 */
export function TableToolbar({ scope, title, subtitle, children }: { scope: RefObject<HTMLElement | null>; title?: string; subtitle?: string; children?: ReactNode }) {
  const toast = useToast();
  const name = () => title || pageTitle("Export");
  const data = () => {
    const table = findTable(scope);
    return table ? readTable(table) : { headers: [], rows: [] };
  };
  function guard(run: (rows: ReturnType<typeof data>) => void) {
    const rows = data();
    if (rows.rows.length === 0) {
      toast("error", "There's nothing on screen to export yet.");
      return;
    }
    run(rows);
  }
  return (
    <div className="table-tools" role="toolbar" aria-label="Export and share" data-export-skip>
      {children}
      <button type="button" className="btn-pill btn-pill-green-soft btn-sm" onClick={() => guard((rows) => downloadTableCsv(name(), rows))}>
        Download
      </button>
      <button type="button" className="btn-pill btn-pill-green-soft btn-sm" onClick={() => guard((rows) => printHtml(tablePrintHtml(name(), rows, subtitle)))}>
        PDF
      </button>
      <button
        type="button"
        className="btn-pill btn-pill-green-soft btn-sm"
        onClick={() =>
          guard(async (rows) => {
            const result = await shareText(name(), tableText(name(), rows));
            if (result === "copied") toast("success", "Copied. Paste it into a message or e-mail.");
          })
        }
      >
        Share
      </button>
      <button type="button" className="btn-pill btn-pill-green-soft btn-sm" onClick={() => guard((rows) => window.open(whatsappUrl(tableText(name(), rows)), "_blank", "noopener"))}>
        WhatsApp
      </button>
    </div>
  );
}

/** A dialog that lists one record's fields, with the record's own Download/PDF/Share. */
export function RecordDialog({ title, fields, onClose, phone }: { title: string; fields: RecordField[]; onClose: () => void; phone?: string | null }) {
  const toast = useToast();
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" role="presentation" onClick={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal-card acad-modal record-dialog" role="dialog" aria-modal="true" aria-labelledby="record-dialog-title">
        <h2 id="record-dialog-title">{title}</h2>
        <dl className="record-fields">
          {fields.map((field, index) => (
            <div key={`${field.label}-${index}`}>
              <dt>{field.label}</dt>
              <dd>{field.value}</dd>
            </div>
          ))}
        </dl>
        <div className="resource-actions acad-modal-actions">
          <button type="button" className="btn-pill btn-pill-green-soft" onClick={() => downloadRecordCsv(title, fields)}>
            Download
          </button>
          <button type="button" className="btn-pill btn-pill-green-soft" onClick={() => printHtml(recordPrintHtml(title, fields))}>
            PDF
          </button>
          <button
            type="button"
            className="btn-pill btn-pill-green-soft"
            onClick={async () => {
              const result = await shareText(title, recordText(title, fields));
              if (result === "copied") toast("success", "Copied. Paste it into a message or e-mail.");
            }}
          >
            Share
          </button>
          <button type="button" className="btn-pill btn-pill-green-soft" onClick={() => window.open(whatsappUrl(recordText(title, fields), phone), "_blank", "noopener")}>
            WhatsApp
          </button>
          <button ref={closeRef} type="button" className="btn-pill btn-pill-green" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * "View" for one table row: opens the row's details with Download/PDF/Share/WhatsApp.
 * Put it in the row's actions; it reads the row it sits in.
 */
export function RowView({ title, label = "View" }: { title?: string; label?: string }) {
  const ref = useRef<HTMLButtonElement>(null);
  const [record, setRecord] = useState<{ title: string; fields: RecordField[] } | null>(null);
  return (
    <>
      <button
        ref={ref}
        type="button"
        className="link-btn"
        onClick={() => {
          const row = ref.current?.closest("tr");
          const table = row?.closest("table");
          if (!row || !table) return;
          const fields = readRecord(table, row);
          setRecord({ title: title || `${pageTitle("Record")}: ${fields[0]?.value ?? ""}`, fields });
        }}
      >
        {label}
      </button>
      {record ? <RecordDialog title={record.title} fields={record.fields} onClose={() => setRecord(null)} /> : null}
    </>
  );
}

/**
 * Download / PDF / Share / WhatsApp for one record shown as a page (a teacher's or parent's
 * profile). `fields` are the details the page already shows; `phone` pre-addresses WhatsApp.
 */
export function RecordActions({ title, fields, phone }: { title: string; fields: () => RecordField[]; phone?: string | null }) {
  const toast = useToast();
  return (
    <div className="table-tools record-actions" role="toolbar" aria-label="Download and share">
      <button type="button" className="btn-pill btn-pill-green-soft btn-sm" onClick={() => downloadRecordCsv(title, fields())}>
        Download
      </button>
      <button type="button" className="btn-pill btn-pill-green-soft btn-sm" onClick={() => printHtml(recordPrintHtml(title, fields()))}>
        PDF
      </button>
      <button
        type="button"
        className="btn-pill btn-pill-green-soft btn-sm"
        onClick={async () => {
          const result = await shareText(title, recordText(title, fields()));
          if (result === "copied") toast("success", "Copied. Paste it into a message or e-mail.");
        }}
      >
        Share
      </button>
      <button type="button" className="btn-pill btn-pill-green-soft btn-sm" onClick={() => window.open(whatsappUrl(recordText(title, fields()), phone), "_blank", "noopener")}>
        WhatsApp
      </button>
    </div>
  );
}

/** Reads label/value pairs from a details block (<dl> lists, or elements marked data-field). */
export function readDetails(root: HTMLElement | null): RecordField[] {
  if (!root) return [];
  const fields: RecordField[] = [];
  root.querySelectorAll("dl").forEach((list) => {
    list.querySelectorAll("dt").forEach((term) => {
      const value = term.nextElementSibling?.tagName === "DD" ? term.nextElementSibling.textContent : "";
      const label = term.textContent?.replace(/\s+/g, " ").trim() ?? "";
      if (label) fields.push({ label, value: (value ?? "").replace(/\s+/g, " ").trim() || "—" });
    });
  });
  return fields;
}

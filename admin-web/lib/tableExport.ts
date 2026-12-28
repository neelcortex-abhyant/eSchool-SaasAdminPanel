/**
 * Export what a list shows on screen: CSV download, a print view (save as PDF from the browser's
 * print dialog), and share text for WhatsApp or the phone's share sheet.
 *
 * The data is read from the rendered table, so the file always matches the screen: the same
 * filters, page, order and wording. Cells or columns marked `data-export-skip` (row buttons) are
 * left out.
 */
import { downloadText, toCsv } from "@/lib/operations/export";

export type TableData = { headers: string[]; rows: string[][] };
export type RecordField = { label: string; value: string };

const clean = (text: string | null | undefined) => (text ?? "").replace(/\s+/g, " ").trim();

const BLOCK = /^(DIV|P|LI|TR|TD|TH|SECTION|ARTICLE|HEADER|FOOTER|H[1-6]|UL|OL|TABLE|DL|DT|DD)$/;

/** Walks a cell so nested blocks keep a space between name, id and similar stacked lines. */
function collectText(node: Node, parts: string[]): void {
  if (node.nodeType === Node.TEXT_NODE) {
    const text = node.textContent ?? "";
    if (text) parts.push(text);
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return;
  const el = node as Element;
  if (el.tagName === "BR") {
    parts.push(" ");
    return;
  }
  const block = BLOCK.test(el.tagName);
  if (block) parts.push(" ");
  for (const child of Array.from(el.childNodes)) collectText(child, parts);
  if (block) parts.push(" ");
}

function cellText(cell: Element): string {
  if (cell.querySelector("[data-export-value]")) return clean(cell.querySelector("[data-export-value]")?.getAttribute("data-export-value"));
  const copy = cell.cloneNode(true) as HTMLElement;
  copy.querySelectorAll("[data-export-skip], button, svg, .acad-sr").forEach((node) => node.remove());
  // Form controls show their current value.
  cell.querySelectorAll("select").forEach((select, index) => {
    const target = copy.querySelectorAll("select")[index];
    if (target) target.replaceWith(document.createTextNode(select.selectedOptions[0]?.textContent ?? ""));
  });
  cell.querySelectorAll("input").forEach((input, index) => {
    const target = copy.querySelectorAll("input")[index];
    if (!target) return;
    const value = input.type === "checkbox" || input.type === "radio" ? (input.checked ? "Yes" : "No") : input.value;
    target.replaceWith(document.createTextNode(value));
  });
  const parts: string[] = [];
  collectText(copy, parts);
  return clean(parts.join(""));
}

/** Reads a rendered table: header labels and every body row, without skipped columns. */
export function readTable(table: HTMLTableElement): TableData {
  const headerCells = Array.from(table.tHead?.rows[0]?.cells ?? []);
  const keep = headerCells.map((cell) => !cell.hasAttribute("data-export-skip") && !cell.classList.contains("acad-row-actions") && clean(cell.textContent).length > 0);
  const headers = headerCells.filter((_, index) => keep[index]).map((cell) => clean(cell.textContent).replace(/[▲▼↕]/g, "").trim());
  const rows: string[][] = [];
  for (const body of Array.from(table.tBodies)) {
    for (const row of Array.from(body.rows)) {
      if (row.classList.contains("acad-skeleton-row") || row.classList.contains("acad-empty-row") || row.hasAttribute("data-export-skip")) continue;
      const cells = Array.from(row.cells);
      // Rows with a full-width cell (group titles, notes) are kept as one value.
      if (cells.length === 1 && headers.length > 1) {
        rows.push([cellText(cells[0]), ...Array(headers.length - 1).fill("")]);
        continue;
      }
      rows.push(cells.filter((_, index) => keep[index] ?? true).slice(0, headers.length || undefined).map(cellText));
    }
  }
  return { headers, rows };
}

/** One table row as label/value pairs (for View, the record PDF and sharing one record). */
export function readRecord(table: HTMLTableElement, row: HTMLTableRowElement): RecordField[] {
  const headerCells = Array.from(table.tHead?.rows[0]?.cells ?? []);
  return Array.from(row.cells)
    .map((cell, index) => ({ label: clean(headerCells[index]?.textContent).replace(/[▲▼↕]/g, "").trim(), value: cellText(cell), skip: cell.hasAttribute("data-export-skip") || cell.classList.contains("acad-row-actions") }))
    .filter((field) => !field.skip && field.label)
    .map(({ label, value }) => ({ label, value: value || "—" }));
}

export function fileSlug(title: string): string {
  return title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "export";
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export function tableCsv(data: TableData): string {
  return toCsv(data.rows, data.headers.map((label, index) => ({ label, value: (row: string[]) => row[index] ?? "" })));
}

export function downloadTableCsv(title: string, data: TableData): void {
  downloadText(`${fileSlug(title)}-${today()}.csv`, tableCsv(data));
}

export function downloadRecordCsv(title: string, fields: RecordField[]): void {
  downloadText(`${fileSlug(title)}-${today()}.csv`, toCsv(fields, [{ label: "Field", value: (field) => field.label }, { label: "Value", value: (field) => field.value }]));
}

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] as string);
}

const PRINT_CSS = `
  *{box-sizing:border-box} body{font-family:Inter,Arial,sans-serif;color:#1F2937;margin:24px;font-size:12px}
  h1{font-size:18px;margin:0 0 4px} .sub{color:#4B5563;margin:0 0 14px}
  table{width:100%;border-collapse:collapse} th,td{border:1px solid #E5E7EB;padding:6px 8px;text-align:left;vertical-align:top}
  th{background:#FEF3C7} tr:nth-child(even) td{background:#FAFAF9}
  .foot{margin-top:12px;color:#6B7280;font-size:11px}
  @page{margin:12mm}
`;

/** HTML for the print view of a table (kept separate so it can be tested). */
export function tablePrintHtml(title: string, data: TableData, subtitle = ""): string {
  const head = data.headers.map((label) => `<th>${escapeHtml(label)}</th>`).join("");
  const body = data.rows.map((row) => `<tr>${row.map((value) => `<td>${escapeHtml(value)}</td>`).join("")}</tr>`).join("");
  return `<!doctype html><html><head><meta charset="utf-8"><title>${escapeHtml(title)}</title><style>${PRINT_CSS}</style></head><body>
    <h1>${escapeHtml(title)}</h1><p class="sub">${escapeHtml(subtitle || `${data.rows.length} record${data.rows.length === 1 ? "" : "s"}`)} · ${escapeHtml(new Date().toLocaleString())}</p>
    <table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table><p class="foot">InstituteEra</p></body></html>`;
}

export function recordPrintHtml(title: string, fields: RecordField[]): string {
  return tablePrintHtml(title, { headers: ["Field", "Value"], rows: fields.map((field) => [field.label, field.value]) }, " ");
}

/** Opens the browser's print dialog for the given HTML (choose "Save as PDF" there). */
export function printHtml(html: string): void {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  document.body.appendChild(frame);
  const doc = frame.contentDocument;
  if (!doc) return;
  doc.open();
  doc.write(html);
  doc.close();
  setTimeout(() => {
    frame.contentWindow?.focus();
    frame.contentWindow?.print();
    setTimeout(() => frame.remove(), 60_000);
  }, 250);
}

/** Plain text of a record for WhatsApp, SMS or e-mail. */
export function recordText(title: string, fields: RecordField[]): string {
  return [title, ...fields.map((field) => `${field.label}: ${field.value}`)].join("\n");
}

/** Plain text of a short table (first rows) for sharing. */
export function tableText(title: string, data: TableData, limit = 25): string {
  const lines = data.rows.slice(0, limit).map((row) => row.filter(Boolean).join(" · "));
  const more = data.rows.length > limit ? [`…and ${data.rows.length - limit} more`] : [];
  return [title, ...lines, ...more].join("\n");
}

export function whatsappUrl(text: string, phone?: string | null): string {
  let digits = (phone ?? "").replace(/\D/g, "").replace(/^0+/, "");
  // A 10-digit Indian mobile number needs the country code for WhatsApp.
  if (digits.length === 10) digits = `91${digits}`;
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
}

/** Uses the device share sheet when there is one; otherwise copies the text. Returns what happened. */
export async function shareText(title: string, text: string, url?: string): Promise<"shared" | "copied" | "cancelled"> {
  const nav = typeof navigator !== "undefined" ? navigator : undefined;
  if (nav?.share) {
    try {
      await nav.share({ title, text, ...(url ? { url } : {}) });
      return "shared";
    } catch (error) {
      if ((error as Error)?.name === "AbortError") return "cancelled";
    }
  }
  await nav?.clipboard?.writeText(url ? `${text}\n${url}` : text);
  return "copied";
}

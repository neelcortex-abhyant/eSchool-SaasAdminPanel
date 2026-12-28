import type { RefKind } from "@/lib/extras/refs";
import type { Raw } from "@/lib/extras/api";

/**
 * "password": a secret the server never sends back; left out of the request when empty.
 * "list": comma-separated text sent as an array.
 */
export type FieldType = "text" | "textarea" | "number" | "date" | "time" | "datetime" | "email" | "tel" | "url" | "select" | "checkbox" | "ref" | "password" | "list";

export type FieldDef = {
  key: string;
  label: string;
  type: FieldType;
  required?: boolean;
  /** For "ref": what the id points at. */
  ref?: RefKind;
  /** For "select". */
  options?: { value: string; label: string }[];
  /** The server's PATCH ignores this field, so it can't change after the record is added. */
  createOnly?: boolean;
  hint?: string;
  span?: boolean;
  maxLength?: number;
  /** Default value for a new record. */
  initial?: string;
  /** A typed id the server can't list yet, so no picker is possible. */
  rawId?: boolean;
  /** For a session ref: pick the current session when the form opens empty. */
  defaultCurrent?: boolean;
  /** Rows for a textarea. */
  rows?: number;
  /** Regular expression the trimmed value must match. */
  pattern?: string;
  patternMessage?: string;
  /** Minimum for a number field. */
  min?: number;
  /** Placeholders inserted at the cursor in a textarea. */
  insert?: string[];
};

export type ColumnDef = {
  key: string;
  label: string;
  /** Show the name for this id. */
  ref?: RefKind;
  /** Turn the cell value into text. */
  format?: (value: unknown, row: Raw) => string;
};

export type FilterDef = {
  key: string;
  label: string;
  /** Select from listed choices, or a date bound. */
  type?: "select" | "date";
  options?: { value: string; label: string }[];
  /** `from` keeps rows whose date is on or after the value; `to` keeps rows on or before. */
  match?: "eq" | "from" | "to";
  /** Row field used for date bounds. Defaults to `key`. */
  field?: string;
};

/** A list of records on one server path, with add, edit and delete as the server allows. */
export type ResourceConfig = {
  kind: "resource";
  title: string;
  description: string;
  /** e.g. "/holidays"; rows are edited at `${path}/{id}`. */
  path: string;
  /** Name of one record, e.g. "holiday". */
  noun: string;
  fields: FieldDef[];
  columns: ColumnDef[];
  canEdit: boolean;
  canDelete: boolean;
  /** False for read-only lists. */
  canCreate?: boolean;
  /** Text searched by the page's search box. */
  searchKeys?: string[];
  /** Fixed query parameters for the list. */
  listParams?: Record<string, string | number>;
  /** What the server doesn't keep or can't do, shown above the table. */
  note?: string;
  /** Rows sorted by this key, newest/largest first when `desc`. */
  sort?: { key: string; desc?: boolean };
  /** Only rows that pass are shown (e.g. student leave out of all leave). */
  rowFilter?: (row: Raw) => boolean;
  /** Edit is offered only on rows that pass (e.g. leave still pending). */
  canEditRow?: (row: Raw) => boolean;
  /** Extra buttons that POST to a row's route after a confirmation, e.g. approve or reject. */
  rowActions?: RowAction[];
  /** Adds "Notify" to each row: an app notification with this text (editable before sending). */
  notify?: (row: Raw, names: (key: string) => string) => { title: string; body: string; audience?: ("all" | "students" | "parents" | "teachers" | "staff")[] };
  /** A row about one student: adds "Message family" (WhatsApp, SMS or e-mail to the parents). */
  familyMessage?: (row: Raw, names: (key: string) => string) => { studentId: number; subject: string; text: string } | null;
  /** A row field holding a link (meeting, file): adds Copy link, Send link and WhatsApp. */
  linkKey?: string;
  /** Extra warning shown before delete, e.g. stored custom-field values. */
  deleteBody?: string;
  /** Warning shown while editing an existing record. */
  editNote?: string;
  /** Extra list filters besides search. */
  filters?: FilterDef[];
  /** Fill in names and other details the list route leaves out. */
  mapRows?: (rows: Raw[]) => Promise<Raw[]>;
};

export type RowAction = {
  label: string;
  /** Shown only on rows that pass. */
  show: (row: Raw) => boolean;
  /** Relative to /school-admin, e.g. (row) => `/academics/leaves/${row.id}/approve`. */
  path: (row: Raw) => string;
  confirm: string;
  done: string;
  danger?: boolean;
};

/** A settings object read with GET and saved with PUT. */
export type SettingsConfig = {
  kind: "settings";
  title: string;
  description: string;
  path: string;
  /** Keys may be dotted ("public_config.phone_number_id") to read and write a nested object. */
  fields: FieldDef[];
  note?: string;
  /** A true/false value from the server shown above the form, e.g. whether a secret is saved. */
  status?: { key: string; yes: string; no: string };
  /** Sent with every save, e.g. {"clear_secret": false}. */
  extraBody?: Raw;
};

/** Read-only figures from one or more GET routes. */
export type ReportConfig = {
  kind: "report";
  title: string;
  description: string;
  paths: { path: string; title: string }[];
  /** Keys shown as money. */
  money?: string[];
};

export type ExtraConfig = ResourceConfig | SettingsConfig | ReportConfig;

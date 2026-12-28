/**
 * The school-admin menu pages built on the routes added in backend 0039, by menu slug
 * (/school/{slug}). Fields and columns follow the server: a field the server's PATCH ignores is
 * `createOnly`, and edit/delete appear only where the server has PATCH/DELETE.
 */
import type { Raw } from "@/lib/extras/api";
import type { ExtraConfig, FieldDef, ResourceConfig, SettingsConfig } from "@/lib/extras/types";
import { enrichLeaveRows } from "@/lib/operations/leave";

const money = (value: unknown) => (value === null || value === undefined || value === "" ? "—" : `₹${Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`);

const STATUS_INQUIRY = [
  { value: "open", label: "Open" },
  { value: "contacted", label: "Contacted" },
  { value: "admitted", label: "Admitted" },
  { value: "closed", label: "Closed" },
];

const TASK_STATUS = [
  { value: "pending", label: "Pending" },
  { value: "in_progress", label: "In progress" },
  { value: "done", label: "Done" },
];

const named = (path: string): { path: string; label: string } => ({ path, label: "name" });

const nameAndDescription = (noun: string, path: string, title: string, description: string, canEdit = true): ResourceConfig => ({
  kind: "resource",
  title,
  description,
  path,
  noun,
  fields: [
    { key: "name", label: "Name", type: "text", required: true, maxLength: 255 },
    { key: "description", label: "Description", type: "textarea" },
  ],
  columns: [
    { key: "name", label: "Name" },
    { key: "description", label: "Description" },
  ],
  canEdit,
  canDelete: true,
});

const CONTACT_STATUS = [
  { value: "new", label: "New" },
  { value: "read", label: "Read" },
  { value: "replied", label: "Replied" },
  { value: "closed", label: "Closed" },
  { value: "spam", label: "Spam" },
];

function contentPage(title: string, path: string, description: string): SettingsConfig {
  return {
    kind: "settings",
    title,
    description,
    path,
    fields: [
      { key: "title", label: "Heading", type: "text", maxLength: 255, span: true },
      { key: "body", label: "Text", type: "textarea", rows: 14, maxLength: 100000 },
    ],
  };
}

function whatsappPage(title: string, description: string): SettingsConfig {
  return {
    kind: "settings",
    title,
    description,
    path: "/whatsapp-settings",
    note: "WhatsApp and Meta WhatsApp credentials are the same settings. The access token is stored encrypted on the server and is never shown again; leave it empty to keep the saved one.",
    status: { key: "configured", yes: "Access token saved", no: "No access token saved yet" },
    fields: [
      { key: "public_config.enabled", label: "Send messages on WhatsApp", type: "checkbox" },
      { key: "public_config.phone_number_id", label: "Phone number ID", type: "text", rawId: true, maxLength: 64 },
      { key: "public_config.business_account_id", label: "WhatsApp Business account ID", type: "text", rawId: true, maxLength: 64 },
      { key: "public_config.display_number", label: "Sender number", type: "tel", maxLength: 32 },
      { key: "public_config.verify_token", label: "Webhook verify token", type: "text", maxLength: 128 },
      { key: "secret", label: "Access token", type: "password", span: true },
      { key: "clear_secret", label: "Remove the saved access token", type: "checkbox" },
    ],
  };
}

const sessionField: FieldDef = { key: "session_year_id", label: "Academic session", type: "ref", ref: "session", required: true, createOnly: true, defaultCurrent: true };

const LEAVE_STATUS = [
  { value: "0", label: "Pending" },
  { value: "1", label: "Approved" },
  { value: "2", label: "Rejected" },
  { value: "3", label: "Cancelled" },
];

const pendingLeave = (row: Raw) => Number(row.status ?? 0) === 0;

const leaveColumns = [
  { key: "person_name", label: "Person" },
  { key: "kind", label: "Type", format: (value: unknown) => ({ student: "Student", teacher: "Teacher", staff: "Staff" })[String(value)] ?? "—" },
  { key: "employee_id", label: "ID", format: (_value: unknown, row: Raw) => String(row.admission_no || row.employee_id || "—") },
  { key: "designation", label: "Class / role", format: (_value: unknown, row: Raw) => [row.class_name, row.section_name].filter(Boolean).join(" ") || [row.designation, row.department].filter(Boolean).join(" · ") || "—" },
  { key: "leave_type", label: "Leave type", format: (value: unknown) => (value ? String(value) : "Not set") },
  { key: "reason", label: "Reason" },
  { key: "from_date", label: "From" },
  { key: "to_date", label: "To" },
  { key: "days", label: "Days", format: (value: unknown) => (value === null || value === undefined || value === "" ? "—" : String(value)) },
  { key: "remarks", label: "Remarks" },
  { key: "document_title", label: "Document", format: (value: unknown, row: Raw) => (row.document_url ? String(value || "Open document") : "None attached") },
  { key: "status", label: "Status", format: (value: unknown) => LEAVE_STATUS.find((item) => item.value === String(value))?.label ?? "—" },
];

export const EXTRA_PAGES: Record<string, ExtraConfig> = {
  // ---------- Academics ----------
  semester: {
    kind: "resource",
    title: "Semesters",
    description: "Terms within an academic session.",
    path: "/semesters",
    noun: "semester",
    fields: [
      { key: "name", label: "Name", type: "text", required: true, maxLength: 255 },
      sessionField,
      { key: "start_date", label: "Starts", type: "date" },
      { key: "end_date", label: "Ends", type: "date" },
    ],
    columns: [
      { key: "name", label: "Name" },
      { key: "session_year_id", label: "Session", ref: "session" },
      { key: "start_date", label: "Starts" },
      { key: "end_date", label: "Ends" },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "start_date" },
  },
  stream: nameAndDescription("stream", "/streams", "Streams", "Streams such as Science, Commerce and Arts."),
  shift: {
    kind: "resource",
    title: "Shifts",
    description: "School shifts and their timings.",
    path: "/shifts",
    noun: "shift",
    fields: [
      { key: "name", label: "Name", type: "text", required: true, maxLength: 255 },
      { key: "start_time", label: "Starts", type: "time" },
      { key: "end_time", label: "Ends", type: "time" },
    ],
    columns: [
      { key: "name", label: "Name" },
      { key: "start_time", label: "Starts" },
      { key: "end_time", label: "Ends" },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "start_time" },
  },
  syllabus: {
    kind: "resource",
    title: "Syllabus",
    description: "What each class covers in a subject.",
    path: "/syllabi",
    noun: "syllabus",
    fields: [
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255 },
      { ...sessionField, required: false },
      { key: "class_id", label: "Class", type: "ref", ref: "class", createOnly: true },
      { key: "subject_id", label: "Subject", type: "ref", ref: "subject", createOnly: true },
      { key: "content", label: "Content", type: "textarea" },
    ],
    columns: [
      { key: "title", label: "Title" },
      { key: "class_id", label: "Class", ref: "class" },
      { key: "subject_id", label: "Subject", ref: "subject" },
      { key: "session_year_id", label: "Session", ref: "session" },
    ],
    canEdit: true,
    canDelete: true,
  },

  // ---------- Students ----------
  "admission-inquiries": {
    kind: "resource",
    title: "Admission inquiries",
    description: "Families who asked about admission, and where each inquiry stands.",
    path: "/admission-inquiries",
    noun: "inquiry",
    fields: [
      { key: "student_name", label: "Student name", type: "text", required: true, maxLength: 255 },
      { key: "parent_name", label: "Parent name", type: "text", maxLength: 255 },
      { key: "mobile", label: "Mobile", type: "tel", maxLength: 64 },
      { key: "email", label: "Email", type: "email", maxLength: 255 },
      { key: "class_interested", label: "Class wanted", type: "text", maxLength: 128 },
      { key: "status", label: "Status", type: "select", options: STATUS_INQUIRY, initial: "open", required: true },
      { key: "message", label: "Message", type: "textarea" },
    ],
    columns: [
      { key: "student_name", label: "Student" },
      { key: "parent_name", label: "Parent" },
      { key: "mobile", label: "Mobile" },
      { key: "class_interested", label: "Class wanted" },
      { key: "status", label: "Status", format: (value) => STATUS_INQUIRY.find((item) => item.value === value)?.label ?? String(value ?? "—") },
      { key: "created_at", label: "Received" },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "created_at", desc: true },
  },

  // ---------- Leave (the academics routes: /academics/leaves) ----------
  "student-leave": {
    kind: "resource",
    title: "Student leave",
    description: "Leave for students, and whether it's approved.",
    path: "/academics/leaves",
    noun: "leave",
    fields: [
      { key: "student_id", label: "Student", type: "ref", ref: "student", required: true, createOnly: true },
      { key: "leave_type_id", label: "Leave type", type: "ref", ref: { path: "/leave-types", label: "name" }, createOnly: true },
      { key: "reason", label: "Reason", type: "text", required: true, maxLength: 255 },
      { key: "from_date", label: "From", type: "date", required: true },
      { key: "to_date", label: "To", type: "date", required: true },
      sessionField,
    ],
    columns: [
      { key: "person_name", label: "Student" },
      { key: "admission_no", label: "Admission no." },
      { key: "class_name", label: "Class", format: (_value, row) => [row.class_name, row.section_name].filter(Boolean).join(" ") || "—" },
      { key: "leave_type", label: "Type" },
      { key: "reason", label: "Reason" },
      { key: "from_date", label: "From" },
      { key: "to_date", label: "To" },
      { key: "days", label: "Days" },
      { key: "remarks", label: "Remarks" },
      { key: "document_title", label: "Document", format: (value: unknown, row: Raw) => (row.document_url ? String(value || "Open document") : "None attached") },
      { key: "status", label: "Status", format: (value: unknown) => LEAVE_STATUS.find((item) => item.value === String(value))?.label ?? "—" },
    ],
    searchKeys: ["person_name", "admission_no", "class_name", "section_name", "leave_type", "reason"],
    filters: [
      { key: "status", label: "Status", options: LEAVE_STATUS },
      { key: "leave_type", label: "Leave type" },
      { key: "class_name", label: "Class" },
      { key: "from_date", label: "From", type: "date", match: "from", field: "to_date" },
      { key: "to_date", label: "To", type: "date", match: "to", field: "from_date" },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "from_date", desc: true },
    mapRows: enrichLeaveRows,
    rowFilter: (row) => row.student_id !== null && row.student_id !== undefined,
    // New leave is pending; the server decides it only through approve/reject/cancel, and
    // a decided leave can't be edited.
    canEditRow: pendingLeave,
    familyMessage: (row, names) => {
      const studentId = Number(row.student_id);
      if (!studentId) return null;
      const status = names("status");
      const subject = `Leave ${status.toLowerCase()}: ${names("student_id")}`;
      const text = [
        `Dear parent, this is about ${names("student_id")}'s leave.`,
        `Dates: ${names("from_date")} to ${names("to_date")}`,
        `Reason: ${names("reason")}`,
        `Status: ${status}`,
      ].join("\n");
      return { studentId, subject, text };
    },
    rowActions: [
      { label: "Approve", show: pendingLeave, path: (row) => `/academics/leaves/${row.id}/approve`, confirm: "Approve this leave?", done: "Leave approved." },
      { label: "Reject", show: pendingLeave, path: (row) => `/academics/leaves/${row.id}/reject`, confirm: "Reject this leave?", done: "Leave rejected.", danger: true },
      { label: "Cancel leave", show: pendingLeave, path: (row) => `/academics/leaves/${row.id}/cancel`, confirm: "Cancel this leave request?", done: "Leave cancelled.", danger: true },
    ],
  },
  "leave-report": {
    kind: "resource",
    title: "Leave report",
    description: "Every leave on record.",
    path: "/academics/leaves",
    noun: "leave",
    fields: [],
    columns: leaveColumns.map(({ format, ...column }) => (format ? { ...column, format } : column)),
    canCreate: false,
    canEdit: false,
    canDelete: false,
    sort: { key: "from_date", desc: true },
    mapRows: enrichLeaveRows,
    searchKeys: ["person_name", "admission_no", "employee_id", "class_name", "designation", "leave_type", "reason"],
    filters: [
      { key: "kind", label: "Type", options: [{ value: "student", label: "Student" }, { value: "teacher", label: "Teacher" }, { value: "staff", label: "Staff" }] },
      { key: "status", label: "Status", options: LEAVE_STATUS },
      { key: "leave_type", label: "Leave type" },
      { key: "from_date", label: "From", type: "date", match: "from", field: "to_date" },
      { key: "to_date", label: "To", type: "date", match: "to", field: "from_date" },
    ],
  },

  // ---------- Timetable, holidays, online classes ----------
  "online-classes": {
    kind: "resource",
    title: "Online classes",
    description: "Scheduled live classes with their meeting links.",
    path: "/online-classes",
    noun: "online class",
    fields: [
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255 },
      { key: "class_section_id", label: "Class and section", type: "ref", ref: "section", createOnly: true },
      { key: "subject_id", label: "Subject", type: "ref", ref: "subject", createOnly: true },
      { key: "teacher_user_id", label: "Teacher", type: "ref", ref: "teacher", createOnly: true },
      { key: "scheduled_at", label: "Starts at", type: "datetime" },
      { key: "duration_minutes", label: "Duration (minutes)", type: "number" },
      { key: "meeting_url", label: "Meeting link", type: "url", span: true },
    ],
    columns: [
      { key: "title", label: "Title" },
      { key: "class_section_id", label: "Class", ref: "section" },
      { key: "subject_id", label: "Subject", ref: "subject" },
      { key: "teacher_user_id", label: "Teacher", ref: "teacher" },
      { key: "scheduled_at", label: "Starts at" },
      { key: "duration_minutes", label: "Minutes" },
      { key: "meeting_url", label: "Link" },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "scheduled_at", desc: true },
    linkKey: "meeting_url",
    notify: (row, names) => ({
      title: `Online class: ${String(row.title ?? "")}`,
      body: [
        `${String(row.title ?? "Online class")} for ${names("class_section_id")}${row.subject_id ? ` (${names("subject_id")})` : ""}.`,
        row.scheduled_at ? `Starts: ${String(row.scheduled_at).replace("T", " ").slice(0, 16)}${row.duration_minutes ? `, ${String(row.duration_minutes)} minutes` : ""}.` : "",
        row.meeting_url ? `Join: ${String(row.meeting_url)}` : "",
      ].filter(Boolean).join("\n"),
      audience: ["students", "parents"],
    }),
  },
  "holiday-list": {
    kind: "resource",
    title: "Holiday list",
    description: "School holidays shown to staff, students and parents.",
    path: "/holidays",
    noun: "holiday",
    fields: [
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255 },
      { key: "holiday_date", label: "Date", type: "date", required: true },
      { key: "end_date", label: "Until (for several days)", type: "date" },
      { key: "description", label: "Description", type: "textarea" },
    ],
    columns: [
      { key: "title", label: "Holiday" },
      { key: "holiday_date", label: "Date" },
      { key: "end_date", label: "Until" },
      { key: "description", label: "Description" },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "holiday_date" },
    notify: (row) => ({
      title: `Holiday: ${String(row.title ?? "")}`,
      body: [
        `${String(row.title ?? "Holiday")} on ${String(row.holiday_date ?? "").slice(0, 10)}${row.end_date ? ` until ${String(row.end_date).slice(0, 10)}` : ""}.`,
        row.description ? String(row.description) : "",
      ].filter(Boolean).join("\n"),
      audience: ["all"],
    }),
  },

  // ---------- Diaries ----------
  "diary-category": {
    ...nameAndDescription("category", "/diary-categories", "Diary categories", "Categories for student diary notes, such as Behaviour or Achievement.", false),
    fields: [{ key: "name", label: "Name", type: "text", required: true, maxLength: 255 }],
    columns: [{ key: "name", label: "Name" }],
  },
  "student-diary": {
    kind: "resource",
    title: "Student diary",
    description: "Notes about a student, filed by category.",
    path: "/student-diaries",
    noun: "diary note",
    fields: [
      { key: "student_id", label: "Student", type: "ref", ref: "student", required: true },
      { key: "category_id", label: "Category", type: "ref", ref: named("/diary-categories") },
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255 },
      { key: "entry_date", label: "Date", type: "date" },
      { key: "body", label: "Note", type: "textarea" },
    ],
    columns: [
      { key: "entry_date", label: "Date" },
      { key: "student_id", label: "Student", ref: "student" },
      { key: "category_id", label: "Category", ref: named("/diary-categories") },
      { key: "title", label: "Title" },
    ],
    canEdit: false,
    canDelete: true,
    sort: { key: "entry_date", desc: true },
  },

  // ---------- Communication and website ----------
  sliders: {
    kind: "resource",
    title: "Sliders",
    description: "Banner images at the top of the school website.",
    path: "/sliders",
    noun: "slider",
    note: "Paste the address of an image that's already online. After a slider is added, only its order and visibility can be changed.",
    fields: [
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255, createOnly: true },
      { key: "image_url", label: "Image link", type: "url", span: true, createOnly: true },
      { key: "link_url", label: "Opens this link when clicked", type: "url", span: true, createOnly: true },
      { key: "sort_order", label: "Order", type: "number", initial: "0" },
      { key: "status", label: "Shown on the website", type: "checkbox", initial: "1" },
    ],
    columns: [
      { key: "sort_order", label: "Order" },
      { key: "title", label: "Title" },
      { key: "image_url", label: "Image" },
      { key: "status", label: "Shown", format: (value) => (Number(value) === 1 ? "Yes" : "No") },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "sort_order" },
  },
  gallery: {
    kind: "resource",
    title: "Gallery",
    description: "Photos for the school website's gallery.",
    path: "/gallery",
    noun: "photo",
    note: "Paste the address of an image that's already online.",
    fields: [
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255 },
      { key: "image_url", label: "Image link", type: "url", span: true },
      { key: "sort_order", label: "Order", type: "number", initial: "0" },
    ],
    columns: [
      { key: "sort_order", label: "Order" },
      { key: "title", label: "Title" },
      { key: "image_url", label: "Image" },
    ],
    canEdit: false,
    canDelete: true,
    sort: { key: "sort_order" },
  },

  // ---------- Staff ----------
  tasks: {
    kind: "resource",
    title: "Tasks",
    description: "Work assigned to staff, with due dates.",
    path: "/staff-tasks",
    noun: "task",
    fields: [
      { key: "title", label: "Task", type: "text", required: true, maxLength: 255 },
      { key: "assigned_to_staff_id", label: "Assigned to", type: "ref", ref: "staff" },
      { key: "due_date", label: "Due", type: "date" },
      { key: "status", label: "Status", type: "select", options: TASK_STATUS, initial: "pending", required: true },
      { key: "description", label: "Details", type: "textarea" },
    ],
    columns: [
      { key: "title", label: "Task" },
      { key: "assigned_to_staff_id", label: "Assigned to", ref: "staff" },
      { key: "due_date", label: "Due" },
      { key: "status", label: "Status", format: (value) => TASK_STATUS.find((item) => item.value === value)?.label ?? String(value ?? "—") },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "due_date" },
  },
  "qr-attendance-settings": {
    kind: "settings",
    title: "QR attendance settings",
    description: "Whether staff can mark attendance by scanning the school's QR code.",
    path: "/staff-qr-attendance-settings",
    fields: [
      { key: "enabled", label: "Staff can mark attendance with the QR code", type: "checkbox" },
      { key: "token", label: "QR code token", type: "text", maxLength: 128, hint: "Changing it makes old printed QR codes stop working." },
      { key: "latitude", label: "School latitude", type: "text", maxLength: 32, hint: "Used with longitude and radius so staff must be on campus to punch." },
      { key: "longitude", label: "School longitude", type: "text", maxLength: 32 },
      { key: "radius", label: "Allowed radius (metres)", type: "text", maxLength: 16 },
    ],
  },

  // ---------- Finance ----------
  "manage-expense": {
    kind: "resource",
    title: "Manage expense",
    description: "Money the school spends.",
    path: "/academics/expenses",
    noun: "expense",
    fields: [
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255 },
      { key: "amount", label: "Amount (₹)", type: "number", required: true },
      { key: "date", label: "Date", type: "date", required: true },
      sessionField,
    ],
    columns: [
      { key: "date", label: "Date" },
      { key: "title", label: "Title" },
      { key: "amount", label: "Amount", format: money },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "date", desc: true },
  },
  "manage-fees": {
    kind: "resource",
    title: "Fee amounts (server)",
    description: "Session fees with a due date and late charges.",
    path: "/academics/fees",
    noun: "fee",
    fields: [
      { key: "name", label: "Name", type: "text", required: true, maxLength: 255 },
      { key: "due_date", label: "Due date", type: "date", required: true },
      { key: "due_charges", label: "Late charges (₹)", type: "number" },
      sessionField,
    ],
    columns: [
      { key: "name", label: "Fee" },
      { key: "due_date", label: "Due" },
      { key: "due_charges", label: "Late charges", format: money },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "due_date" },
  },
  "manage-expense-category": nameAndDescription("category", "/expense-categories", "Expense categories", "Categories for the school's spending."),
  "manage-income-category": {
    ...nameAndDescription("category", "/income-categories", "Income categories", "Categories for income other than student fees.", false),
  },
  "manage-income": {
    kind: "resource",
    title: "Manage income",
    description: "Money the school receives other than student fees.",
    path: "/incomes",
    noun: "income",
    fields: [
      { key: "title", label: "Title", type: "text", required: true, maxLength: 255 },
      { key: "amount", label: "Amount (₹)", type: "number", required: true },
      { key: "income_date", label: "Date", type: "date" },
      { key: "category_id", label: "Category", type: "ref", ref: named("/income-categories"), createOnly: true },
      { ...sessionField, required: false },
    ],
    columns: [
      { key: "income_date", label: "Date" },
      { key: "title", label: "Title" },
      { key: "category_id", label: "Category", ref: named("/income-categories") },
      { key: "amount", label: "Amount", format: money },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "income_date", desc: true },
  },
  "income-dashboard": {
    kind: "report",
    title: "Income dashboard",
    description: "Income, spending and what's left, across all records.",
    paths: [{ path: "/incomes/dashboard", title: "Overview" }],
  },
  "payroll-settings": {
    kind: "settings",
    title: "Payroll settings",
    description: "When staff are paid and in which currency.",
    path: "/payroll-settings",
    fields: [
      { key: "pay_day", label: "Pay day (day of the month)", type: "number", hint: "1 to 31" },
      { key: "currency", label: "Currency", type: "text", maxLength: 8, initial: "INR" },
      { key: "notes", label: "Notes", type: "textarea" },
    ],
  },

  // ---------- Certificates and ID cards ----------
  "certificate-template": {
    kind: "resource",
    title: "Certificate templates",
    description: "Wording for certificates such as bonafide, character or leaving certificates.",
    path: "/certificate-templates",
    noun: "template",
    note: "Write the certificate text. Placeholders such as {name}, {admission_no}, {class}, {section}, {roll_number}, {guardian}, {session}, {certificate_no} and {date} are filled in when a certificate is issued.",
    fields: [
      { key: "name", label: "Name", type: "text", required: true, maxLength: 255 },
      { key: "template_type", label: "Type", type: "text", maxLength: 64, initial: "general", hint: "For example bonafide, character or leaving." },
      { key: "body_text", label: "Certificate text", type: "textarea", required: true, hint: "Required. Use placeholders so each certificate shows that person's details.", insert: ["{name}", "{admission_no}", "{class}", "{section}", "{roll_number}", "{guardian}", "{session}", "{certificate_no}", "{date}"] },
    ],
    columns: [
      { key: "name", label: "Name" },
      { key: "template_type", label: "Type" },
      { key: "body_text", label: "Certificate text", format: (value) => (value ? String(value) : "No text yet") },
    ],
    canEdit: true,
    canDelete: true,
  },

  // ---------- Subscription ----------
  plans: {
    kind: "resource",
    title: "Plans",
    description: "The subscription plans available to the school.",
    path: "/subscription/plans",
    noun: "plan",
    fields: [],
    columns: [
      { key: "name", label: "Plan" },
      { key: "description", label: "Description" },
      { key: "monthly_price", label: "Monthly", format: money },
      { key: "yearly_price", label: "Yearly", format: money },
      { key: "student_limit", label: "Students" },
      { key: "staff_limit", label: "Staff" },
    ],
    canCreate: false,
    canEdit: false,
    canDelete: false,
    note: "To change plan, go to Subscription.",
  },
  addons: {
    kind: "resource",
    title: "Add-ons",
    description: "Extra features the school can add to its plan.",
    path: "/subscription/addons",
    noun: "add-on",
    fields: [],
    columns: [
      { key: "name", label: "Add-on" },
      { key: "description", label: "Description" },
      { key: "price", label: "Price", format: money },
    ],
    canCreate: false,
    canEdit: false,
    canDelete: false,
  },

  // ---------- Settings (backend 0040) ----------
  "privacy-policy": contentPage("Privacy policy", "/content/privacy_policy", "How the school handles personal data. Shown in the apps and on the school website."),
  "terms-and-conditions": contentPage("Terms and conditions", "/content/terms_condition", "The terms parents and students agree to."),
  "refund-cancellation": contentPage("Refund and cancellation", "/content/refund_cancellation", "When fees are refunded and how cancellations work."),
  "contact-us": contentPage("Contact us", "/content/contact_us", "Contact details shown on the Contact us page."),
  "about-us": contentPage("About us", "/content/about_us", "The school's story, shown on the About us page."),
  "web-content": contentPage("Website content", "/web-content", "Main text for the school website."),
  "online-exam-terms": contentPage("Online exam terms", "/online-exam-terms", "Rules students accept before starting an online exam."),
  whatsapp: whatsappPage("WhatsApp", "Send school messages on WhatsApp."),
  "meta-whatsapp-credentials": whatsappPage("Meta WhatsApp credentials", "The WhatsApp Business account the school sends messages from."),
  "school-theme": {
    kind: "settings",
    title: "Website theme",
    description: "City and colours shown on the public school website.",
    path: "/school-theme",
    fields: [
      { key: "public_config.city", label: "City", type: "text", maxLength: 80 },
      { key: "public_config.theme_primary", label: "Primary colour", type: "text", maxLength: 7, hint: "Use a hex colour such as #FBBF24." },
      { key: "public_config.theme_secondary", label: "Secondary colour", type: "text", maxLength: 7 },
    ],
  },
  "payment-settings": {
    kind: "settings",
    title: "Payment settings",
    description: "The payment gateway parents use to pay fees online.",
    path: "/payment-gateway-settings",
    note: "The secret key is stored encrypted on the server and is never shown again. Leave it empty to keep the saved one.",
    status: { key: "configured", yes: "Secret key saved", no: "No secret key saved yet" },
    fields: [
      { key: "public_config.enabled", label: "Online fee payments are on", type: "checkbox" },
      { key: "public_config.provider", label: "Gateway", type: "select", options: [{ value: "razorpay", label: "Razorpay" }, { value: "stripe", label: "Stripe" }, { value: "paytm", label: "Paytm" }, { value: "other", label: "Other" }], initial: "razorpay" },
      { key: "public_config.mode", label: "Mode", type: "select", options: [{ value: "test", label: "Test" }, { value: "live", label: "Live" }], initial: "test" },
      { key: "public_config.key_id", label: "Key ID (public)", type: "text", rawId: true, maxLength: 128 },
      { key: "public_config.currency", label: "Currency", type: "text", maxLength: 8, initial: "INR" },
      { key: "secret", label: "Secret key", type: "password", span: true },
      { key: "clear_secret", label: "Remove the saved secret key", type: "checkbox" },
    ],
  },
  "email-template": {
    kind: "resource",
    title: "Email templates",
    description: "Wording for the emails the school sends, such as fee reminders and admission confirmations.",
    path: "/email-templates",
    noun: "template",
    fields: [
      { key: "key", label: "Template key", type: "text", required: true, maxLength: 64, hint: "A short name, e.g. fee_reminder.", pattern: "^[A-Za-z][A-Za-z0-9_]*$", patternMessage: "Start with a letter and use only letters, numbers or underscores." },
      { key: "subject", label: "Subject", type: "text", required: true, maxLength: 255 },
      { key: "locale", label: "Language", type: "select", options: [{ value: "none", label: "None" }, { value: "en", label: "English" }, { value: "hi", label: "Hindi" }], initial: "en" },
      { key: "body_text", label: "Email text", type: "textarea", rows: 8, hint: "Placeholders: {name}, {student_name}, {parent_name}, {admission_no}, {staff_name}, {school_name}." },
      { key: "body_html", label: "Email HTML (optional)", type: "textarea", rows: 6 },
    ],
    columns: [
      { key: "key", label: "Key" },
      { key: "subject", label: "Subject" },
      { key: "locale", label: "Language" },
      { key: "updated_at", label: "Updated" },
    ],
    canEdit: true,
    canDelete: true,
  },
  "additional-user-fields": {
    kind: "resource",
    title: "Additional user fields",
    description: "Extra details to collect for students, staff or parents, such as blood group or bus pass number.",
    path: "/user-form-fields",
    noun: "field",
    fields: [
      { key: "entity_type", label: "For", type: "select", required: true, options: [{ value: "student", label: "Students" }, { value: "staff", label: "Staff" }, { value: "parent", label: "Parents" }, { value: "user", label: "All users" }], initial: "student" },
      { key: "label", label: "Label", type: "text", required: true, maxLength: 255 },
      { key: "field_key", label: "Field key", type: "text", required: true, maxLength: 64, hint: "A short name without spaces, e.g. blood_group.", pattern: "^[A-Za-z][A-Za-z0-9_]*$", patternMessage: "Start with a letter and use only letters, numbers or underscores." },
      { key: "field_type", label: "Type", type: "select", required: true, options: [{ value: "text", label: "Text" }, { value: "number", label: "Number" }, { value: "date", label: "Date" }, { value: "select", label: "Choice from a list" }, { value: "boolean", label: "Yes / no" }], initial: "text" },
      { key: "options", label: "Choices (for a list)", type: "list" },
      { key: "sort_order", label: "Order", type: "number", initial: "0" },
      { key: "required", label: "Required", type: "checkbox" },
    ],
    columns: [
      { key: "entity_type", label: "For", format: (value) => ({ student: "Students", staff: "Staff", parent: "Parents", user: "All users" })[String(value)] ?? String(value ?? "—") },
      { key: "label", label: "Label" },
      { key: "field_key", label: "Key" },
      { key: "field_type", label: "Type" },
      { key: "required", label: "Required", format: (value) => (Number(value) === 1 ? "Yes" : "No") },
      { key: "sort_order", label: "Order" },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "sort_order" },
    deleteBody: "This field will be hidden from profiles. Values already saved for students, staff or parents stay on the server but will no longer be shown.",
    editNote: "Values already saved stay attached to this field. Changing the type does not convert stored values.",
  },
  faqs: {
    kind: "resource",
    title: "FAQs",
    description: "Questions and answers shown on the school website.",
    path: "/faqs",
    noun: "FAQ",
    fields: [
      { key: "question", label: "Question", type: "text", required: true, maxLength: 512, span: true },
      { key: "answer", label: "Answer", type: "textarea", rows: 5 },
      { key: "sort_order", label: "Order", type: "number", initial: "0" },
      { key: "status", label: "Shown on the website", type: "checkbox", initial: "1" },
    ],
    columns: [
      { key: "sort_order", label: "Order" },
      { key: "question", label: "Question" },
      { key: "status", label: "Shown", format: (value) => (Number(value) === 1 ? "Yes" : "No") },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "sort_order" },
  },
  "contact-inquiry": {
    kind: "resource",
    title: "Contact inquiries",
    description: "Messages sent from the school website's contact form.",
    path: "/contact-inquiries",
    noun: "inquiry",
    note: "Messages arrive from the website. Change an inquiry's status as you handle it.",
    fields: [{ key: "status", label: "Status", type: "select", required: true, options: CONTACT_STATUS }],
    columns: [
      { key: "created_at", label: "Received" },
      { key: "name", label: "Name" },
      { key: "email", label: "Email" },
      { key: "phone", label: "Phone" },
      { key: "subject", label: "Subject" },
      { key: "message", label: "Message" },
      { key: "status", label: "Status", format: (value) => CONTACT_STATUS.find((item) => item.value === value)?.label ?? String(value ?? "—") },
    ],
    canCreate: false,
    canEdit: true,
    canDelete: false,
    sort: { key: "created_at", desc: true },
  },

  "leave-settings": {
    kind: "resource",
    title: "Leave types",
    description: "The kinds of leave staff and students can take, and how many days a year each allows.",
    path: "/leave-types",
    noun: "leave type",
    fields: [
      { key: "name", label: "Name", type: "text", required: true, maxLength: 120 },
      { key: "code", label: "Short code", type: "text", required: true, maxLength: 32, hint: "e.g. CL, SL.", pattern: "^[A-Za-z0-9_-]+$", patternMessage: "Use letters, numbers, hyphens or underscores." },
      { key: "days_per_year", label: "Days per year", type: "number", min: 0, hint: "Leave empty for no yearly limit." },
      { key: "applies_to", label: "For", type: "select", required: true, options: [{ value: "staff", label: "Staff" }, { value: "teacher", label: "Teachers" }, { value: "student", label: "Students" }, { value: "all", label: "Everyone" }], initial: "staff" },
      { key: "is_paid", label: "Paid leave", type: "checkbox", initial: "1" },
      { key: "is_active", label: "In use", type: "checkbox", initial: "1" },
      { key: "description", label: "Description", type: "textarea" },
    ],
    columns: [
      { key: "name", label: "Leave type" },
      { key: "code", label: "Code" },
      { key: "days_per_year", label: "Days / year", format: (value) => (value === null || value === undefined ? "No limit" : String(value)) },
      { key: "applies_to", label: "For", format: (value) => ({ staff: "Staff", teacher: "Teachers", teachers: "Teachers", student: "Students", students: "Students", all: "Everyone" })[String(value)] ?? String(value ?? "—") },
      { key: "is_paid", label: "Paid", format: (value) => (value === true || Number(value) === 1 ? "Yes" : "No") },
      { key: "is_active", label: "In use", format: (value) => (value === true || Number(value) === 1 ? "Yes" : "No") },
    ],
    canEdit: true,
    canDelete: true,
  },

  // ---------- Payroll (backend 0041) ----------
  "salary-components": {
    kind: "resource",
    title: "Salary components",
    description: "The school's list of earnings and deductions, such as HRA, travel allowance or PF, used in salary structures.",
    path: "/salary-components",
    noun: "component",
    fields: [
      { key: "name", label: "Name", type: "text", required: true, maxLength: 120 },
      { key: "code", label: "Short code", type: "text", maxLength: 64, hint: "Optional, e.g. HRA." },
      { key: "kind", label: "Type", type: "select", required: true, options: [{ value: "earning", label: "Earning (allowance)" }, { value: "deduction", label: "Deduction" }], initial: "earning" },
      { key: "calc_type", label: "Worked out as", type: "select", required: true, options: [{ value: "fixed", label: "A fixed amount (₹)" }, { value: "percent", label: "A percentage of basic pay" }], initial: "fixed" },
      { key: "default_value", label: "Default amount or %", type: "number", required: true, initial: "0" },
      { key: "sort_order", label: "Order", type: "number", initial: "0" },
      { key: "is_active", label: "In use", type: "checkbox", initial: "1" },
    ],
    columns: [
      { key: "name", label: "Component" },
      { key: "code", label: "Code" },
      { key: "kind", label: "Type", format: (value) => (value === "deduction" ? "Deduction" : "Earning") },
      { key: "default_value", label: "Default", format: (value, row) => (row.calc_type === "percent" ? `${Number(value)}% of basic` : money(value)) },
      { key: "is_active", label: "In use", format: (value) => (Number(value) === 1 ? "Yes" : "No") },
    ],
    canEdit: true,
    canDelete: true,
    sort: { key: "sort_order" },
  },

  // ---------- Reports ----------
  "student-reports": { kind: "report", title: "Student reports", description: "Students by enrollment status.", paths: [{ path: "/reports/students", title: "Students" }] },
  "teacher-reports": { kind: "report", title: "Teacher reports", description: "Teaching staff on record.", paths: [{ path: "/reports/teachers", title: "Teachers" }] },
  "staff-reports": { kind: "report", title: "Staff reports", description: "Staff by employment status.", paths: [{ path: "/reports/staff", title: "Staff" }] },
  "exam-reports": { kind: "report", title: "Exam reports", description: "Offline exams and processed results.", paths: [{ path: "/reports/exams", title: "Exams" }] },
  "expense-report": { kind: "report", title: "Expense report", description: "All recorded spending.", paths: [{ path: "/reports/expenses", title: "Expenses" }], money: ["total_amount"] },
  "income-report": { kind: "report", title: "Income report", description: "All recorded income other than fees.", paths: [{ path: "/reports/income", title: "Income" }], money: ["total_amount"] },
  "financial-summary-report": {
    kind: "report",
    title: "Financial summary",
    description: "Income, fees collected and spending.",
    paths: [{ path: "/reports/financial-summary", title: "Summary" }],
    money: ["income_total", "expense_total", "fees_collected", "net"],
  },
};

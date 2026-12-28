"use client";

import { useCallback, useMemo, useState } from "react";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { DataTable, Pagination, type Column } from "@/components/ui/DataTable";
import { ErrorAlert } from "@/components/ui/ErrorAlert";
import { SelectField, TextAreaField, TextField } from "@/components/ui/Fields";
import { useFormErrors, useOptions, usePagedList } from "@/components/ui/hooks";
import { useToast } from "@/components/ui/Toasts";
import { ExtrasPage, StudentSearch } from "@/components/extras/Frame";
import { Chip, Stat } from "@/components/ui/Badge";
import { AcademicApiError, academicsService, errorMessage, listAll } from "@/lib/academics";
import { create, listRows, staffDirectory, type Raw } from "@/lib/extras/api";
import { num, str } from "@/lib/teaching/client";
import type { StudentRow } from "@/lib/people";
import { IconBell } from "@/lib/icons";

const AUDIENCES = [
  { value: "student", label: "One student" },
  { value: "parent", label: "A student's parent" },
  { value: "class", label: "Students in a class" },
  { value: "class_parents", label: "Parents of a class" },
  { value: "staff", label: "One staff member or teacher" },
  { value: "all_staff", label: "All staff" },
  { value: "all_students", label: "All students (to parents)" },
  { value: "custom", label: "A custom email address" },
];

type SendRow = { id: number; recipient_name: string; recipient_email: string; subject: string; status: string; created_at: string; audience: string };

export function SendEmailPage() {
  return (
    <ExtrasPage title="Send email" description="Send a saved template, or a one-off message, to students, parents or staff. Templates stay on the Email templates page." icon={<IconBell width={18} height={18} />}>
      <SendEmailBody />
    </ExtrasPage>
  );
}

function SendEmailBody() {
  const toast = useToast();
  const templates = useOptions(useCallback(() => listRows("/email-templates"), []));
  const people = useOptions(useCallback(() => staffDirectory(), []));
  const sections = useOptions(useCallback(() => listAll((page) => academicsService("sections").listSections({ page, pageSize: 50 })), []));
  const [audience, setAudience] = useState("student");
  const [student, setStudent] = useState<StudentRow | null>(null);
  const [staffId, setStaffId] = useState("");
  const [sectionId, setSectionId] = useState("");
  const [classId, setClassId] = useState("");
  const [recipientCount, setRecipientCount] = useState(0);
  const [previewing, setPreviewing] = useState(false);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [page, setPage] = useState(1);
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const errors = useFormErrors();
  const history = usePagedList(useCallback(() => listRows("/emails").then((rows) => ({ items: rows.map((row): SendRow => ({ id: num(row.id), recipient_name: str(row.recipient_name), recipient_email: str(row.recipient_email), subject: str(row.subject), status: str(row.status), created_at: str(row.created_at), audience: str(row.audience) })), total: rows.length, page: 1, page_size: rows.length || 20 })).catch((caught) => {
    if (caught instanceof AcademicApiError && caught.status === 404) throw new AcademicApiError(404, "Delivery history appears after the school server is updated.");
    throw caught;
  }), []));
  const selected = templates.options.find((row) => String(row.id) === templateId);
  const columns: Column<SendRow>[] = [
    { key: "to", label: "To", render: (row) => <div><strong>{row.recipient_name || row.recipient_email}</strong><div className="muted">{row.recipient_email}</div></div> },
    { key: "subject", label: "Subject", render: (row) => row.subject },
    { key: "audience", label: "Sent to", render: (row) => AUDIENCES.find((item) => item.value === row.audience)?.label ?? row.audience },
    { key: "status", label: "Status", render: (row) => <Chip tone={row.status === "sent" ? "green" : "red"}>{row.status}</Chip> },
    { key: "when", label: "When", render: (row) => row.created_at.slice(0, 16).replace("T", " ") },
  ];
  const shown = (history.data?.items ?? []).slice((page - 1) * 20, page * 20);

  const payload = useMemo(() => {
    const next: Raw = { audience, subject: subject.trim() || undefined, body_text: body || undefined, template_id: templateId ? Number(templateId) : undefined };
    if (audience === "student" || audience === "parent") next.student_id = student?.id;
    if (audience === "class" || audience === "class_parents") {
      next.class_id = classId ? Number(classId) : undefined;
      if (sectionId) next.class_section_id = Number(sectionId);
    }
    if (selected?.body_html && body !== str(selected.body_text)) next.body_html = null;
    if (audience === "staff") next.staff_id = staffId ? Number(staffId) : undefined;
    if (audience === "custom") {
      next.email = email.trim();
      next.name = name.trim() || "Recipient";
    }
    return next;
  }, [audience, body, classId, email, name, sectionId, selected, staffId, student, subject, templateId]);

  const classes = useMemo(() => {
    const result = new Map<string, string>();
    sections.options.forEach((row) => result.set(String(row.class_id), row.class_name));
    return [...result].map(([value, label]) => ({ value, label }));
  }, [sections.options]);

  function problems(): Record<string, string> {
    const invalid: Record<string, string> = {};
    if (!subject.trim() && !selected) invalid.subject = "Enter a subject or choose a template.";
    if (!body.trim() && !selected) invalid.body_text = "Enter the email text or choose a template.";
    if ((audience === "student" || audience === "parent") && !student) invalid.student_id = "Choose a student.";
    if ((audience === "class" || audience === "class_parents") && !classId) invalid.class_id = "Choose a class.";
    if (audience === "staff" && !staffId) invalid.staff_id = "Choose a staff member.";
    if (audience === "custom" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) invalid.email = "Enter a valid email address.";
    return invalid;
  }

  return (
    <>
      <form
        className="resource-card resource-fields"
        noValidate
        onSubmit={async (event) => {
          event.preventDefault();
          if (previewing) return;
          const invalid = problems();
          if (Object.keys(invalid).length) {
            errors.setFieldErrors(invalid);
            return;
          }
          errors.clear();
          setPreviewing(true);
          try {
            const preview = await create("/emails/preview", payload);
            setRecipientCount(num(preview.count));
            setConfirming(true);
          } catch (caught) {
            errors.fromError(caught, "Unable to check the recipients.");
          } finally {
            setPreviewing(false);
          }
        }}
      >
        <SelectField id="em-audience" label="Send to" required value={audience} onChange={setAudience} options={AUDIENCES} />
        {audience === "student" || audience === "parent" ? <StudentSearch id="em-student" label="Student" required value={student} onChange={setStudent} error={errors.fieldErrors.student_id} /> : null}
        {audience === "class" || audience === "class_parents" ? (
          <>
            <SelectField id="em-class" label="Class" required placeholder="Choose a class" loading={sections.loading} value={classId} onChange={(value) => { setClassId(value); setSectionId(""); }} options={classes} error={errors.fieldErrors.class_id} />
            <SelectField id="em-section" label="Section (optional)" placeholder="All sections" disabled={!classId} loading={sections.loading} value={sectionId} onChange={setSectionId} options={sections.options.filter((row) => String(row.class_id) === classId).map((row) => ({ value: String(row.id), label: row.section_name }))} error={errors.fieldErrors.class_section_id} />
          </>
        ) : null}
        {audience === "staff" ? (
          <SelectField id="em-staff" label="Staff member" required loading={people.loading} value={staffId} onChange={setStaffId} options={people.options.map((row) => ({ value: String(row.staff_id), label: `${row.name}${row.designation ? ` · ${row.designation}` : ""}` }))} error={errors.fieldErrors.staff_id} />
        ) : null}
        {audience === "custom" ? (
          <>
            <TextField id="em-email" label="Email address" type="email" required value={email} onChange={setEmail} error={errors.fieldErrors.email} />
            <TextField id="em-name" label="Name" value={name} onChange={setName} />
          </>
        ) : null}
        <SelectField
          id="em-template"
          label="Template"
          placeholder="Write the message below"
          loading={templates.loading}
          value={templateId}
          onChange={(value) => {
            setTemplateId(value);
            const row = templates.options.find((item) => String(item.id) === value);
            if (row) {
              setSubject(str(row.subject));
              setBody(str(row.body_text));
            } else {
              setSubject("");
              setBody("");
            }
          }}
          options={templates.options.map((row) => ({ value: String(row.id), label: `${str(row.key)} · ${str(row.subject)}${row.locale ? ` · ${str(row.locale)}` : ""}` }))}
        />
        <TextField id="em-subject" label="Subject" required value={subject} onChange={setSubject} error={errors.fieldErrors.subject} hint="Placeholders: {name}, {student_name}, {parent_name}, {admission_no}, {staff_name}, {school_name}." />
        <TextAreaField id="em-body" label="Email text" required span rows={8} value={body} onChange={setBody} error={errors.fieldErrors.body_text} />
        {errors.formError ? <p className="field-error">{errors.formError}</p> : null}
        <button className="btn-pill btn-pill-green ops-inline-btn" type="submit" disabled={previewing}>{previewing ? "Checking recipients…" : "Send email"}</button>
      </form>
      {history.error instanceof AcademicApiError && history.error.status === 404 ? <div className="alert alert-info">Delivery history appears after the school server is updated. Each recipient still gets a separate message once sending is available.</div> : null}
      {!history.loading && history.data && history.data.total === 0 && !history.error ? <div className="alert alert-info">Delivery history appears here after the first send. Each recipient gets a separate message.</div> : null}

      <div className="teach-stats">
        <Stat label="Sent" value={(history.data?.items ?? []).filter((row) => row.status === "sent").length} tone="green" />
        <Stat label="Failed" value={(history.data?.items ?? []).filter((row) => row.status === "failed").length} tone="red" />
      </div>
      <ErrorAlert error={templates.error ?? (history.error instanceof AcademicApiError && history.error.status === 404 ? null : history.error)} onRetry={() => void history.reload()} />
      <div className="resource-card">
        <DataTable columns={columns} rows={shown} loading={history.loading} emptyText="No emails have been sent from this page yet." />
        <Pagination page={page} pageSize={20} total={history.data?.items.length ?? 0} onPage={setPage} />
      </div>
      {confirming ? (
        <ConfirmDialog
          title="Send this email?"
          body={`This email will be sent to ${recipientCount} recipient${recipientCount === 1 ? "" : "s"}. Each recipient gets their own message, so addresses stay private.`}
          confirmLabel="Send"
          pending={sending}
          onCancel={() => setConfirming(false)}
          onConfirm={async () => {
            if (sending) return;
            setSending(true);
            try {
              const result = await create("/emails/send", payload);
              toast(num(result.failed) ? "error" : "success", `${num(result.sent)} sent${num(result.failed) ? `, ${num(result.failed)} failed` : ""}.`);
              void history.reload();
            } catch (caught) {
              const missing = caught instanceof AcademicApiError && caught.status === 404;
              toast("error", missing ? "This school server does not have email sending yet. Save the template, then try again after the server is updated." : errorMessage(caught, "Unable to send the email."));
            } finally {
              setSending(false);
              setConfirming(false);
            }
          }}
        />
      ) : null}
    </>
  );
}

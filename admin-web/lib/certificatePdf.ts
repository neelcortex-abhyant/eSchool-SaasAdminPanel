import { fillTemplate } from "@/components/extras/Tools";
import { ownSchool } from "@/lib/domains/school";
import { getOne, listRows, staffDirectory, type Raw } from "@/lib/extras/api";
import { certificateVerifyHref } from "@/lib/certificateVerify";
import { loadPdfSignature, simplePdf } from "@/lib/simplePdf";
import { parseCertificateSignature } from "@/lib/extras/idCards";
import { get, optNum, optStr, str } from "@/lib/teaching/client";

function extraValues(raw: unknown): Record<string, string> {
  if (!raw) return {};
  let data: unknown = raw;
  if (typeof raw === "string") {
    try {
      data = JSON.parse(raw);
    } catch {
      return {};
    }
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) return {};
  const values: Record<string, string> = {};
  for (const [key, value] of Object.entries(data as Record<string, unknown>)) {
    if (value === null || value === undefined) continue;
    values[key] = String(value);
  }
  return values;
}

function personName(row: Raw): string {
  return str(row.name) || `${str(row.first_name)} ${str(row.last_name)}`.trim();
}

/** Fill leftover placeholders from the issued snapshot so {name} never stays raw. */
export function certificatePlaceholderValues(values: Record<string, string>): Record<string, string> {
  const next = { ...values };
  next.name = next.name || next.student_name || next.staff_name || "";
  next.student_name = next.student_name || next.name;
  next.staff_name = next.staff_name || next.name;
  return next;
}

async function loadTemplate(templateId: number): Promise<Raw | undefined> {
  if (!templateId) return undefined;
  const one = await getOne(`/certificate-templates/${templateId}`).catch(() => null);
  if (one && (one.body_text || one.name)) return one;
  const templates = await listRows("/certificate-templates").catch(() => [] as Raw[]);
  return templates.find((item) => Number(item.id) === templateId);
}

/** When the certificate PDF route fails, build a downloadable PDF from the issued record. */
export async function certificatePdfFallback(path: string): Promise<string | null> {
  const match = path.match(/\/school-admin\/certificates\/(\d+)\/pdf$/);
  if (!match) return null;
  const row = await getOne(`/certificates/${match[1]}`);
  const studentId = optNum(row.student_id);
  const staffId = optNum(row.staff_id);
  const [template, school, student, staff] = await Promise.all([
    loadTemplate(Number(row.template_id) || 0),
    ownSchool().catch(() => null),
    studentId ? get<Raw>(`/school-admin/students/${studentId}`, {}, "Unable to load this student.").catch(() => null) : Promise.resolve(null),
    staffId ? staffDirectory().catch(() => []) : Promise.resolve([]),
  ]);
  const values = certificatePlaceholderValues(extraValues(row.data_json));
  const issued = str(row.issued_at).slice(0, 10);
  values.certificate_no = values.certificate_no || str(row.certificate_no);
  values.date = values.date || issued;
  values.issued_at = values.issued_at || issued;
  values.school_name = values.school_name || school?.name || "School";

  let subject = "";
  if (studentId) {
    if (student) {
      const name = personName(student);
      values.name = values.name || name;
      values.student_name = values.student_name || name;
      values.admission_no = values.admission_no || str(student.admission_no);
      values.class = values.class || str(student.class_name);
      values.section = values.section || str(student.section_name);
      values.roll_number = values.roll_number || (student.roll_number === null || student.roll_number === undefined ? "" : String(student.roll_number));
      values.guardian = values.guardian || str(student.guardian_name);
      values.session = values.session || str(student.session_name);
    }
    const filled = certificatePlaceholderValues(values);
    Object.assign(values, filled);
    subject = `Student: ${values.name || values.student_name || studentId}`;
  } else if (staffId) {
    const person = staff.find((item) => item.staff_id === staffId);
    if (person) {
      values.name = values.name || person.name;
      values.staff_name = values.staff_name || person.name;
      values.designation = values.designation || person.designation;
      values.employee_id = values.employee_id || person.employee_code || "";
      values.department = values.department || person.department || "";
    }
    subject = `Staff: ${values.name || values.staff_name || staffId}`;
  }

  const body = fillTemplate(str(template?.body_text), values);
  const lines = [
    values.school_name,
    str(template?.name, "Certificate"),
    `Certificate No: ${values.certificate_no || match[1]}`,
  ];
  if (subject) lines.push(subject);
  if (values.date) lines.push(`Date: ${values.date}`);
  if (str(row.status) && str(row.status) !== "issued") lines.push(`Status: ${str(row.status)}`);
  if (values.guardian) lines.push(`Guardian: ${values.guardian}`);
  if (values.session) lines.push(`Session: ${values.session}`);
  if (body) lines.push("", ...body.split(/\n/));
  const verify = certificateVerifyHref(optStr(row.verify_url) || optStr(row.qr_verify_url) || optStr(row.verification_token));
  if (verify) lines.push("", `Verify: ${verify}`);
  const settings = await getOne("/id-card-settings").catch(() => null);
  const signature = settings ? await loadPdfSignature(parseCertificateSignature(settings)) : null;
  if (!signature) lines.push("", "Authorised signature", "Principal");
  const bytes = simplePdf(lines, signature);
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  return URL.createObjectURL(new Blob([copy], { type: "application/pdf" }));
}

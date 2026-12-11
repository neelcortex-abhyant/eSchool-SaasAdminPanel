"use client";

import { useParams, useSearchParams } from "next/navigation";
import { outcomeText, subjectResultText } from "@/lib/ops/grading-math";
import { Suspense, useCallback, useRef, useState } from "react";
import { TableToolbar } from "@/components/ui/TableTools";
import type { ReportExam } from "@/lib/ops/types";
import { ErrorAlert } from "@/components/ui/ErrorAlert";
import { useOptions } from "@/components/ui/hooks";
import { OPS_LIVE_NOTE } from "@/components/ops/notes";
import { TeachingPage } from "@/components/teaching/Frame";
import { Chip } from "@/components/ui/Badge";
import { dayLabel } from "@/components/teaching/offline";
import { useCurrentSessionId } from "@/components/teaching/Pickers";
import { gradingService } from "@/lib/ops/grading";
import { IconExam } from "@/lib/icons";
import { apiBlobUrl } from "@/lib/api";

export default function ReportCardPage() {
  const params = useParams<{ studentId: string }>();
  const id = Number(params.studentId);
  return (
    <TeachingPage
      module="grading"
      title="Report card"
      icon={<IconExam width={18} height={18} />}
      liveNote={OPS_LIVE_NOTE.grading}
      back={{ href: "/school/report-cards", label: "Report cards" }}
    >
      {Number.isInteger(id) && id > 0 ? (
        <Suspense fallback={<div className="skeleton" style={{ height: 300 }} />}>
          <CardBody studentId={id} />
        </Suspense>
      ) : (
        <div className="alert alert-danger">This report card link isn't valid.</div>
      )}
    </TeachingPage>
  );
}

function CardBody({ studentId }: { studentId: number }) {
  const search = useSearchParams();
  const current = useCurrentSessionId();
  const sessionId = Number(search.get("session")) || Number(current) || 0;
  const scales = useOptions(useCallback(() => gradingService().scales(), []));
  const [scaleId, setScaleId] = useState<number | "">("");
  const loader = useCallback(() => gradingService().reportCard(studentId, sessionId, scaleId || undefined).then((card) => [card]), [studentId, sessionId, scaleId]);
  const state = useOptions(sessionId ? loader : null);
  const card = state.options[0] ?? null;
  const scope = useRef<HTMLDivElement>(null);

  if (state.error) return <ErrorAlert error={state.error} onRetry={() => void state.reload()} />;
  if (!card) return <div className="resource-card"><div className="skeleton" style={{ height: 320 }} /></div>;

  return (
    <>
      <div className="school-filters ops-no-print">
        <select aria-label="Grading scale" value={scaleId} onChange={(event) => setScaleId(event.target.value ? Number(event.target.value) : "")}>
          <option value="">Default grading scale</option>
          {scales.options.filter((scale) => scale.status === 1).map((scale) => (
            <option key={scale.id} value={scale.id}>
              {scale.name}
            </option>
          ))}
        </select>
        <button className="btn-pill btn-pill-green" type="button" onClick={() => window.print()}>
          Print full report card
        </button>
      </div>
      <div ref={scope} className="ops-no-print">
        {card.exams.length ? (
          <>
            <TableToolbar
              scope={scope}
              title={`Report card: ${card.student_name} (GR ${card.admission_no})`}
              subtitle={`${card.class_name} ${card.section_name} · ${card.session_name || "Session"} · Overall ${card.overall.total_obtained} / ${card.overall.total_max} (${card.overall.percentage}%)${card.overall.grade ? ` · Grade ${card.overall.grade}` : ""} · ${card.overall.passed === false && !card.exams.some((exam) => exam.outcome === "fail") ? "Absent" : resultText(card.overall.passed)}`}
            />
            <table hidden data-export-source aria-hidden>
              <thead>
                <tr><th>Exam</th><th>Date</th><th>Subject</th><th>Marks</th><th>Out of</th><th>Pass mark</th><th>%</th><th>Grade</th><th>Result</th></tr>
              </thead>
              <tbody>
                {card.exams.flatMap((exam) => [
                  ...exam.subjects.map((subject) => (
                    <tr key={`${exam.exam_id}-${subject.subject_name}`}>
                      <td>{exam.exam_name}</td>
                      <td>{exam.exam_date ?? ""}</td>
                      <td>{subject.subject_name}</td>
                      <td>{marksText(subject)}</td>
                      <td>{subject.max_marks}</td>
                      <td>{subject.passing_marks ?? ""}</td>
                      <td>{subjectPercent(subject)}</td>
                      <td>{subject.grade ?? ""}</td>
                      <td>{subjectResultText(subject)}</td>
                    </tr>
                  )),
                  <tr key={`${exam.exam_id}-total`}>
                    <td>{exam.exam_name}</td>
                    <td>{exam.exam_date ?? ""}</td>
                    <td>Total</td>
                    <td>{exam.total_obtained}</td>
                    <td>{exam.total_max}</td>
                    <td></td>
                    <td>{exam.percentage}%</td>
                    <td>{exam.grade ?? ""}</td>
                    <td>{outcomeText(exam.outcome ?? (exam.passed === null ? "none" : exam.passed ? "pass" : "fail"))}{exam.fail_reasons?.length ? ` (${exam.fail_reasons.join("; ")})` : ""}</td>
                  </tr>,
                ])}
              </tbody>
            </table>
          </>
        ) : null}
      </div>
      <article className="resource-card ops-report" aria-labelledby="rc-title">
        <header className="ops-report-head">
          <div>
            <h2 id="rc-title">{card.student_name}</h2>
            <p className="muted">
              {card.class_name} {card.section_name} · {card.session_name || "Session"}
            </p>
          </div>
          <div className="ops-report-overall">
            {card.overall.grade ? <span className="ops-report-grade">{card.overall.grade}</span> : null}
            <span>{card.exams.length ? `${card.overall.percentage}%` : "No results"}</span>
          </div>
        </header>
        <dl className="teach-facts">
          <div><dt>Admission no.</dt><dd>{card.admission_no}</dd></div>
          <div><dt>Roll number</dt><dd>{card.roll_number ?? "—"}</dd></div>
          <div><dt>Parent / guardian</dt><dd>{card.guardian_name ?? "—"}</dd></div>
          <div><dt>Overall marks</dt><dd>{card.exams.length ? `${card.overall.total_obtained} / ${card.overall.total_max} (${card.overall.percentage}%)` : "—"}</dd></div>
          <div><dt>Result</dt><dd>{card.overall.passed === null ? "—" : card.overall.passed ? <Chip tone="green">Pass</Chip> : card.exams.some((exam) => exam.outcome === "fail") ? <Chip tone="red">Fail</Chip> : <Chip tone="amber">Absent</Chip>}</dd></div>
          <div><dt>Pass rule</dt><dd>{card.pass_rule ?? "—"}</dd></div>
          <div><dt>Exam cycle</dt><dd>{cycleText(card.exams.length, card.pending_exams?.length ?? 0)}</dd></div>
          <div><dt>Promotion</dt><dd>{card.promotion ?? "No exams in this session yet"}</dd></div>
          <div><dt>Grading</dt><dd>{card.scale_name ?? "No grading scale"}</dd></div>
        </dl>
        {card.exams.length === 0 ? (
          <div className="empty-state">No processed exam results for this student in this session yet.</div>
        ) : (
          card.exams.map((exam) => (
            <section key={exam.exam_id} className="ops-report-exam" aria-label={exam.exam_name}>
              <h3>
                {exam.exam_name} <span className="muted">{exam.exam_date ? dayLabel(exam.exam_date) : ""}</span> {exam.published ? null : <Chip tone="amber">Not published</Chip>}
                {exam.report_id ? <PdfButton reportId={exam.report_id} name={`${card.student_name}-${exam.exam_name}`} /> : null}
              </h3>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Subject</th>
                      <th scope="col">Marks</th>
                      <th scope="col">Pass mark</th>
                      <th scope="col">%</th>
                      <th scope="col">Grade</th>
                      <th scope="col">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {exam.subjects.map((subject) => (
                      <tr key={subject.subject_name}>
                        <td>{subject.subject_name}</td>
                        <td>{marksText(subject)}</td>
                        <td>{subject.passing_marks ?? "—"}</td>
                        <td>{subjectPercent(subject) || "—"}</td>
                        <td>{subject.grade ?? "—"}</td>
                        <td>{subject.status === "absent" ? <span className="ops-absent">Absent (AB)</span> : subject.passed === null ? "—" : subject.passed ? "Pass" : <span className="ops-fail">Fail</span>}</td>
                      </tr>
                    ))}
                    <tr className="ops-report-total">
                      <th scope="row">Total</th>
                      <td>
                        {exam.total_obtained} / {exam.total_max}
                      </td>
                      <td></td>
                      <td>{exam.total_max ? `${exam.percentage}%` : "—"}</td>
                      <td>{exam.grade ?? "—"}</td>
                      <td>{examVerdict(exam)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          ))
        )}
        {card.pending_exams?.length ? (
          <section className="ops-report-exam" aria-label="Exams without results">
            <h3>Exams without results yet</h3>
            <ul className="teach-list">
              {card.pending_exams.map((exam) => (
                <li key={exam.exam_id}>
                  {exam.exam_name}
                  {exam.exam_date ? ` · ${dayLabel(exam.exam_date)}` : ""} · marks not entered or results not processed
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        <p className="muted ops-report-foot">Generated {new Date().toLocaleDateString()} · Marks come from processed offline exam results.</p>
      </article>
    </>
  );
}

type SubjectLine = ReportExam["subjects"][number];

function marksText(subject: SubjectLine): string {
  if (subject.status === "present") return `${subject.marks_obtained ?? 0} / ${subject.max_marks}`;
  if (subject.status === "absent") return `Absent (0 / ${subject.max_marks})`;
  return "Withheld";
}

function subjectPercent(subject: SubjectLine): string {
  if (subject.status === "withheld" || !subject.max_marks) return "";
  return `${Math.round(((subject.marks_obtained ?? 0) / subject.max_marks) * 1000) / 10}%`;
}

function resultText(passed: boolean | null): string {
  return passed === null ? "No result" : passed ? "Pass" : "Fail";
}

/** Fail says which subjects were below their pass mark, so the reason is visible. */
function examVerdict(exam: ReportExam) {
  if (exam.passed === null) return "No result (all withheld)";
  if (exam.passed) return "Pass";
  if (exam.outcome === "absent") return <span className="ops-absent">Absent{exam.fail_reasons?.length ? ` (${exam.fail_reasons.join("; ")})` : ""}</span>;
  return <span className="ops-fail">Fail{exam.fail_reasons?.length ? ` (${exam.fail_reasons.join("; ")})` : ""}</span>;
}

function cycleText(done: number, pending: number): string {
  if (!done && !pending) return "No exams in this session yet";
  return pending ? `${done} of ${done + pending} exams have results` : `All ${done} exams have results`;
}

/** The server's PDF of one exam's report card (fetched with the signed-in user's token). */
function PdfButton({ reportId, name }: { reportId: number; name: string }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  return (
    <button
      className="link-btn ops-no-print"
      type="button"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        setFailed(false);
        try {
          const url = await apiBlobUrl(`/school-admin/report-cards/${reportId}/pdf`);
          const link = document.createElement("a");
          link.href = url;
          link.download = `${name.replace(/[^A-Za-z0-9-]+/g, "-")}.pdf`;
          document.body.appendChild(link);
          link.click();
          link.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch {
          setFailed(true);
        } finally {
          setBusy(false);
        }
      }}
    >
      {busy ? "Downloading…" : failed ? "PDF unavailable, try again" : "Download PDF"}
    </button>
  );
}

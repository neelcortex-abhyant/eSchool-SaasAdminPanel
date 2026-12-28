"use client";

import { useCallback, useMemo, useState } from "react";
import { BulkQuestionBuilder } from "@/components/teaching/BulkQuestionBuilder";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useDebounced, useOptions } from "@/components/ui/hooks";
import { SelectField } from "@/components/ui/Fields";
import { useToast } from "@/components/ui/Toasts";
import { TeachingPage } from "@/components/teaching/Frame";
import { EXAM_TABS, QuestionCard, QuestionForm } from "@/components/teaching/exams";
import { useSubjects } from "@/components/teaching/Pickers";
import { bankQuestions, removeBankQuestion, saveBankQuestion } from "@/lib/teaching/exams";
import type { BankQuestion } from "@/lib/teaching/types";
import { IconExam } from "@/lib/icons";
import { errorMessage } from "@/lib/academics";

const BANK_NOTE = "Use “Add from question bank” on an exam to copy questions into it; copied questions are saved with the exam.";

export default function QuestionBankPage() {
  const [editing, setEditing] = useState<BankQuestion | "new" | null>(null);
  const [bulk, setBulk] = useState(false);
  return (
    <TeachingPage
      module="exams"
      title="Question bank"
      description="Keep reusable questions by subject and topic, add one or many at a time, then copy them into any exam."
      icon={<IconExam width={18} height={18} />}
      tabs={EXAM_TABS}
      liveNote={BANK_NOTE}
      actions={
        <>
          <button className="btn-pill btn-pill-green-soft" type="button" onClick={() => setBulk(true)}>
            Add many questions
          </button>
          <button className="btn-pill btn-pill-green" type="button" onClick={() => setEditing("new")}>
            Add question
          </button>
        </>
      }
    >
      <BankBody editing={editing} setEditing={setEditing} bulk={bulk} setBulk={setBulk} />
    </TeachingPage>
  );
}

function BankBody({ editing, setEditing, bulk, setBulk }: { editing: BankQuestion | "new" | null; setEditing: (value: BankQuestion | "new" | null) => void; bulk: boolean; setBulk: (value: boolean) => void }) {
  const toast = useToast();
  const [searchInput, setSearchInput] = useState("");
  const search = useDebounced(searchInput.trim());
  const [subject, setSubject] = useState("");
  const [formSubject, setFormSubject] = useState("");
  const [formDifficulty, setFormDifficulty] = useState("");
  const [formClass, setFormClass] = useState("");
  const [deleting, setDeleting] = useState<BankQuestion | null>(null);
  /** A saved question opened as a new one (Duplicate). */
  const [copying, setCopying] = useState<BankQuestion | null>(null);
  const subjects = useSubjects("");
  const subjectNames = [...new Set(subjects.options.map((row) => row.name))].sort();
  const list = useOptions(useCallback(() => bankQuestions(search, subject), [search, subject]));
  const [topic, setTopic] = useState("");
  const [marks, setMarks] = useState("");
  const markOptions = useMemo(() => [...new Set(list.options.map((row) => row.marks))].sort((a, b) => a - b), [list.options]);
  const topics = useMemo(() => [...new Set(list.options.map((row) => row.topic?.trim()).filter((value): value is string => Boolean(value)))].sort(), [list.options]);
  const shown = useMemo(
    () => list.options.filter((row) => (!topic || row.topic?.trim() === topic) && (!marks || row.marks === Number(marks))),
    [list.options, topic, marks],
  );

  function openForm(value: BankQuestion | "new") {
    setFormSubject(value === "new" ? subject : value.subject_name ?? "");
    setFormDifficulty(value === "new" ? "" : value.difficulty ?? "");
    setFormClass(value === "new" || !value.class_section_id ? "" : String(value.class_section_id));
    setEditing(value);
  }

  return (
    <>
      <div className="school-filters">
        <input type="search" aria-label="Search questions" placeholder="Search question or topic" value={searchInput} onChange={(event) => setSearchInput(event.target.value)} />
        <select aria-label="Filter by subject" value={subject} onChange={(event) => setSubject(event.target.value)}>
          <option value="">All subjects</option>
          {subjectNames.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <select aria-label="Filter by topic" value={topic} onChange={(event) => setTopic(event.target.value)}>
          <option value="">All topics</option>
          {topics.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <select aria-label="Filter by marks" value={marks} onChange={(event) => setMarks(event.target.value)}>
          <option value="">Any marks</option>
          {markOptions.map((value) => (
            <option key={value} value={value}>
              {value} mark{value === 1 ? "" : "s"}
            </option>
          ))}
        </select>
        <span className="muted">{shown.length} question{shown.length === 1 ? "" : "s"}</span>
      </div>
      {bulk ? <BulkQuestionBuilder subjects={subjectNames} defaultSubject={subject} onClose={() => setBulk(false)} onSaved={() => void list.reload()} /> : null}
      <section className="resource-card">
        {shown.length === 0 ? (
          <div className="empty-state">{search || subject || topic || marks ? "No questions match these filters." : "The question bank is empty. Use Add question to start it."}</div>
        ) : (
          <ol className="teach-questions">
            {shown.map((question, index) => (
              <QuestionCard
                key={question.id}
                index={index}
                question={question}
                actions={
                  <>
                    {question.subject_name ? <span className="muted">{question.subject_name}</span> : null}
                    <button className="link-btn" type="button" onClick={() => openForm(question)}>
                      Edit
                    </button>
                    <button className="link-btn" type="button" onClick={() => {
                        setFormSubject(question.subject_name ?? "");
                        setCopying(question);
                      }}>
                      Duplicate
                    </button>
                    <button className="link-btn danger" type="button" onClick={() => setDeleting(question)}>
                      Delete
                    </button>
                  </>
                }
              />
            ))}
          </ol>
        )}
      </section>
      {editing ? (
        <QuestionForm
          title={editing === "new" ? "Add question to the bank" : "Edit bank question"}
          question={editing === "new" ? null : editing}
          nextOrder={0}
          extra={
            <>
              <SelectField
                id="bank-subject"
                label="Subject"
                placeholder="No subject"
                value={formSubject}
                onChange={setFormSubject}
                options={subjectNames.map((name) => ({ value: name, label: name }))}
              />
              <SelectField
                id="bank-difficulty"
                label="Difficulty"
                placeholder="Not set"
                value={formDifficulty}
                onChange={setFormDifficulty}
                options={[{ value: "easy", label: "Easy" }, { value: "medium", label: "Medium" }, { value: "hard", label: "Hard" }]}
              />
              <label className="form-field" htmlFor="bank-class">
                <span className="field-label">Class section id</span>
                <input id="bank-class" inputMode="numeric" value={formClass} onChange={(event) => setFormClass(event.target.value)} placeholder="Optional" />
              </label>
            </>
          }
          onClose={() => setEditing(null)}
          onSubmit={async (input) => {
            await saveBankQuestion({ ...input, subject_name: formSubject || null, difficulty: formDifficulty || null, class_section_id: formClass ? Number(formClass) : null }, editing === "new" ? undefined : editing.id);
            setEditing(null);
            toast("success", editing === "new" ? "Question added to the bank." : "Question updated.");
            void list.reload();
          }}
        />
      ) : null}
      {copying ? (
        <QuestionForm
          title="Duplicate question"
          question={{ question_text: copying.question_text, topic: copying.topic, marks: copying.marks, sort_order: 0, question_type: copying.question_type, choices: copying.choices }}
          nextOrder={0}
          extra={
            <SelectField
              id="bank-copy-subject"
              label="Subject"
              placeholder="No subject"
              value={formSubject}
              onChange={setFormSubject}
              options={subjectNames.map((name) => ({ value: name, label: name }))}
            />
          }
          onClose={() => setCopying(null)}
          onSubmit={async (input) => {
            await saveBankQuestion({ ...input, subject_name: formSubject || null });
            setCopying(null);
            toast("success", "Copy added to the bank.");
            void list.reload();
          }}
        />
      ) : null}
      {deleting ? (
        <ConfirmDialog
          title="Delete this question from the bank?"
          body={`${deleting.question_text} — exams that already use a copy keep it.`}
          confirmLabel="Delete question"
          tone="danger"
          pending={false}
          onCancel={() => setDeleting(null)}
          onConfirm={async () => {
            try {
              await removeBankQuestion(deleting.id);
              toast("success", "Question removed from the bank.");
              void list.reload();
            } catch (caught) {
              toast("error", errorMessage(caught, "Unable to delete the question."));
            } finally {
              setDeleting(null);
            }
          }}
        />
      ) : null}
    </>
  );
}

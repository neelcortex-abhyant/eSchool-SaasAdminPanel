"use client";

import { useEffect, useState } from "react";
import { downloadText } from "@/lib/operations/export";
import { parseCsv } from "@/lib/extras/csv";
import { Chip } from "@/components/ui/Badge";
import { useToast } from "@/components/ui/Toasts";
import { saveBankQuestion } from "@/lib/teaching/exams";
import {
  ASSERTION_REASON_OPTIONS,
  BULK_TYPES,
  cardProblems,
  cardToInput,
  cardsFromCsv,
  clearDraft,
  duplicateCard,
  loadDraft,
  questionCsvTemplate,
  saveDraft,
  type CsvQuestionRow,
  moveCard,
  newCard,
  saveAllCards,
  type BulkCard,
  type BulkType,
} from "@/lib/teaching/bulkQuestions";

/** Many question cards at once, each with its own type, subject, topic, marks and answer (IE-028). */
export function BulkQuestionBuilder({ subjects, defaultSubject, onClose, onSaved }: { subjects: string[]; defaultSubject: string; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  // A batch left unsaved last time comes back (autosaved draft in this browser).
  const [restored] = useState(() => loadDraft());
  const [cards, setCards] = useState<BulkCard[]>(() => restored ?? [newCard({ subject: defaultSubject })]);
  const [showRestored, setShowRestored] = useState(Boolean(restored));
  const [preview, setPreview] = useState(false);
  const [csv, setCsv] = useState<{ name: string; rows: CsvQuestionRow[]; problems: string[] } | null>(null);
  const [errors, setErrors] = useState<Record<string, Record<string, string>>>({});
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);

  const unsaved = cards.filter((card) => !card.savedId);

  useEffect(() => {
    saveDraft(cards);
  }, [cards]);

  async function readCsv(file: File | undefined) {
    if (!file) return;
    if (file.size > 2_000_000) {
      setCsv({ name: file.name, rows: [], problems: ["The file is larger than 2 MB. Split it into smaller files."] });
      return;
    }
    const result = cardsFromCsv(parseCsv(await file.text()), subjects);
    setCsv({ name: file.name, rows: result.cards.slice(0, 200), problems: result.cards.length > 200 ? [...result.problems, "Only the first 200 questions were read. Import the rest in another file."] : result.problems });
  }

  function addCsvCards() {
    if (!csv) return;
    const usable = csv.rows.filter((row) => !row.problems.some((problem) => problem.includes("isn't supported")));
    setCards((current) => {
      // Replace a single untouched starting card instead of leaving it empty at the top.
      const keep = current.length === 1 && !current[0].savedId && !current[0].text.trim() && !current[0].choices.some((choice) => choice.trim()) ? [] : current;
      return [...keep, ...usable.map((row) => row.card)];
    });
    toast("success", `${usable.length} question${usable.length === 1 ? "" : "s"} added to the builder. Check them, then Save all.`);
    setCsv(null);
  }

  function update(key: string, change: Partial<BulkCard>) {
    setCards((current) => current.map((card) => (card.key === key ? { ...card, ...change } : card)));
    setErrors((current) => (current[key] ? { ...current, [key]: {} } : current));
    setServerErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
  }

  function validateAll(): boolean {
    const next: Record<string, Record<string, string>> = {};
    let bad = 0;
    for (const card of unsaved) {
      const problems = cardProblems(card);
      if (Object.keys(problems).length) {
        next[card.key] = problems;
        bad += 1;
      }
    }
    setErrors(next);
    setSummary(bad ? `${bad} of ${unsaved.length} questions need fixing. Check the highlighted cards.` : `All ${unsaved.length} questions are ready to save.`);
    return bad === 0;
  }

  async function saveAll() {
    if (!validateAll()) return;
    setSaving(true);
    try {
      const outcome = await saveAllCards(cards, (input) => saveBankQuestion(input));
      setCards((current) => current.map((card) => (outcome.ids[card.key] ? { ...card, savedId: outcome.ids[card.key] } : card)));
      setServerErrors(outcome.errors);
      const text = `${outcome.saved} saved${outcome.failed ? `, ${outcome.failed} not saved` : ""}${outcome.skipped ? `, ${outcome.skipped} already saved` : ""}.`;
      setSummary(outcome.failed ? `${text} Fix the highlighted cards and press Save all again; saved ones won't be added twice.` : text);
      if (outcome.saved) onSaved();
      toast(outcome.failed ? "error" : "success", text);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="resource-card bulk-builder" aria-label="Add many questions">
      <div className="page-actions">
        <div>
          <h2>Add many questions</h2>
          <p className="muted">Each card is saved as its own question. Saved cards are locked so pressing Save all again won’t add them twice.</p>
        </div>
        <button className="tool-btn" type="button" onClick={onClose}>
          Close
        </button>
      </div>
      {showRestored ? (
        <div className="alert bulk-restored" role="status">
          Restored {cards.length} unsaved question{cards.length === 1 ? "" : "s"} from your last visit.{" "}
          <button className="link-btn" type="button" onClick={() => setShowRestored(false)}>
            Keep
          </button>{" "}
          <button
            className="link-btn danger"
            type="button"
            onClick={() => {
              clearDraft();
              setCards([newCard({ subject: defaultSubject })]);
              setShowRestored(false);
            }}
          >
            Discard draft
          </button>
        </div>
      ) : null}
      <div className="bulk-import">
        <span className="field-label">Import from a spreadsheet (CSV)</span>
        <div className="bulk-footer">
          <button className="btn-pill btn-pill-green-soft btn-sm" type="button" onClick={() => downloadText("question-bank-template.csv", questionCsvTemplate())}>
            Download template
          </button>
          <label className="btn-pill btn-pill-green-soft btn-sm bulk-file">
            Choose CSV file
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={(event) => {
                void readCsv(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
          </label>
          <span className="muted">MCQ, True/False and Assertion–Reason. Each row becomes a card you can check before saving.</span>
        </div>
        {csv ? (
          <div className="bulk-csv-preview">
            <p>
              <strong>{csv.name}</strong>: {csv.rows.length} row{csv.rows.length === 1 ? "" : "s"}, {csv.rows.filter((row) => !row.problems.length).length} ready, {csv.rows.filter((row) => row.problems.length).length} need fixing.
            </p>
            {csv.problems.map((problem) => (
              <p key={problem} className="field-error">
                {problem}
              </p>
            ))}
            {csv.rows.length ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Row</th>
                      <th scope="col">Type</th>
                      <th scope="col">Question</th>
                      <th scope="col">Marks</th>
                      <th scope="col">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {csv.rows.map((row) => (
                      <tr key={row.line}>
                        <td>{row.line}</td>
                        <td>{row.problems.some((problem) => problem.includes("isn't supported")) ? "Not supported" : BULK_TYPES.find((type) => type.value === row.card.type)?.label ?? "—"}</td>
                        <td>{row.card.type === "assertion_reason" ? `A: ${row.card.assertion}` : row.card.text || "—"}</td>
                        <td>{row.card.marks || "—"}</td>
                        <td>{row.problems.length ? <span className="field-error">{row.problems.join(" ")}</span> : <Chip tone="green">Ready</Chip>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
            <div className="bulk-footer">
              <button className="btn-pill btn-pill-green" type="button" disabled={!csv.rows.some((row) => !row.problems.some((problem) => problem.includes("isn't supported")))} onClick={addCsvCards}>
                Add to builder
              </button>
              <button className="link-btn" type="button" onClick={() => setCsv(null)}>
                Cancel
              </button>
              <span className="muted">Rows with problems are added too, so you can fix them on their cards. Unsupported types are left out.</span>
            </div>
          </div>
        ) : null}
      </div>
      {preview ? (
        <ol className="teach-questions bulk-preview" aria-label="Preview">
          {unsaved.map((card, index) => {
            const input = cardToInput(card);
            return (
              <li key={card.key} className="teach-question">
                <div className="teach-question-head">
                  <strong style={{ whiteSpace: "pre-line" }}>
                    Q{index + 1}. {input.question_text || "(no question yet)"}
                  </strong>
                  <span className="muted">
                    {input.marks || 0} mark{input.marks === 1 ? "" : "s"}
                    {input.topic ? ` · ${input.topic}` : ""}
                    {input.subject_name ? ` · ${input.subject_name}` : ""}
                  </span>
                </div>
                <ol type="A">
                  {input.choices.map((choice) => (
                    <li key={choice.choice_text}>
                      {choice.choice_text} {choice.is_correct ? "✓" : ""}
                    </li>
                  ))}
                </ol>
              </li>
            );
          })}
        </ol>
      ) : null}
      <ol className="bulk-cards" hidden={preview}>
        {cards.map((card, index) => (
          <li key={card.key} className={`bulk-card${card.savedId ? " is-saved" : ""}${Object.keys(errors[card.key] ?? {}).length || serverErrors[card.key] ? " has-error" : ""}`}>
            <CardEditor
              card={card}
              index={index}
              total={cards.length}
              subjects={subjects}
              errors={errors[card.key] ?? {}}
              serverError={serverErrors[card.key]}
              onChange={(change) => update(card.key, change)}
              onDuplicate={() => setCards((current) => [...current.slice(0, index + 1), duplicateCard(card), ...current.slice(index + 1)])}
              onRemove={() => setCards((current) => current.filter((item) => item.key !== card.key))}
              onMove={(by) => setCards((current) => moveCard(current, index, by))}
            />
          </li>
        ))}
      </ol>
      <div className="bulk-footer">
        <button className="btn-pill btn-pill-green-soft" type="button" onClick={() => setCards((current) => [...current, newCard({ subject: current[current.length - 1]?.subject ?? defaultSubject, type: current[current.length - 1]?.type ?? "mcq", topic: current[current.length - 1]?.topic ?? "" })])}>
          + Add question
        </button>
        <button className="btn-pill" type="button" disabled={!unsaved.length} onClick={validateAll}>
          Check all
        </button>
        <button className="btn-pill" type="button" disabled={!unsaved.length} aria-pressed={preview} onClick={() => setPreview((value) => !value)}>
          {preview ? "Back to editing" : "Preview"}
        </button>
        <button className="btn-pill btn-pill-green" type="button" disabled={saving || !unsaved.length} onClick={() => void saveAll()}>
          {saving ? "Saving…" : `Save all (${unsaved.length})`}
        </button>
        {cards.some((card) => card.savedId) ? (
          <button className="link-btn" type="button" onClick={() => setCards((current) => current.filter((card) => !card.savedId))}>
            Clear saved cards
          </button>
        ) : null}
      </div>
      {summary ? <p className="bulk-summary" role="status">{summary}</p> : null}
      <p className="muted bulk-note">Unsaved cards are kept in this browser as a draft until they’re saved. Matching pairs use left =&gt; right. Case sub-questions use question ||| answer.</p>
    </section>
  );
}

function CardEditor({
  card,
  index,
  total,
  subjects,
  errors,
  serverError,
  onChange,
  onDuplicate,
  onRemove,
  onMove,
}: {
  card: BulkCard;
  index: number;
  total: number;
  subjects: string[];
  errors: Record<string, string>;
  serverError?: string;
  onChange: (change: Partial<BulkCard>) => void;
  onDuplicate: () => void;
  onRemove: () => void;
  onMove: (by: -1 | 1) => void;
}) {
  const locked = Boolean(card.savedId);
  const id = (field: string) => `${card.key}-${field}`;
  return (
    <>
      <div className="bulk-card-tools">
        <button className="bulk-icon-btn" type="button" title="Move up" aria-label={`Move question ${index + 1} up`} disabled={index === 0} onClick={() => onMove(-1)}>
          ↑
        </button>
        <button className="bulk-icon-btn" type="button" title="Move down" aria-label={`Move question ${index + 1} down`} disabled={index === total - 1} onClick={() => onMove(1)}>
          ↓
        </button>
        <button className="link-btn" type="button" onClick={onDuplicate}>
          Duplicate
        </button>
        <button className="link-btn danger" type="button" onClick={onRemove} disabled={total === 1}>
          Remove
        </button>
      </div>
    <fieldset disabled={locked}>
      <legend>
        Question {index + 1} {locked ? <Chip tone="green">Saved</Chip> : null}
      </legend>
      <div className="bulk-grid">
        <label htmlFor={id("type")}>
          <span className="field-label">Type</span>
          <select id={id("type")} value={card.type} onChange={(event) => onChange({ type: event.target.value as BulkType, correct: null })}>
            {BULK_TYPES.map((type) => (
              <option key={type.value} value={type.value}>
                {type.label}
              </option>
            ))}
          </select>
        </label>
        <label htmlFor={id("subject")}>
          <span className="field-label">Subject</span>
          <select id={id("subject")} value={card.subject} onChange={(event) => onChange({ subject: event.target.value })}>
            <option value="">No subject</option>
            {subjects.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label htmlFor={id("topic")}>
          <span className="field-label">Topic</span>
          <input id={id("topic")} maxLength={255} value={card.topic} onChange={(event) => onChange({ topic: event.target.value })} />
        </label>
        <label htmlFor={id("marks")}>
          <span className="field-label">Marks</span>
          <input id={id("marks")} type="number" min="0.5" step="0.5" value={card.marks} aria-invalid={Boolean(errors.marks)} onChange={(event) => onChange({ marks: event.target.value })} />
          {errors.marks ? <span className="field-error">{errors.marks}</span> : null}
        </label>
      </div>
      {card.type === "assertion_reason" ? (
        <>
          <label htmlFor={id("assertion")} className="bulk-wide">
            <span className="field-label">Assertion (A)</span>
            <textarea id={id("assertion")} rows={2} value={card.assertion} aria-invalid={Boolean(errors.assertion)} onChange={(event) => onChange({ assertion: event.target.value })} />
            {errors.assertion ? <span className="field-error">{errors.assertion}</span> : null}
          </label>
          <label htmlFor={id("reason")} className="bulk-wide">
            <span className="field-label">Reason (R)</span>
            <textarea id={id("reason")} rows={2} value={card.reason} aria-invalid={Boolean(errors.reason)} onChange={(event) => onChange({ reason: event.target.value })} />
            {errors.reason ? <span className="field-error">{errors.reason}</span> : null}
          </label>
          <AnswerRadios name={id("correct")} options={ASSERTION_REASON_OPTIONS.map((text, i) => `${"ABCD"[i]}. ${text}`)} correct={card.correct} onPick={(value) => onChange({ correct: value })} error={errors.correct} />
        </>
      ) : (
        <label htmlFor={id("text")} className="bulk-wide">
          <span className="field-label">{card.type === "true_false" ? "Statement" : "Question"}</span>
          <textarea id={id("text")} rows={2} value={card.text} aria-invalid={Boolean(errors.text)} onChange={(event) => onChange({ text: event.target.value })} />
          {errors.text ? <span className="field-error">{errors.text}</span> : null}
        </label>
      )}
      {card.type === "true_false" ? <AnswerRadios name={id("correct")} options={["True", "False"]} correct={card.correct} onPick={(value) => onChange({ correct: value })} error={errors.correct} /> : null}
      {card.type === "fill_blank" || card.type === "short_answer" || card.type === "long_answer" ? (
        <label htmlFor={id("model")} className="bulk-wide">
          <span className="field-label">Model answer</span>
          <input id={id("model")} value={card.modelAnswer} aria-invalid={Boolean(errors.modelAnswer)} onChange={(event) => onChange({ modelAnswer: event.target.value })} />
          {errors.modelAnswer ? <span className="field-error">{errors.modelAnswer}</span> : null}
        </label>
      ) : null}
      {card.type === "matching" || card.type === "ordering" || card.type === "case" || card.type === "multiple_correct" ? (
        <div className="bulk-wide bulk-choices" role="group" aria-label={`Choices for question ${index + 1}`}>
          <span className="field-label">{card.type === "matching" ? "Pairs as left => right" : card.type === "case" ? "Sub-questions as question ||| answer" : card.type === "ordering" ? "Items in the correct order" : "Choices (select every correct one)"}</span>
          {card.choices.map((choice, choiceIndex) => (
            <div key={choiceIndex} className="bulk-choice">
              {card.type === "multiple_correct" ? <input type="checkbox" aria-label={`Choice ${choiceIndex + 1} is correct`} checked={card.corrects.includes(choiceIndex)} onChange={() => onChange({ corrects: card.corrects.includes(choiceIndex) ? card.corrects.filter((item) => item !== choiceIndex) : [...card.corrects, choiceIndex] })} /> : null}
              <input aria-label={`Choice ${choiceIndex + 1}`} value={choice} onChange={(event) => onChange({ choices: card.choices.map((item, i) => (i === choiceIndex ? event.target.value : item)) })} />
            </div>
          ))}
          {errors.choices || errors.correct ? <span className="field-error">{errors.choices ?? errors.correct}</span> : null}
        </div>
      ) : null}
      {card.type === "mcq" ? (
        <div className="bulk-wide bulk-choices" role="group" aria-label={`Choices for question ${index + 1}`}>
          <span className="field-label">Choices (select the correct one)</span>
          {card.choices.map((choice, choiceIndex) => (
            <div key={choiceIndex} className="bulk-choice">
              <span className="bulk-choice-letter" aria-hidden="true">{"ABCDEFGH"[choiceIndex]}</span>
              <input type="radio" name={id("correct")} aria-label={`Choice ${choiceIndex + 1} is correct`} checked={card.correct === choiceIndex} onChange={() => onChange({ correct: choiceIndex })} />
              <input aria-label={`Choice ${choiceIndex + 1}`} value={choice} onChange={(event) => onChange({ choices: card.choices.map((item, i) => (i === choiceIndex ? event.target.value : item)) })} />
              <button
                className="bulk-icon-btn"
                type="button"
                title="Remove choice"
                aria-label={`Remove choice ${choiceIndex + 1}`}
                disabled={card.choices.length <= 2}
                onClick={() =>
                  onChange({
                    choices: card.choices.filter((_, i) => i !== choiceIndex),
                    correct: card.correct === null || card.correct === choiceIndex ? null : card.correct > choiceIndex ? card.correct - 1 : card.correct,
                  })
                }
              >
                ✕
              </button>
            </div>
          ))}
          {card.choices.length < 8 ? (
            <button className="link-btn bulk-add-choice" type="button" onClick={() => onChange({ choices: [...card.choices, ""] })}>
              + Add choice
            </button>
          ) : null}
          {errors.choices || errors.correct ? <span className="field-error">{errors.choices ?? errors.correct}</span> : null}
        </div>
      ) : null}
      {serverError ? <p className="field-error">Not saved: {serverError}</p> : null}
    </fieldset>
    </>
  );
}

function AnswerRadios({ name, options, correct, onPick, error }: { name: string; options: string[]; correct: number | null; onPick: (value: number) => void; error?: string }) {
  return (
    <div className="bulk-wide bulk-choices" role="radiogroup" aria-label="Correct answer">
      <span className="field-label">Correct answer</span>
      {options.map((option, index) => (
        <label key={option} className="bulk-choice">
          <input type="radio" name={name} checked={correct === index} onChange={() => onPick(index)} /> {option}
        </label>
      ))}
      {error ? <span className="field-error">{error}</span> : null}
    </div>
  );
}

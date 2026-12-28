/**
 * Bulk question builder for the question bank (IE-028).
 *
 * The school's server stores bank questions as:
 *   - mcq: 2–8 choices, one correct
 *   - true_false: stored with the choices "True" and "False"
 *   - assertion_reason: assertion/reason text with the four standard answer options
 *   - fill_blank / short_answer / long_answer: one model answer
 *   - multiple_correct: 2–8 choices, one or more correct
 *   - matching: pairs stored as left => right
 *   - ordering: choices in the correct order
 *   - case: passage plus sub-questions stored as question ||| answer
 */
import type { QuestionInput } from "@/lib/teaching/types";

export type BulkType = "mcq" | "true_false" | "assertion_reason" | "fill_blank" | "short_answer" | "long_answer" | "multiple_correct" | "matching" | "ordering" | "case";

export const BULK_TYPES: { value: BulkType; label: string }[] = [
  { value: "mcq", label: "Multiple choice (one correct)" },
  { value: "true_false", label: "True / False" },
  { value: "assertion_reason", label: "Assertion and reason" },
  { value: "fill_blank", label: "Fill in the blank" },
  { value: "short_answer", label: "Short answer" },
  { value: "long_answer", label: "Long answer" },
  { value: "multiple_correct", label: "Multiple correct answers" },
  { value: "matching", label: "Matching" },
  { value: "ordering", label: "Ordering" },
  { value: "case", label: "Case or passage" },
];

/** Types the brief asks for that the server can't store yet. */
export const UNAVAILABLE_TYPES: string[] = [];

export const ASSERTION_REASON_OPTIONS = [
  "Both A and R are true, and R is the correct explanation of A.",
  "Both A and R are true, but R is not the correct explanation of A.",
  "A is true, but R is false.",
  "A is false, but R is true.",
];

export type BulkCard = {
  key: string;
  type: BulkType;
  subject: string;
  topic: string;
  marks: string;
  text: string;
  /** mcq only */
  choices: string[];
  /** Index of the correct choice (mcq, true_false: 0 True / 1 False, assertion_reason: 0–3). */
  correct: number | null;
  /** multiple_correct indexes */
  corrects: number[];
  /** assertion_reason only */
  assertion: string;
  reason: string;
  /** fill_blank / short_answer model answer */
  modelAnswer: string;
  /** Set once the server saved this card, so Save all never saves it twice. */
  savedId?: number;
};

let counter = 0;

export function newCard(seed: Partial<BulkCard> = {}): BulkCard {
  counter += 1;
  return {
    key: `card-${Date.now()}-${counter}`,
    type: "mcq",
    subject: "",
    topic: "",
    marks: "1",
    text: "",
    choices: ["", "", "", ""],
    correct: null,
    corrects: [],
    assertion: "",
    reason: "",
    modelAnswer: "",
    ...seed,
  };
}

/** A copy that is not yet saved, placed as a new card. */
export function duplicateCard(card: BulkCard): BulkCard {
  const { savedId: _saved, key: _key, ...rest } = card;
  return newCard({ ...rest, choices: [...card.choices] });
}

export function moveCard(cards: BulkCard[], index: number, by: -1 | 1): BulkCard[] {
  const target = index + by;
  if (target < 0 || target >= cards.length) return cards;
  const next = [...cards];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

/** Problems with one card, keyed by field; empty when it can be saved. */
export function cardProblems(card: BulkCard): Record<string, string> {
  const errors: Record<string, string> = {};
  const marks = Number(card.marks);
  if (!card.marks.trim() || !(marks > 0)) errors.marks = "Marks must be more than 0.";
  if (card.type === "assertion_reason") {
    if (!card.assertion.trim()) errors.assertion = "Enter the assertion.";
    if (!card.reason.trim()) errors.reason = "Enter the reason.";
    if (card.correct === null || card.correct < 0 || card.correct > 3) errors.correct = "Choose the correct option.";
    return errors;
  }
  if (!card.text.trim()) errors.text = card.type === "true_false" ? "Enter the statement." : "Enter the question.";
  if (card.type === "true_false") {
    if (card.correct !== 0 && card.correct !== 1) errors.correct = "Choose True or False.";
    return errors;
  }
  if (card.type === "fill_blank" || card.type === "short_answer" || card.type === "long_answer") {
    if (!card.modelAnswer.trim()) errors.modelAnswer = "Enter the model answer.";
    return errors;
  }
  const filled = card.choices.map((choice) => choice.trim());
  const count = filled.filter(Boolean).length;
  if (count < 2 || count > 8) errors.choices = "Add 2 to 8 answer choices.";
  else if (card.type === "matching") {
    if (filled.filter(Boolean).some((choice) => !choice.includes(" => "))) errors.choices = "Write each pair as left => right.";
  } else if (card.type === "case") {
    if (filled.filter(Boolean).some((choice) => !choice.includes(" ||| "))) errors.choices = "Write each sub-question as question ||| answer.";
  } else if (card.type === "multiple_correct") {
    if (!card.corrects.length) errors.correct = "Mark at least one correct choice.";
  } else if (card.type === "ordering") {
    /* order is the stored choice order */
  } else if (new Set(filled.filter(Boolean).map((choice) => choice.toLowerCase())).size !== count) errors.choices = "Two choices are the same.";
  else if (card.correct === null || !filled[card.correct]) errors.correct = "Mark the correct choice.";
  return errors;
}

/** The question as the bank stores it. */
export function cardToInput(card: BulkCard): QuestionInput & { subject_name: string | null } {
  const base = { topic: card.topic.trim() || null, marks: Number(card.marks), sort_order: 0, subject_name: card.subject || null, question_type: card.type };
  if (card.type === "true_false") {
    return { ...base, question_text: card.text.trim(), choices: ["True", "False"].map((choice_text, index) => ({ choice_text, is_correct: index === card.correct })) };
  }
  if (card.type === "assertion_reason") {
    return {
      ...base,
      question_text: `Assertion (A): ${card.assertion.trim()}\nReason (R): ${card.reason.trim()}`,
      choices: ASSERTION_REASON_OPTIONS.map((choice_text, index) => ({ choice_text, is_correct: index === card.correct })),
    };
  }
  if (card.type === "fill_blank" || card.type === "short_answer" || card.type === "long_answer") {
    return { ...base, question_text: card.text.trim(), choices: [{ choice_text: card.modelAnswer.trim(), is_correct: true }] };
  }
  const choices: QuestionInput["choices"] = [];
  card.choices.forEach((choice, index) => {
    if (!choice.trim()) return;
    const correct = card.type === "multiple_correct" ? card.corrects.includes(index) : card.type === "matching" || card.type === "ordering" || card.type === "case" ? true : index === card.correct;
    choices.push({ choice_text: choice.trim(), is_correct: correct });
  });
  return { ...base, question_text: card.text.trim(), choices };
}

export type SaveAllOutcome = { saved: number; skipped: number; failed: number; errors: Record<string, string>; ids: Record<string, number> };

/**
 * Saves every unsaved, valid card one at a time. Cards already saved are skipped, so a retry
 * after a partial failure never creates duplicates. Invalid cards aren't sent.
 */
export async function saveAllCards(cards: BulkCard[], save: (input: ReturnType<typeof cardToInput>) => Promise<{ id: number }>): Promise<SaveAllOutcome> {
  const outcome: SaveAllOutcome = { saved: 0, skipped: 0, failed: 0, errors: {}, ids: {} };
  for (const card of cards) {
    if (card.savedId) {
      outcome.skipped += 1;
      continue;
    }
    const problems = cardProblems(card);
    if (Object.keys(problems).length) {
      outcome.failed += 1;
      outcome.errors[card.key] = Object.values(problems)[0];
      continue;
    }
    try {
      const row = await save(cardToInput(card));
      outcome.saved += 1;
      outcome.ids[card.key] = row.id;
    } catch (caught) {
      outcome.failed += 1;
      outcome.errors[card.key] = caught instanceof Error && caught.message ? caught.message : "Couldn't save this question.";
    }
  }
  return outcome;
}

// ---------- CSV template and import (IE-028 "bulk import") ----------

/** Columns of the question CSV. choice_1…choice_8 and correct (1–8) are for MCQ only. */
export const QUESTION_CSV_HEADERS = [
  "type",
  "subject",
  "topic",
  "marks",
  "question",
  "assertion",
  "reason",
  "choice_1",
  "choice_2",
  "choice_3",
  "choice_4",
  "choice_5",
  "choice_6",
  "choice_7",
  "choice_8",
  "correct",
];

const csvCell = (value: string) => (/[",\n\r]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value);

/** A template with one example row per type. */
export function questionCsvTemplate(): string {
  const rows = [
    QUESTION_CSV_HEADERS,
    ["mcq", "Mathematics", "Fractions", "1", "What is 3/4 of 20?", "", "", "12", "15", "16", "10", "", "", "", "", "2"],
    ["true_false", "Science", "Light", "1", "Light travels faster than sound.", "", "", "", "", "", "", "", "", "", "", "true"],
    ["assertion_reason", "Science", "Chemistry", "2", "", "Iron rusts in moist air.", "Iron reacts with oxygen and water.", "", "", "", "", "", "", "", "", "A"],
    ["fill_blank", "Mathematics", "Fractions", "1", "3/4 of 20 is ____.", "", "", "15", "", "", "", "", "", "", "", ""],
    ["short_answer", "Science", "Light", "2", "Why does a pencil look bent in water?", "", "", "Refraction", "", "", "", "", "", "", "", ""],
    ["long_answer", "Science", "Light", "3", "Explain refraction.", "", "", "Light bends when it changes medium.", "", "", "", "", "", "", "", ""],
    ["matching", "Science", "Light", "2", "Match the terms.", "", "", "Lens => Refracts light", "Mirror => Reflects light", "", "", "", "", "", "", ""],
    ["ordering", "Science", "Light", "2", "Put these in order of increasing wavelength.", "", "", "Gamma", "X-ray", "Visible", "Radio", "", "", "", "", ""],
    ["multiple_correct", "Mathematics", "Numbers", "2", "Which are even?", "", "", "2", "3", "4", "5", "", "", "", "", "1,3"],
    ["case", "Science", "Light", "3", "A pencil looks bent in a glass of water.", "", "", "Why does it look bent? ||| Refraction", "What happens to speed? ||| It changes", "", "", "", "", "", "", ""],
  ];
  return rows.map((row) => row.map(csvCell).join(",")).join("\r\n");
}

const TYPE_ALIASES: Record<string, BulkType> = {
  mcq: "mcq",
  "multiple choice": "mcq",
  true_false: "true_false",
  "true/false": "true_false",
  tf: "true_false",
  assertion_reason: "assertion_reason",
  "assertion-reason": "assertion_reason",
  ar: "assertion_reason",
  fill_blank: "fill_blank",
  "fill in the blank": "fill_blank",
  short_answer: "short_answer",
  "short answer": "short_answer",
  long_answer: "long_answer",
  "long answer": "long_answer",
  multiple_correct: "multiple_correct",
  "multiple correct": "multiple_correct",
  matching: "matching",
  ordering: "ordering",
  case: "case",
};

export type CsvQuestionRow = { line: number; card: BulkCard; problems: string[] };

/**
 * Turns parsed CSV rows (first row = headers) into builder cards, each with its own problems.
 * Rows whose type isn't supported are reported, not dropped silently. `subjects` are the
 * school's subject names, matched case-insensitively.
 */
export function cardsFromCsv(rows: string[][], subjects: string[]): { cards: CsvQuestionRow[]; problems: string[] } {
  if (!rows.length) return { cards: [], problems: ["The file is empty."] };
  const header = rows[0].map((cell) => cell.trim().toLowerCase());
  const col = (name: string) => header.indexOf(name);
  const missing = ["type", "marks"].filter((name) => col(name) < 0);
  if (missing.length) return { cards: [], problems: [`Missing column: ${missing.join(", ")}. Download the template for the expected columns.`] };
  const subjectByLower = new Map(subjects.map((name) => [name.toLowerCase(), name]));
  const cards: CsvQuestionRow[] = [];
  rows.slice(1).forEach((cells, index) => {
    const value = (name: string) => (col(name) >= 0 ? (cells[col(name)] ?? "").trim() : "");
    const line = index + 2;
    const problems: string[] = [];
    const rawType = value("type").toLowerCase();
    const type = TYPE_ALIASES[rawType];
    if (!type) {
      cards.push({ line, card: newCard({ text: value("question") }), problems: [`Type “${value("type") || "(blank)"}” isn't supported yet. Use mcq, true_false, assertion_reason, fill_blank, short_answer, long_answer, multiple_correct, matching, ordering or case.`] });
      return;
    }
    const subjectText = value("subject");
    const subject = subjectText ? subjectByLower.get(subjectText.toLowerCase()) ?? "" : "";
    if (subjectText && !subject) problems.push(`Subject “${subjectText}” isn't one of the school's subjects.`);
    const correctText = value("correct");
    let correct: number | null = null;
    let choices = ["", "", "", ""];
    let modelAnswer = "";
    let corrects: number[] = [];
    if (type === "mcq") {
      choices = Array.from({ length: 8 }, (_, i) => value(`choice_${i + 1}`));
      while (choices.length > 2 && !choices[choices.length - 1]) choices.pop();
      const n = Number(correctText);
      correct = Number.isInteger(n) && n >= 1 && n <= 8 ? n - 1 : null;
      if (correctText && correct === null) problems.push("correct must be the choice number, 1 to 8.");
    } else if (type === "true_false") {
      const t = correctText.toLowerCase();
      correct = ["true", "t", "1", "yes"].includes(t) ? 0 : ["false", "f", "0", "no"].includes(t) ? 1 : null;
      if (correctText && correct === null) problems.push("correct must be true or false.");
    } else if (type === "fill_blank" || type === "short_answer" || type === "long_answer") {
      modelAnswer = value("choice_1") || correctText;
      if (!modelAnswer) problems.push("Enter the model answer in choice_1.");
    } else if (type === "matching" || type === "ordering" || type === "case") {
      choices = Array.from({ length: 8 }, (_, i) => value(`choice_${i + 1}`));
      while (choices.length > 2 && !choices[choices.length - 1]) choices.pop();
    } else if (type === "multiple_correct") {
      choices = Array.from({ length: 8 }, (_, i) => value(`choice_${i + 1}`));
      while (choices.length > 2 && !choices[choices.length - 1]) choices.pop();
      corrects = correctText.split(/[,\s]+/).map((part) => Number(part)).filter((n) => Number.isInteger(n) && n >= 1 && n <= 8).map((n) => n - 1);
      if (correctText && !corrects.length) problems.push("correct must list choice numbers, for example 1,3.");
    } else {
      const letter = correctText.toUpperCase();
      correct = ["A", "B", "C", "D"].includes(letter) ? "ABCD".indexOf(letter) : ["1", "2", "3", "4"].includes(letter) ? Number(letter) - 1 : null;
      if (correctText && correct === null) problems.push("correct must be A, B, C or D.");
    }
    const card = newCard({ type, subject, topic: value("topic"), marks: value("marks"), text: value("question"), assertion: value("assertion"), reason: value("reason"), choices, correct, corrects, modelAnswer });
    problems.push(...Object.values(cardProblems(card)));
    cards.push({ line, card, problems });
  });
  if (!cards.length) return { cards, problems: ["The file has a header row but no questions."] };
  return { cards, problems: [] };
}

// ---------- Draft autosave ----------

const DRAFT_KEY = "ie.questionBank.bulkDraft.v1";

/** Unsaved cards kept in this browser, so a closed tab or reload doesn't lose the batch. */
export function loadDraft(): BulkCard[] | null {
  try {
    const raw = window.localStorage.getItem(DRAFT_KEY);
    if (!raw) return null;
    const cards = JSON.parse(raw) as BulkCard[];
    return Array.isArray(cards) && cards.length ? cards.map((card) => newCard({ ...card, savedId: undefined })) : null;
  } catch {
    return null;
  }
}

export function saveDraft(cards: BulkCard[]): void {
  try {
    const unsaved = cards.filter((card) => !card.savedId && (card.text.trim() || card.assertion.trim() || card.reason.trim() || card.modelAnswer.trim() || card.choices.some((choice) => choice.trim())));
    if (unsaved.length) window.localStorage.setItem(DRAFT_KEY, JSON.stringify(unsaved));
    else window.localStorage.removeItem(DRAFT_KEY);
  } catch {
    /* storage full or blocked: the draft just isn't kept */
  }
}

export function clearDraft(): void {
  try {
    window.localStorage.removeItem(DRAFT_KEY);
  } catch {
    /* ignore */
  }
}

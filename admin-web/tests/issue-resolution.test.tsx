import { describe, expect, it, vi } from "vitest";
import { certificatePlaceholderValues } from "@/lib/certificatePdf";
import { certificateVerifyHref, certificateVerifyPath, certificateVerifyToken } from "@/lib/certificateVerify";
import { simplePdf } from "@/lib/simplePdf";
import { readRecord, readTable, tableCsv, tablePrintHtml, tableText, whatsappUrl } from "@/lib/tableExport";
import { cardProblems, cardToInput, duplicateCard, moveCard, newCard, saveAllCards, type BulkCard } from "@/lib/teaching/bulkQuestions";

function table(html: string): HTMLTableElement {
  document.body.innerHTML = `<table>${html}</table>`;
  return document.querySelector("table") as HTMLTableElement;
}

describe("table export (shared Download / PDF / Share)", () => {
  it("reads headers and rows, skipping the actions column and placeholder rows", () => {
    const el = table(`
      <thead><tr><th>Name</th><th>Status</th><th data-export-skip>Actions</th></tr></thead>
      <tbody>
        <tr class="acad-skeleton-row"><td>…</td><td>…</td><td></td></tr>
        <tr><td>Asha <button>Edit</button></td><td><select><option>Active</option><option selected>Inactive</option></select></td><td data-export-skip><button>Delete</button></td></tr>
        <tr><td>Ravi</td><td><input type="checkbox" checked /></td><td data-export-skip></td></tr>
      </tbody>`);
    expect(readTable(el)).toEqual({ headers: ["Name", "Status"], rows: [["Asha", "Inactive"], ["Ravi", "Yes"]] });
    expect(readRecord(el, el.tBodies[0].rows[1])).toEqual([
      { label: "Name", value: "Asha" },
      { label: "Status", value: "Inactive" },
    ]);
  });

  it("keeps a space between a name and the admission details stacked under it", () => {
    const el = table(`
      <thead><tr><th>Student</th><th>Route</th></tr></thead>
      <tbody>
        <tr><td><div><strong>Adarsh Mishra</strong><div class="muted">0001 · Class 5 A</div></div></td><td>Suncity</td></tr>
      </tbody>`);
    expect(readRecord(el, el.tBodies[0].rows[0])).toEqual([
      { label: "Student", value: "Adarsh Mishra 0001 · Class 5 A" },
      { label: "Route", value: "Suncity" },
    ]);
  });

  it("makes CSV and escapes HTML in the print view", () => {
    const data = { headers: ["Name", "Note"], rows: [["<b>Asha</b>", 'Says "hi", ok']] };
    expect(tableCsv(data)).toContain('"Says ""hi"", ok"');
    const html = tablePrintHtml("Students <list>", data);
    expect(html).toContain("&lt;b&gt;Asha&lt;/b&gt;");
    expect(html).not.toContain("<b>Asha</b>");
    expect(html).toContain("Students &lt;list&gt;");
  });

  it("shares short text and builds WhatsApp links with the country code", () => {
    const data = { headers: ["A"], rows: Array.from({ length: 30 }, (_, i) => [`row ${i}`]) };
    expect(tableText("List", data, 2)).toBe("List\nrow 0\nrow 1\n…and 28 more");
    expect(whatsappUrl("Hi there", "098765 43210")).toBe("https://wa.me/919876543210?text=Hi%20there");
    expect(whatsappUrl("Hi", "+44 7700 900123")).toBe("https://wa.me/447700900123?text=Hi");
    expect(whatsappUrl("Hi")).toBe("https://wa.me/?text=Hi");
  });
});

describe("public certificate verification links", () => {
  it("turns the API path into a page anyone can open", () => {
    expect(certificateVerifyToken("/api/v1/public/certificates/verify/abc123token")).toBe("abc123token");
    expect(certificateVerifyPath("/api/v1/public/certificates/verify/abc123token")).toBe("/verify/certificate/abc123token");
    expect(certificateVerifyHref("/verify/certificate/abc123token", "https://school.example")).toBe("https://school.example/verify/certificate/abc123token");
    expect(certificateVerifyHref("abc123tokenvalue", "https://school.example")).toBe("https://school.example/verify/certificate/abc123tokenvalue");
  });
});

describe("certificate PDF fallback", () => {
  it("fills {name} from the issued student snapshot", () => {
    expect(certificatePlaceholderValues({ student_name: "Adarsh Mishra", admission_no: "0001" })).toMatchObject({
      name: "Adarsh Mishra",
      student_name: "Adarsh Mishra",
    });
  });

  it("builds a PDF file from certificate lines", () => {
    const bytes = simplePdf(["Delhi Public School", "Achievement", "Certificate No: 2", "Student: Adarsh Mishra"]);
    expect(String.fromCharCode(...bytes.slice(0, 5))).toBe("%PDF-");
  });
});

describe("question bank bulk builder (IE-028)", () => {
  const mcq = (change: Partial<BulkCard> = {}) => newCard({ text: "2 + 2 = ?", choices: ["3", "4", "", ""], correct: 1, ...change });

  it("validates each type", () => {
    expect(cardProblems(mcq())).toEqual({});
    expect(cardProblems(mcq({ correct: null })).correct).toBeTruthy();
    expect(cardProblems(mcq({ correct: 2 })).correct).toBeTruthy();
    expect(cardProblems(mcq({ choices: ["4", "", "", ""] })).choices).toBeTruthy();
    expect(cardProblems(mcq({ choices: ["4", "4", "", ""] })).choices).toBe("Two choices are the same.");
    expect(cardProblems(mcq({ marks: "0" })).marks).toBeTruthy();
    expect(cardProblems(newCard({ type: "true_false", text: "The sun is a star.", correct: null })).correct).toBeTruthy();
    expect(cardProblems(newCard({ type: "assertion_reason", assertion: "A", reason: "", correct: 0 })).reason).toBeTruthy();
  });

  it("turns every type into a single-answer MCQ the server accepts", () => {
    const sparse = cardToInput(mcq({ choices: ["", "3", "", "4"], correct: 3 }));
    expect(sparse.choices).toEqual([
      { choice_text: "3", is_correct: false },
      { choice_text: "4", is_correct: true },
    ]);
    const tf = cardToInput(newCard({ type: "true_false", text: "Water boils at 100°C at sea level.", correct: 0 }));
    expect(tf.choices).toEqual([
      { choice_text: "True", is_correct: true },
      { choice_text: "False", is_correct: false },
    ]);
    const ar = cardToInput(newCard({ type: "assertion_reason", assertion: "Iron rusts.", reason: "Iron reacts with oxygen and water.", correct: 0, subject: "Science", topic: "Chemistry" }));
    expect(ar.question_text).toBe("Assertion (A): Iron rusts.\nReason (R): Iron reacts with oxygen and water.");
    expect(ar.choices).toHaveLength(4);
    expect(ar.choices.filter((choice) => choice.is_correct)).toHaveLength(1);
    expect(ar).toMatchObject({ subject_name: "Science", topic: "Chemistry", marks: 1 });
  });

  it("duplicates as unsaved and reorders", () => {
    const a = mcq({ savedId: 9 });
    const copy = duplicateCard(a);
    expect(copy.savedId).toBeUndefined();
    expect(copy.key).not.toBe(a.key);
    copy.choices[0] = "changed";
    expect(a.choices[0]).toBe("3");
    const b = mcq();
    expect(moveCard([a, b], 1, -1)).toEqual([b, a]);
    expect(moveCard([a, b], 0, -1)).toEqual([a, b]);
  });

  it("saves all, reports per-card errors, and never saves a card twice on retry", async () => {
    const good = mcq();
    const bad = mcq({ text: "" });
    const flaky = mcq({ text: "Capital of India?", choices: ["Delhi", "Mumbai"], correct: 0 });
    let failNext = true;
    const save = vi.fn(async (input: { question_text: string }) => {
      if (input.question_text.startsWith("Capital") && failNext) {
        failNext = false;
        throw new Error("Network error");
      }
      return { id: save.mock.calls.length };
    });
    const first = await saveAllCards([good, bad, flaky], save);
    expect(first.saved).toBe(1);
    expect(first.failed).toBe(2);
    expect(first.errors[bad.key]).toBe("Enter the question.");
    expect(first.errors[flaky.key]).toBe("Network error");
    const after = [good, bad, flaky].map((card) => (first.ids[card.key] ? { ...card, savedId: first.ids[card.key] } : card));
    const second = await saveAllCards([after[0], { ...after[1], text: "Fixed?" }, after[2]], save);
    expect(second).toMatchObject({ saved: 2, skipped: 1, failed: 0 });
    // 1 first save + 1 failed attempt + 2 retries; the first card was not sent again.
    expect(save).toHaveBeenCalledTimes(4);
  });
});

describe("academic delete (IE-006, sample data)", () => {
  it("keeps the current session and classes that still have sections", async () => {
    const { mockAcademicsService: mockAcademics, resetMockAcademics } = await import("@/lib/academics/mock");
    window.localStorage.clear();
    resetMockAcademics();
    const sessions = await mockAcademics.listSessions();
    const current = sessions.items.find((row) => row.is_active)!;
    await expect(mockAcademics.deleteSession(current.id)).rejects.toThrow(/current session/);
    const sections = await mockAcademics.listSections({ page: 1, pageSize: 50 });
    const usedClass = sections.items[0].class_id;
    await expect(mockAcademics.deleteClass(usedClass)).rejects.toThrow(/still has sections/);
    await mockAcademics.deleteSection(sections.items[0].id);
    const after = await mockAcademics.listSections({ page: 1, pageSize: 50 });
    expect(after.items.some((row) => row.id === sections.items[0].id)).toBe(false);
  });
});

describe("question CSV import and draft (IE-028)", () => {
  it("reads the template back into valid cards", async () => {
    const { cardsFromCsv, questionCsvTemplate } = await import("@/lib/teaching/bulkQuestions");
    const { parseCsv } = await import("@/lib/extras/csv");
    const result = cardsFromCsv(parseCsv(questionCsvTemplate()), ["Mathematics", "Science"]);
    expect(result.problems).toEqual([]);
    expect(result.cards.map((row) => [row.line, row.card.type, row.problems])).toEqual([
      [2, "mcq", []],
      [3, "true_false", []],
      [4, "assertion_reason", []],
      [5, "fill_blank", []],
      [6, "short_answer", []],
      [7, "long_answer", []],
      [8, "matching", []],
      [9, "ordering", []],
      [10, "multiple_correct", []],
      [11, "case", []],
    ]);
    expect(result.cards[0].card).toMatchObject({ subject: "Mathematics", correct: 1, choices: ["12", "15", "16", "10"] });
    expect(result.cards[1].card.correct).toBe(0);
    expect(result.cards[2].card.correct).toBe(0);
  });

  it("reports unsupported types, unknown subjects and bad answers per row", async () => {
    const { cardsFromCsv } = await import("@/lib/teaching/bulkQuestions");
    const rows = [
      ["type", "subject", "marks", "question", "choice_1", "choice_2", "correct"],
      ["essay", "", "1", "Write an essay", "", "", ""],
      ["mcq", "Geography", "1", "Capital?", "Delhi", "Pune", "9"],
      ["true_false", "", "0", "Sky is blue", "", "", "maybe"],
    ];
    const result = cardsFromCsv(rows, ["Science"]);
    expect(result.cards[0].problems[0]).toMatch(/isn't supported/);
    expect(result.cards[1].problems.join(" ")).toMatch(/Geography/);
    expect(result.cards[1].problems.join(" ")).toMatch(/1 to 8/);
    expect(result.cards[2].problems.join(" ")).toMatch(/true or false/);
    expect(result.cards[2].problems.join(" ")).toMatch(/Marks/);
    expect(cardsFromCsv([["question"]], []).problems[0]).toMatch(/Missing column/);
  });

  it("keeps only unsaved, non-empty cards as the draft", async () => {
    const { clearDraft, loadDraft, newCard, saveDraft } = await import("@/lib/teaching/bulkQuestions");
    clearDraft();
    saveDraft([newCard(), newCard({ text: "Saved one", savedId: 3 }), newCard({ text: "Keep me" })]);
    const draft = loadDraft();
    expect(draft?.map((card) => card.text)).toEqual(["Keep me"]);
    saveDraft([newCard()]);
    expect(loadDraft()).toBeNull();
  });
});

describe("pass rule: every subject's pass mark AND overall % (IE-026)", () => {
  const scale = {
    name: "School scale",
    ranges: [
      { grade: "E", min_percent: 0, max_percent: 39.99, grade_point: null, remark: null, is_pass: false },
      { grade: "D", min_percent: 40, max_percent: 59.99, grade_point: null, remark: null, is_pass: true },
      { grade: "A", min_percent: 60, max_percent: 100, grade_point: null, remark: null, is_pass: true },
    ],
  };
  const subjects = (failed: string[] = []) =>
    ["Maths", "Science"].map((name) => ({ subject_name: name, included: true, status: "present", passed: !failed.includes(name) }));

  it("takes the overall pass % from the lowest Pass grade, else 33%", async () => {
    const { overallPassPercent } = await import("@/lib/ops/grading-math");
    expect(overallPassPercent(scale).percent).toBe(40);
    expect(overallPassPercent(null)).toMatchObject({ percent: 33 });
    expect(overallPassPercent({ name: "All fail", ranges: scale.ranges.map((r) => ({ ...r, is_pass: false })) }).percent).toBe(33);
  });

  it("passes only when both rules hold and says why it fails", async () => {
    const { passVerdict } = await import("@/lib/ops/grading-math");
    expect(passVerdict({ percentage: 55, total_max: 200, subjectsPassed: true, subjects: subjects() }, 40)).toMatchObject({ passed: true, outcome: "pass", reasons: [] });
    // Every subject passed but overall is too low.
    expect(passVerdict({ percentage: 38, total_max: 200, subjectsPassed: true, subjects: subjects() }, 40)).toMatchObject({ passed: false, outcome: "fail", reasons: ["Overall 38% is below the 40% needed"] });
    // Overall is fine but one subject is below its pass mark.
    expect(passVerdict({ percentage: 70, total_max: 200, subjectsPassed: false, subjects: subjects(["Science"]) }, 40)).toMatchObject({ passed: false, outcome: "fail", reasons: ["Below pass mark in Science"] });
    // Both fail.
    expect(passVerdict({ percentage: 20, total_max: 200, subjectsPassed: false, subjects: subjects(["Maths"]) }, 40).reasons).toHaveLength(2);
    // Exactly at the minimum passes.
    expect(passVerdict({ percentage: 40, total_max: 200, subjectsPassed: true, subjects: subjects() }, 40).passed).toBe(true);
    // Everything withheld: no result, not a fail.
    expect(passVerdict({ percentage: 0, total_max: 0, subjectsPassed: false, subjects: [] }, 40).passed).toBeNull();
  });
});

describe("promotion from the final exam only (school rule)", () => {
  const exams = [
    { id: 1, name: "Unit Test 1", exam_type: "Unit test", exam_date: "2026-07-10" },
    { id: 2, name: "Annual Exam", exam_type: null, exam_date: "2027-03-01" },
    { id: 3, name: "Revision Test", exam_type: null, exam_date: "2027-03-20" },
  ];
  it("picks the exam named final/annual, else the latest", async () => {
    const { finalExam } = await import("@/lib/ops/grading");
    expect(finalExam(exams)?.id).toBe(2);
    expect(finalExam(exams.filter((exam) => exam.id !== 2))?.id).toBe(3);
    expect(finalExam([])).toBeNull();
  });
  it("ignores other exams' results", async () => {
    const { promotionFrom } = await import("@/lib/ops/grading");
    const final = exams[1];
    expect(promotionFrom(final, [{ exam_id: 1, passed: false }, { exam_id: 2, passed: true }])).toMatch(/^Promoted/);
    expect(promotionFrom(final, [{ exam_id: 1, passed: true }, { exam_id: 2, passed: false }])).toMatch(/^Not promoted/);
    expect(promotionFrom(final, [{ exam_id: 1, passed: true }])).toMatch(/once its results are processed/);
  });
});

describe("absent papers: 0 marks, shown as Absent not Fail (school rule)", () => {
  const paper = (name: string, status: string, passed: boolean) => ({ subject_name: name, included: true, status, passed });
  it("absent alone gives an Absent result, absent plus a failed paper gives Fail", async () => {
    const { passVerdict, subjectResultText } = await import("@/lib/ops/grading-math");
    const absentOnly = passVerdict({ percentage: 45, total_max: 200, subjectsPassed: false, subjects: [paper("Maths", "absent", false), paper("Science", "present", true)] }, 40);
    expect(absentOnly).toMatchObject({ passed: false, outcome: "absent", absent: ["Maths"], reasons: ["Absent in Maths"] });
    const both = passVerdict({ percentage: 20, total_max: 200, subjectsPassed: false, subjects: [paper("Maths", "absent", false), paper("Science", "present", false)] }, 40);
    expect(both.outcome).toBe("fail");
    expect(both.reasons).toEqual(["Below pass mark in Science", "Absent in Maths", "Overall 20% is below the 40% needed"]);
    expect(subjectResultText({ status: "absent", passed: false })).toBe("Absent (AB)");
    expect(subjectResultText({ status: "present", passed: false })).toBe("Fail");
  });
  it("absent in the final exam means not promoted", async () => {
    const { promotionFrom } = await import("@/lib/ops/grading");
    expect(promotionFrom({ id: 9, name: "Annual" }, [{ exam_id: 9, passed: false, outcome: "absent" }])).toBe("Not promoted: absent in the final exam (Annual)");
  });
  it("portal shows Absent unless a paper the student sat failed", async () => {
    const { portalExamOutcome } = await import("@/lib/portal/api");
    expect(portalExamOutcome({ passed: false, subjects: [{ subject_name: "Maths", status: "absent", passed: false }, { subject_name: "Science", status: "present", passed: true }] }).outcome).toBe("absent");
    expect(portalExamOutcome({ passed: false, subjects: [{ subject_name: "Maths", status: "absent", passed: false }, { subject_name: "Science", status: "present", passed: false }] }).outcome).toBe("fail");
    expect(portalExamOutcome({ passed: true, subjects: [] }).outcome).toBe("pass");
  });
});

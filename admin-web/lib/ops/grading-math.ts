/** Grade ranges: checks and lookup, shared by the grading pages, results and report cards. */
import type { GradeRange, GradingScale } from "@/lib/ops/types";

/** Problems with a scale's ranges, by field ("ranges" for the list as a whole, "ranges.N.field" per row). */
export function rangeProblems(ranges: GradeRange[]): Record<string, string> {
  const errors: Record<string, string> = {};
  if (ranges.length === 0) errors.ranges = "Add at least one grade range.";
  const seen = new Set<string>();
  ranges.forEach((range, index) => {
    const grade = range.grade.trim().toUpperCase();
    if (!grade) errors[`ranges.${index}.grade`] = "Enter the grade.";
    else if (seen.has(grade)) errors[`ranges.${index}.grade`] = `${range.grade} is used twice.`;
    seen.add(grade);
    if (!Number.isFinite(range.min_percent) || !Number.isFinite(range.max_percent) || range.min_percent < 0 || range.max_percent > 100) {
      errors[`ranges.${index}.min_percent`] = "Percentages must be between 0 and 100.";
    } else if (range.min_percent > range.max_percent) {
      errors[`ranges.${index}.min_percent`] = "The lower bound can't be above the upper bound.";
    }
  });
  if (Object.keys(errors).length) return errors;
  const sorted = [...ranges].sort((a, b) => a.min_percent - b.min_percent);
  for (let i = 1; i < sorted.length; i += 1) {
    if (sorted[i].min_percent <= sorted[i - 1].max_percent) {
      errors.ranges = `${sorted[i - 1].grade} (${sorted[i - 1].min_percent}–${sorted[i - 1].max_percent}) and ${sorted[i].grade} (${sorted[i].min_percent}–${sorted[i].max_percent}) overlap.`;
      return errors;
    }
  }
  if (sorted[0].min_percent > 0 || sorted[sorted.length - 1].max_percent < 100) {
    errors.ranges = "The ranges must cover every percentage from 0 to 100.";
    return errors;
  }
  for (let i = 1; i < sorted.length; i += 1) {
    // Ranges are inclusive and percentages have up to two decimals, so a gap bigger than 0.01 leaves marks ungraded.
    if (sorted[i].min_percent - sorted[i - 1].max_percent > 0.01 + 1e-9) {
      errors.ranges = `Nothing covers ${sorted[i - 1].max_percent}–${sorted[i].min_percent}%.`;
      return errors;
    }
  }
  return errors;
}

/** The range a percentage falls in. Percentages between two ranges' bounds (e.g. 89.995) round to 2 decimals first. */
export function gradeFor(percent: number | null | undefined, scale: Pick<GradingScale, "ranges"> | null | undefined): GradeRange | null {
  if (percent === null || percent === undefined || !Number.isFinite(percent) || !scale) return null;
  const value = Math.round(percent * 100) / 100;
  return scale.ranges.find((range) => value >= range.min_percent && value <= range.max_percent) ?? null;
}

export function defaultScale<T extends Pick<GradingScale, "is_default" | "status">>(scales: T[]): T | null {
  return scales.find((scale) => scale.is_default && scale.status === 1) ?? scales.find((scale) => scale.status === 1) ?? null;
}

// ---------- Pass rule (IE-026, confirmed by the school on 11 Dec 2026) ----------
// A student passes an exam only when BOTH hold:
//   1. every counted subject is at or above that paper's pass mark (the server checks this), and
//   2. the overall percentage is at least the school's overall pass percentage.
// The overall pass percentage comes from the grading scale: the lowest band marked "Pass".
// Without a scale, 33% is used. No grace marks; absent counts as 0 and withheld is left out
// (both as the server does).

/** Used when the school has no grading scale with a Pass band. */
export const DEFAULT_OVERALL_PASS_PERCENT = 33;

/** The overall percentage needed to pass, and where it came from. */
export function overallPassPercent(scale: Pick<GradingScale, "ranges" | "name"> | null | undefined): { percent: number; source: string } {
  const passing = (scale?.ranges ?? []).filter((range) => range.is_pass);
  if (scale && passing.length) {
    return { percent: Math.min(...passing.map((range) => range.min_percent)), source: `lowest Pass grade in “${scale.name}”` };
  }
  return { percent: DEFAULT_OVERALL_PASS_PERCENT, source: "default (no grading scale with a Pass grade)" };
}

export type SubjectResultLike = { subject_name: string | null; included?: boolean; status?: string; passed: boolean | null };

export type ExamOutcome = "pass" | "fail" | "absent" | "none";

export type PassVerdict = {
  /** True only for a pass; false for fail and absent; null when nothing counts. */
  passed: boolean | null;
  /** Absent (school rule, 11 Dec 2026): 0 marks that count in the total, shown as Absent, not Fail. */
  outcome: ExamOutcome;
  reasons: string[];
  absent: string[];
};

/**
 * The exam result under the school's rule. `subjectsPassed` is the server's result (all
 * subjects at their pass marks). An absent paper scores 0 in the total but is shown as
 * Absent: the exam is "absent" unless a paper the student sat is below its pass mark,
 * which makes it a fail (both are listed). Nothing counts (every paper withheld): "none".
 */
export function passVerdict(
  result: { percentage: number; total_max: number; subjectsPassed: boolean; subjects: SubjectResultLike[] },
  minPercent: number,
): PassVerdict {
  if (!(result.total_max > 0)) return { passed: null, outcome: "none", reasons: ["Every subject was withheld"], absent: [] };
  const counted = result.subjects.filter((subject) => subject.included !== false && subject.status !== "withheld");
  const absent = counted.filter((subject) => subject.status === "absent").map((subject) => subject.subject_name ?? "Subject");
  const below = counted.filter((subject) => subject.status !== "absent" && subject.passed === false).map((subject) => subject.subject_name ?? "Subject");
  const low = result.percentage + 1e-9 < minPercent;
  const reasons: string[] = [];
  if (below.length) reasons.push(`Below pass mark in ${below.join(", ")}`);
  else if (!result.subjectsPassed && !absent.length) reasons.push("Below the pass mark in a subject");
  if (absent.length) reasons.push(`Absent in ${absent.join(", ")}`);
  if (low) reasons.push(`Overall ${result.percentage}% is below the ${minPercent}% needed`);
  const outcome: ExamOutcome = below.length || (!absent.length && reasons.length) ? "fail" : absent.length ? "absent" : "pass";
  return { passed: outcome === "pass", outcome, reasons: outcome === "pass" ? [] : reasons, absent };
}

/** "Pass", "Fail" or "Absent" for one subject paper (absent is never shown as Fail). */
export function subjectResultText(subject: { status?: string; passed: boolean | null }): string {
  if (subject.status === "withheld" || subject.passed === null) return "—";
  if (subject.status === "absent") return "Absent (AB)";
  return subject.passed ? "Pass" : "Fail";
}

/** Label for an exam outcome. */
export function outcomeText(outcome: ExamOutcome): string {
  return outcome === "pass" ? "Pass" : outcome === "fail" ? "Fail" : outcome === "absent" ? "Absent" : "No result";
}

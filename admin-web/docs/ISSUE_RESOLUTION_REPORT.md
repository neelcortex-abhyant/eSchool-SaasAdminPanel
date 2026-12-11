# Issue resolution report: InstituteEra issue analysis (IE-001 to IE-028)

Date: 10 Dec 2026. Source: "InstituteEra_Complete_Issue_Analysis_and_Requirements.pdf".

All changes are in the admin website (`admin-web`) and use only Nitish's existing API. No backend
code was changed. Server-side gaps are written up for Nitish in `NOTE_FOR_NITISH_FINAL_BACKEND.md`
("Issue analysis follow-ups, 10 Dec 2026").

**Status key**
- **Fixed:** done in the website.
- **Partly fixed:** done as far as the current server allows; the rest is a server gap.
- **Needs decision:** waiting on a school rule from the owner.

## Shared building blocks

These cover most of the "missing Download / PDF / Share / View" items:

- **`components/ui/TableTools.tsx` + `lib/tableExport.ts`:** a toolbar with Download (CSV), PDF (print view, then "Save as PDF"), Share (phone share sheet, or copy) and WhatsApp.
  - It reads the table as shown, so the file matches the screen: same filters, order and wording.
  - Lists that page or filter through a hidden full table (`allRows`), so Download and PDF include every filtered row, not just the visible page.
- **`components/ui/DataTable.tsx`:** every list built on it now shows that toolbar, plus a **View** button on each row. View opens the record with Download, PDF, Share and WhatsApp.
- **`RecordActions`:** the same actions for a single profile page.
- **`components/ui/NotifyDialog.tsx`:** sends an app notification with a title, a message and an audience (students, parents, teachers, staff, all) through `POST /school-admin/notifications`.
- **`components/ui/LinkActions.tsx`:** Copy link, Send link and WhatsApp for any web link.

## Issue by issue

| ID | Area | Status | What changed |
|---|---|---|---|
| IE-001 | Dashboard announcements | Fixed | New Announcements card with the latest 5 (drafts hidden), status chips and a link to all announcements. |
| IE-002 | Dashboard leave details | Fixed | Today's leaves show name, GR or employee no., class/section or designation, type, reason, dates and status. Names are looked up from the leave list and the student/staff directories. |
| IE-003 | Admission documents by type | Fixed | One upload row per document type, each marked Ready to upload, Uploaded or Not added, plus "Other documents". Stored files have Download. |
| IE-004 | Student bulk import result | Partly fixed | Preview of the parsed rows before import. After import: added/failed summary, a table of imported rows or per-row results, all downloadable. The server returns only a count, so the website lists the rows it sent (server gap). |
| IE-005 | Parent/guardian actions | Fixed | Parent profile has Download, PDF, Share and WhatsApp (to the parent's number). Lists have the shared toolbar. |
| IE-006 | Academic records actions | Fixed (11 Dec) | View, Download and PDF on every academic list. Classes, sections and sessions now have Delete with a confirmation. Because the server's delete doesn't check for linked records, the website checks first and refuses with a clear message if anything is still linked: sections or students for a class; students or teacher assignments for a section; students or teacher assignments for a session. The current session can't be deleted. A server-side check is still recommended. |
| IE-007 | Teacher/manager documents by type | Fixed | Same per-type upload as IE-003 on teacher and staff forms. |
| IE-008 | Teacher details download | Fixed | Teacher and staff profiles have Download, PDF, Share and WhatsApp. |
| IE-009 | Salary structure actions | Fixed | View, Download, PDF and Share on structures and on "who is on which structure". Edit and Delete were already there. |
| IE-010 | Monthly salary download | Fixed | Monthly salary list exports the full filtered list. Payslips already had a server PDF. |
| IE-011 | Salary components | Fixed | View, Download, PDF, Share and WhatsApp. Sending runs through Share or WhatsApp from the admin's device. Components are school-wide (HRA, PF), not one person's pay. An in-app notification to one employee would need per-person notifications on the server. |
| IE-012 | Teacher bulk upload result | Fixed | Same preview, summary and per-row results table as IE-004. Teachers are created one row at a time, so each row's error is shown. |
| IE-013 | Timetable download | Fixed | Class and teacher weekly timetables have Download, PDF, Share and WhatsApp. They export day, time, subject, teacher or class, and room/note. |
| IE-014 | Online class link | Fixed | Copy link, Send link, WhatsApp and Notify (students and parents, with class, subject, time and link). |
| IE-015 | Monthly attendance report | Fixed | Per-student Present, Absent, Late (and Leave where supported) and **Not marked** counts, plus a percentage. Toolbar has Download, PDF and Share. |
| IE-016 | Attendance search | Fixed | Monthly report: search by name, GR or roll no. Student history: a school-wide name/GR search that fills in the class, section and student. |
| IE-017 | Wrong name on Student History | Fixed | History shows the chosen student's name, GR, class, roll no. and date range in a header and a Student column. The title is used in exports. |
| IE-018 | Incomplete monthly download | Fixed | The CSV includes every day, all status counts, Not marked, Days marked, %, a totals row and a key. It follows the search. A reliable download helper replaced the old link click. |
| IE-019 | Student leave download/notify | Fixed (11 Dec) | Download, PDF, Share and View on the leave list. New "Message family" action opens the parents' WhatsApp, SMS or e-mail with the leave dates, reason and status filled in and editable. It uses the guardians linked to the student. An in-app push to only that family still needs per-person notifications on the server. |
| IE-020 | Holiday list | Fixed | Download, PDF and Share, plus Notify (audience: all). |
| IE-021 | Homework actions | Fixed | View, Download, PDF and Share on the list. Attached files have Open and Download. |
| IE-022 | Study material | Fixed | Copy link, Send link and WhatsApp for link materials. Open and Download for file materials. |
| IE-023 | Offline exam actions | Fixed | Download, PDF and Share on the list, plus Notify (students and parents, with class, type, date and published state). |
| IE-024 | Grading scales | Fixed | Each scale's grade ranges are shown in full (View) and now have Download, PDF, Share and WhatsApp. Edit and Delete were already there. |
| IE-025 | Report card | Fixed | Each subject shows marks, pass mark, %, grade and result. The overall section shows marks, result and the exam cycle ("2 of 3 exams have results"), and lists exams without results. Download, PDF and Share export the whole card. Print and the server's per-exam PDF are still there. |
| IE-026 | Pass/fail display | Fixed (11 Dec) | Uses the rule the school confirmed on 11 Dec: a student passes an exam only if **every subject reaches its pass mark AND the overall percentage reaches the school's minimum**. The minimum comes from the school's grading scale on the server: the lowest grade marked Pass (for example, if D (40–59%) is the lowest Pass grade, 40% is needed). With no such scale, 33% is used. A Fail shows why: the subjects below their pass mark and/or the overall % against the minimum. The rule applies on the report card, the exam results table, its pass/fail counts and the CSV. No grace marks (confirmed 11 Dec; none exist in the code). **Promotion** (confirmed 11 Dec) depends only on the session's final exam: the latest exam named or typed "Final"/"Annual", or else the latest exam by date. The report card shows "Promoted / Not promoted (based on the final exam: …)" under the same pass rule. **Late counts as present** (confirmed 11 Dec): admin attendance already did this, and it is now labelled "Late (counts as present)". The student/parent web portal used to leave Late out of the percentage; it now counts it as present. **Absent** (confirmed 11 Dec): an absent paper scores 0, and the 0 counts in the total, but it is shown as "Absent (AB)", never as Fail. The exam result is "Absent (Absent in …)" unless a paper the student sat is below its pass mark, which makes it Fail and lists both. The results page counts Absent separately from Passed and Failed, and the CSV shows AB (0). Absent in the final exam means "Not promoted: absent in the final exam". The student/parent portal shows each paper's marks, with AB for absent papers, and an Absent badge. |
| IE-027 | Online exam actions | Fixed | Download, PDF and Share on the list, plus Notify (students and parents, with subject, class, window, duration, marks and pass mark). |
| IE-028 | Question Bank bulk builder | Partly fixed | "Add many questions" builder: see the details below. Other types need the server. |

### IE-028 bulk builder

**What the builder does:**
- Each card has its own type, subject, topic, marks, question and answer.
- Cards can be added, duplicated, removed and moved up or down.
- New cards copy the previous card's subject, topic and type.
- "Check all" shows each card's errors. "Save all" saves the cards one at a time.
- Saved cards lock and turn green, so pressing Save all again never saves a card twice.
- If the server rejects a card, that card shows the server's message.
- The question list now has a topic filter and a count.

**Added 11 Dec, after re-checking the PDF's Question Bank spec (sections 3.2 and 3.3):**
- **CSV bulk import:** "Download template" gives a CSV with one example of each supported type. "Choose CSV file" previews every row as Ready or with its own problems: unknown subject, bad answer, missing marks, or unsupported type. "Add to builder" turns the rows into cards to check before Save all. Unsupported types are listed and left out, never dropped silently.
- **Draft autosave:** unsaved cards are kept in this browser and offered back next time, with Keep or Discard draft.
- **Preview:** shows every unsaved card as students would see it, with the correct answer marked.
- **Bank list:** a new marks filter alongside subject, topic and search. Every saved question has a Duplicate action, which opens a copy to edit and save as a new question.
- **Already in place:** exam totals are checked against the exam's total marks when questions are copied in, and uploads check file type and size.

**Types offered:** the server stores single-answer multiple choice only (2–8 choices, exactly one correct). So the builder offers:
- MCQ.
- True/False, stored as an MCQ with True and False as the choices.
- Assertion–Reason, stored as an MCQ with the standard A–D options.

**Needs the server:** fill-in-the-blank, matching, ordering, VSA/SA/LA with model answer and rubric, case/passage-based, multiple correct answers, difficulty and class on a bank question.

## Update, 11 Dec 2026

**No new server changes:** `origin/main` has no new commits since 10 Dec, so the server gaps are unchanged.

**Website:**
- IE-006: safe Delete added.
- IE-011: marked fixed.
- IE-019: "Message family" added.

**Teacher (staff) app:** saving class attendance was broken; fixed on the app side (not built or committed yet).
- The app sent the list as form fields (`attendance[0][type]`), which the server's form reader doesn't turn back into a list. So nothing was saved, though the server replied "Data Stored Successfully". The app now sends the list as JSON text, which the server parses.
- Absent is sent as `"0"` (text), so the server's `or 1` doesn't turn it into Present.
- Dates are zero-padded (`2026-01-05`). The server rejected `2026-1-5`, so marking failed on the 1st–9th of a month and in January–September. The same padding was applied to the app's attendance lookups and leave requests.
- Still open: the app's "on leave" status is sent as `2`, which the server stores as **Late** (the server has no leave type). Recorded in the Nitish note.

## Bug found and worked around: Absent saved as Present

**What happened:** the server reads the attendance type as `int(body.get("type") or 1)`, so Absent (`0`) became Present (`1`).

**Workaround:** the website now sends the type as text (`"0"`), which the server keeps.

**Still wrong:**
- Absent marks saved from the website before this fix are stored as Present.
- The teacher app's attendance route has the same `or 1` pattern.

Both are in the Nitish note.

## Questions for the owner (needed before changing pass/fail or adding features)

1. ~~Pass rule~~ answered 11 Dec: both (each subject's pass mark and an overall %). Done.
2. **Grace marks:** are there any, and how many per subject or per exam?
3. **Absent:** count as 0 and fail (today's rule), or exclude the paper like "withheld"?
4. **Promotion:** should it require passing every exam in the session, or only the final exam?
5. **Board/curriculum and question types:** which types are required first (for example CBSE), and is multiple-correct MCQ needed?
6. **Written answers:** should VSA/SA/LA be teacher-marked in the website?
7. **Notifications:** should leave, salary and exam messages go to one family or employee (needs the server), or is a broadcast to the audience enough? Which channels: app only, or also SMS, email or WhatsApp?
8. **Attendance:** should "Late" count as present in the percentage (today it does)? Is a half day needed?

## Checks run

- **Type check:** `tsc --noEmit` passed with no errors.
- **Tests:** `vitest run` passed: 29 files, 248 tests on 11 Dec (237 on 10 Dec). This includes the new `tests/issue-resolution.test.tsx`, which covers table export, CSV, print escaping, WhatsApp links and the bulk builder (validation, conversion, duplicate/reorder, and no duplicate saves on retry).
- **Production build:** `next build` compiled successfully, run in a separate copy so the running dev server wasn't disturbed.
- **Browser check:** done on sample data with a local fake API; no real school data or accounts were used. No console errors. Screens checked:
  - Question Bank builder: errors, save and lock.
  - Monthly attendance report: search and toolbar.
  - Student history: school-wide search and header.
  - Report card page.
  - Class timetable: the toolbar exports 12 periods.

# Note for Nitish: final backend spec vs. what's live (1 Nov 2026)

From Vishal's side, read-only. I checked against the live OpenAPI on Render (639 paths) and `origin/main` at `42eaaee`.
Routes below are under `/api/v1/school-admin` unless shown. The spec's proposed paths (`/api/v1/school/...`)
differ from ours; **please keep the current `/school-admin/...` paths**, since the admin panel already calls them.

## 1. Spec vs. backend

| Spec item | State | Today |
| --- | --- | --- |
| Template CRUD | Partial | `GET/POST /certificate-templates`, `PATCH/DELETE /{id}`. Missing: **activate/deactivate** (no status field); a fixed list of **types** (Bonafide, Transfer, Character, Achievement, Experience; `template_type` is free text, default "general"); **placeholder validation**; **branding fields** (logo, signature, school name/address). |
| Generate certificate | Partial | `POST /certificates/issue` (student), `/certificates/issue-staff`. School ownership is checked (`_owned`, `_same_school`). The number is unique, and there's a verify token plus a QR URL. |
| Certificate PDF | **Defect** | `GET /certificates/{id}/pdf` prints `template.body_text` **raw**: placeholders like `{student_name}` aren't filled from the student/staff record or `data_json`. There's no logo, school name/address or signature. |
| History, re-download, revoke, verify | Exists | `GET /certificates?student_id&staff_id&status`, `GET /{id}`, `/{id}/pdf`, `POST /{id}/revoke`, `GET /public/certificates/verify/{token}` |
| Student ID card | Partial | `GET /students/{id}/id-card` returns JSON (ids only for class, section and session; `image`, `qr_code_url`). There's **no PDF/printable file** and **no bulk route**; the panel renders cards and loops for bulk. |
| Staff ID card | Partial | `GET /staff/{id}/id-card` returns JSON (`employee_id`, department, designation, `qr_code_url`). Same gaps: no PDF, no bulk. |
| Student reports | Partial | `/reports/students` has the total and status only. Missing: session/class/section counts, admission trends, attendance summaries, monthly attendance %. There are **no filters**. |
| Academic reports | Partial | `/reports/exams` has counts only; `/offline-exams/{id}/results` and `/summary` are per exam. Missing: class/subject analysis, grade distribution, trends. |
| Financial reports | Mostly exists | `/fees/collection-report?from_date&to_date&class_id` (`by_method`, items), `/fees/outstanding` (summary), `/reports/financial-summary`, income and expenses. Missing: overdue totals, monthly trend, class-wise summary. |
| Staff and payroll reports | Partial | `/reports/staff`, `/reports/teachers`, `/staff-attendance/reports` (with `by_month`), `/leave-balances`, `/payroll/summary?year`. Missing: leave statistics and department-wise payroll. |
| Transport reports | Partial | `/transport/reports/trips` (paged). Missing: route-wise allocation and utilisation (the panel counts these from `/student-transport-assignments`). |
| Super-admin analytics | Exists | `/super-admin/dashboard` (+ `/stats`, `/registrations?year`, `/subscriptions`, `/recent-activities`, `/recent-schools`, `/school-status`) and `/super-admin/reports/schools`, `/subscriptions`, `/bills` (`amount_sum`). Missing: a monthly revenue summary. |
| Report infrastructure | Missing | No date/session/class filters on most report routes, no CSV/PDF export routes. The panel exports CSV and prints in the browser today. |
| Security, tenant isolation, production | Not started | No cross-tenant tests found in `tests_offline`; see the known issues below. |

## 2. Contract the admin panel relies on (please don't break)

- **Certificates:**
  - `certificate-templates` items have `id, name, template_type, body_text`.
  - `issue` takes `{template_id, student_id, certificate_no?, data}`; `issue-staff` takes `{template_id, staff_id, certificate_no?, data}`.
  - Responses must include `id, certificate_no, status, verify_url, qr_verify_url, issued_at`.
  - `GET /certificates?status=` is used for the list; `/{id}/pdf` must return `application/pdf` with a Bearer token; `/{id}/revoke`.
- **ID cards:**
  - `students/{id}/id-card` fields: `admission_no, roll_number, class_section_id, session_year_id, first_name, last_name, image, qr_code_url, qr_verify_url, settings`.
  - The staff card: `employee_id, department, designation, …`.
  - `GET/PUT /id-card-settings {front_template, back_template, show_fields}`.
  - If you add PDF or bulk routes, please add them **next to** these JSON routes, not instead of them.
- **Reports page** (`/school/reports`) calls:
  - `/reports/students`, `/reports/staff`, `/reports/financial-summary`
  - `/fees/collection-report`, `/fees/outstanding`
  - `/staff-attendance/reports?from_date&to_date`, `/payroll/summary?year`
  - `/offline-exams` + `/{id}/results`, `/academics/attendances`, `/students`, `/staff`, `/teachers`, `/academics/leaves`, `/leave-types`
  - `/transport-routes`, `/vehicles`, `/transport-trips` (+ `/{id}/attendance`)

  New aggregate routes are welcome; please keep these shapes, and send me the new contract so I can switch over.
- **Lists:** `{items, total, page, page_size}`, max `page_size` 50. Errors: `{detail}` (string or a FastAPI list).

## 3. Known issues found so far

| # | Issue | Priority |
| --- | --- | --- |
| 1 | **Notifications go to whole roles.** `POST /fees/send-reminders` sends "balance for student #N" to every parent and student. Student-absence notices go to all parents, and leave decisions to all staff and teachers. Target the specific family or person. Nothing sends until Firebase credentials are set. | P0 before enabling FCM |
| 2 | **Migrations 0044/0045**: your report says they weren't applied on Neon, while the code using them is live (leave decisions, notification retry/idempotency, attachments, payroll). Please confirm or apply them. | P0 |
| 3 | **Backups only write a record** (`metadata_only`; "full pg_dump not wired"), and restore only records the request. There's no documented recovery procedure. | P1 |
| 4 | **School logos** are stored on the Next.js server's disk (`/api/school-logos`), which Netlify doesn't keep. A backend upload/serve route is needed. | P1 |
| 5 | **Custom domains**: `GET/PATCH /school-admin/domain` and `POST /domain/verify` don't exist (see `SCHOOL_DOMAINS_API_CONTRACT.md`). | P2 |
| 6 | **Attendance**: the generic PATCH refuses `attendances`; there's no lock/unlock, no Leave status, and no date/class filters on `/academics/attendances` (the panel reads every page). | P1 |
| 7 | **No PATCH** for `/transport-stops/{id}`, `/student-transport-assignments/{id}`, `/fee-concessions/{id}` (admins must delete and re-add). | P2 |
| 8 | **Student `user_id`**: it's in `StudentOut` now. Please keep it in list items too; leave and messaging rely on it. | P2 |
| 9 | **`admin-web` was deleted on `main`** twice (`b1258e9`, `ce89003`). Netlify builds from `admin-web`, so please pull before pushing, and don't delete it. | P0 process |
| 10 | Leave PATCH now refuses status changes (good). The panel uses `/leaves/{id}/approve|reject|cancel`; that fix is ready but not yet pushed by Vishal. | — |

---

## Student sign-in with the admission number (requested by the owner, 1 Dec 2026)

**Today** `POST /api/student/login` (`app/services/mobile_auth.py::login_student`) matches the `gr_number` field against `users.email` only.
- The apps label that field "GR Number", and schools hand out the admission number.
- A student admitted without an email gets a private placeholder email (`_placeholder_student_email`), so that student **cannot sign in at all**.

**Change wanted:** match the identifier against the student's **admission number first, then the email**, within the school. Nothing else changes: same route, same form fields, same response.

```python
# app/services/mobile_auth.py
from sqlalchemy import func, select

def login_student(central, school_db, school, gr_number, password, fcm_id):
    identifier = (gr_number or "").strip()
    student = school_db.scalar(
        select(Student).where(
            Student.school_id == school.id,
            Student.deleted_at.is_(None),
            func.lower(Student.admission_no) == identifier.lower(),
        )
    )
    user = school_db.get(User, student.user_id) if student is not None else None
    if user is None:  # fall back to the email, as today
        user = school_db.scalar(
            select(User).where(func.lower(User.email) == identifier.lower(), User.school_id == school.id)
        )
        student = None if user is None else school_db.scalar(
            select(Student).where(
                Student.user_id == user.id,
                Student.school_id == school.id,
                Student.deleted_at.is_(None),
            )
        )
    # ...the rest unchanged: password check, deleted/session-year/status checks, token, resource
```

**Notes:**
- Admission numbers are unique per school (`_assert_admission_no_unique`), so the lookup is unambiguous within `school.id`.
- **Tests:**
  - log in with the admission number;
  - log in with the email (as today);
  - an admission number from another school is refused;
  - a deleted student is refused.
- **Same file, small:** `app/api/mobile.py` rejects school codes that aren't `isalnum()`, but the admin side allows `-` and `_` (`_normalize_code`). Please accept `[A-Za-z0-9_-]` there, or stop allowing them in codes.
- **Frontend:** once this is deployed, the admin panel switches its wording with one flag (`STUDENT_LOGIN_BY_ADMISSION_NO` in `components/school/appSignIn.tsx`), so the student profile and admission message then show "school code + admission number". The portal field already says "GR number or email". The app's field is already "GR Number". No app rebuild is needed.

## Parent password (still open)

There is no route to set a parent's password (only `POST /school-admin/students/{id}/reset-password` for students). Please add `POST /school-admin/parents/{id}/reset-password` with the same body, `{password}`, min 8. The panel will add a "Reset password" action on the Parents page.

## Parent app: "Child's account is not active" for every parent (8 Dec 2026)

**What parents see:** they sign in fine, then the home screen shows "Child's account is not active currently". Nothing else loads.

**Why:** the parent login (`login_parent` → `guardian_user_resource`) sends each child with `"id": <the child's user id>` (`student_user_resource` uses `user.id`). The app sends that id back as `child_id`. Two lookups disagree with that:

1. **`app/api/student_reads.py`, `_guardian_child`:** matches `Student.id == child_id` (the students-table id, not the user id). It also only checks the old `Student.guardian_id` link, not `student_guardians`. The app's first call is `GET /parent/school-settings?child_id=`, so the whole parent home fails with code 115. The same helper is used by `/parent/attendance`, `/parent/subjects`, `/parent/announcements` and `/parent/get-exam-list`.
2. **`/parent/get-data`, same file:** lists children only through `Student.guardian_id`. Parents linked through `student_guardians` get an empty list after a refresh, although login found their children.

`mobile_portal.resolve_child_for_guardian` (used by `/parent/timetable`, `/parent/assignments`, `/parent/fees` and others) already gets this right. It accepts either id and uses `guardian_children()`, which checks both links.

**Fix (suggested):** make `_guardian_child` use the same rule, and make `/parent/get-data` use `guardian_children()`:

```python
from app.services.mobile_portal import guardian_children

def _guardian_child(db, guardian, child_id):
    if child_id is None:
        return None
    for child in guardian_children(db, guardian, guardian.school_id):
        if child.id == child_id or child.user_id == child_id:
            return child
    return None
```

In `parent_get_data`, take `guardian_children(db, user, school.id)` and keep the session-year filter.

**Check:** sign in as a parent whose child was added from the admin panel. `GET /parent/school-settings?child_id=<id from login>` returns 200, and the app home then shows the child.


## Issue analysis follow-ups (10 Dec 2026)

These came up while fixing the 28-item issue list (`admin-web/docs/ISSUE_RESOLUTION_REPORT.md`). The website works around what it can; these need the server.

### 1. Absent attendance is saved as Present (data bug, please fix first)

- **Admin route:** `school_academics.create_attendance` does `kind = int(body.get("type") or 1)`. `0` (absent) is falsy, so it becomes `1` (present). The website now sends `"0"` as a string, which survives, but every Absent marked from the website before 10 Dec is stored as Present.
- **Teacher app:** `mobile_teacher_staff_compat.py` (around line 829) has the same `int(rec.get("type") or rec.get("status") or 1)`, so the teacher app's Absent marks are affected too.
- **Fix:** read the value without `or`, e.g. `raw = body.get("type"); kind = 1 if raw is None or raw == "" else int(raw)`. Then decide with the school whether to correct past records. They can't be told apart from real Present marks, so that's a school decision.

### 1b. Teacher app class attendance was never saved (found 11 Dec)

`POST /teacher/submit-attendance` (`teacher_staff_flutter._body` → `mobile_teacher_staff_compat.submit_attendance`) reads `body["attendance"]` as one field.

**What went wrong:**
- **The list was never read.** The app (Dio `FormData`) sent the list as `attendance[0][student_id]`, `attendance[0][type]` and so on. `_body` keeps those keys flat, so `attendance` was missing, nothing was saved, and the route still returned "Data Stored Successfully".
- **Unpadded dates failed.** `date.fromisoformat` rejects dates like `2026-1-5`, which the app sent for the 1st–9th of a month and for January–September.

**What I changed in the app** (11 Dec, not yet released):
- It sends `attendance` as one JSON text field, with each `type` as text (`"0"`), so the Absent problem in item 1 doesn't hit it either.
- It sends zero-padded dates.

**Suggested server changes, so older app builds also work:**
- Accept the bracket keys too.
- Parse dates leniently.
- Return an error instead of success when nothing was saved.

**Leave status mismatch:** the app's "on leave" status is sent as `2`, which the server stores as **Late** (`2 = late`). The server has no leave type for attendance, so it needs one, or the app needs to know what to send for leave.

### 2. Attendance written with the students-table id, read with the user id

The admin route and the teacher app save `Attendance.student_id = Student.id`. The student and parent apps read it with `_attendance_bundle(db, student.user_id, …)` (`student_reads.py`, lines 791 and 897), which filters `Attendance.student_id == student_user_id`. Unless the two ids happen to match, students and parents don't see attendance marked by the school. Read with `student.id` (and `child.id`) instead.

### 3. Deleting classes, sections and sessions doesn't check linked records

`DELETE /school-admin/academics/{resource}/{id}` soft-deletes `classes`, `sections`, `class-sections` and `sessions` without checking for students, timetable periods, exams or fees that still use them. The website therefore keeps activate/deactivate only for these (IE-006). Suggested: return 409 with a clear message when a linked active record exists.

### 4. Notifications can only be broadcast

`POST /school-admin/notifications` takes `audience` (`all`, `students`, `parents`, `teachers`, `staff`) only. These items need a message to one family or one employee, or to one class:
- Student leave approved or rejected (IE-019).
- Salary or payslip sent to an employee (IE-011).
- Exam notices for one class (IE-023/027).

Suggested: optional `user_ids: int[]` and/or `class_section_ids: int[]` on the same route.

### 5. Student import doesn't return what it created

`POST /school-admin/students/import` returns only `{created}`. Staff import returns `{created, items}`. Returning `items` (id, admission no., name, class/section) and per-row errors for students too would let the import summary show the server's own records (IE-004).

### 6. Question bank stores single-answer MCQ only

`question_bank_questions.question_type` is always `"mcq"`, and `_validate_qb_choices` needs 2–8 choices with exactly one correct. The website's bulk builder (IE-028) offers MCQ, True/False and Assertion–Reason, which all fit that shape. These need the server:
- Fill-in-the-blank: accepted answers.
- Matching: pairs.
- Ordering: the correct order.
- VSA/SA/LA: model answer, rubric, manual marking.
- Case/passage-based: a passage with sub-questions.
- Multiple-correct MCQ.
- `difficulty` and `class_id` on a bank question.

Also useful: a bulk create (`POST /school-admin/question-bank/bulk` with per-item results), so a batch can't half-save.

### 8. Pass rule confirmed by the school (11 Dec): subject pass marks AND overall %

The school confirmed that a student passes an exam only if:
- every subject is at or above that paper's `passing_marks`, **and**
- the overall percentage is at least the school's minimum.

**What the server does now:** `process_results` only checks the first rule (`overall_pass = passed_all`). So the stored `passed`, the summary's `passed_count`/`failed_count`, the report-card PDF, and the student and parent apps can still show Pass for a student whose overall % is too low.

**What the admin website does:** it applies both rules. The minimum is taken from the grading scale: the lowest band with `is_pass = 1` in the default scale, or 33% when there is none.

**Suggested server change:** in `process_results`, set `overall_pass = passed_all and percentage >= min_pass`, where `min_pass` is the lowest `is_pass` band's `min_percent` of the school's default grading scale (or 33). Or add an explicit `overall_pass_percent` setting per school or exam, and the website will switch to it.

Also confirmed by the school on 11 Dec:
- **No grace marks.**
- **Promotion is based only on the final exam.** The website picks the exam named or typed Final/Annual, or else the latest exam by date. If the server gets a promotion feature, please add an explicit "final exam" flag per session, and use that exam's result under the rule above.
- **Late counts as present** in attendance percentages. Please check that the student/parent app attendance % and any server summaries count type 2 (Late) as present.

- **Absent:** the paper scores 0 and counts in the total (as the server does now), but it should be shown as "Absent (AB)", not Fail. An exam where the student was only absent (no paper they sat failed) is "Absent", not "Fail". Please consider storing a result status (pass / fail / absent) next to `passed`, and showing AB on the report-card PDF and in the apps. Absent in the final exam = not promoted.

### 7. Pass/fail when every subject is withheld

`process_results` sets `overall_pass = 0` when `total_max == 0` (all subjects withheld), so the student shows as failed. The website now shows "No result" in that case. Storing `passed = NULL` there would be clearer for the apps too. The pass rule itself (every included subject at or above its pass mark; absent counts as 0) is waiting on the school's decision on grace marks, absent handling and overall-percentage rules.

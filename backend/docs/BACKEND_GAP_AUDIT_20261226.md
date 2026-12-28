# Backend gap audit, 26 December 2026

Branch `ci/jenkins-pipeline`. Only `backend/` changed. No migration was needed.
Existing paths and response fields are unchanged; everything below is additive unless marked **behaviour**.

## New and changed APIs for the frontend

All `/api/v1/school-admin/...` routes use the usual login and `X-Branch-Id`.

### Attendance (D-3)

| Call | Notes |
|---|---|
| `GET /academics/attendances` | New filters: `class_section_id`, `class_id`, `session_year_id`, `student_id`, `from_date`, `to_date`. Rows now include `student_name`, `admission_no`, `roll_number`, `class_section_id`, `session_year_id`, `status` (`present`/`absent`/`late`). Page size is still 50 at most. |
| `PATCH /academics/attendances/{id}` | Body: `type` (0 absent, 1 present, 2 late) and/or `remark`. Anything else is 422. |
| `GET /attendance-locks` | Active locks. Filters: `class_section_id`, `from_date`, `to_date`. |
| `POST /attendance-locks` | `{class_section_id, date, session_year_id?, reason?}` returns `{id, class_section_id, date, locked, ...}`. Repeating it returns the same lock. |
| `DELETE /attendance-locks/{id}` | Unlocks. |

A locked class and date answers 409 to marking and correcting, in the panel and in the teacher app.

### Files and logos

| Call | Notes |
|---|---|
| `GET /homework/{id}/attachments/{index}` | Uploaded file at that position (from 0) in `attachments`. Only entries with `stored: true` have a file. |
| `GET /homework-submissions/{id}/attachments/{index}` | Same, for a submission. |
| `POST /api/school-logos` | Multipart `file`; same rules and `{logo}` answer as the Next.js route (D-1). No login, 20 per hour per IP address. |
| `GET /api/school-logos/{name}` | Serves the logo. The host that receives `/api/school-logos/...` must pass it to the backend. |

All of these need `DOCUMENT_STORAGE_*` to be configured; without it they answer 503.

### Notifications (D-7)

`POST /notifications` also accepts `user_ids` and `class_section_ids`. With `class_section_ids`, `audience` may be `students`, `parents` or `all`. `POST /fees/send-reminders` is now safe to wire: each notice goes only to that student and their guardians.

### Extra response fields

- Offline exam results: `result_status` (`pass`, `fail`, `absent`, `withheld`). Class summary: `withheld_count`.
- `GET /reports/teachers`: `total_teachers`.
- Dashboard `attendance_today`: `late`.

## Behaviour changes to know about

- Late students count as present, not absent, on the dashboard.
- A teacher can submit attendance only for class sections they are assigned to.
- Staff-app payroll list, fee payments and staff attendance need the School Admin role. Student leave needs Teacher or School Admin. Other staff see and update the status of their own tasks only.
- A medium, subject or session that is still in use can no longer be deleted (409).
- A branch-limited admin sees and changes only records of their branches, on every school-admin route.
- Old role-wide absence, leave and fee notices are hidden from app feeds.

## Coverage matrix

| Module | Frontend requirement | Backend status found | Action taken | Test status |
|---|---|---|---|---|
| Payments | Confirm Razorpay payment, webhooks | Crashed with 500 | Fixed audit writing | Pass |
| School isolation | Own school's data only | Correct | None | Pass |
| Branch isolation | Limited admins stay in their branches | Many routes unfiltered | Enforced per request | Pass |
| Permissions | Four admin roles | Panel correct; staff app open | Staff-app role checks added | Pass |
| Students and staff | Add, edit, import | Imported siblings hidden from parents | Guardian link added on import | Pass |
| Attendance | Filter, correct, lock | Missing | Implemented | Pass |
| Sessions and classes | Safe delete | Medium, subject, session unguarded | Guards added | Pass |
| Fees and invoices | Collect, receipts, reminders | Reminders reached newest assignments only | Fixed | Pass |
| Exams and results | Pass, fail, absent, withheld | Withheld shown as failed | Status added | Pass |
| Homework | Download files | Missing; editing lost files | Implemented, fixed | Pass |
| Timetable | Clash checks | Correct | None | Pass |
| Transport | Routes, stops, assignments, trips | Correct | None | Pass |
| Library | No page | No backend | None; not a gap | n/a |
| Payroll | Runs, payslips | Staff app had no payslip PDF | Implemented | Pass |
| Notifications | Right people only | Every user saw everything | Targeting rebuilt | Pass |
| Reports | Teacher count | Counted all staff | Fixed | Pass |
| Logos | Permanent storage | Missing | Implemented | Pass |
| Error responses | Safe messages | SQL and values exposed on database errors | Generic message | Pass |
| Student website | Sliders, class teachers | 501 | Implemented | Pass |

## Test results

Local only: disposable PostgreSQL 18 and offline tests. This does not show production readiness.

| Run | Passed | Failed | Skipped |
|---|---|---|---|
| PostgreSQL suite before the changes | 881 | 18 | 3 |
| PostgreSQL suite after the changes | 913 | 0 | 3 |
| Branch isolation tests rerun with the new salary test | 6 | 0 | 0 |
| Offline suite | 505 | 0 | 0 |

The 3 skipped tests run only on Windows; they pass there.

## Not done, and why

- **Attendance "Leave" status:** needs an owner decision and a schema change.
- **Question types beyond single choice, difficulty, grace marks, written answers:** need owner decisions and schema changes.
- **Certificate template activate/deactivate:** needs a new status column.
- **Real database backup and restore (D-5):** needs a server that can run `pg_dump` and somewhere to keep the files.
- **Online school-fee payment by parents:** needs each school's gateway credentials.
- **Push notifications, email, file storage:** need Firebase, SMTP and storage settings on the server.
- **WhatsApp, Stripe and GPS live tracking:** still answer 501; they need provider accounts or a tracking design.
- **`GET /api/system-settings` (student website branding):** an existing test records it as deliberately not ported.
- **Report totals by class, subject or month (D-6):** optional in the frontend checklist.
- **Fee reminders are sent once per assignment, ever:** repeat reminders need an owner decision.

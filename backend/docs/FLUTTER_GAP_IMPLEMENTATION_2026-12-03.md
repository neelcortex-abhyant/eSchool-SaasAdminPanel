# Flutter Backend API Gap Implementation — 2026-12-03

## Scope

Backend-only implementation of Teacher/Staff/Driver Flutter Laravel paths and remaining Student/Parent adapters identified in `COMPLETE_BACKEND_API_AUDIT_STUDENT_STAFF_2026-12-03.md`.

- WRITE: `eSchool-SaasAdminPanel/backend/` only
- No Flutter edits, no commit/push/deploy, no production DB mutations, no schema migrations

## Architecture

1. Service adapters: `app/services/mobile_teacher_staff_compat.py`
2. Route layer: `app/api/teacher_staff_flutter.py`
3. Registered in `app/main.py` **before** `stub_router`
4. Student/Parent gaps largely already in `mobile_portal.py` / `mobile_flutter_compat.py`; diaries GET wired to real diary listing

## Decision: `POST /api/parent/add-fees-transaction`

Declared in Flutter constants but unused by live repository calls (audit). **Not implemented** as a duplicate payment endpoint. Manual + gateway-unavailable paths remain the supported fee payment surface.

## Honest blockers (not fabricated)

| Area | Status | Reason |
|---|---|---|
| Gateway fee pay (`/parent/fees/*/pay`) | Explicit unavailable | No school-configured fee gateway credentials for Flutter; returns documented unavailable envelope |
| Forgot-password email + single-use tokens | Partial | Schema has `users.reset_request` only — no reset-token table / SMTP wire-up. Requests recorded; responses do **not** claim email delivery |
| Payroll slip PDF | 422 unavailable | No PDF generator configured for staff payslips |
| QR geo fencing | Partial | Punch uses configured token + staff identity; advanced geo schema incomplete |
| Driver trip start/end | Real when trip assigned | Requires existing `transport_trips` row for the authenticated driver |

## Security notes

- Teacher routes: `require_teacher_user` (Teacher role + Staff row)
- Staff/driver routes: `require_staff_user`
- Profile updates allowlist fields only (no role/school_id mutation)
- Leave approve blocks self-approval; student leave status checks student ownership
- Driver trip actions validate assigned `driver_staff_id`
- `GET /api/diaries`: student → own only; parent → linked child only (missing id denied); Teacher/School Admin → school-wide; Driver/other denied
- `POST /api/staff/payroll-create`: Spatie `School Admin` only (aligned with admin `fees.manage` payroll gate)

## Tests

- Offline: `tests_offline/test_teacher_staff_flutter_routes.py`, `tests_offline/test_mobile_teacher_staff_compat_unit.py`
- Integration: `tests/test_teacher_staff_flutter_integration.py` (requires reachable isolated Postgres/Neon test DB)

## Files touched (primary)

- `app/services/mobile_teacher_staff_compat.py` (new/expanded)
- `app/api/teacher_staff_flutter.py` (new)
- `app/main.py` (router include)
- `app/api/mobile_portal.py` (diaries list)
- `app/api/student_reads.py` / `app/services/mobile_portal.py` (forgot-password honesty)
- Tests + this doc

## Endpoint coverage (implemented vs stub)

| Feature | Method + Path | Before | After |
|---|---|---|---|
| Lessons | GET/POST `/api/teacher/get-lesson`, `create/update/delete-lesson` | 501 | Real (StudyMaterial) |
| Topics | GET/POST `/api/teacher/get-topic`, `create/update/delete-topic` | 501 | Real |
| Assignments | GET/POST `/api/teacher/get-assignment*`, create/update/delete + submissions | 501 | Real (Homework) |
| Attendance | GET/POST `/api/teacher/get-attendance`, `submit-attendance` | 501 | Real |
| Academics | GET `/api/teacher/subjects`, `teacher_timetable`, `student-list`, `class-detail` | 501 | Real |
| Exams | GET `/api/teacher/get-exam-list`, POST `submit-exam-marks/subject` | 501 | Real |
| Online classes | `/api/teacher/online-classes*` | 501 | Real (OnlineClass) |
| Profile | POST `/api/update-profile` | 501 | Real (allowlisted) |
| Payroll | `/api/staff/my-payroll`, `payroll-*`, `allowances-deductions` | 501 | Real / honest 422 slip |
| QR | `/api/staff/qr-attendance/*` | 501 | Real |
| Tasks | `/api/staff/tasks*` + `users-role-wise` | 501 | Real |
| Staff attendance | `staff-attendance`, store, self attendance | 501 | Real |
| Leave (staff) | leave-request / leave-approve | Already real in stubs | Preserved |
| Student leave (staff) | `student-leave`, update-status | 501 | Real |
| Driver | `/api/driver-helpr/*` | 501 | Real ERP wrap |
| Announcements | teacher/staff get/send/update/delete | 501 | Real |
| Diaries | GET `/api/diaries` + teacher diary CRUD | empty/501 | Real |
| Staff misc | roles, users, staffs, get-fees, fees-paid-list, student attendance, id-card, offline results | 501 | Real / honest 422 PDF |
| Gateway fees | parent fee pay | 501 | Documented unavailable |
| Forgot password | student/parent | partial | Request flag; no fake email |

## Git

- Branch: `main`
- HEAD: `09d517df8d80966520669c28c8c3cba1331d8d61` (unchanged; no commit)
- Unrelated dirty: workspace file preserved

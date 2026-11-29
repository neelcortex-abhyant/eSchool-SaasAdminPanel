# Student & parent portal (`/student`)

The website version of the InstituteEra Student app, at `instituteera.com/student`.
It uses only Nitish's existing mobile API (`/api/...`), the same routes the app uses. There's no new backend.

## Sign-in

| Who | Fields | Backend |
| --- | --- | --- |
| Student | School code, GR number **or email**, password | `POST /api/student/login` (form fields `school_code`, `gr_number`, `password`) |
| Parent | School code, email, password | `POST /api/parent/login` (`school_code`, `email`, `password`) |

**How sign-in behaves:**
- The school code is sent in capitals. The backend accepts only letters and numbers, so a code with a dash can't sign in.
- Each later call sends `Authorization: Bearer <token>` and `school-code: <code>`.
- The session is kept in `localStorage` (`v1_portal_session`), separate from the admin panel's. It survives a refresh, a new tab and a browser restart.
- A token the server refuses (`Unauthenticated.`) ends the session and opens `/student?expired=1&next=…`.
- Sign-in has a 45 s limit and other calls 60 s, with a "server may be starting up" message.
- Only one request is sent per submit.
- The sign-in guard in `middleware.ts` leaves `/student/*` open, because the portal guards itself.

**Accounts:** the school admin admits the student (Students → Students admission) and sets their password (Students → Reset password). Today the backend matches the student field against the student's **email**, not the admission number (see Nitish note 1).

## Sections

| Section | Student route | Parent route (`child_id`) | State today |
| --- | --- | --- | --- |
| Home | attendance + announcements | same | Works |
| Attendance | `/student/attendance?month&year` | `/parent/attendance` | Works |
| Timetable | `/student/timetable` | `/parent/timetable` | **Coming soon**: student route is a placeholder (always empty), parent route not ported |
| Homework | `/student/homework` | — | Student works; parent **coming soon** (no parent route) |
| Exams | `/student/get-exam-list` | `/parent/get-exam-list` | Works (list only; results not yet) |
| Subjects | `/student/subjects` | `/parent/subjects` | Works |
| Announcements | `/student/announcements` | `/parent/announcements` | Works, paged |
| Fees | `/student/fees/balance`, `/student/fees/payments` | — | Student works (installments, payments); parent **coming soon** (no parent fee route) |

Any route that answers `code: 501` ("Route not yet ported") shows a "Coming soon" panel instead of an error. The screen then starts working when Nitish ports it, with no frontend change.

## Files

**Client and screens:**
- `lib/portal/api.ts`: client, session, shapes
- `components/portal/PortalLogin.tsx`
- `components/portal/PortalShell.tsx`: header, child picker, menu, session checks
- `components/portal/sections.tsx`
- `app/student/page.tsx`: sign-in
- `app/student/(portal)/*/page.tsx`
- styles: `.portal-*` in `app/globals.css`

**Tests:**
- unit tests: `tests/student-portal.test.tsx`
- browser walkthrough: `qa/student-portal.mjs` (screenshots in `docs/qa-screenshots/student-portal/`)

## For Nitish

1. **Student login by GR number:** `/api/student/login` matches `gr_number` against `users.email`. Admissions from the admin panel store the student's real email there, so the admission number doesn't work. Please also match `students.admission_no`.
2. **Parent routes for fees, homework and timetable** (e.g. `/parent/fees/balance?child_id=`). Needed for those parent sections.
3. **`/student/timetable` and `/student/assignments`** always return an empty list; they need real data.
4. **School codes with `-` or `_`:** the admin side allows them, but mobile login rejects anything that isn't a letter or number.

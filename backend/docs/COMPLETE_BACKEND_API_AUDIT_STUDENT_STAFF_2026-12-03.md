# COMPLETE BACKEND API AUDIT — eSchool SaaS

**Student App + Staff App | AUDIT ONLY | NO IMPLEMENTATION**

| Field | Value |
|-------|-------|
| Date | 2026-12-03 |
| Deployed / HEAD context | `09d517df8d80966520669c28c8c3cba1331d8d61` |
| Branch | `main` |
| Mode | Read / search / route-trace only |
| Production API | `https://api.instituteera.com` |

---

## A. Workspace verification

| Path | Status |
|------|--------|
| `eSchool-SaasAdminPanel/backend/` | **OK** — source of truth |
| `eSchool-SaasAppCode/e-school-saas/e-school-saas/` | **OK** — Student/Parent Flutter (READ-ONLY) |
| `eSchool-SaasAppCode/eschool-saas-staff/eschool-saas-staff/` | **OK** — Staff/Teacher Flutter (READ-ONLY) |

| Git | Value |
|-----|--------|
| Branch | `main` (tracking `origin/main`) |
| HEAD | `09d517d` — `fix(api): student teachers endpoint auth and SubjectTeacher shape` |
| Working tree at audit | Only unrelated local dirty file: `eschool/eSchool-SaasAdminPanel.code-workspace` |
| Backend route methods registered | **868** total; **360** non-`/api/v1` Flutter-style paths |

**Important:** Checked-in Student Flutter default base URL is still vendor `https://eschool-saas.wrteam.me/api/` unless overridden. HostDzire production is `https://api.instituteera.com/api/`.

---

## B. Student application discovery

| Metric | Count |
|--------|------:|
| `*Screen.dart` under `lib/ui/screens/` | **69** |
| Repositories under `lib/data/repositories/` | **31** |
| Static API path constants in `lib/utils/api.dart` | **~110** |
| Distinct live repo call paths inventoried | **~108** method+path pairs |
| HTTP helpers | `get` / `post` / `postRaw` / `download` only (no PUT/PATCH/DELETE) |

### B.1 Auth headers (authenticated calls)

- `Authorization: Bearer <token>`
- `school-code: <code>`
- `Accept: application/json`

### B.2 Student/Parent API inventory by domain

#### Auth & account

| Feature | Method | Path | Source (representative) | Auth |
|---------|--------|------|-------------------------|------|
| Student login | POST | `/api/student/login` | `authRepository.dart` | No |
| Parent login | POST | `/api/parent/login` | `authRepository.dart` | No |
| Student forgot password | POST | `/api/student/forgot-password` | `authRepository.dart` | No |
| Parent forgot password | POST | `/api/forgot-password` | `authRepository.dart` | No |
| Change password | POST | `/api/change-password` | `authRepository.dart` | Yes |
| Logout | POST | `/api/logout` | `authRepository.dart` | Yes |
| Parent refresh | GET | `/api/parent/get-data` | `authRepository.dart` | Yes |

#### Settings / CMS / shared

| Feature | Method | Path | Source | Auth |
|---------|--------|------|--------|------|
| App settings | GET | `/api/settings` | `systemInfoRepository.dart` | No |
| School CMS settings | GET | `/api/school-settings` | `systemInfoRepository.dart` | Yes |
| Student school config | GET | `/api/student/school-settings` | `schoolRepository.dart` | Yes |
| Parent school config | GET | `/api/parent/school-settings` | `schoolRepository.dart` | Yes |
| School details | GET | `/api/school-details` | `schoolDetailsRepository.dart` | Yes |
| Holidays | GET | `/api/holidays` | `systemInfoRepository.dart` | Yes |
| Languages | GET | `/api/get-languages` | `localizationRepository.dart` | No |
| Language labels | POST | `/api/set-languages` | `localizationRepository.dart` | No |
| Gallery | GET | `/api/gallery` | `schoolRepository.dart` | Yes |
| Session years | GET | `/api/session-years` | `schoolRepository.dart` | Yes |
| Semesters | GET | `/api/semester` | `semesterRepository.dart` | Yes |
| Student sliders | GET | `/api/student/sliders` | `schoolRepository.dart` | Yes |
| Parent sliders | GET | `/api/parent/sliders` | `schoolRepository.dart` | Yes |
| Notifications | GET | `/api/notifications` | `notificationRepository.dart` | Yes |

#### Student academics

| Feature | Method | Path | Source | Auth |
|---------|--------|------|--------|------|
| Subjects | GET | `/api/student/subjects` | `studentRepository.dart` | Yes |
| Class subjects | GET | `/api/student/class-subjects` | `classRepository.dart` | Yes |
| Select electives | POST | `/api/student/select-subjects` | `studentRepository.dart` | Yes |
| Guardian details | GET | `/api/student/guradian-details` | `studentRepository.dart` | Yes |
| Timetable | GET | `/api/student/timetable` or `/api/parent/timetable` | `studentRepository.dart` | Yes |
| Exam marks | GET | `/api/student/exam-marks` or `/api/parent/exam-marks` | `studentRepository.dart` | Yes |
| Attendance | GET | `/api/student/attendance` or `/api/parent/attendance` | `studentRepository.dart` | Yes |
| Exam list | GET | `/api/student/get-exam-list` or parent twin | `studentRepository.dart` | Yes |
| Exam details | GET | `/api/student/get-exam-details` or parent twin | `studentRepository.dart` | Yes |
| Profile | GET | `/api/student/get-profile-data` or `/api/parent/get-child-profile-data` | `studentRepository.dart` | Yes |
| ID card | GET | `/api/student/id-card` | `studentRepository.dart` | Yes |
| Lessons | GET | `/api/student/lessons` or `/api/parent/lessons` | `subjectRepository.dart` | Yes |
| Lesson topics | GET | `/api/student/lesson-topics` or parent twin | `subjectRepository.dart` | Yes |
| Assignments | GET | `/api/student/assignments` or parent twin | `assignmentRepository.dart` | Yes |
| Submit assignment | POST | `/api/student/submit-assignment` | `assignmentRepository.dart` | Yes |
| Delete submission | POST | `/api/student/delete-assignment-submission` | `assignmentRepository.dart` | Yes |
| Announcements | GET | `/api/student/announcements` or parent twin | `announcementRepository.dart` | Yes |
| Parent subjects | GET | `/api/parent/subjects` | `parentRepository.dart` | Yes |
| Teachers | GET | `/api/teachers?student_id=` | `parentRepository.dart` | Yes |
| Subject report | GET | `/api/student/report` | `subjectWiseReportRepository.dart` | Yes |

#### Online exams & reports

| Feature | Method | Path | Source |
|---------|--------|------|--------|
| Online exam list | GET | `/api/student/get-online-exam-list` or parent | `onlineExamRepository.dart` |
| Questions | GET | `/api/student/get-online-exam-questions` | `onlineExamRepository.dart` |
| Submit answers | POST | `/api/student/submit-online-exam-answers` | `onlineExamRepository.dart` |
| Result list/detail/report | GET | student/parent online-exam result paths | `resultRepository.dart` / `reportRepository.dart` |
| Result PDF | GET | `/api/student-exan-result-pdf` *(typo in FE path)* | `resultRepository.dart` |
| Assignment report | GET | student/parent get-assignments-report | `reportRepository.dart` |

#### Fees & payments (mostly parent)

| Feature | Method | Path | Source |
|---------|--------|------|--------|
| Child fees | GET | `/api/parent/fees` | `feeRepository.dart` |
| Pay compulsory/optional | POST | `/api/parent/fees/compulsory/pay`, `.../optional/pay` | `feeRepository.dart` |
| Manual pay | POST | `/api/parent/fees/manual/compulsory/pay`, `.../optional/pay` | `feeRepository.dart` |
| Fee transactions | GET | `/api/parent/fees/fees-transactions` | `feeRepository.dart` |
| Tx receipt | GET | `/api/parent/fees/transaction-receipt` | `feeRepository.dart` |
| Fee receipt PDF | GET | `/api/parent/fees/receipt` | `feeRepository.dart` |
| Store fees / fail tx | POST | `/api/parent/store-fees`, `/api/parent/fail-payment-transaction` | fees/transport repos |
| Confirm / transactions | GET | `/api/payment-confirmation`, `/api/payment-transactions` | `paymentRepository.dart` |
| Legacy add-fees-transaction | POST | `/api/parent/add-fees-transaction` | Constant only; **commented / unused live** |

#### Chat / leave / certificates / diary / transport

| Feature | Method | Path | Source |
|---------|--------|------|--------|
| Chat users/history/messages | GET/POST | `/api/users`, `/api/users/chat/history`, `/api/message`, read/delete | `chatRepository.dart` |
| Leave settings | GET | `/api/leave-settings` | `studentLeaveRepository.dart` |
| Student leave CRUD (parent) | GET/POST | `/api/parent/student/leave`, `.../cancel` | `studentLeaveRepository.dart` |
| Certificates | POST | `/api/certificate/assign`, `/api/certificate/generate` | `certificateRepository.dart` |
| Diaries / categories | GET | `/api/diaries`, diary-categories | `diaryRepository.dart` |
| Student details | GET | `/api/student-details` | `studentDetailsRepository.dart` |
| Transport stack | GET/POST | pickup-points, shifts, fees, payments, dashboard, plans, stops, live-route, live-tracking/link, attendance-list, requests, receipt, trip-reports | transport repos |

### B.3 Student mock / hardcoded inventory

| Finding | Verdict |
|---------|---------|
| `mock` / `hardcoded` / `dummy` / `fake` API substitutes | **None found** in repositories |
| Empty `fromJson({})` | Local clear after logout / UI empty state — **not** fake APIs |
| `Api.addFeesTransaction` | Declared; live pay uses compulsory/optional endpoints |

---

## C. Staff application discovery

| Metric | Count |
|--------|------:|
| `*Screen.dart` | **87** |
| Repositories | **45** |
| Static API path constants | **139** |
| Distinct live call paths | **139** (all path+method pairs registered on FastAPI) |

### C.1 Staff feature list

1. Teacher/Staff login (school code + email/password, FCM)
2. Permissions & module gates
3. Dashboard statistics counters
4. Student attendance (take & view)
5. Teacher my attendance
6. Staff attendance management
7. QR staff attendance
8. Homework / assignments CRUD + submission review
9. Lessons & topics CRUD + study material files
10. Exams & marks / offline results / PDF
11. Payroll (self + manage)
12. Fees lists / receipts
13. Leaves (apply, approve staff requests, settings)
14. Student leave review
15. Student diary categories + notes
16. Chat
17. Notifications inbox/send/delete
18. Announcements (staff general + teacher subject)
19. Online classes
20. Certificates
21. Tasks
22. Transport (enroll, plans, driver trips, live location, expenses)
23. Academics support (classes, timetable, teachers, students, staff directory)
24. Staff ID card
25. Localization / settings / school details / country codes

### C.2 Staff API inventory (high-level)

Primary login: `POST /api/teacher/login`  
Core academic writes: `teacher/create|update|delete-lesson|topic|assignment`, `submit-attendance`, `submit-exam-marks/subject`, diary CRUD, online-classes\*  
Staff ops: `staff/counter`, `features-permission`, payroll\*, qr-attendance\*, tasks\*, leave-request/approve, staff-attendance\*  
Transport/driver: `driver-helpr/*`, transportation-\*, transport/\*  
Shared: message/users, certificates, holidays, settings, profile, update-profile

### C.3 Staff mock / hardcoded inventory

| Location | What |
|----------|------|
| `tripDetailsScreen.dart` | Dummy trip fallback when trip details null |
| Online class utils | Client-derived live/upcoming/past status from dates |
| `getUserImage` API constant | Declared, unused |
| No FakeRepository / hardcoded login payloads | Confirmed |

---

## D. Backend coverage report

### D.1 How routes are layered

1. Real routers registered first (`mobile`, `student_reads`, `mobile_portal`, teacher/staff modules, …)
2. `app.api.stubs` registered **last** — Laravel-shaped **501** with `details="contract-stub"`
3. Path registration alone does **not** mean COMPLETE

### D.2 Flutter path existence vs FastAPI registration

| App | Inventoried paths | Exact route match | Missing route |
|-----|------------------:|------------------:|--------------:|
| Student/Parent | ~108 | 107 | 1 (`POST /api/parent/add-fees-transaction`, unused live) |
| Staff | 139 | 139 | 0 |

### D.3 Classification totals (behavior-based)

| Status | Student/Parent | Staff | Meaning |
|--------|----------------:|------:|---------|
| **COMPLETE** | ~55–65 | ~25–35 | Implemented adapter + usable contract |
| **PARTIAL** | ~25–30 | ~15–20 | Exists but incomplete / unavailable / empty shell |
| **STUB** | ~0–5 (most overridden) | **~70+** | Hits `app.api.stubs` → 501 |
| **MISSING** | 1 unused path | 0 | No registered route |
| **BROKEN** | 0 newly open (prior subjects/teachers fixed) | — | Confirmed functional bug |
| **INTEGRATION GAP** | Chat model; dual REST vs Laravel; base URL | Dual stack unused by Flutter | Contract mismatch |
| **DATA PENDING** | Class subjects/sliders/teachers empty for some schools | Ops-dependent | Backend OK, data absent |
| **BLOCKED** | Credentialed login not re-audited (no secrets) | Same | Safe limits |

### D.4 Critical path → implementing module (verified)

| Method + path | Module |
|---------------|--------|
| `POST /api/student/login`, `POST /api/teacher/login` | `app.api.mobile` |
| `GET /api/student/subjects` | `app.api.student_reads` |
| `GET /api/teachers` | `app.api.mobile_portal` |
| `GET /api/staff/features-permission` | `app.api.student_reads` |
| `GET /api/staff/counter` | `app.api.staff_and_writes` |
| `POST /api/parent/fees/manual/compulsory/pay` | `app.api.mobile_portal` |
| `POST /api/parent/fees/compulsory/pay` | `app.api.mobile_portal` (422 unavailable) |
| `POST /api/teacher/create-lesson`, `GET .../get-lesson` | **`app.api.stubs`** |
| `POST /api/teacher/create-assignment`, `GET .../get-assignment` | **`app.api.stubs`** |
| `GET/POST teacher attendance` | **`app.api.stubs`** |
| `GET /api/teacher/subjects`, `teacher_timetable`, `student-list` | **`app.api.stubs`** |
| `GET /api/teacher/get-exam-list`, `POST submit-exam-marks/subject` | **`app.api.stubs`** |
| Staff payroll / QR / tasks | **`app.api.stubs`** |
| `driver-helpr/*`, `POST /api/update-profile`, `teacher/online-classes*` | **`app.api.stubs`** |
| `GET/POST /api/leaves` | `app.api.staff_and_writes` |
| `GET /api/staff/leave-request`, `POST leave-approve` | **`app.api.stubs`** |
| Staff attendance list/store | **`app.api.stubs`** |
| Teacher diary CRUD | **`app.api.stubs`** |
| `GET /api/diaries` | `app.api.mobile_portal` (empty shell) |
| Chat `/api/message*` | `app.api.mobile_portal` |
| Certificates assign/generate | `app.api.mobile_portal` (overrides stub) |

---

## E. Detailed missing / stub / gap report

### E.1 P0 — Staff Teacher core (STUB)

| Feature | Frontend source | Method + path | Current backend | Exact reason | Likely files |
|---------|-----------------|---------------|-----------------|--------------|--------------|
| Lessons CRUD | `lessonRepository.dart` | `GET/POST /api/teacher/get\|create\|update\|delete-lesson` | 501 stub | No Flutter-path adapter; REST study-materials ≠ lessons | `stubs.py`, new adapter in `teacher_portal` / `mobile_portal`, study/lesson services |
| Topics CRUD | `topicRepository.dart` | `teacher/get\|create\|update\|delete-topic` | 501 stub | Same | same |
| Assignments CRUD + review | `assignmentRepository.dart`, submissions repo | assignment + submission paths | 501 stub | Real twin `/api/teacher/homework*` unused by Flutter | adapter mapping homework ↔ assignment contract |
| Student attendance take | `attendanceRepository.dart` | `GET teacher/get-attendance`, `POST teacher/submit-attendance` | 501 stub | No Laravel-shaped adapter | attendance services + portal |
| Subjects / timetable / students | academic repos | `teacher/subjects`, `teacher_timetable`, `student-list`, `class-detail` | 501 stub | Blocks teacher home academics | teacher academics services |
| Exam list / submit marks | exam/student repos | `teacher/get-exam-list`, `submit-exam-marks/subject` | 501 stub | Offline marks path stubbed | offline exam services |
| Online classes | `onlineClassRepository.dart` | `teacher/online-classes*` | 501 stub | Admin v1 online-classes different contract | adapter or contract decision |
| Update profile | `authRepository.dart` | `POST /api/update-profile` | 501 stub | v1 user update not wired to Flutter path | `staff_and_writes` / auth |

**Auth:** Bearer + school-code; Teacher role expected.  
**DB:** lessons/topics/homework/attendance/exams/online-classes tables largely exist under admin/REST models — gap is **Flutter path adapters**, not always missing tables.

### E.2 P0 — Staff payroll / QR / tasks / driver (STUB)

| Feature | Paths | Backend | Note |
|---------|-------|---------|------|
| Payroll | `/api/staff/my-payroll`, `payroll-*`, `allowances-deductions` | 501 stub | ERP v1 payroll exists under school-admin |
| QR attendance | `/api/staff/qr-attendance/*` | 501 stub | Settings may exist in v1; punch path stubbed |
| Tasks | `/api/staff/tasks*` | 501 stub | — |
| Driver trips | `/api/driver-helpr/*` | 501 stub | Alternate `/api/staff/transport/*` different contract |

### E.3 P1 — Student/Parent PARTIAL

| Feature | Path | Issue | Expected FE behavior |
|---------|------|-------|----------------------|
| Gateway fee pay | `POST parent/fees/compulsory\|optional/pay` | Explicit **422 unavailable** | Payment intent / success envelope |
| Transport pay | `POST transportation-payments` | Partial / unavailable pattern | Enrollment payment |
| Diaries list | `GET diaries` | Always `[]` shell | Paginated diary rows |
| Live tracking link | `POST transportation/live-tracking/link` | 422 / incomplete | Scoped tracking URL |
| Transport attendance/receipt/requests | related POSTs | Empty shells | Lists/HTML |
| Transportation shifts | `GET transportation-shifts` | Always `[]` | Shift list for pickup point |
| Forgot password | student + parent | Flag only / no reliable email | Reset delivery |
| Chat | `/users`, `/message*` | Guardian↔teacher channel; peer/student risk | Role-based chat lists |
| Certificates | assign/generate | List + HTML fill | Full assign/issue/PDF product |
| `add-fees-transaction` | constant | **MISSING route**; unused live | N/A or implement/remove |

### E.4 Dual-stack INTEGRATION GAP

| Flutter Laravel path | Alternate real backend | Gap |
|----------------------|------------------------|-----|
| `/teacher/create-assignment`, `get-assignment`, … | `/api/teacher/homework*` | Flutter does not call REST twin |
| `/teacher/create-lesson\|topic` | study-materials REST / no lesson twin | Missing adapter |
| `/teacher/online-classes*` | `/api/v1/school-admin/online-classes` | Different auth/contract |
| `/staff/payroll*`, `qr-attendance*`, `tasks*` | v1 ERP / settings | No Flutter adapter |
| `/driver-helpr/*` | `/api/staff/transport/*` | Different path/shape |
| `/message` peer model | `/api/teacher/conversations*` | Parallel messaging stacks |

---

## F. Authentication and security report

| Area | Finding | Classification |
|------|---------|----------------|
| Student login | Implemented; admission_no + email fallback | COMPLETE |
| Parent login | Implemented | COMPLETE |
| Teacher login | Implemented; Staff app uses this | COMPLETE |
| `POST /api/staff/login` | Route exists; not primary Staff Flutter login | INTEGRATION note |
| Forgot password | Partial (request flag / delivery uncertain) | PARTIAL |
| Change password | Real verify+hash | COMPLETE |
| Update profile (staff) | Stub 501 | STUB |
| Logout | Present | COMPLETE |
| School-code header | Enforced on tenant routes | COMPLETE pattern |
| Role gates | `require_student_user` / `require_guardian_user` / `require_tenant_user` / staff/teacher deps | PARTIAL consistency historically |
| Teachers endpoint | Fixed in `09d517d`: student auth + `student_id` + self-check | COMPLETE |
| Cross-school isolation | school_id filters in adapters generally | Needs per-endpoint hardening in impl phase |
| OTP / email verification / refresh | Not in Flutter api inventories as primary flows | MISSING / N/A |
| Admin registration / invitation | v1 admin-web track | Out of Student/Staff Flutter primary inventory |
| IDOR risk | child_id/student_id endpoints that accept user id or student id | Review in impl; guardians intentionally resolve both |

**Do not treat 501 stubs as authorized “empty success.”** They fail closed functionally but are not product-complete.

---

## G. Database dependency report

| Category | Finding |
|----------|---------|
| Schema richness | Students, class_sections, class_subjects, teacher_assignments, timetable, fees, homework, online assessments, transport, payroll ERP, diaries, etc. exist in models |
| Primary Flutter blocker | **Laravel-path stubs**, not wholesale missing tables |
| DATA PENDING (ops) | Example Class 5-A (Vishal): `class_subjects=0`, sliders=0, teacher_assignments for `class_section_id=2` = 0, timetable=0 → empty student dashboard / no teachers |
| Relationship note | Teacher assignments exist for other class_sections (1/3/4), not section 2 |
| Rule | Do **not** invent subjects/teachers/mappings |

---

## H. Final feature coverage matrix

| Feature domain | Student app | Staff app | Backend Flutter-path status |
|----------------|-------------|-----------|------------------------------|
| Login | Yes | Yes (`teacher/login`) | COMPLETE |
| Profile / password | Yes | Profile update stub | PARTIAL / STUB |
| Subjects / electives | Yes | subjects stub | Student COMPLETE*; Staff STUB |
| Dashboard | Yes | counters real | DATA PENDING / PARTIAL |
| Timetable | Yes | teacher/staff paths | Student real; Staff teacher path STUB |
| Attendance | Yes | take/submit/staff/QR | Student real; Staff take/QR/store STUB |
| Homework/assignments | Yes | full CRUD | Student real; Staff STUB |
| Lessons/topics | Yes | CRUD | Student real; Staff STUB |
| Exams / marks / online | Yes | list/marks | Student online real*; Staff exam STUB |
| Fees | Parent heavy | staff fee lists | Lists real*; gateway PARTIAL |
| Leave | Parent | self + approve + student leave | Self PARTIAL/real; approve STUB |
| Chat | Yes | Yes | REAL handlers / INTEGRATION GAP |
| Notifications | Yes | Yes + send | REAL / PARTIAL |
| Announcements | Yes | staff + teacher | Student real; teacher may stub |
| Certificates | Yes | Yes | PARTIAL |
| Diary | Yes | CRUD | List empty; teacher CRUD STUB |
| Transport | Yes | enroll + driver | PARTIAL + driver STUB |
| Payroll | — | Yes | STUB |
| Tasks | — | Yes | STUB |
| Online classes | — | Yes | STUB |
| Teachers list | Yes | — | COMPLETE (empty `[]` OK) |
| Gallery/holidays/settings | Yes | Yes | COMPLETE |

\*Contract-compatible adapters; school operational data may still be empty.

---

## I. Implementation backlog (DO NOT IMPLEMENT IN THIS PHASE)

### P0 — Critical blockers

1. Teacher Flutter Laravel adapters: lessons, topics, assignments, attendance, subjects, timetable, student-list, class-detail, exam list/marks  
2. Staff payroll + QR attendance + tasks Flutter paths  
3. `POST /api/update-profile`  
4. Driver-helpr adapters **or** explicit Flutter path remap decision  
5. Teacher online-classes Flutter paths  

### P1 — Core workflows

1. Gateway fee + transport payment real providers (or supported unavailable UX)  
2. Diaries list + teacher diary CRUD  
3. Staff leave approve / student-leave status / staff attendance store  
4. Chat contract alignment (student/peer vs guardian-only)  
5. Forgot-password email delivery  
6. Certificates full generate/issue contract  

### P2 — Important secondary

1. Transport shifts / live-link / receipt / requests completion  
2. Remaining announcement stubs  
3. Document or wire REST `/api/teacher/homework*` vs Laravel paths  
4. Parent `add-fees-transaction` implement or remove from FE constants  

### P3 — Enhancements

1. FE unused-constant cleanup (separate FE approval)  
2. Default base URL documentation for instituteera  
3. Report/export polish, ID card edge cases  

---

## J. Previously reported issues — reverify vs `09d517d`

| Issue | Code at HEAD | Verdict |
|-------|--------------|---------|
| Elective navigation omit | `student_reads._is_elective_subject_type` + omit key when no electives | **Still present** |
| Subject `pivot.class_id` | `_subject_payload` | **Still present** |
| `class_section.full_name` | `mobile_auth._class_section_payload` | **Still present** |
| Teachers auth + `student_id` + SubjectTeacher shape | `mobile_portal` teachers route + `list_teachers_for_child` | **Still present** |
| Dashboard “No data found” | Flutter: empty subjects **and** sliders | **DATA PENDING** (not API crash) |
| Password reset / email | Partial flag behavior | **PARTIAL** |
| Admin invite/registration | v1 admin-web | Separate track |

---

## K. Verification and safety report

| Check | Result |
|-------|--------|
| Backend source modified for audit work | **No** (this report file only, on request) |
| Frontend modified | **No** |
| DB writes / migrations | **No** |
| Git commit / push / deploy | **No** |
| Production mutating HTTP (POST/PUT/PATCH/DELETE) | **Not called** for audit |
| Safe verification performed | Directory existence; git status; FastAPI route enumeration; Flutter `api.dart` + repository inventories; critical path → module mapping (`stubs` vs real) |
| Uncommitted local workspace file | Preserved |

---

## L. Executive bottom line

1. **Student/Parent app:** Most declared `/api/*` paths are registered and largely adapted. Remaining issues are **PARTIAL** payments/transport/diary/chat and **DATA PENDING** empty school mappings. Prior subjects/teachers fixes remain in `09d517d`.  
2. **Staff/Teacher app:** Paths almost all **exist**, but a **large teaching/ops core still resolves to `app.api.stubs` (501)** — lessons, assignments, attendance, exams, payroll, QR, tasks, driver, online classes. Parallel REST/v1 implementations often exist but **are not what Flutter calls**.  
3. **Next step:** Wait for explicit implementation approval. Do not treat this backlog as authorization to code.

---

## Appendix — Stub mechanism

```text
File: backend/app/api/stubs.py
Behavior: fail("Route not yet ported: {METHOD} {path}", code=501, details="contract-stub")
Registration: after real mobile/portal routers in app.main
```

## Appendix — Key backend files for future implementation

| Area | Files |
|------|-------|
| Student reads / settings / staff permissions | `app/api/student_reads.py` |
| Flutter portal adapters | `app/api/mobile_portal.py`, `app/services/mobile_portal.py`, `app/services/mobile_flutter_compat.py` |
| Auth login resources | `app/api/mobile.py`, `app/services/mobile_auth.py` |
| Staff writes | `app/api/staff_and_writes.py` |
| Teacher REST (unused by many Flutter paths) | `app/api/teacher_portal.py` |
| Contract stubs | `app/api/stubs.py` |
| Admin v1 ERP / academics | `app/api/v1/school_admin*.py`, related services |

---

**END OF AUDIT REPORT — STOPPED FOR APPROVAL**

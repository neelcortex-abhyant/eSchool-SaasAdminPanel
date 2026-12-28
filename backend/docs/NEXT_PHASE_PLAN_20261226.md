# Next-phase completion plan, 26 December 2026

Planning document only. Nothing in it has been implemented, deployed or approved.
Facts come from the code on `ci/jenkins-pipeline` (uncommitted audit changes included). Production was not inspected.

Status words: **Ready** = can be built now. **Decision** = needs an owner answer. **Access** = needs an account, credential or server.
"Migration" means a new database migration would be written and tested locally, never applied to a shared database without approval.

---

## 1. Gaps the first audit missed

The first audit looked for missing routes and 501 answers. These routes exist and answer success, so it did not catch them.

| # | Gap | Evidence | Effect |
|---|---|---|---|
| G1 | `POST /api/parent/store-fees` answers "Fees stored successfully" but only appends a line to `data/fee_events.jsonl` | `app/api/staff_and_writes.py` | A parent can be told a fee is paid when nothing was recorded |
| G2 | `POST /api/parent/fail-payment-transaction` answers success and does nothing | same file | False confirmation |
| G3 | `POST /api/webhook/stripe`, `/razorpay`, `/paystack`, `/flutterwave` accept any body without a login or signature check, write it to `data/webhook_events.jsonl` and answer "Webhook received" | same file | Anyone can fill the server disk; a gateway pointed here would believe its event was handled |
| G4 | Teacher app attendance with `holiday=1` answers "Data Stored Successfully" and stores nothing | `submit_attendance` in `app/services/mobile_teacher_staff_compat.py` | False confirmation |
| G5 | Absence, fee-reminder, exam and homework notices are queued, but nothing sends them. Only admin-written notices and leave decisions are pushed. `process_queued_for_school` has no caller | `app/services/v1/notification_delivery.py` | Firebase keys alone will not deliver these notices |
| G6 | A parent's manual fee payment is saved as `pending`, and no route confirms or rejects it. Cancel refuses it because it is not `success` | `parent_manual_fee_pay`, `school_erp_fees.py` | The payment never counts towards the balance |
| G7 | Always-empty answers: `/api/payment-transactions`, `/api/payment-confirmation`, `/api/transport/user/attendance-list`, `/api/transport/receipt`, `/api/transport/requests`, `/api/transportation-shifts` | `app/api/mobile_portal.py`, `mobile_flutter_compat.py` | Users see "no records" even where records exist |
| G8 | `/api/transportation/live-route` returns the transport dashboard; `/api/transportation/live-tracking/link` always answers 422 | same files | Student website tracking page cannot work |

Existing tests assert the current answers of G1 and `/webhook/stripe` (`tests/test_api.py`), and the 501 on `/api/system-settings`. Fixing them means changing those tests, so approval A1 is needed.

---

## 2. Phase 1: business decisions

Recommendations are suggestions, not decisions.

### B1. Attendance "Leave" status

**Today:** the server stores 0 absent, 1 present, 2 late. Approving a student's leave does not touch attendance. The admin panel already has a Leave option, switched off for the live server.

| Question | Options | Recommendation |
|---|---|---|
| How is Leave recorded? | (a) New value 3 in `attendances.type`; (b) keep Absent and show "on leave" from approved leave requests | (a): simple to report and correct |
| Who sets it? | (a) Teacher or admin by hand; (b) approved leave fills it in; (c) both | (c), with manual marks taking priority |
| Does Leave count in the attendance percentage? | (a) Left out of the total; (b) counts as absent; (c) counts as present | (a) |
| Leave approved after the child was marked absent? | (a) Change the mark automatically, with history; (b) admin corrects it | (a), unless that day is locked |
| Do parents get an absence notice for Leave? | Yes / No | No |

**Work:** accept value 3 in all four attendance write paths, dashboard, reports, apps' monthly view, tests. No migration: the column is an unrestricted integer.
**Dependency:** both mobile apps must be able to show a value they do not know today; the frontend team must switch on the Leave option.

### B2. Exams

**Today:** one question type, `mcq` (one correct answer), enforced by a database rule. No difficulty field. Unanswered = 0, no negative marks. Offline exams: every included subject must reach its pass mark and the overall percentage must reach the minimum. Absent = 0, withheld is left out.

| Question | Options | Recommendation |
|---|---|---|
| Which question types first? | Multiple correct, fill in the blank, matching, ordering, short/long answer, passage with sub-questions | Stage 1: multiple correct and fill in the blank. Stage 2: short/long answers. Stage 3: the rest |
| Marks for a partly right multiple-correct answer? | All or nothing / share per correct choice / negative for wrong choices | All or nothing |
| Fill in the blank matching? | Exact / ignore capitals and extra spaces / several accepted answers | Ignore capitals and spaces, with several accepted answers |
| Negative marking? | None / per exam | Per exam, off by default |
| Difficulty | Free text / easy, medium, hard / 1 to 5 | Easy, medium, hard; optional; used for filtering only |
| Who marks written answers? | Subject teacher / any assigned teacher / plus a second checker | The exam's teacher; School Admin may correct, with history |
| When are results shown if written answers are unmarked? | Partial result / hold the whole result | Hold until all are marked |
| Grace marks: who gives them? | Automatic rule / School Admin by hand / both | School Admin by hand, with a reason and history |
| Grace marks: limit? | Per subject, per student, number of subjects | **Your school rule is needed; no recommendation** |
| Do grace marks raise the total and rank, or only pass/fail? | Total and rank / only the pass result, shown separately | Only the pass result, shown separately |
| Grace marks after results are published? | Not allowed / allowed with a new result version | Not allowed |

**Work:** migrations for the question type rule, difficulty, accepted answers, written answers, marking records and grace marks. Published results stay unchanged.

### B3. Certificate template activate/deactivate

**Today:** templates can only be edited or deleted.

| Question | Options | Recommendation |
|---|---|---|
| What does "inactive" stop? | (a) New certificates only; (b) also downloads of issued ones | (a) |
| Are issued certificates still verifiable? | Yes / No | Yes |
| Several active templates per type? | Any number / one per type | Any number |
| State of existing templates | Active / inactive | Active |

**Work:** one small migration (`is_active`, default active), a filter, a 422 when issuing from an inactive template, tests.

### B4. Repeat fee reminders

**Today:** started by an admin; one reminder per fee assignment, ever. Sent to the student and guardians.

| Question | Options | Recommendation |
|---|---|---|
| Who starts reminders? | Admin only / automatic schedule / both | Admin first; schedule later |
| Minimum gap for the same fee | 1, 3, 7, 14 days | 7 days |
| Maximum reminders per due date | No limit / number | 3 |
| Send before the due date? | No / N days before | 3 days before |
| Below what balance is nothing sent? | Amount | **Needs your figure** |
| Should the student get it as well as the parents? | Both / parents only | Parents only |
| Quiet hours | Hours and time zone | 8 am to 8 pm, Indian time |
| Channels | App / email / WhatsApp | App first; others when available |

**Work:** the gap and maximum need no migration (the date goes into the duplicate check). Per-school settings and automatic sending need a settings store and a scheduler.
**Dependency:** G5; Firebase for push.

### B5. Parent notice when a teacher marks a child absent

**Today:** a notice is created when an admin marks absence through the main API, not from the teacher app or the older `/api/admin/attendances` route.

| Question | Options | Recommendation |
|---|---|---|
| Send for teacher marks? | Yes / No / per school | Per school, on by default |
| When? | At once / after a delay / when the day is locked | After 15 minutes, so mistakes can be corrected |
| Mark corrected after sending? | Nothing / a correction notice | A correction notice |
| Late arrivals too? | Yes / No | No |
| Back-dated absences? | Send / skip | Skip anything older than today |

**Work:** use the existing notice code in both paths and tests. A delay needs a scheduler; "at once" does not.
**Dependency:** G5.

---

## 3. Phase 2: integrations

No credential below exists in this plan. Put them in the server's secret settings, never in Git or chat.

### I1. Firebase push — sending code exists

- **Provider/access:** Firebase project; service account allowed to send messages; the Android, iOS and web apps must belong to the same project; an Apple push key uploaded to Firebase for iOS.
- **Settings:** `FIREBASE_SERVICE_ACCOUNT_JSON`, or `FIREBASE_PROJECT_ID` + `FIREBASE_CLIENT_EMAIL` + `FIREBASE_PRIVATE_KEY`.
- **Backend work:** G5; clear tokens Firebase reports as invalid; retry job; a start date so old queued notices are **not** sent all at once when keys are added.
- **Limit:** one token per user, so only the last device used gets the push. Several devices need a new table.

### I2. SMTP email — sending code exists

- **Used by:** school-admin invitations and password reset only.
- **Settings:** `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_FROM_NAME`, `SMTP_USE_TLS` or `SMTP_USE_SSL`, `ADMIN_RESET_URL`. Mail stays off until host, from address and reset URL are all set.
- **Access:** a mail provider; SPF, DKIM and DMARC records on the sending domain (DNS change, needs approval).
- **Backend work:** none for current use. Email for fee reminders or notices would be new work.

### I3. File and logo storage — code exists

- **Provider:** private S3-compatible bucket (Cloudflare R2 or AWS S3). A local folder works only for a single server.
- **Settings:** `DOCUMENT_STORAGE_BACKEND=s3`, `DOCUMENT_S3_BUCKET`, `DOCUMENT_S3_REGION`, `DOCUMENT_S3_ENDPOINT_URL` (R2), `DOCUMENT_S3_ACCESS_KEY_ID`, `DOCUMENT_S3_SECRET_ACCESS_KEY`, `DOCUMENT_S3_PREFIX`. Same values on every server.
- **Also needed:** `/api/school-logos` must reach the backend instead of the Next.js route (hosting/frontend change); copy existing logos and files; bucket backup or versioning.
- **Backend work:** a test against the real bucket. See `ops/hostdzire/SHARED_DOCUMENT_STORAGE.md`.

### I4. Online school-fee payments — not built

- **Exists:** each school's gateway settings can be saved, encrypted (`PUT /payment-gateway-settings`). Nothing reads them. The working Razorpay code is for platform subscriptions only.
- **Decisions:** money goes straight to each school's own Razorpay account (recommended) or through the platform; who pays gateway charges; part payments; refunds; how a bank dispute is handled.
- **Per school:** completed Razorpay KYC, key ID, key secret, webhook secret, webhook address set up in the school's dashboard, contact person for refunds.
- **Server:** `SCHOOL_SECRETS_KEY` (must be backed up; losing it makes saved keys unreadable).
- **Backend work:** order table (migration); create order, verify signature, signed webhook per school, receipt and allocation, refund, daily check against the gateway. The settings hold one secret today; Razorpay needs two.
- **App work:** the parent app must open the gateway's checkout.
- **Testing:** Razorpay test keys from one school first.

### I5. WhatsApp — not built

- **Exists:** encrypted settings; webhook answers 501.
- **Access:** Meta Business account (verified), WhatsApp Business account ID, phone number ID, permanent access token, app secret, webhook verify token, approved message templates.
- **Decisions:** one platform number or one per school; which notices; parent opt-in and opt-out; who pays per message.
- **Backend work:** sender, signed webhook, delivery status, opt-in records (migration), scheduler.

### I6. Stripe — not built

- **Decision first:** is Stripe needed? Subscriptions already use Razorpay in INR. Recommendation: leave it out unless schools outside India must pay.
- **Access if wanted:** Stripe account approved for your country, secret key, publishable key, webhook secret.
- **Backend work:** order, verification and signed webhook. Until then `/api/webhook/stripe` should stop answering success (G3).

### I7. Live GPS tracking — partly built

- **Exists:** drivers can send positions for a running trip; parents have `/api/parent/children/{id}/transport/live`; 90-day expiry dates are stored but nothing deletes old points.
- **Missing:** `/api/student/transportation/live-tracking`, `/api/transportation/live-tracking/link`, `/api/transportation/live-tracking/session` (contract is in the student website code). These need no new account.
- **Access:** driver app that sends positions, or GPS devices with a provider; stop coordinates entered by each school; optional Google Maps key restricted to your domains.
- **Decisions:** how long a shared link works; whether links may be shared at all; how long positions are kept (they reveal where children are).

### I8. Database backup and restore — server scripts exist

- **Exists:** `ops/hostdzire/backup-instituteera.sh` (real encrypted dump, 14 days), `verify-backup.sh` (real test restore), a daily Jenkins check. The super-admin Backups page is separate and only writes a record.
- **Not confirmed:** whether these run today; the last status note is dated 24 November 2026.
- **Access:** an off-site target and SSH key (`OFFSITE_ENABLED`, `OFFSITE_RSYNC_TARGET`); the backup key kept in a password manager, away from the backups.
- **Decisions:** acceptable data loss and downtime; whether the page should only show the server job's results (recommended) or start backups. Recommendation: never restore the live database from a web button.
- **Backend work:** let the page read the job's status file. No database password in the web process.

---

## 4. Phase 3: remaining backend features

### 501 routes still live (all others are overridden by real code)

| Route | Used by | Plan |
|---|---|---|
| `GET /api/system-settings` | Student website branding | R7 |
| `GET /api/student/transportation/live-tracking` | Student website | R8 |
| `GET /api/transportation/live-tracking/session` | Student website | R8 |
| `POST /api/subscription/webhook/razorpay` | No caller in either website. The real one is `/api/v1/payments/webhook/razorpay` | Keep 501 or remove; check the Razorpay dashboard address first |
| `POST /api/subscription/webhook/stripe` | No caller | Depends on I6 |
| `GET` and `POST /api/whatsapp/webhook/{schoolCode}` | Meta | Depends on I5 |
| `GET /api/get-image` | No caller in either website | Keep or remove |

### 503 answers

All are correct "not set up" or "temporarily unavailable" answers, not missing code:

| Cause | Cleared by |
|---|---|
| File, homework, message and logo storage | I3 |
| Saving gateway or WhatsApp secrets | `SCHOOL_SECRETS_KEY` |
| Subscription payment keys missing or Razorpay unreachable | Razorpay keys |
| Super-admin backup page | `BACKUP_STORAGE_PATH`, or the change in I8 |
| Demo requests | Migration `20261126_0049` on the target database |
| API documentation in production | `DOCS_BASIC_AUTH_USERNAME`, `DOCS_BASIC_AUTH_PASSWORD` |
| Database unreachable, DNS lookup, maintenance mode | Operational |

### Closed since the frontend team wrote its list

Custom domain routes (D-2), edit routes for stops, student transport and concessions (D-4), parent timetable, homework and fees, student login by admission number, and school codes with `-` or `_` are all in the backend.

### Can be built without a business decision or credential

| # | Task | Migration | Size | Note |
|---|---|---|---|---|
| R1 | G1 and G2: answer honestly that no payment was recorded | No | S | Changes an existing test (A1) |
| R2 | G3: stop unsigned webhooks from writing files and answering success | No | S | Changes an existing test (A1); check gateway dashboards first |
| R3 | G4: report clearly that no attendance was saved for a holiday | No | S | Check the teacher app's handling |
| R4 | G5: send queued notices, with retry, invalid-token clean-up and no flood of old notices | No | M | Tested with a fake sender |
| R5 | G6: list, confirm and reject pending parent payments, with receipt and history | No | M | School Admin and Accounts Admin only; frontend page needed later |
| R6 | G7: real payment history and student transport attendance | No | S | Receipts, requests and shifts have no tables: say "not available" instead of empty |
| R7 | Branding for the student website: app name, school logo, maintenance flag | No | S | Changes an existing test (A1). Theme colour and background image need new allowed settings |
| R8 | Student live tracking, shareable link and session | No | M | Short-lived signed link; proposed 2 hours, ending with the trip, until you decide (I7) |
| R9 | Report totals by class, section, subject and month: students, attendance, exams, fees | No | M | New routes; the reports page changes later |
| R10 | Backups page shows the server job's status | No | S | Needs the server to expose a read-only status file |

---

## 5. Priority order

| Order | Tasks | Why | Needs |
|---|---|---|---|
| 1 | Review and commit the current audit changes | 40 uncommitted backend files, including the payment and privacy fixes | A2 |
| 2 | R1, R2, R3 | Wrong "success" answers and an open write to disk | A1 |
| 3 | R5, R4 | Stuck parent payments; notices never sent | A3 |
| 4 | R6, R7, R8, R9 | Missing data on existing screens | A3 (R7 also A1) |
| 5 | B5, B4, B1, B3 | Small once decided | Your answers |
| 6 | I3, I2, I1 | Code exists; mostly set-up | Accounts, A4 |
| 7 | I8 | Confirm backups before any production migration | Server access, A4 |
| 8 | B2 | Largest feature, several migrations | Your answers |
| 9 | I4 | Money handling; after storage, backups and R5 | Decisions and a test school |
| 10 | I7 maps and devices, I5, I6 | Extra channels | Decisions and accounts |

Dependencies: I1 → R4. B4 and B5 → R4. Automatic reminders and delays → scheduler. I4 → `SCHOOL_SECRETS_KEY`, R1, R2. Any production migration → verified backup.

## 6. Approvals needed

| # | Approval | Blocks |
|---|---|---|
| A1 | Change three existing tests that assert false-success or 501 answers (`store-fees`, `webhook/stripe`, `system-settings`) | R1, R2, R7 |
| A2 | Commit the current work locally on `ci/jenkins-pipeline` | Order 1 |
| A3 | Build R3 to R6 and R8 to R10 locally, with tests | Orders 2 to 4 |
| A4 | Any server, DNS, credential or production change, each asked for separately | I1 to I8 |
| A5 | Any production migration, after a verified backup | B2, B3, I4, I5 |
| A6 | Answers to B1 to B5 and the decisions in I4 to I8 | Those items |

## 7. Work for the frontend team (not done here)

- Switch on attendance correction and locks, which the backend now supports; Leave after B1.
- Add the fee reminder button; wire `/api/school-logos` to the backend.
- Add a page for pending parent payments after R5.
- Use server report totals after R9.

## 8. Check on the server before release

- `ops/hostdzire/DUAL_BACKEND_STATUS.md` (24 November) recorded Render running with `APP_ENV=local` and open API documentation. Confirm this is fixed.
- Confirm which migrations are applied in production.
- `data/fee_events.jsonl` and `data/webhook_events.jsonl` are tracked in Git and hold test entries. Decide whether to stop tracking them.

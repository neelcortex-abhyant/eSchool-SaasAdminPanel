# Admin-Web API Gap Closure — 2026-11-26

**Scope:** Backend-only. `admin-web/` was inspected read-only and **not modified**.  
**Production Neon:** no migrations applied; no destructive SQL; no deploy in this pass.

---

## A. Frontend inspection (read-only)

| Metric | Count / note |
|--------|----------------|
| Admin page groups under `app/(admin)` | addons, announcements, attendances, audit-logs, backups, classes, dashboard, exams, expenses, fees, leaves, packages, payments, plans, reports, school, school-admins, schools, settings, students, subjects, subscriptions |
| Lib API modules inspected | academics, domains, extras, marketing, operations, ops, people, reports, schoolAdminUsers, teaching, plus root `lib/*.ts` |
| Features / workflows | CRUD for people/academics/fees/transport/payroll/messaging/certificates/reports; super-admin schools/plans/payments/backups; public demo form; domain settings |
| Frontend files changed | **ZERO** (`git status -- admin-web` clean) |

---

## B. API gap summary

Heuristic FE path strings ≈ **140**; backend route defs ≈ **623**.  
Confirmed actionable gaps from FE comments + Nitish note + live route grep:

| Category | Count |
|---|---:|
| Total high-signal FE API surfaces reviewed | 140+ path strings / contracts |
| APIs already working (critical checklist) | 15+ (auth, people, fees create/list, subdomain-availability, by-host, leave-types, messaging, salary-components, …) |
| Missing APIs confirmed | **4 route groups** (demo-requests; domain GET/PATCH/verify) |
| Incomplete APIs confirmed | **4** (PATCH concessions/stops/assignments; certificate PDF placeholders) |
| APIs implemented this pass | **8 endpoints + PDF fix** |
| APIs fixed this pass | **1** (certificate PDF body fill) |
| Remaining gaps | See §F (reports depth, logos, notification targeting, backups dump, migrations on Neon, …) |

---

## C. Implementation details

| Module | Endpoint | Method | Description | Files | Tests |
|--------|----------|--------|-------------|-------|-------|
| Marketing | `/api/v1/public/demo-requests` | POST | Persist public demo form | `public_demo.py`, `demo_requests.py`, `DemoRequest` model, migration `0049` | offline PASS |
| Domains | `/api/v1/school-admin/domain` | GET | Domain settings payload | `school_domain.py`, `school_admin_settings.py` | offline PASS |
| Domains | `/api/v1/school-admin/domain` | PATCH | Set/clear custom domain | same | offline PASS |
| Domains | `/api/v1/school-admin/domain/verify` | POST | TXT+CNAME check via DoH | same | registered + unit |
| Fees | `/api/v1/school-admin/fee-concessions/{row_id}` | PATCH | Update kind/value/reason | `school_academic_mgmt.py`, `school_admin_mgmt.py`, schemas | OpenAPI PASS |
| Transport | `/api/v1/school-admin/transport-stops/{row_id}` | PATCH | Update stop fields | same | offline PASS |
| Transport | `/api/v1/school-admin/student-transport-assignments/{row_id}` | PATCH | Update route/stop | same | OpenAPI PASS |
| Certificates | `/api/v1/school-admin/certificates/{row_id}/pdf` | GET | Fill `{placeholders}` from student/staff/school/`data_json` | `render_certificate_pdf` | unit PASS |

---

## D. Database changes

| Item | Status |
|------|--------|
| Existing tables reused | `schools`, fee/transport tables, `certificate_*` |
| New migration prepared | `alembic/versions/20261126_0049_demo_requests.py` (revises `20261106_0048`) |
| Migrations applied to Neon | **None** (requires explicit approval) |
| Production data changes | **None** |
| Data safety | Demo table additive only; domain uses existing school columns |

---

## E. Testing results

| Suite | Result |
|-------|--------|
| `tests_offline/test_admin_web_gap_closure_20261126.py` | **6 passed** |
| `tests_offline/test_root_and_docs_protection.py` | **7 passed** (regression) |
| Combined | **13 passed** |
| Backend startup | `app.main` imports; routes registered |
| Pre-existing failures | Not re-run full `tests_offline` wall-clock in this pass beyond targeted suites |

---

## F. Remaining issues (honest — not 100%)

| Issue | Reason | Action | Layer |
|-------|--------|--------|-------|
| Apply `20261126_0049` on Neon | Demo POST returns 503 until table exists | Approve migrate | Ops |
| Certificate branding (logo/signature images) | PDF still text-centric | Future enhancement | Backend |
| Richer report aggregates / CSV export | Panel builds CSV client-side; server reports partial | Prioritize if product requires | Backend |
| School logo upload on API | FE stores via Next `/api/school-logos` (ephemeral on Netlify) | Backend upload/serve | Backend |
| Fee reminder / leave notification targeting | Broadcasts to whole roles | Targeted recipient fix | Backend |
| Backups full `pg_dump` | Metadata-only today | Wire dump + restore procedure | Backend/Ops |
| Authenticated live E2E vs Render | Needs QA credentials | Separate pass | QA |
| Unapplied older migrations (`0044`–`0048`) on some envs | Historical | Inventory + approve | Ops |

**Do not claim 100% completion** while §F remains.

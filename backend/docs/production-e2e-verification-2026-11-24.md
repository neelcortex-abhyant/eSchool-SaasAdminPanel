# InstituteEra Production End-to-End Verification

**Date:** 2026-11-24  
**Mode:** Read-only audit + safe negative/authenticated-gate API tests  
**Hosts:**
- HostDzire: `https://api.instituteera.com`
- Render: `https://eschool-backend-8322.onrender.com`
- Shared DB: Neon PostgreSQL `eschool_saas_v1` (`ep-dark-shape-b346remz-pooler.c-4.ap-southeast-1.aws.neon.tech`)

**Safety adhered to:** no production data writes, no migrations, no container restart/delete, no env/config changes, no credentials/tokens printed.

---

## Executive summary

Both deployments are **up** and point at the **same intended Neon database**. Public health/ready, docs Basic Auth gates, unauthenticated API protection, CORS preflight, OpenAPI path parity (649/649), and invalid-login rejection all **passed** on both hosts.

**Not verified in this run (blocked by safety / missing approved test credentials):** successful app login, `/api/v1/users/me` with a real session, RBAC allow/deny with real roles, school tenant isolation with two schools, CRUD with dedicated test records, and document upload/download.

---

## Passed tests

| # | Test | HostDzire | Render | Evidence |
|---|------|-----------|--------|----------|
| 1 | `GET /` operational JSON | 200 | 200 | Identical body |
| 2 | `GET /health` production + Neon target | 200 | 200 | Same host + `eschool_saas_v1` |
| 3 | `GET /health/ready` DB ready | 200 `database=ok` | 200 `database=ok` | Status/db match |
| 4 | Docs gate unauthenticated | `/docs` `/redoc` `/openapi.json` → 401 | same | Expected Basic Auth |
| 5 | Docs OpenAPI with Basic Auth | 200, 649 paths | 200, 649 paths | Path sets identical (`only_hd=0`, `only_rd=0`) |
| 6 | Unauthenticated `GET /api/v1/users/me` | 401 | 401 | `Not authenticated` |
| 7 | Unauthenticated `GET /api/v1/auth/me` | 401 | 401 | `Not authenticated` |
| 8 | Unauthenticated `GET /api/v1/school-admin/me` | 401 | 401 | `Not authenticated` |
| 9 | Unauthenticated `GET /api/v1/super-admin/me` | 401 | 401 | `Not authenticated` |
| 10 | Unauthenticated `GET /api/v1/school-admin/students` | 401 | 401 | Auth gate |
| 11 | Invalid login (`POST /api/v1/auth/login`) | 401 | 401 | `Invalid email or password` |
| 12 | Subdomain availability `?slug=e2e-probe-xyz` | 200 available=true | 200 available=true | Identical JSON; `base_domain=schoolsarthi.com` |
| 13 | CORS `OPTIONS /api/v1/auth/login` from `https://instituteera.com` | 200 + ACAO allow | 200 + ACAO allow | |
| 14 | Neon SQL connectivity from HostDzire API | OK | n/a (same DB via health) | `select 1`, `current_database=eschool_saas_v1` |
| 15 | HostDzire API logs (2h) error/traceback scan | no matching error lines | n/a | `docker logs --since 2h` |

### Database verification (read-only, via HostDzire → Neon)

| Check | Result |
|-------|--------|
| DB host | `ep-dark-shape-b346remz-pooler.c-4.ap-southeast-1.aws.neon.tech` |
| DB name | `eschool_saas_v1` |
| Tables present | 126 (incl. `v1_users`, `schools`, `school_branches`, `auth_sessions`, `person_documents`) |
| `v1_users` | 18 (`school_admin` 10, `super_admin` 1, `user` 7) |
| `schools` | 12 (all `status=1`) |
| `school_branches` | 10 |
| `auth_sessions` | 207 total; 13 active |
| `person_documents` | 0 |
| Local document files on HostDzire | 0 files under `/var/lib/instituteera/documents` |

Both `/health` payloads report the **same** Neon host + database name.

---

## Failed tests

None of the **executed** functional checks failed (no unexpected status codes on the matrix above).

---

## Pending tests (not executed / blocked)

| # | Test | Reason blocked |
|---|------|----------------|
| P1 | Successful app login on both hosts | No approved production/QA credentials provided; safety forbids guessing or dumping secrets |
| P2 | Authenticated `GET /api/v1/users/me` | Depends on P1 |
| P3 | RBAC allow/deny matrix (school_admin / super_admin / user) | Depends on P1 + at least two role accounts |
| P4 | School-level tenant isolation / IDOR | Depends on P1 + two school-scoped accounts; also forbids probing live student data without approval |
| P5 | CRUD with dedicated test records | Safety: **no production writes without approval** |
| P6 | Document upload/download E2E | `person_documents=0`; HostDzire storage=`local` (not shared S3); writes need approval |
| P7 | Render application log error scan | No SSH to Render; dashboard Logs page not scraped this run |
| P8 | Cross-host session portability | Would need login + shared `SESSION_SECRET` verification without exposing secret values |

---

## API endpoint status (executed)

| Endpoint | HD | RD | Notes |
|----------|----|----|-------|
| `GET /` | 200 | 200 | Identical |
| `GET /health` | 200 | 200 | Same Neon; HD exposes `release_git_sha`, RD does not |
| `GET /health/ready` | 200 | 200 | `database=ok` |
| `GET /docs` | 401 | 401 | Basic Auth required |
| `GET /redoc` | 401 | 401 | Basic Auth required |
| `GET /openapi.json` | 401 / 200 w/ Basic | same | 649 paths each |
| `POST /api/v1/auth/login` (bad creds) | 401 | 401 | |
| `GET /api/v1/users/me` (no token) | 401 | 401 | |
| `GET /api/v1/auth/me` (no token) | 401 | 401 | |
| `GET /api/v1/school-admin/me` (no token) | 401 | 401 | |
| `GET /api/v1/super-admin/me` (no token) | 401 | 401 | |
| `GET /api/v1/school-admin/students` (no token) | 401 | 401 | |
| `GET /api/v1/schools/subdomain-availability?slug=…` | 200 | 200 | Identical |

OpenAPI includes `/api/v1/auth/login`, `/api/v1/users/me`, `/api/v1/auth/me`, `/api/v1/school-admin/me`, `/api/v1/super-admin/me`, `/api/v1/schools/subdomain-availability` on **both**.

---

## HostDzire vs Render comparison

| Area | Result |
|------|--------|
| Neon host/db | **Match** |
| Root + ready + subdomain JSON | **Match** |
| OpenAPI paths | **Match** (649) |
| Auth gates (401) | **Match** |
| `release_git_sha` in `/health` | HD=`68d0d2d…` ; RD=absent |
| Env completeness (keys observed) | **Diverge** (see Security) |
| Document storage | HD=`local` configured; RD env UI shows **no** `DOCUMENT_STORAGE_*` keys (app default is `none`) |
| SMTP / Razorpay on HD | Keys present; SMTP host empty on HD |
| Orphan local Postgres on HD | Container `instituteera-api` healthy; `instituteera-db` also running on `127.0.0.1:5432` but API uses Neon (not local) |

---

## Security issues

| Severity | Finding | Detail |
|----------|---------|--------|
| **High** | Weak HostDzire `SESSION_SECRET` | Length **9** observed (value not disclosed). Too short for production session signing. |
| **High** | Render likely missing `SESSION_SECRET` | Render Environment UI listed only: `ALLOW_DDL`, `APP_DEBUG`, `APP_ENV`, `DOCS_BASIC_AUTH_*`, `FRONTEND_ORIGIN`, `NEON_DATABASE_URL`, `PYTHON_VERSION`, `SCHOOL_BASE_DOMAIN`, `SCHOOL_SECRETS_KEY`. Code default is `dev-session-secret` if unset. |
| **Medium** | Document storage not shared / not S3 | HD=`local`; RD has no S3/document keys in UI; dual-backend uploads will not be consistent. |
| **Medium** | HostDzire SMTP empty | Password-reset / email flows will not send from HD. |
| **Low** | HostDzire orphan `instituteera-db` listening | Unused by API (Neon), but increases attack surface if exposed beyond localhost. |
| **Info** | `V1_SUPER_ADMIN_EMAIL` empty on HD | Super-admin bootstrap email env not set (DB still has 1 `super_admin` user). |

No credentials, tokens, or secret values are included in this report.

---

## Recommended next steps

1. **Approve a dedicated QA credential pack** (super_admin + school_admin@schoolA + school_admin@schoolB, passwords stored in a secrets manager). Re-run P1–P4.
2. **Approve a write window** for dedicated `e2e-*` test records (create → read → update → soft-delete) to cover P5; delete after.
3. **Rotate / strengthen `SESSION_SECRET`** on both hosts to a long random value and keep them **identical** if session sharing across HD/Render is required (requires controlled restart — needs approval).
4. **Align env parity:** `DOCUMENT_STORAGE_BACKEND=s3` (+ bucket keys) on both; SMTP; Razorpay; `RELEASE_GIT_SHA`; `SCHOOL_SECRETS_KEY` on HD if missing.
5. **Stop orphan HostDzire Postgres** using `ops/hostdzire/stop-orphan-db.sh` after explicit approval.
6. Re-scan Render Logs in dashboard after the authenticated pass.

---

## Claim discipline

- Features marked **Passed** have measured HTTP/DB evidence from this run.
- Features marked **Pending** were **not** claimed as working.
- No production mutations were performed.

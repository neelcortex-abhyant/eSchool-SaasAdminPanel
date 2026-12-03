# InstituteEra Production Hardening Status

**Date:** 2026-11-26  
**Git branch:** `main`  
**Code status:** HostDzire + Render share `SESSION_SECRET` (SHA12 `380d8406176d`); Render `ae930c3` **Live** (2026-11-26)  

---

## Status legend

| Status | Meaning |
|--------|---------|
| **PASS** | Verified in production this run |
| **IMPLEMENTED — NOT DEPLOYED** | Code/docs ready; not live yet |
| **BLOCKED — CREDENTIAL REQUIRED** | Waiting for secrets via secure channel |
| **BLOCKED — APPROVAL REQUIRED** | Waiting for explicit operator approval |
| **FAILED** | Verified broken |

---

## Phase results

| Phase | Item | Status |
|-------|------|--------|
| A | Production refuses empty / `dev-session-secret` / short `SESSION_SECRET` | **PASS — live on Render `ae930c3`** |
| A | `APP_DEBUG=true` refused in production | **PASS — live on Render `ae930c3`** |
| A | New 64-char secret prepared on HostDzire (`secrets/session_secret.new`, SHA12 `380d8406176d`) | **PASS — applied 2026-11-26** (backup `.env.bak.session.20261126T154517Z`) |
| A | Apply same secret on Render Environment | **PASS — `SESSION_SECRET` present** (SHA12 `380d8406176d`) |
| A | Deploy fail-safe build after secrets set | **PASS — Render `ae930c3` Live**; `/health` + `/ready` HTTP 200 |
| A | Opaque v1 Bearer sessions | **PASS** (SHA-256 hashed; not signed with `SESSION_SECRET`) |
| A | Razorpay rejects `rzp_test_` when `APP_ENV=production` | **PASS** (existing code; HD currently has test key → payments 503) |
| B | S3/R2 document storage adapter | **PASS** (code already present) |
| B | `S3_*` / `SMTP_FROM_EMAIL` env aliases | **IMPLEMENTED — NOT DEPLOYED** |
| B | Switch both hosts to shared private bucket | **BLOCKED — CREDENTIAL REQUIRED** |
| C | SMTP mailer + TLS + safe logging | **PASS** (code present) |
| C | Configure SMTP on both hosts + send test | **BLOCKED — CREDENTIAL REQUIRED** |
| D | Razorpay order/signature/webhook code | **PASS** (code present; no live charge run) |
| D | Production `rzp_live_` keys on both hosts | **BLOCKED — CREDENTIAL REQUIRED** |
| E | Env parity report | **PASS** (see below) |
| F | Super-admin bootstrap via `V1_SUPER_ADMIN_EMAIL` | **PASS** (code); env empty on HD; DB has 1 `super_admin` |
| F | Set / change super-admin email or passwords | **BLOCKED — APPROVAL REQUIRED** |
| G | Orphan `instituteera-db` audit | **PASS** (unused; localhost-only; no compose depends_on) |
| G | Stop orphan DB (`stop-orphan-db.sh`) | **BLOCKED — APPROVAL REQUIRED** |
| H | Authenticated E2E / RBAC / tenant / docs upload | **BLOCKED — CREDENTIAL REQUIRED** (QA accounts) |
| I | Deploy hardened build to HD + Render | **PASS** — HD + Render both healthy on shared secret; Render Live `ae930c3` |

---

## Session rotation impact (read before approving)

| Auth stack | Effect of rotating `SESSION_SECRET` |
|------------|-------------------------------------|
| Legacy signed admin cookie (`itsdangerous` / `sign_session`) | **Invalidated** — users must sign in again |
| `/api/v1` opaque Bearer (`auth_sessions.token_hash`) | **Unaffected** |
| Docs Basic Auth | **Unaffected** |

**Rollback:** restore `.env` from `.env.bak.session.*` created by `apply-session-secret-rotation.sh`, recreate API.

**Order of operations (required):**
1. Approve rotation.
2. Apply prepared secret on HostDzire (`apply-session-secret-rotation.sh`).
3. Set the **same** `SESSION_SECRET` on Render → Environment (Dashboard → eschool-backend → Environment).
4. Deploy/push code that includes production fail-safe.
5. Verify `/health`, `/health/ready`, docs Basic Auth, login.

Do **not** deploy the fail-safe build while HD still has a 9-character secret or Render still uses the insecure default — both will refuse to boot.

---

## Environment parity (safe; no secret values)

| Variable | HostDzire | Render (UI keys observed) |
|----------|-----------|---------------------------|
| `APP_ENV` | production | present |
| `APP_DEBUG` | false | present |
| `SESSION_SECRET` | set, **len=64** (SHA12 `380d8406176d`) | **present**, same SHA12 `380d8406176d` |
| `NEON_DATABASE_URL` | set → same Neon DB | present |
| `SCHOOL_SECRETS_KEY` | **missing** (`school_secrets_configured=false`) | present |
| `DOCUMENT_STORAGE_BACKEND` | `local` | **missing** (default `none`) |
| `DOCUMENT_S3_*` / `S3_*` | missing | missing |
| `SMTP_*` | keys present; host/from **empty** | missing in UI list |
| `RAZORPAY_*` | present but **`rzp_test_`** | missing in UI list |
| `SCHOOL_BASE_DOMAIN` | schoolsarthi.com | present |
| `FRONTEND_ORIGIN` | instituteera.com | present |
| `RELEASE_GIT_SHA` | `68d0d2d…` (stale vs `main` tip) | missing |
| `DOCS_BASIC_AUTH_*` | set | present |
| `V1_SUPER_ADMIN_EMAIL` | empty | not in UI list |

---

## Credentials required (secure input only)

Never paste into GitHub, source, or ordinary chat.

| Need | Where to create / copy |
|------|-------------------------|
| Approve apply of HostDzire `session_secret.new` + set identical value on Render | HD: `/opt/instituteera/compose/secrets/session_secret.new` · Render: Dashboard → **eschool-backend** → **Environment** → `SESSION_SECRET` |
| Cloudflare R2 (or AWS S3) private bucket + API token | Cloudflare → **R2** → bucket + **Manage R2 API Tokens** |
| SMTP host/user/password/from | Your mail provider (e.g. Gmail App Password, SES, Brevo, Resend SMTP) |
| Razorpay **live** key id + secret + webhook secret | Razorpay Dashboard → **Settings → API Keys** (Live mode) + Webhooks |
| QA accounts (super_admin, school_admin×2 schools, user) | Your password manager / secure channel |
| Optional `SCHOOL_SECRETS_KEY` (Fernet) for HD | Generate with Fernet; set on HD to match Render if sharing encrypted school secrets |
| Optional `V1_SUPER_ADMIN_EMAIL` | Existing `v1_users.email` only (does not create users) |

---

## Orphan PostgreSQL (HostDzire)

| Check | Result |
|-------|--------|
| API uses Neon? | Yes |
| Compose `depends_on` / postgres service? | **No** |
| Bind address | `127.0.0.1:5432` only |
| Restart policy | `unless-stopped` |
| Data dir size | ~76 MB `/var/lib/instituteera/pgdata` |
| Safe stop | Yes — `ops/hostdzire/stop-orphan-db.sh` (stop only; volume retained) |

---

## Offline verification (this change)

`pytest --noconftest tests_offline/test_production_session_secret.py tests_offline/test_root_and_docs_protection.py tests_offline/test_p0_school_domain.py` → **31 passed**

---

## Production hosts (current, pre-hardening deploy)

| Host | Health | Ready | Notes |
|------|--------|-------|-------|
| HostDzire | 200 | 200 Neon ok | Container healthy; weak session secret; local docs storage |
| Render | 200 | 200 Neon ok | Missing several env keys vs HD |

---

## Remaining blockers (ordered)

1. **Approve SESSION_SECRET rotation** (HD apply + Render set identical value).  
2. **Deploy** hardening commit to both hosts.  
3. Provide **R2/S3** credentials → enable shared document storage.  
4. Provide **SMTP** → configure + approve one test email.  
5. Provide **Razorpay live** keys → replace test keys on HD; add on Render.  
6. Provide **QA credentials** → finish Phase H authenticated E2E.  
7. **Approve** orphan DB stop.

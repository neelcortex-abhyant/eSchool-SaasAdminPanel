# Render deployment (single Neon PostgreSQL)

## Required environment variables

| Variable | Required | Notes |
| --- | --- | --- |
| `NEON_DATABASE_URL` | **Yes** | `postgresql+psycopg://…/eschool_saas_v1?sslmode=require` |
| `APP_ENV` | Yes | `production` |
| `SESSION_SECRET` | **Yes** | Cryptographically random, **≥32 chars**. Production refuses empty, `dev-session-secret`, or shorter values (boot fails). Rotating invalidates legacy signed admin cookies only; opaque v1 Bearer `auth_sessions` stay valid. |
| `ALLOW_DDL` | Yes | Must be `false` |
| `FRONTEND_ORIGIN` | Recommended | Comma-separated browser origins (localhost). Netlify `*.netlify.app` is allowed via CORS regex in `main.py`. |
| `V1_SESSION_TTL_MINUTES` | Optional | Default `10080` |
| `SCHOOL_BASE_DOMAIN` | **Yes** | `schoolsarthi.com`. Default school hosts are `<slug>.schoolsarthi.com`. Unset falls back to `APP_URL`'s host (default is the vendor demo host), which production now refuses. |
| `TRUSTED_PROXY_HOPS` | Recommended | `1` behind Render alone. `2` once the Netlify proxy forwards `x-forwarded-for`. Login rate limits then key on the real client instead of the shared proxy IP. |
| `DB_CONNECT_TIMEOUT_SECONDS` | Optional | Default `10`. A new DB connection that takes longer fails fast instead of hanging the request. |
| `APP_DEBUG` | Recommended | `false` in production. |
| `DOCS_BASIC_AUTH_USERNAME` | **Yes in production** | HTTP Basic user for `/docs`, `/redoc`, `/openapi.json`. |
| `DOCS_BASIC_AUTH_PASSWORD` | **Yes in production** | HTTP Basic password for documentation. Without both, production returns 503 on docs routes. |

**Region:** run the Render service in the **same region as Neon**. As of 2026-11-12 Render is in Oregon (`gcp-us-west1`) and Neon is in Singapore (`ap-southeast-1`). Every DB round trip crosses the Pacific, which makes a warm login take about 2.7 s and a one-query read about 1.1–1.5 s. Move Render to Singapore, or Neon to US West.

### Document storage (teacher/staff/student files, homework, study materials)

| Variable | Required for uploads | Notes |
| --- | --- | --- |
| `DOCUMENT_STORAGE_BACKEND` | **Yes** | `local` (single host) or `s3` (dual-backend shared). Default `none` → uploads return 503. |
| `DOCUMENT_STORAGE_PATH` | Required for `local` | Absolute path on a Render **persistent disk**, for example `/var/data/documents` with the disk mounted at `/var/data`. Must not be inside a `public`/`static`/`www` directory. |
| `DOCUMENT_S3_*` | Required for `s3` | `DOCUMENT_S3_BUCKET`, `DOCUMENT_S3_ACCESS_KEY_ID`, `DOCUMENT_S3_SECRET_ACCESS_KEY`, optional `DOCUMENT_S3_ENDPOINT_URL` / `DOCUMENT_S3_REGION` / `DOCUMENT_S3_PREFIX`. Private bucket only. See `ops/hostdzire/SHARED_DOCUMENT_STORAGE.md`. |
| `DOCUMENT_MAX_IMAGE_BYTES` | Optional | Default `5242880` (People uploads are further capped at 2 MB) |
| `DOCUMENT_MAX_FILE_BYTES` | Optional | Default `10485760` (People uploads are further capped at 5 MB) |

Render's normal filesystem is ephemeral: anything written outside a persistent disk is
lost on restart and redeploy, while the `person_documents` rows survive in Neon, so
downloads then return `404 Document file not found` when using `local`. For dual-backend
(HostDzire + Render) set `DOCUMENT_STORAGE_BACKEND=s3` with a private Cloudflare R2 or
AWS S3 bucket on **both** hosts (same credentials). The S3 adapter lives in
`app/services/v1/document_storage.py` (`boto3` is already in requirements). Plain
`S3_BUCKET_NAME` / `S3_ENDPOINT_URL` / `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY` /
`S3_REGION` aliases are accepted in addition to `DOCUMENT_S3_*`.

At boot the service logs `document_storage_unavailable reason=…` when uploads cannot work.

**Remove** obsolete MySQL variables if present: `DB_CONNECTION`, `DB_HOST`, `DB_PORT`,
`DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD`. They are no longer read.

Never commit real credentials. Set secrets only in the Render dashboard.

## Tenancy model

One Neon database. Schools are isolated with `school_id` (+ school-code header / admin cookie).
`schools.database_name` is legacy metadata only.

## Auth stacks (not merged)

- `/api/v1/*` → `v1_users` + `auth_sessions` (UUID)
- `/api/student|parent|teacher|staff|admin/*` → legacy `users` + `personal_access_tokens` / cookie

## Deploy commands (after approval)

```bash
# IMPORTANT: unset TEST_DATABASE_URL in the shell so Alembic cannot target the test DB.
# Alembic only uses TEST_DATABASE_URL when ALLOW_TEST_MIGRATIONS=1.

# From backend/ against the TARGET database (staging first):
export NEON_DATABASE_URL='postgresql+psycopg://USER:PASS@HOST/DB?sslmode=require'
unset TEST_DATABASE_URL
unset ALLOW_TEST_MIGRATIONS

# Confirm target before mutating:
python -c "from app.core.db_urls import safe_url_target, normalize_neon_database_url as n; import os; print(safe_url_target(n(os.environ['NEON_DATABASE_URL'])))"
alembic current

alembic upgrade head

# Start (Render start command example):
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

## Health checks

- `GET /health` — liveness (no DB open)
- `GET /ready` — requires `NEON_DATABASE_URL`
- `GET /health/ready` — runs `SELECT 1` against the database. Returns `{"status":"ready","db_ms":…}`, or 503 when the DB is unreachable. **Set this as the Render health check path**, and ping it every 10 minutes from an uptime monitor (e.g. UptimeRobot). On the free instance type that keeps the service and Neon awake. A cold start measured **83 s** on 2026-11-12, longer than the Netlify proxy can wait, so the login form spins on "Signing in…".

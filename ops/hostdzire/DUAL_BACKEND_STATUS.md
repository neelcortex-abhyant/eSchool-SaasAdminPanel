# Dual-backend status (2026-11-24)

## Live

| Component | Status |
| --- | --- |
| Render | Healthy; shared Neon; CORS OK for instituteera.com; `APP_ENV=local` / `/docs` open (**BLOCKED** fix) |
| HostDzire | Healthy; shared Neon; CORS OK; `APP_ENV=production`; `SCHOOL_BASE_DOMAIN=schoolsarthi.com` |
| Neon | `eschool_saas_v1` / alembic `20261106_0048` / 126 public tables |
| OpenAPI | 648 paths identical |
| Backups | Encrypted Neon dump verified (decrypt + plaintext SHA256 + pg_restore TOC) |
| Shared S3 storage | Code ready; production enablement **BLOCKED** (credentials + deploy) |

## Rollback (HostDzire env)

```bash
cp -a /opt/instituteera/compose/.env.bak.20261124T132542Z /opt/instituteera/compose/.env
cd /opt/instituteera/compose && docker compose up -d --force-recreate --no-deps api
```

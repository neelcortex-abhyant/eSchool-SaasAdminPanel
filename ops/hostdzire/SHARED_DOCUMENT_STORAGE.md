# Shared document storage for dual-backend (Render + HostDzire)

## Problem

`DOCUMENT_STORAGE_BACKEND=local` stores files on each host’s disk. Uploads on
Render are invisible on HostDzire (and the reverse). Neon only stores
`storage_key` metadata.

## Solution (code ready, credentials required)

Use S3-compatible private object storage on **both** deployments:

| Variable | Alias | Example |
| --- | --- | --- |
| `DOCUMENT_STORAGE_BACKEND` | — | `s3` |
| `DOCUMENT_S3_BUCKET` | `S3_BUCKET_NAME` | `instituteera-documents` |
| `DOCUMENT_S3_REGION` | `S3_REGION` | `auto` (R2) or AWS region |
| `DOCUMENT_S3_ENDPOINT_URL` | `S3_ENDPOINT_URL` | `https://<accountid>.r2.cloudflarestorage.com` |
| `DOCUMENT_S3_ACCESS_KEY_ID` | `S3_ACCESS_KEY_ID` | access key |
| `DOCUMENT_S3_SECRET_ACCESS_KEY` | `S3_SECRET_ACCESS_KEY` | secret |
| `DOCUMENT_S3_PREFIX` | `S3_PREFIX` | `documents` |

Preferred providers: **Cloudflare R2** or **AWS S3**. Bucket must be **private**
(no public ACL; app never emits public object URLs — downloads go through authenticated API).
Objects use the same key layout as local: `{school_id}/{owner_user_id}/{uuid}.{ext}`.

### Cloudflare R2 dashboard path

1. Cloudflare Dashboard → **R2 Object Storage** → Create bucket (private).
2. **Manage R2 API Tokens** → Create token with Object Read & Write on that bucket.
3. Note Account ID → endpoint `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`.
4. Paste keys into Render Environment + HostDzire `/opt/instituteera/compose/.env`
   via secure operator channel (not GitHub, not chat).

## Activation (requires approval)

1. Create private bucket + API token (no public access).
2. Set the env vars on **Render and HostDzire** (same bucket/credentials).
3. Deploy backend revision that includes the `s3` adapter (`boto3` in requirements).
4. Migrate existing local files (optional): upload under the same `storage_key`
   paths; never delete local originals until cross-host download is verified.
5. Cross-test: upload on Render → download on HostDzire; reverse; delete; ACL.

## Status

- Adapter: implemented in `backend/app/services/v1/document_storage.py`
- Env aliases: implemented in `backend/app/core/config.py`
- Production switch: **BLOCKED** until bucket credentials + deploy approval
- Local disks: retain as fallback; do not delete existing files (currently 0 files on HD)

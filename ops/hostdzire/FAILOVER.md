# Dual-backend failover (active–passive)

## Topology

| Role | Endpoint |
| --- | --- |
| Primary | `https://api.instituteera.com` (HostDzire) |
| Secondary | `https://eschool-backend-8322.onrender.com` (Render) |
| Database | Shared Neon `eschool_saas_v1` |

Frontend today still targets Render via Netlify env. Do **not** change production
DNS or `NEXT_PUBLIC_*` API URLs without explicit Phase H / traffic approval.

## Health monitors

- Path: `GET /health/ready` (DB round-trip)
- Interval: 30–60 seconds
- Unhealthy: non-200, timeout > 10s, or sustained high latency
- Soft liveness: `GET /health` (no DB)

## Routing rules (recommended)

1. Active–passive: send traffic to HostDzire while healthy.
2. Fail over to Render only after N consecutive failed ready checks (e.g. 3).
3. Fail back when HostDzire ready succeeds for M consecutive checks.
4. Retry policy: retry `GET`/`HEAD`/`OPTIONS` only. Never blind-retry
   `POST`/`PATCH`/`PUT`/`DELETE` (fees, payments, uploads).
5. Auth: v1 sessions are DB-backed → continuous across hosts when Neon is shared.
   Legacy signed cookies require identical `SESSION_SECRET` on both hosts.

## Preconditions before active–active

- [x] Shared Neon
- [x] Compatible OpenAPI contracts
- [x] HostDzire CORS for `https://instituteera.com`
- [ ] Shared S3 document storage enabled on both
- [ ] Render `APP_ENV=production` / `APP_DEBUG=false`
- [ ] Secret parity (`SESSION_SECRET`, Fernet, Razorpay, SMTP)
- [ ] Pool sizes tuned for dual clients

## Cloudflare Load Balancing (example)

Configure only after approval:

1. Origin pool: HostDzire (priority 1) + Render (priority 2)
2. Monitor: HTTPS `/health/ready` every 60s
3. Steering: failover (not random/weighted) until shared storage is live
4. Keep public hostname stable for the frontend

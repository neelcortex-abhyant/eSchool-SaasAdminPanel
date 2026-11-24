# Health monitoring checklist

## Endpoints

| Target | Liveness | Readiness |
| --- | --- | --- |
| HostDzire | `https://api.instituteera.com/health` | `https://api.instituteera.com/health/ready` |
| Render | `https://eschool-backend-8322.onrender.com/health` | `https://eschool-backend-8322.onrender.com/health/ready` |

## Recommended external monitor (UptimeRobot / Better Stack / Cloudflare)

- Interval: **60 seconds**
- Method: GET
- Path: `/health/ready`
- Alert when: status ≠ 200 for 2–3 consecutive checks
- Optional keep-warm ping every 10 minutes on Render free/sleeping plans

## Local cron example (HostDzire)

```cron
* * * * * root curl -fsS https://api.instituteera.com/health/ready >/dev/null || logger -t instituteera-health "ready failed"
```

Do not modify production DNS or enable automatic traffic cutover from this monitor alone.
See `FAILOVER.md`.

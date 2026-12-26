# School ERP release runbook

GitHub → Jenkins (its own server) → QA → approval → HostDzire (`163.227.192.33`) → checks → rollback if they fail.

Steps marked **APPROVAL** change production or an outside service. Do them only when the owner has agreed to that step.
Never paste passwords, tokens, keys or database addresses into chats, tickets, commits or Jenkins parameters.

## 1. Before anything else (APPROVAL)

1. **Render.** It runs the same code against the same Neon database, and may deploy every push to `main`.
   Turn off its auto-deploy before merging this branch. Stop its writes before the database move.
2. **Offsite backups.** On HostDzire create `/opt/instituteera/compose/backup-offsite.env` (mode 600):
   `OFFSITE_ENABLED=1` and `OFFSITE_RSYNC_TARGET=user@host:path`. Root needs an SSH key for that target.
   Copy `/var/lib/instituteera/backups/keys/backup.key` to a password manager: without it the copies cannot be
   opened, and it must not be stored beside them. Migrations stay blocked until a backup has an offsite copy.
3. **SSH.** Keep a second session open during all of this. Add an administrator account with a key and test it.
   Then set `PasswordAuthentication no` and `PermitRootLogin prohibit-password`, run `sshd -t`, reload SSH, log in
   again from a new window, and enable fail2ban.
4. **`backend/_release_apply_migrations.py`** applies every pending migration to `NEON_DATABASE_URL` with no approval
   or backup check. Do not run it. Decide whether to delete it.

## 2. Jenkins server

Current setup: Jenkins runs on the EaseMySeat machine (the same Jenkins that builds EaseMySeat);
nothing Jenkins-related is installed on HostDzire. See `ops/jenkins/EASEMYSEAT-SETUP.md` for the
jobs, credential IDs and agent labels to create there. The dedicated-server steps below are the
original alternative and are not used in the current setup.

Ubuntu LTS, 4 vCPU, 8 GB memory, 80 GB disk, Docker Engine with the Compose plugin. Open port 22, and ports 80 and 443
if GitHub's webhook will be used. Never use HostDzire for this.

    git clone <repository> /opt/school-erp && ln -s /opt/school-erp/ops/jenkins /opt/school-erp-jenkins
    install -d -m 700 /etc/school-erp-jenkins && install -d -o 1000 -g 1000 /srv/jenkins-agent
    cd /etc/school-erp-jenkins
    ssh-keygen -t ed25519 -N '' -f agent_ssh_key          # Jenkins to its agents
    ssh-keygen -t ed25519 -N '' -f hostdzire_deploy_key   # Jenkins to HostDzire
    openssl rand -hex 32 >github_webhook_secret
    openssl rand -base64 24 >admin_password
    openssl rand -base64 32 >backup_key                   # also keep a copy elsewhere

Put these there too, one value per file: `github_app_key`, `ghcr_token`, `smtp_password` (empty if unused),
`smoke_password`. Then `chown 1000:1000 *; chmod 400 *; chown root:root backup_key`.

| Value | Where it comes from |
|---|---|
| GitHub App | Repository access only to this repository. Read: contents, metadata, pull requests. Write: commit statuses, checks. Event: push. Webhook URL `https://<jenkins address>/github-webhook/`, secret from `github_webhook_secret`. Convert its key: `openssl pkcs8 -topk8 -nocrypt -in app.pem -out github_app_key` |
| `ghcr_token` | Token that can write packages. HostDzire gets a different one that can only read |
| `smoke_password` | A School ERP account made for these checks, with the lowest role that can sign in |
| `hostdzire_known_hosts` | `ssh-keyscan -t ed25519 163.227.192.33`. Compare its fingerprint with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on HostDzire. Mode 644 |

`.env` beside `docker-compose.yml`: `RELEASE_APPROVERS`, `DATABASE_APPROVERS` (Jenkins user names, comma-separated),
`ALERT_EMAIL`, `SMTP_HOST`, `SMTP_USER`, `GITHUB_APP_ID`, `GHCR_USER`, `SMOKE_EMAIL`, `DOCKER_GID`
(`stat -c %g /var/run/docker.sock`), `AGENT_SSH_PUBKEY` (contents of `agent_ssh_key.pub`), `JENKINS_PUBLIC_HOST`.

    docker compose up -d --build                    # add --profile public for the webhook
    ssh -L 8080:127.0.0.1:8080 <jenkins server>     # from your PC, then open http://127.0.0.1:8080

Sign in as `admin`, then create one account per approver under Manage Jenkins → Users, with the names used in `.env`.
Without the public profile, Jenkins still finds new commits every 30 minutes. `JENKINS_PUBLIC_HOST` can be the
server's IP address. Use a domain only after its ownership and DNS are confirmed.

**Limits to know.** The `docker` agent controls Docker, which equals root on the Jenkins server, and Jenkinsfiles come
from the branch being built. So anyone who can push a branch can take over Jenkins, including the HostDzire deploy key.
Give push access only to trusted people, require two-factor login and protect `main`. The deploy key itself can only run
the fixed commands of `release-wrapper.sh`. A Jenkins administrator can approve any release.

## 3. HostDzire (APPROVAL)

**Deploy account.** From a checkout, as root: `bash ops/hostdzire/install-release-access.sh hostdzire_deploy_key.pub`.
It does not restart anything. Then `docker login ghcr.io` as root with the read-only token.
From Jenkins, Health-Monitoring should now connect. It will report problems until a release and offsite backups exist.

**Public IP certificate.** Needs Certbot 5.4 or newer (`certbot/certbot:v5.12.1` works). Port 80 must serve
`/.well-known/acme-challenge/` from `/var/www/html` for the IP before the first request.

    docker run --rm -v /etc/school-erp/tls:/etc/letsencrypt -v /var/www/html:/var/www/html certbot/certbot:v5.12.1 \
      certonly --staging --preferred-profile shortlived --webroot --webroot-path /var/www/html \
      --ip-address 163.227.192.33 --cert-name school-erp-ip

When staging works, delete that certificate and repeat without `--staging`. It lasts about six days, so renewal must run
twice a day and be followed by `systemctl reload nginx`. Health-Monitoring warns three days before expiry.

**Nginx.** Copy `nginx-school-erp-routes.conf` to `/etc/nginx/snippets/school-erp-routes.conf` and
`nginx-school-erp.conf` to `/etc/nginx/conf.d/`. No other site may be `default_server`. Run `nginx -t`, then reload.
`api.instituteera.com` stays as it is, for the mobile apps.

**First release.** Until it, HostDzire has no frontend container, so `https://163.227.192.33/` shows an error.
Existing school logos stored by another host must be copied to `/var/lib/instituteera/school-logos` (owner 10001).
If the first release is rolled back, the old backend returns without a frontend; the Rollback job's frontend check
then fails, which is expected that one time.

## 4. Releasing

1. Merge to `main`. School-ERP-Pipeline tests, scans, builds and runs QA.
2. Release → Deploy-Production → enter the full commit SHA. An older commit also needs its pipeline build number.
3. A release approver accepts. If migrations are pending, a database approver reads `plan.txt` and accepts it.
4. The job takes a backup, proves it restores, migrates if approved, deploys all three images
   (backend, frontend, student web) and checks the public address. The student web runs at
   `/student/` on this address; reinstall the release wrapper and compose files first
   (`install-release-access.sh`) so the wrapper knows the student-web service.

| Result | Meaning |
|---|---|
| BLOCKED | A safety check refused. Production is unchanged, unless an approved migration had already finished |
| ROLLED BACK | The new release failed and the previous one runs |
| NEEDS ATTENTION | Look at HostDzire now: `school-erp-release status`, `/var/lib/school-erp-release/failed-*` |

**Rollback.** Release → Rollback, with a reason. Both images return together. The database is never downgraded, so
migrations must also work with the previous release: add first, remove in a later release.

## 5. Moving the database from Neon to HostDzire

`instituteera-db` on HostDzire is an **old copy** at revision `20261106_0048`. Never promote it.

**Rehearse (APPROVAL).** `/opt/instituteera/release-tools/rehearse-database-move.sh` as root. It reads Neon, restores into
a temporary container and compares every table. Do it at least twice, note the times, and check free memory first.

**Cutover (separate APPROVAL, in a maintenance window).** Go only if: a rehearsal had no differences, offsite backups
work, the backup key is stored elsewhere, and Render can no longer write.

1. Take a backup: `school-erp-release backup`.
2. Create `secrets/pg_primary_password` (URL-safe characters) and `/var/lib/instituteera/wal-archive`, owned by uid 999.
   Start the server: `docker compose --env-file /var/lib/school-erp-release/current.env --profile primarydb up -d postgres`.
3. Stop all writers: `docker stop instituteera-api`, and Render's service. Confirm Neon shows no other connections.
4. Dump Neon through its direct address, restore into `school-erp-postgres`, and run `compare_databases.py`.
   **Any difference cancels the move**: start the API again; it still uses Neon.
5. Keep a copy of `.env`. Point `NEON_DATABASE_URL` at
   `postgresql+psycopg://school_erp_owner:<password>@school-erp-postgres:5432/eschool_saas_v1`. The name stays because
   the application reads it. Recreate the API with the same image and test it.
6. Before reopening, going back means restoring the old `.env`. **After users write to HostDzire, Neon is out of date**
   and going back would lose their work: from then on, fix forward or restore a HostDzire backup.
7. Keep Neon untouched. Deleting it is another decision.

**Recovery to a point in time.** The daily `base_*.tar.gz.enc` plus `/var/lib/instituteera/wal-archive` can restore to any
minute since. Decrypt and unpack the base copy into a new, empty data directory, set
`restore_command = 'cp /wal-archive/%f %p'` and `recovery_target_time`, create `recovery.signal`, and start a **separate**
container on it. Check the data before replacing anything. The archive is on HostDzire only: if the whole server is lost,
up to a day of work is lost, from the last offsite copy.

## 6. Watching and recovering

- Health-Monitoring: every 5 minutes; emails when the state changes. If Jenkins itself is down nothing is sent, so also
  point an outside uptime service at `https://163.227.192.33/health/ready`.
- Backup-Verification: daily. Restores the newest backup into a throwaway database.
- **Jenkins backup:** put `OFFSITE_RSYNC_TARGET=...` in `/etc/school-erp-jenkins/backup.conf` and run
  `backup-jenkins.sh` daily from root's crontab.
- **Restoring Jenkins:** new server, section 2 with the same secret files, `docker compose create`, then
  `openssl enc -d -aes-256-cbc -pbkdf2 -in <file> -pass file:backup_key | tar -xz -C <jenkins-home volume>`, and start.
  Rehearse this once before relying on it. HostDzire keeps running while Jenkins is down.

## 7. Later, once a domain is confirmed

- DNS and certificate for the domain; add it next to the IP address.
- `ADMIN_RESET_URL` on HostDzire still points to `admin.example.com`, so password-reset links do not work.
- Mobile apps need a rebuild with the new `API_BASE_URL`. Keep `api.instituteera.com` until old versions are gone.
  Its certificate ends 22 Feb 2027.
- Netlify and Render: retire each only after its own approval.

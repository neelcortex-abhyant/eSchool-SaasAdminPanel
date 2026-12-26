# Running School ERP CI/CD on the EaseMySeat Jenkins

The EaseMySeat machine already runs Jenkins for EaseMySeat. School ERP shares that Jenkins —
there is no Jenkins on HostDzire (`163.227.192.33`) and none is installed there. Builds run on
the EaseMySeat machine, images go to GHCR by digest, and HostDzire only pulls and runs them.

Do **not** apply `casc.yaml` or `docker-compose.yml` from this folder on that machine: they
describe the original dedicated Jenkins server. Reuse the pipelines and jobs defined here.

## 1. Inventory the EaseMySeat Jenkins first

On the EaseMySeat machine, record (no changes yet):

- Jenkins URL, version, and how it was installed (native package, Docker, …).
- Existing jobs and their names — EaseMySeat uses one thin pipeline per app calling
  `/srv/jenkins/scripts/deploy-easemyseat-*.sh`. Those jobs stay untouched.
- Agent labels available (`Manage Jenkins → Nodes`), and the built-in node's executor count.
- Installed plugins, at least: Pipeline, Git, GitHub (or generic webhook), Credentials,
  SSH Credentials, Copy Artifact, JUnit, Matrix Authorization, Job DSL (only if you use
  `jobs.groovy`).
- Where `/srv/jenkins/scripts/` scripts live, so new eSchool helper scripts sit beside them.

## 2. Credentials to create (IDs must match the pipelines)

Create these in the Jenkins credential store. Values never go into the repository or build logs.

| ID | Kind | Used by |
|---|---|---|
| `github-app-school-erp` | GitHub App or username/token with read access to both repos | All SCM checkouts |
| `ghcr-push` | Username/password: GHCR user + token with `write:packages` | Root `Jenkinsfile`, student `Jenkinsfile` |
| `hostdzire-deploy-ssh` | SSH private key (the restricted deploy key) | `Release/Deploy-Production`, all `Release/*` jobs — folder-scoped only |
| `live-smoke-account` | Username/password: School ERP account for post-release checks | `Release/Deploy-Production` |
| `hostdzire_known_hosts` | File: output of `ssh-keyscan -t ed25519 163.227.192.33` | SSH host verification |

Folder-scoping matters: the production credentials exist only in the `Release` folder (see
`jobs.groovy`), so ordinary jobs can never read them.

Environment values the pipelines read (set on the `Release` folder or globally, as appropriate):
`DEPLOY_HOST=163.227.192.33`, `DEPLOY_USER` (rendered by the SSH credential),
`RELEASE_APPROVERS`, `DATABASE_APPROVERS`, `ALERT_EMAIL` (optional).

## 3. Agents

The pipelines use `agent { label 'docker' }` and `agent { label 'release' }`. On the shared
machine, give the built-in node those labels (`Manage Jenkins → Nodes → built-in → Configure →
Labels: docker release`). Builds run Docker containers on this host, like the EaseMySeat scripts.

Keep the built-in node's executors low (1–2) so a School ERP PostgreSQL test run cannot starve
EaseMySeat builds; every pipeline here already sets `disableConcurrentBuilds()` where it matters
and discards old logs.

## 4. Jobs

Create one folder or view named **School ERP** and these jobs. Each is “Pipeline script from SCM”:

| Job | Repository | Script path | Notes |
|---|---|---|---|
| `School-ERP-Pipeline` | `eSchool-SaasAdminPanel` | `Jenkinsfile` (root) | Multibranch: builds every branch; images + QA on `main` only |
| `Backend-CI` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/backend-ci.Jenkinsfile` | Parameter `GIT_SHA`; called by the pipeline |
| `Frontend-CI` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/frontend-ci.Jenkinsfile` | Parameter `GIT_SHA` |
| `Student-Web-Pipeline` | `eSchool-SaasStudentWebCode` | `Jenkinsfile` (repo root) | Publishes `student-web.properties` |
| `Deploy-QA` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/deploy-qa.Jenkinsfile` | Called by the pipeline |
| `Release/Deploy-Production` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/deploy-production.Jenkinsfile` | Manual, approval-gated |
| `Release/Database-Migration` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/database-migration.Jenkinsfile` | Started by Deploy-Production |
| `Release/Rollback` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/rollback.Jenkinsfile` | Manual, needs a reason |
| `Release/Health-Monitoring` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/health-monitoring.Jenkinsfile` | Cron every 5 minutes |
| `Release/Backup-Verification` | `eSchool-SaasAdminPanel` | `ops/jenkins/pipelines/backup-verification.Jenkinsfile` | Cron daily |

If the Job DSL plugin is installed, `jobs.groovy` creates the same definitions in one run;
otherwise create them by hand from this table. `School-ERP-Pipeline` as multibranch needs a
GitHub webhook (`/github-webhook/`) plus the 30-minute periodic scan as a safety net;
`Student-Web-Pipeline` gets its own webhook or polling (it is a plain pipeline job).

Light-weight checkout is assumed; credentials on multibranch and pipeline jobs must be the
`github-app-school-erp` credential above.

## 5. Registry (GHCR)

Packages (created on the first push, owned by `neelcortex-abhyant`):

- `school-erp-backend`
- `school-erp-frontend`
- `school-erp-student-web`

Each pipeline run pushes `<full-sha>` tags only — never `latest` — and records the digest.
HostDzire pulls by digest with `pull_policy: never` semantics via the release wrapper, which
also verifies the `org.opencontainers.image.revision` label equals the recorded SHA.
HostDzire needs pull access: either public packages or a read-only GHCR token in
`/etc/school-erp/ghcr_pull_token` (see `ops/hostdzire/install-release-access.sh`).

## 6. First trial run (no production)

1. Push `ci/jenkins-pipeline` and `fix/payment-confirmation`. Run `School-ERP-Pipeline` on
   `ci/jenkins-pipeline`: Backend-CI, Frontend-CI and scans run; images/QA are skipped off `main`.
2. Run `Student-Web-Pipeline` on its `main`: expect a published student-web image and the
   `student-web.properties` artifact.
3. Only after a separate, explicit merge of the payment fix into the release line does `main`
   produce images, QA results and `release.properties` (now including `STUDENT_SHA` /
   `STUDENT_IMAGE` copied from the last green student build).
4. Before the first production release, install the updated wrapper, compose and nginx files on
   HostDzire (`ops/hostdzire/install-release-access.sh`, root) and rehearse
   `Release/Deploy-Production` in QA only. Production itself stays behind its approval gates.

## 7. Day-to-day

- Releases: `Release → Deploy-Production` with the full commit SHA (see `../hostdzire/RUNBOOK.md`).
- Rollback: `Release → Rollback` with a reason. All three images return together; the database
  is never downgraded.
- If a build fails on `main`, the pipeline mails `ALERT_EMAIL` and nothing is published further.
- Back up the Jenkins home directory (jobs, credentials metadata) with the EaseMySeat backup;
  credential secrets themselves live in the Jenkins store on that machine only.

## 8. Removing this setup

Delete the School ERP folder/jobs and its credentials from the EaseMySeat Jenkins. EaseMySeat
jobs, HostDzire and GHCR images are unaffected; HostDzire keeps running the last release.

# QA round 4: login, session, domain preview, regression

**Branch and scope:**
- Branch `qa/p0-login`, 19 Nov 2026, on main `68d0d2d`, which includes Nitish's `21df61a` (login gate), `b18e11a` (fee auto-assign) and `1b5a38d` (DB pool fix).
- Frontend only. It uses Nitish's API, with no backend changes and no new API.
- Nothing was created on Render, and no real credentials were used. The live site was checked only with a made-up email address.

## Results

| Check | Result |
| --- | --- |
| Unit and component tests | 23 files, **194 / 194 pass** (10 new in `tests/qa-round4.test.tsx`; 2 domain tests updated) |
| Type check, production build | Pass; 0 build warnings |
| Regression script, local production build with the fake API | **17 Passed, 0 Failed, 3 Blocked** (Branch) at [`qa-screenshots/round4/`](qa-screenshots/round4/) (`results.json`) |
| Same script on the live site, deployed **before** this fix, signed out only | 5 Passed, **3 Failed** (double submit, domain ×2), the rest Blocked (no QA account): [`round4/live-before/`](qa-screenshots/round4/live-before/) |

**Regression tools:**
- **Script:** `qa/round4-regression.mjs`. It uses Playwright (`playwright-core`) with the installed Chrome, and reads any credentials from the environment only.
- **Manual checklist:** [QA_ROUND4_CHECKLIST.md](QA_ROUND4_CHECKLIST.md).

## Issue 1 (P0): Login stuck on "Signing in…": fixed (frontend), backend part fixed by Nitish

### Root cause: both frontend and backend

**1. Backend cold start, with no time limit in the frontend (frontend fix).**
- Render puts the API to sleep when it's idle. The first request then takes up to ~80 s; Nitish measured 83 s.
- The login request had no time limit, so the button stayed on "Signing in…" for as long as the request was pending.
- It still happens on the deployed site. This round, a wrong-password sign-in during a cold start was still spinning after 60 s. Warm, the same request answers in 0.46 s.

**2. Backend access rule mismatch (fixed by Nitish in `21df61a`).**
- Login succeeded for some School Admins, but every page then answered 403. The panel looked signed in but couldn't load.
- Login now refuses those accounts up front, with a clear 403 `detail` (awaiting approval, suspended, and so on).
- Nitish's `1b5a38d` also fixes the 500s that 20+ requests at once caused right after sign-in.

**3. Why a new tab went back to login (frontend fix).**
- When login never finished, the `v1_session` cookie was never set, so the sign-in guard sent every new tab to `/login`.
- When it did finish, the cookie had no lifetime, so it ended when the browser closed.

**4. A loop (frontend fix).** If the cookie survived but the saved token didn't (storage cleared), `/login` sent the user to `/dashboard`, and nothing sent them back.

### Fixes

| Area | Change |
| --- | --- |
| Time limits | Every API call stops after 90 s and sign-in after 45 s. The message is "The server is taking too long to answer. It may be starting up; please try again in a few seconds." File uploads have no limit. The Next proxy stops after 25 s with a 504 "starting up" message. |
| Wake-up | The sign-in page pings `/health/ready` when it opens, so Render is starting while the user types. |
| Loading state | Always reset on failure, timeout or network error. It stays on only while it moves to the panel after success. |
| Messages | 401 → "Invalid email or password."; 403/429 → the server's reason; 422 → "Enter a valid email address and your password."; 5xx → "The sign-in service had a problem…"; timeout and offline get their own messages. |
| Double submit | A ref guard: three submits in the same tick send one request. The live site sends 3 today. |
| Session | Token in localStorage, plus a `v1_session` cookie that lasts until the token's `expires_at` (`Secure` on https). It survives a refresh, a new tab and a browser restart (checked with a saved browser state). |
| Expired / no loop | A 401 with a saved token, or the cookie without a token, clears the session and opens `/login?expired=1&next=…` (or `/login`). Signed-out visits get `/login?next=…`. |
| Proxy | Passes the real client IP (`x-forwarded-for` / Netlify's header), so the backend's per-IP sign-in limit doesn't treat everyone as one IP. |

**Evidence (screenshots):**
- `01` wrong password
- `02` 403 reason
- `03a/03b` spinner, then the timeout message after 45 s
- `04` protected-page redirect
- `05` stale cookie back to sign-in
- `06` 375 px
- `10`–`11` signed in, new tab
- `16` expired session

**Still needed (not code):**
- **Render free tier sleeps.** The frontend now copes, but the first sign-in after idle can still take up to ~80 s. To remove the wait:
  - keep the service warm (an uptime ping to `/health/ready` every 10 min), or
  - move to a paid instance.
  Decision: owner/Nitish.

## Issue 2 (P1): Domain preview showed only "qa-sunrise-1105": fixed

**Cause:** in "pending" mode, the panel never called the availability API, and no root domain was configured on Netlify, so it had nothing to add after the prefix.

**Fix:**
- The panel now asks `GET /schools/subdomain-availability` (Nitish's route) as the user types, and shows the server's `hostname` and `base_domain`.
- This works for both **Default** and **Custom** (the custom hint shows the full fallback address).
- Nothing is hard-coded and there's no `.localhost`. If the server is unreachable, it falls back to `NEXT_PUBLIC_SCHOOL_ROOT_DOMAIN`.
- Before the first answer, the suffix shows "…".
- An answer counts only for the address it was given, so a 2-letter address no longer shows the previous "available". The live site shows "ab — we'll confirm it's free…".
- Format problems (too short, reserved) show at once.
- Taken addresses show the server's message and suggestions.
- After registration, the server's `hostname` is used.

**Evidence:** `07` full host, `08` custom, `09` taken.

**⚠ Config to fix:** Render currently answers `base_domain: "eschool-saas.wrteam.me"`, which is the vendor's demo domain. So the preview will show `qa-sunrise-1105.eschool-saas.wrteam.me` until:
- **Render:** `SCHOOL_BASE_DOMAIN` is set to the platform domain (Nitish suggests `schoolsarthi.com`), and
- **Netlify:** `NEXT_PUBLIC_SCHOOL_ROOT_DOMAIN` is set to the same value (used only as a fallback).

## Issue 3 (P2): Terms, Privacy, Refund policy: unchanged

- The pages still open publicly.
- **No legal text was written.** They keep their "being finalised" notices until approved wording is supplied (`lib/marketing/legal.ts`, `lib/marketing/refund.ts`).

## Issue 4 (P1): Regression retest

The local results use the fake API, with the same routes and shapes as Nitish's backend. The live results need a QA account and your OK.

| Module | Check | Local | Live |
| --- | --- | --- | --- |
| Login | Wrong password, error, button usable | **Passed** | **Passed** (when warm) |
| Login | Double submit = one request | **Passed** | **Failed** before fix (3 requests) |
| Login | 403 reason shown | **Passed** | Blocked (needs such an account) |
| Login | No endless spinner (45 s limit) | **Passed** | **Failed** before fix (still spinning after 60 s on a cold start) |
| Session | Protected page → `/login?next=` | **Passed** | **Passed** |
| Session | Stale cookie → back to sign-in, no loop | **Passed** | **Passed** |
| Session | Sign in → School panel; refresh, new tab, restart | **Passed** | Blocked (QA account) |
| Session | Expired token → `/login?expired=1&next=` | **Passed** | Blocked (QA account) |
| Domain | Full hostname, both options; invalid/taken | **Passed** | **Failed** before fix (prefix only) |
| Fees | Wording matches the auto-assign rule (`b18e11a`) | **Passed** | Blocked (QA account) |
| Fees | Assign to whole class (`POST /fee-structures/{id}/assign-class`) shows counts | **Passed** | Blocked (writes data) |
| Fees | Structures, assignments, concessions, collection, receipts | Unchanged since round 3 (Verified) | Blocked (QA account) |
| Admission | Required fields flagged, nothing sent | **Passed** | Blocked (QA account) |
| Admission | Create, duplicate admission number, class → section | Unchanged since round 2 (Verified) | Blocked (writes data) |
| Branch | Add/edit/disable, admin, switcher, isolation | **Blocked** | **Blocked**: screens not built, waiting on your approval (API exists in `5fdc23f`) |
| UI | 375 px sign-in, no console errors | **Passed** | **Passed** |

### Fee rule change (from Nitish's `b18e11a`)

The round 3 wording ("a student owes a structure only after it's assigned") became wrong when the backend started assigning class structures automatically. Updated:
- **Page text, banner, empty table and dialog:** an active class structure is assigned to every enrolled student of the class when it's added. Individual assignment is for optional fees (like transport) or a student outside the class. Concessions lower what a student owes.
- **New "Assign to whole class" button** (Assignments, once a class structure is chosen):
  - It asks for confirmation, then calls `POST /school-admin/fee-structures/{id}/assign-class`.
  - The toast reports the server's counts, for example "Assigned to 4 students. 26 students already had it."
  - Repeating it is safe.
  - Evidence: `13`, `14a`, `14b`.

## Files

**Login and session:**
- `lib/api.ts`
- `app/login/LoginForm.tsx`
- `lib/backendProxy.ts`
- `components/AdminShell.tsx`

**Domain:**
- `lib/domains/{types,client}.ts`
- `components/domains/DomainStep.tsx`
- `components/marketing/RegisterSchoolForm.tsx`

**Fees:**
- `lib/ops/{feeCopy,fees}.ts`
- `components/ops/notes.ts`
- `app/(admin)/school/fees/{structures,assignments}/page.tsx`

**Tests and QA:**
- `tests/qa-round4.test.tsx` (new)
- `tests/{domains-real,qa-round3}.test.tsx`
- `qa/round4-regression.mjs`
- `docs/QA_ROUND4_CHECKLIST.md`
- screenshots in `docs/qa-screenshots/round4/`

## Deploy

Not committed or pushed. Pushing to main deploys to Netlify, and that waits for your approval.

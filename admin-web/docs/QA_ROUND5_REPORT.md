# QA round 5: login, session, domain preview, regression (retest)

**Scope:**
- Branch `qa/p0-login`, 28 Nov 2026, on main `ae930c3`, which includes Nitish's new routes from 26 Nov.
- Frontend only. It uses Nitish's API; no backend changes and no new API.
- Nothing was created on Render, and no real credentials were used.

**Builds tested:**
- **(a) Fake API:** a local production build against a fake API with the same routes and shapes as Nitish's backend.
- **(b) Live Render API:** a local production build against the live Render API through the panel's own proxy. It ran only the wrong-password and signed-out checks.
- **(c) The deployed site:** https://instituteera.com, which still runs the build from before round 4 (not deployed yet).

## Results

| Check | Result |
| --- | --- |
| Unit and component tests | 23 files, **196 / 196 pass** (2 new this round) |
| Type check, production build | Pass, 0 warnings |
| (a) fake API | **17 Passed, 0 Failed, 3 Blocked** (Branch) |
| (b) live Render API | **9 / 9 Passed**: wrong password, double submit, sign-in redirects, no loop, 375 px, full hostname, both domain options, invalid/reserved address, no console errors |
| (c) deployed site (old build) | **3 Failed**: double submit (3 requests), full hostname missing ×2. Fixed in this branch; needs deploy. |

- **Screenshots:** in [`qa-screenshots/round5/`](qa-screenshots/round5/), with subfolders `live-render/` and `deployed-before/`.
- **Regression script:** `qa/round4-regression.mjs`.
- **Manual checklist:** [QA_ROUND4_CHECKLIST.md](QA_ROUND4_CHECKLIST.md).

## Issue 1 (P0): Login stuck on "Signing in…": Passed (needs deploy)

**Root cause** (unchanged from [round 4](QA_ROUND4_REPORT.md)): frontend and backend both contributed.
- **Frontend:**
  - There was no time limit, so a Render cold start (up to 89 s measured this week) left the button spinning.
  - The session cookie had no lifetime, so new tabs went to login.
  - A cookie without a token caused a redirect loop.
- **Backend (Nitish, `21df61a`):** login succeeded, but every page then answered 403.

**This round:**
- Rechecked against live Render: wrong password shows "Invalid email or password." and the button works again.
- One request per double submit.
- Signed-out pages go to `/login?next=…`.
- A stale cookie returns to sign-in, with no loop.
- On the fake API, these were also checked: success → `/school`, refresh, new tab, browser restart, expired session → `/login?expired=1&next=…`, and the 45 s timeout message.
- **Render CORS:** allows `https://instituteera.com`, `www`, and `*.netlify.app`. localhost is not allowed (expected; the proxy covers local runs).

## Issue 2 (P1): Domain preview: Passed (needs deploy)

- Live Render now returns `hostname: "qa-sunrise-1105.schoolsarthi.com"` and `base_domain: "schoolsarthi.com"`.
- The preview shows that full hostname for **Default** and in the **Custom** fallback text. It updates as you type and flags short or reserved addresses at once; taken addresses show the server's message.
- Nothing is hard-coded and there's no `.localhost`.

**Decision for the owner:** the brand is now **InstituteEra** and the site is on `instituteera.com`, but Render's `SCHOOL_BASE_DOMAIN` is `schoolsarthi.com`. If school sites should be `myschool.instituteera.com`:
- change `SCHOOL_BASE_DOMAIN` on Render;
- add a wildcard DNS record `*.instituteera.com`;
- add the matching Netlify domain alias.
The panel follows automatically.

## Issue 3 (P2): Policy pages: unchanged by design

Terms, Privacy and Refund still open from the footer and registration (new tab); they are unchanged since round 3, when they were checked at 1366 and 375 px. **No legal text was written.** The placeholder stays until the business/legal owner supplies approved wording (`lib/marketing/legal.ts`, `lib/marketing/refund.ts`).

## Issue 4 (P1): Regression

| Module | Check | Result |
| --- | --- | --- |
| Admission | Form opens; required fields flagged; nothing sent | **Passed** (fake API) |
| Admission | Create, edit, profile with real data | **Blocked**: needs a QA school-admin account and OK to write on Render |
| Fees | Structures, wording for class auto-assign, Assign to whole class with server counts | **Passed** (fake API) |
| Fees | **New:** edit a concession (Nitish's `PATCH /fee-concessions/{id}`) | **Passed** (unit test); the Edit button now shows in live mode, and student/structure are locked while editing |
| Fees | Collection, receipts, outstanding with real data | **Blocked**: QA account |
| Branch | Listing, create/edit, profile, permissions, isolation | **Blocked**: the branch API exists (`5fdc23f`), but the screens were never approved or built |
| Marketing | **New:** Request demo with Nitish's `POST /public/demo-requests` | **Passed** (unit test). Until his migration 0049 runs, the route answers 503; the form says the request wasn't sent and offers email, never a false success. |

## For Nitish

1. **Migration `0049_demo_requests`:** apply it on Neon. Until then the demo form can't store requests.
2. **`SCHOOL_BASE_DOMAIN`:** confirm `schoolsarthi.com` versus `instituteera.com` with the owner (see Issue 2).
3. **Domain settings routes** (`GET/PATCH /school-admin/domain`, `/verify`) match the panel's contract exactly. The panel switches to them with `NEXT_PUBLIC_DOMAINS_API_MODE=live` once school sites resolve (wildcard DNS). It's left off for now so no site is shown as "Live" before its address works.
4. **Mobile app:** 108 of the 135 `/api/…` routes the staff app calls are still contract stubs (501) in `app/api/stubs.py`, so most app screens fail after login. Suggested porting order: teacher timetable/subjects/student list → attendance → staff timetables, leaves → announcements, profile → the rest.
5. **Cold start:** Render took up to 89 s to wake. Use a paid instance or a `/health/ready` ping every 10 min.

## Deploy

Not committed or pushed. Pushing to main deploys to Netlify (instituteera.com); waiting for the owner's approval.

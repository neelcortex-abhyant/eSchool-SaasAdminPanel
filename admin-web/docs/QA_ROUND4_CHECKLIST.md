# QA round 4: manual checklist (live site)

Run on https://eschool-saas.netlify.app after the `qa/p0-login` changes are deployed.

**Before you start:**
- Use a **QA school-admin account** made for testing, never a real school's.
- Steps marked ✎ write data. Run them only on a QA school, with the owner's OK.

The same checks are automated in `qa/round4-regression.mjs`. Run it with:

```bash
NODE_PATH=<folder with playwright-core> BASE_URL=https://eschool-saas.netlify.app QA_EMAIL=… QA_PASSWORD=… node qa/round4-regression.mjs
```

Without `QA_EMAIL`, it runs only the signed-out checks, which use a made-up address.

## Login and session (P0)

| # | Step | Expected | Result |
| --- | --- | --- | --- |
| 1 | Sign in with a wrong password | "Invalid email or password." Sign in works again | |
| 2 | Double-click Sign in, or hold Enter | One `/auth/login` request (DevTools → Network) | |
| 3 | Sign in after the backend has been idle for 15+ minutes | The page says "Signing in…". It either signs in, or after 45 s says "The server is taking too long… may be starting up". It never spins forever. | |
| 4 | Sign in with the QA account | Opens `/school` within a few seconds | |
| 5 | Refresh (F5) | Still signed in | |
| 6 | Open `/school/fees/structures` in a new tab | Still signed in, with no trip to `/login` | |
| 7 | Quit the browser fully, reopen, then open `/school` | Still signed in (until the token expires) | |
| 8 | Log out, then open `/school/students` | `/login?next=%2Fschool%2Fstudents`; after signing in, you land on Students | |
| 9 | DevTools → Application: delete `v1_access_token` from Local Storage, then open `/login` | You end on the sign-in form, with no redirect loop | |
| 10 | Sign in with a school awaiting approval or suspended (if a QA one exists) | The server's reason is shown, not a spinner | |

## Domain preview (P1)

| # | Step | Expected | Result |
| --- | --- | --- | --- |
| 11 | `/register-school` → type school name "QA Sunrise 1105" | The address fills in; the suffix shows the server's domain (now `.eschool-saas.wrteam.me`, see the report) | |
| 12 | Edit the address to `qa-sunrise-1105` | "✓ qa-sunrise-1105.<domain> is available" | |
| 13 | Choose **Custom domain** | The hint shows the full default address `qa-sunrise-1105.<domain>` | |
| 14 | Type `ab`, then `admin` | "Use at least 3 characters." / "reserved"; never "available" | |
| 15 | Type the address of an existing school | "already taken" plus suggestions | |
| 16 | Search the page for `localhost` | Not found | |

Don't submit registration on the live site. It creates a real school.

## Fees (regression and new rule)

| # | Step | Expected | Result |
| --- | --- | --- | --- |
| 17 | Fees → Fee structures | The text says an active structure is assigned to the class's enrolled students when it's added | |
| 18 | ✎ Add an active structure for a QA class with students | Saved; those students then appear under Assignments for it | |
| 19 | Assignments → pick that structure → **Assign to whole class** → confirm | "Assigned to N students…" or "All N students already have this fee structure." Running it again changes nothing. | |
| 20 | ✎ Assign to a student (optional fee such as transport) | Added; a second try says "already has these fees" | |
| 21 | ✎ Add a concession | The student's balance (Collect fees / Outstanding) drops by that amount | |
| 22 | ✎ Collect a payment, then open the receipt | Paid amount and receipt match; one payment even after a double-click | |
| 23 | Split a structure into 2 installments | Labels are "Installment 1" and "Installment 2", amounts split evenly | |

## Admission (regression)

| # | Step | Expected | Result |
| --- | --- | --- | --- |
| 24 | Students admission → Submit empty | Required fields are flagged; nothing is sent | |
| 25 | Choose class, then change it | Section resets; old class/section errors clear | |
| 26 | ✎ Admit a QA student | Saved; it appears in Students, search finds it | |
| 27 | ✎ Admit again with the same admission number | The server's duplicate message shows on Admission no. | |

## Branch management: BLOCKED

These wait on the owner's approval to build the screens (the backend API exists in `5fdc23f`, `X-Branch-Id`):
- Add, view, edit and disable a branch
- Branch admin and the branch switcher
- Branch-scoped admission and fees
- Branch 1 unchanged after Branch 2 writes

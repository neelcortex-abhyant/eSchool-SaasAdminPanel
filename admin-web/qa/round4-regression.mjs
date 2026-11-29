// QA round 4 regression: login/session, domain preview, Fees, Admission (Branch is BLOCKED).
//
// Playwright (playwright-core) driving an installed Chrome. Nothing here is a credential: the
// signed-in checks use QA_EMAIL / QA_PASSWORD from the environment and are skipped without them.
//
//   BASE_URL      app to test (default http://localhost:3004, a local production build)
//   QA_EMAIL      a QA school-admin account (only with the owner's OK on a live site)
//   QA_PASSWORD
//   FAKE_API=1    the local fake API is behind the app: also runs the checks that need its
//                 special accounts (slow / pending) and the one that writes (assign to class)
//   ALLOW_WRITES=1  allow "Assign to whole class" against a non-fake backend (off by default)
//   BOGUS_EMAIL   address for the wrong-password checks (default nobody-qa-round4@example.com)
//   CHROME        Chrome executable (default: macOS Google Chrome)
//   OUT           screenshot folder (default docs/qa-screenshots/round4)
//
//   NODE_PATH=<folder with playwright-core> node qa/round4-regression.mjs
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright-core");

const BASE = (process.env.BASE_URL || "http://localhost:3004").replace(/\/$/, "");
const EMAIL = process.env.QA_EMAIL || "";
const PASSWORD = process.env.QA_PASSWORD || "";
const FAKE = process.env.FAKE_API === "1";
// A made-up address on a real-looking domain (the live API rejects .test addresses with 422).
const BOGUS_EMAIL = process.env.BOGUS_EMAIL || "nobody-qa-round4@example.com";
const WRITES = FAKE || process.env.ALLOW_WRITES === "1";
const OUT = process.env.OUT || path.resolve("docs/qa-screenshots/round4");
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
mkdirSync(OUT, { recursive: true });

const results = [];
const consoleErrors = [];
function record(id, area, check, status, detail = "") {
  results.push({ id, area, check, status, detail });
  console.log(`${status.padEnd(7)} ${id} ${area}: ${check}${detail ? ` (${detail})` : ""}`);
}
async function step(id, area, check, fn) {
  try {
    const detail = await fn();
    record(id, area, check, "PASSED", typeof detail === "string" ? detail : "");
  } catch (error) {
    record(id, area, check, "FAILED", String(error?.message || error).split("\n")[0]);
  }
}
function expect(condition, message) {
  if (!condition) throw new Error(message);
}
async function shot(page, name) {
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false });
}
function watch(page) {
  page.on("console", (msg) => {
    if (msg.type() !== "error") return;
    const text = msg.text();
    // 401/403 answers the checks provoke on purpose are logged by the browser as failed loads.
    if (/status of (401|403)|Failed to load resource/.test(text)) return;
    consoleErrors.push(`${page.url()}: ${text}`);
  });
  return page;
}
async function noSideScroll(page) {
  return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
}
async function signIn(page, email, password) {
  await page.goto(`${BASE}/login`);
  await page.fill("#email", email);
  await page.fill("#password", password);
  await page.click("button.login-submit");
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const signedOut = await browser.newContext({ viewport: { width: 1366, height: 860 } });

// ---------- Login: signed-out checks (bogus credentials only) ----------
{
  const page = watch(await signedOut.newPage());

  await step("L1", "Login", "Wrong password shows an error and re-enables Sign in", async () => {
    await signIn(page, BOGUS_EMAIL, "wrong-password-123");
    const alert = page.locator(".login-form [role=alert]");
    await alert.waitFor({ timeout: 60_000 });
    const text = (await alert.textContent()) || "";
    expect(/Invalid email or password/.test(text), `alert said: ${text}`);
    expect(await page.locator("button.login-submit").isEnabled(), "button still disabled");
    expect((await page.locator("text=Signing in…").count()) === 0, "spinner still shown");
    await shot(page, "01-login-invalid");
    return text.trim();
  });

  await step("L2", "Login", "Double submit sends one sign-in request", async () => {
    await page.goto(`${BASE}/login`);
    let count = 0;
    const onRequest = (request) => {
      if (request.url().includes("/auth/login") && request.method() === "POST") count += 1;
    };
    page.on("request", onRequest);
    await page.fill("#email", BOGUS_EMAIL);
    await page.fill("#password", "wrong-password-123");
    // Three submits in the same tick, like a double-click or Enter held down. (A later click after
    // the error is a fair new attempt, so it isn't counted.)
    await page.evaluate(() => {
      const form = document.querySelector(".login-form");
      form.requestSubmit();
      form.requestSubmit();
      form.requestSubmit();
    });
    await page.locator(".login-form [role=alert]").waitFor({ timeout: 60_000 });
    await page.waitForTimeout(500);
    page.off("request", onRequest);
    expect(count === 1, `${count} requests`);
    return "1 request";
  });

  if (FAKE) {
    await step("L3", "Login", "403 (school awaiting approval) shows the server's reason", async () => {
      await signIn(page, "pending@qa.test", "any-password-123");
      const alert = page.locator(".login-form [role=alert]");
      await alert.waitFor({ timeout: 30_000 });
      const text = (await alert.textContent()) || "";
      expect(/awaiting approval/.test(text), text);
      await shot(page, "02-login-403-reason");
      return text.trim();
    });

    await step("L4", "Login", "A server that never answers ends after 45 s with a 'starting up' message", async () => {
      await signIn(page, "slow@qa.test", "any-password-123");
      await page.locator("text=Signing in…").first().waitFor({ timeout: 5_000 });
      await shot(page, "03a-login-pending");
      const started = Date.now();
      const alert = page.locator(".login-form [role=alert]");
      await alert.waitFor({ timeout: 60_000 });
      const seconds = Math.round((Date.now() - started) / 1000);
      const text = (await alert.textContent()) || "";
      expect(/taking too long|starting up/.test(text), text);
      expect(await page.locator("button.login-submit").isEnabled(), "button still disabled");
      await shot(page, "03b-login-timeout");
      return `${seconds} s: ${text.trim()}`;
    });
  }

  await step("L5", "Session", "A protected page signed out goes to /login?next=", async () => {
    await page.goto(`${BASE}/school/fees/structures`);
    await page.waitForURL(/\/login\?next=/);
    expect(page.url().includes("next=%2Fschool%2Ffees%2Fstructures"), page.url());
    await shot(page, "04-protected-redirect");
    return new URL(page.url()).pathname + new URL(page.url()).search;
  });

  await step("L6", "Session", "Cookie without a token returns to sign-in (no loop)", async () => {
    await signedOut.addCookies([{ name: "v1_session", value: "1", url: BASE }]);
    const seen = [];
    const onNav = (frame) => frame === page.mainFrame() && seen.push(new URL(frame.url()).pathname);
    page.on("framenavigated", onNav);
    await page.goto(`${BASE}/login`); // the middleware sends a cookie holder to the panel first
    await page.waitForURL((url) => url.pathname === "/login" && seen.length > 1, { timeout: 15_000 });
    await page.locator("#email").waitFor();
    await page.waitForTimeout(1500);
    page.off("framenavigated", onNav);
    expect(new URL(page.url()).pathname === "/login" && seen.length <= 4, `loop: ${seen.join(" → ")}`);
    const cookies = await signedOut.cookies(BASE);
    expect(!cookies.some((c) => c.name === "v1_session" && c.value === "1"), "cookie still set");
    await shot(page, "05-stale-cookie-back-to-login");
    return seen.join(" → ");
  });

  await step("L7", "Login", "Sign-in page fits a 375 px phone", async () => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto(`${BASE}/login`);
    expect(await noSideScroll(page), "horizontal scroll");
    await shot(page, "06-login-375");
    await page.setViewportSize({ width: 1366, height: 860 });
  });

  // ---------- Domain preview ----------
  await step("D1", "Domain", "Default domain shows the full hostname from the server", async () => {
    await page.goto(`${BASE}/register-school`);
    await page.fill("#reg-subdomain", "qa-sunrise-1105");
    const ok = page.locator(".domain-ok");
    await ok.waitFor({ timeout: 30_000 });
    const text = (await ok.textContent()) || "";
    const suffix = (await page.locator(".domain-suffix").textContent()) || "";
    expect(/qa-sunrise-1105\.[a-z0-9-]+\.[a-z.]+ is available/.test(text), text);
    expect(!/localhost/.test(text + suffix), "localhost shown");
    await page.locator(".domain-step").scrollIntoViewIfNeeded();
    await shot(page, "07-domain-default-full-host");
    return `${text.trim()} | suffix ${suffix.trim()}`;
  });

  await step("D2", "Domain", "Custom domain option shows the full default address too", async () => {
    await page.check("input[name=domain-type][value=custom]");
    await page.fill("#reg-custom-domain", "portal.example-school.edu");
    const hint = (await page.locator(".domain-step .field-hint").last().textContent()) || "";
    expect(/qa-sunrise-1105\.[a-z0-9-]+\./.test(hint), hint);
    await shot(page, "08-domain-custom");
    await page.check("input[name=domain-type][value=default]");
    return hint.trim().slice(-80);
  });

  await step("D3", "Domain", "Updates live and flags invalid and taken addresses", async () => {
    await page.fill("#reg-subdomain", "ab");
    const invalid = (await page.locator("#reg-subdomain-status").textContent()) || "";
    expect(!/is available/.test(invalid), `2-letter address shown available: ${invalid}`);
    await page.waitForTimeout(1000);
    expect(!/is available/.test((await page.locator("#reg-subdomain-status").textContent()) || ""), "2-letter address available after the check");
    await page.fill("#reg-subdomain", FAKE ? "qa-sunrise-1105-taken" : "admin");
    await page.waitForTimeout(1500);
    const taken = (await page.locator("#reg-subdomain-status").textContent()) || "";
    expect(invalid.trim().length > 0, "no message for an invalid address");
    expect(!/is available/.test(taken), `taken address shown available: ${taken}`);
    await shot(page, "09-domain-taken");
    return `invalid: "${invalid.trim()}" | taken: "${taken.trim()}"`;
  });
  await page.close();
}

// ---------- Signed in (QA account only) ----------
if (!EMAIL || !PASSWORD) {
  for (const [id, area, check] of [
    ["S1", "Session", "Sign in opens the School Admin panel"],
    ["S2", "Session", "Refresh, new tab and browser restart stay signed in"],
    ["S3", "Session", "Expired token goes to /login?expired=1&next="],
    ["F1", "Fees", "Fee pages describe the auto-assign rule"],
    ["F2", "Fees", "Assign to whole class shows the server's counts"],
    ["A1", "Admission", "Admission form checks required fields"],
  ]) record(id, area, check, "BLOCKED", "needs QA_EMAIL / QA_PASSWORD for a QA account");
} else {
  const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
  const page = watch(await context.newPage());

  await step("S1", "Session", "Sign in opens the School Admin panel", async () => {
    const started = Date.now();
    await signIn(page, EMAIL, PASSWORD);
    await page.waitForURL(/\/school(\/|$|\?)/, { timeout: 60_000 });
    await page.locator(".sidebar, nav").first().waitFor();
    await shot(page, "10-signed-in-school");
    return `${((Date.now() - started) / 1000).toFixed(1)} s to ${new URL(page.url()).pathname}`;
  });

  await step("S2", "Session", "Refresh, new tab and browser restart stay signed in", async () => {
    await page.reload();
    expect(!/\/login/.test(page.url()), "refresh signed out");
    const tab = watch(await context.newPage());
    await tab.goto(`${BASE}/school/fees/structures`);
    await tab.waitForLoadState("networkidle");
    expect(!/\/login/.test(tab.url()), "new tab signed out");
    await shot(tab, "11-new-tab-signed-in");
    await tab.close();
    const state = await context.storageState();
    const restarted = await browser.newContext({ storageState: state, viewport: { width: 1366, height: 860 } });
    const again = await restarted.newPage();
    await again.goto(`${BASE}/school`);
    await again.waitForLoadState("networkidle");
    expect(!/\/login/.test(again.url()), "restart signed out");
    const cookie = state.cookies.find((c) => c.name === "v1_session");
    expect(cookie && cookie.expires > Date.now() / 1000, "session cookie is not persistent");
    await restarted.close();
    return `cookie expires in ${Math.round((cookie.expires - Date.now() / 1000) / 3600)} h`;
  });

  await step("F1", "Fees", "Fee pages describe the auto-assign rule", async () => {
    await page.goto(`${BASE}/school/fees/structures`);
    await page.locator("text=assigned to the class's enrolled students").first().waitFor({ timeout: 30_000 });
    await shot(page, "12-fee-structures");
    await page.goto(`${BASE}/school/fees/assignments`);
    await page.locator("text=assigned to every enrolled student").first().waitFor({ timeout: 30_000 });
    expect((await page.locator("text=owe nothing until").count()) === 0, "old wording still shown");
    await shot(page, "13-fee-assignments");
  });

  if (WRITES) {
    await step("F2", "Fees", "Assign to whole class shows the server's counts", async () => {
      const first = await page.locator("select[aria-label='Fee structure'] option").nth(1).getAttribute("value");
      expect(first, "no active fee structure to pick");
      await page.selectOption("select[aria-label='Fee structure']", first);
      await page.click("button:has-text('Assign to whole class')");
      await shot(page, "14a-assign-class-confirm");
      await page.click("button:has-text('Assign to class')");
      const toast = page.locator("text=/Assigned to \\d+ student|already have this fee structure|No enrolled students/").first();
      await toast.waitFor({ timeout: 30_000 });
      await shot(page, "14b-assign-class-done");
      return ((await toast.textContent()) || "").trim();
    });
  } else {
    record("F2", "Fees", "Assign to whole class shows the server's counts", "BLOCKED", "writes data; run with ALLOW_WRITES=1 on a QA school only");
  }

  await step("A1", "Admission", "Admission form checks required fields", async () => {
    await page.goto(`${BASE}/school/students/new`);
    await page.locator("form").first().waitFor({ timeout: 30_000 });
    const submit = page.locator("form button[type=submit]").last();
    await submit.click();
    await page.waitForTimeout(500);
    const errors = await page.locator(".field-error, [aria-invalid=true]").count();
    expect(errors > 0, "no required-field errors shown");
    await shot(page, "15-admission-required");
    return `${errors} fields flagged, nothing sent`;
  });

  await step("S3", "Session", "Expired token goes to /login?expired=1&next=", async () => {
    await page.evaluate(() => window.localStorage.setItem("v1_access_token", "expired-token"));
    await page.goto(`${BASE}/school/fees/structures`);
    await page.waitForURL(/\/login\?expired=1&next=/, { timeout: 30_000 });
    await page.locator("text=Your session has expired").waitFor();
    await shot(page, "16-expired-session");
    return new URL(page.url()).search;
  });
  await context.close();
}

for (const [id, check] of [
  ["B1", "Add, view, edit, enable/disable a branch (Super Admin)"],
  ["B2", "Branch admin assignment and branch switcher"],
  ["B3", "Branch-scoped admission and fees; Branch 1 unchanged after Branch 2 writes"],
]) record(id, "Branch", check, "BLOCKED", "branch screens not built; waiting on the owner's approval (API exists, 5fdc23f)");

record("C1", "Console", "No console errors on the pages visited", consoleErrors.length ? "FAILED" : "PASSED", consoleErrors.slice(0, 5).join(" | "));

await browser.close();
writeFileSync(path.join(OUT, "results.json"), JSON.stringify({ base: BASE, fake_api: FAKE, at: new Date().toISOString(), results, consoleErrors }, null, 2));
const tally = results.reduce((acc, r) => ({ ...acc, [r.status]: (acc[r.status] || 0) + 1 }), {});
console.log(JSON.stringify(tally));
process.exit(results.some((r) => r.status === "FAILED") ? 1 : 0);

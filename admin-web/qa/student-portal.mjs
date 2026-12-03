// Student & parent portal walkthrough (/student): sign-in, sessions, every section, phone width.
//
// Playwright (playwright-core) with the installed Chrome. Credentials come from the environment
// only and the signed-in checks are skipped without them.
//
//   BASE_URL           app to test (default http://localhost:3004)
//   SCHOOL_CODE        school code for the signed-in checks
//   STUDENT_LOGIN / STUDENT_PASSWORD   a QA student's GR number (or email) and password
//   PARENT_EMAIL / PARENT_PASSWORD     a QA parent's email and password
//   OUT                screenshot folder (default docs/qa-screenshots/student-portal)
//   CHROME             Chrome executable (default: macOS Google Chrome)
//
//   NODE_PATH=<folder with playwright-core> node qa/student-portal.mjs
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright-core");

const BASE = (process.env.BASE_URL || "http://localhost:3004").replace(/\/$/, "");
const CODE = process.env.SCHOOL_CODE || "";
const STUDENT = process.env.STUDENT_LOGIN || "";
const STUDENT_PW = process.env.STUDENT_PASSWORD || "";
const PARENT = process.env.PARENT_EMAIL || "";
const PARENT_PW = process.env.PARENT_PASSWORD || "";
const OUT = process.env.OUT || path.resolve("docs/qa-screenshots/student-portal");
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
mkdirSync(OUT, { recursive: true });

const results = [];
const consoleErrors = [];
function record(id, check, status, detail = "") {
  results.push({ id, check, status, detail });
  console.log(`${status.padEnd(7)} ${id} ${check}${detail ? ` (${detail})` : ""}`);
}
async function step(id, check, fn) {
  try {
    const detail = await fn();
    record(id, check, "PASSED", typeof detail === "string" ? detail : "");
  } catch (error) {
    record(id, check, "FAILED", String(error?.message || error).split("\n")[0]);
  }
}
function expect(condition, message) {
  if (!condition) throw new Error(message);
}
const shot = (page, name) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
function watch(page) {
  page.on("console", (msg) => {
    if (msg.type() === "error" && !/Failed to load resource/.test(msg.text())) consoleErrors.push(`${page.url()}: ${msg.text()}`);
  });
  return page;
}
const noSideScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
async function signIn(page, role, code, login, password) {
  await page.goto(`${BASE}/student`);
  if (role === "parent") await page.click("button[role=tab]:has-text('Parent')");
  await page.fill("#portal-school", code);
  await page.fill("#portal-login", login);
  await page.fill("#portal-password", password);
  await page.click("button.login-submit");
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true });

// ---------- signed out ----------
{
  const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
  const page = watch(await context.newPage());

  await step("P1", "Portal pages signed out go to /student?next=", async () => {
    await page.goto(`${BASE}/student/fees`);
    await page.waitForURL(/\/student\?next=/);
    await page.locator("#portal-school").waitFor();
    await shot(page, "01-login");
    return new URL(page.url()).search;
  });

  await step("P2", "Form checks fields before sending", async () => {
    await page.click("button.login-submit");
    const errors = await page.locator(".field-error").allTextContents();
    expect(errors.length === 3, errors.join(" | "));
    await page.fill("#portal-school", "SCH 12");
    await page.click("button.login-submit");
    expect(/without spaces/.test((await page.locator(".field-error").first().textContent()) || ""), "space not flagged");
    return errors.join(" | ");
  });

  await step("P3", "Wrong details show a plain error and re-enable Sign in", async () => {
    await signIn(page, "student", "NOSUCHSCHOOL1", "GR0", "wrong-password-1");
    const alert = page.locator(".login-form [role=alert]");
    await alert.waitFor({ timeout: 60_000 });
    expect(await page.locator("button.login-submit").isEnabled(), "button disabled");
    await shot(page, "02-login-wrong");
    return ((await alert.textContent()) || "").trim();
  });

  await step("P4", "Sign-in page fits a 375 px phone", async () => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto(`${BASE}/student?as=parent`);
    expect(await noSideScroll(page), "horizontal scroll");
    await shot(page, "03-login-parent-375");
  });

  await step("P5", "Staff login links to the student portal", async () => {
    await page.setViewportSize({ width: 1366, height: 860 });
    await page.goto(`${BASE}/login`);
    await page.click("a[href='/student']");
    await page.waitForURL(/\/student$/);
  });
  await context.close();
}

// ---------- student ----------
const SECTIONS = ["home", "attendance", "timetable", "homework", "exams", "results", "subjects", "announcements", "fees", "teachers", "holidays", "guardian", "notifications"];
if (CODE && STUDENT && STUDENT_PW) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
  const page = watch(await context.newPage());
  await step("S1", "Student signs in and lands on Home", async () => {
    const started = Date.now();
    await signIn(page, "student", CODE.toLowerCase(), STUDENT, STUDENT_PW);
    await page.waitForURL(/\/student\/home$/, { timeout: 60_000 });
    await page.locator(".portal-dashboard .portal-banner").waitFor();
    await shot(page, "10-student-home");
    return `${((Date.now() - started) / 1000).toFixed(1)} s`;
  });
  for (const [i, name] of SECTIONS.slice(1).entries()) {
    await step(`S${i + 2}`, `Student: ${name} opens without an error`, async () => {
      await page.click(`.portal-side-nav a[href='/student/${name}']`);
      await page.waitForURL(new RegExp(`/student/${name}$`));
      await page.locator(".portal-main .portal-section, .portal-main .portal-dashboard").first().waitFor();
      await page.waitForFunction(() => !document.querySelector(".portal-main .skeleton"), null, { timeout: 60_000 });
      expect((await page.locator(".portal-main .portal-error").count()) === 0, (await page.locator(".portal-error").first().textContent().catch(() => "")) || "error shown");
      const soon = await page.locator(".portal-main .portal-soon").count();
      await shot(page, `${String(11 + i).padStart(2, "0")}-student-${name}`);
      return soon ? "coming soon" : "data";
    });
  }
  await step("S9", "Refresh, new tab and browser restart stay signed in", async () => {
    await page.reload();
    await page.locator(".portal-who").waitFor();
    const tab = await context.newPage();
    await tab.goto(`${BASE}/student/exams`);
    await tab.locator(".portal-who").waitFor();
    await tab.close();
    const restarted = await browser.newContext({ storageState: await context.storageState() });
    const again = await restarted.newPage();
    await again.goto(`${BASE}/student/home`);
    await again.locator(".portal-who").waitFor();
    await restarted.close();
  });
  await step("S10", "Phone width (375 px): fees and attendance fit", async () => {
    await page.setViewportSize({ width: 375, height: 812 });
    for (const name of ["fees", "attendance"]) {
      await page.goto(`${BASE}/student/${name}`);
      await page.waitForFunction(() => !document.querySelector(".portal-main .skeleton"), null, { timeout: 60_000 });
      expect(await noSideScroll(page), `${name} scrolls sideways`);
    }
    await shot(page, "19-student-fees-375");
    await page.setViewportSize({ width: 1366, height: 860 });
  });
  await step("S11", "A refused token ends the session (back to sign-in, no loop)", async () => {
    await page.evaluate(() => {
      const s = JSON.parse(localStorage.getItem("v1_portal_session"));
      s.token = "expired";
      localStorage.setItem("v1_portal_session", JSON.stringify(s));
    });
    await page.goto(`${BASE}/student/subjects`);
    await page.waitForURL(/\/student\?expired=1/, { timeout: 60_000 });
    await page.locator("text=Your session has ended").waitFor();
    await shot(page, "20-student-expired");
  });
  await step("S12", "Sign out returns to sign-in and protects the portal", async () => {
    await signIn(page, "student", CODE, STUDENT, STUDENT_PW);
    await page.waitForURL(/\/student\/home$/, { timeout: 60_000 });
    await page.click("button:has-text('Sign out')");
    await page.waitForURL(/\/student$/);
    await page.goto(`${BASE}/student/home`);
    await page.waitForURL(/\/student\?next=/);
  });
  await context.close();
} else {
  record("S*", "Student signed-in checks", "BLOCKED", "needs SCHOOL_CODE, STUDENT_LOGIN, STUDENT_PASSWORD for a QA student");
}

// ---------- parent ----------
if (CODE && PARENT && PARENT_PW) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
  const page = watch(await context.newPage());
  await step("R1", "Parent signs in and sees their child", async () => {
    await signIn(page, "parent", CODE, PARENT, PARENT_PW);
    await page.waitForURL(/\/student\/home$/, { timeout: 60_000 });
    await page.locator(".portal-who").waitFor();
    await shot(page, "30-parent-home");
    return ((await page.locator(".portal-who .muted").textContent()) || "").trim();
  });
  await step("R2", "Parent can switch child (when more than one)", async () => {
    const select = page.locator(".portal-child select");
    if (!(await select.count())) return "one child";
    const options = await select.locator("option").allTextContents();
    await select.selectOption({ index: 1 });
    await page.locator(`.portal-who .muted:has-text("${options[1]}")`).waitFor();
    await page.click(".portal-side-nav a[href='/student/attendance']");
    await page.waitForFunction(() => !document.querySelector(".portal-main .skeleton"), null, { timeout: 60_000 });
    await shot(page, "31-parent-second-child-attendance");
    return `now viewing ${options[1]}`;
  });
  for (const [i, name] of ["timetable", "homework", "results", "fees", "teachers", "holidays"].entries()) {
    await step(`R${i + 3}`, `Parent: ${name} opens without an error`, async () => {
      await page.click(`.portal-side-nav a[href='/student/${name}']`);
      await page.waitForFunction(() => !document.querySelector(".portal-main .skeleton"), null, { timeout: 60_000 });
      expect((await page.locator(".portal-main .portal-error").count()) === 0, "error shown");
      await shot(page, `${32 + i}-parent-${name}`);
      return (await page.locator(".portal-main .portal-soon").count()) ? "coming soon" : "data";
    });
  }
  await context.close();
} else {
  record("R*", "Parent signed-in checks", "BLOCKED", "needs SCHOOL_CODE, PARENT_EMAIL, PARENT_PASSWORD for a QA parent");
}

record("C1", "No console errors", consoleErrors.length ? "FAILED" : "PASSED", consoleErrors.slice(0, 3).join(" | "));
await browser.close();
writeFileSync(path.join(OUT, "results.json"), JSON.stringify({ base: BASE, at: new Date().toISOString(), results, consoleErrors }, null, 2));
const tally = results.reduce((acc, r) => ({ ...acc, [r.status]: (acc[r.status] || 0) + 1 }), {});
console.log(JSON.stringify(tally));
process.exit(results.some((r) => r.status === "FAILED") ? 1 : 0);

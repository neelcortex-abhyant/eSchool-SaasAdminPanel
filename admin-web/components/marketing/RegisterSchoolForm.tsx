"use client";

import Link from "next/link";
import { ChangeEvent, FormEvent, useMemo, useState } from "react";
import { DomainStep, EMPTY_DOMAIN, type DomainCheck, type DomainDraft } from "@/components/domains/DomainStep";
import { api, apiErrorMessage } from "@/lib/api";
import { domainRequestFields, knownBaseDomain, saveSampleSite } from "@/lib/domains/client";
import { customDomainProblem, defaultSlug, displayRootDomain, rootDomain, schoolAddress, schoolSiteUrl, slugProblem } from "@/lib/domains/core";
import { domainsMock, domainsMode } from "@/lib/domains/mode";
import { IconBuilding, IconCheck } from "@/lib/icons";
import {
  EMPTY_REGISTRATION,
  registrationRequestBody,
  validateRegistration,
  type RegistrationErrors,
  type SchoolRegistrationValues,
} from "@/lib/schoolRegistration";

type RegistrationResult = {
  school_id?: number;
  status?: string;
  message?: string;
  detail?: unknown;
  subdomain?: string;
  site_url?: string;
  hostname?: string;
  domain_verification?: { txt_name: string; txt_value: string; cname_name: string; cname_target: string } | null;
};

type Registered = { slug: string; siteUrl: string; previewUrl: string; customDomain: string | null; dns: RegistrationResult["domain_verification"] };

const STEPS = [
  { id: 1, label: "Institute Type" },
  { id: 2, label: "Information" },
  { id: 3, label: "Address" },
  { id: 4, label: "Academic Config" },
  { id: 5, label: "Subscription" },
  { id: 6, label: "Review & Launch" },
] as const;

const STEP_FIELDS: Record<number, (keyof SchoolRegistrationValues)[]> = {
  2: ["name", "support_email", "support_phone", "tagline", "logo", "admin_first_name", "admin_last_name", "admin_email", "admin_mobile", "admin_password", "confirm_password"],
  3: ["address", "city", "state", "country", "postal_code"],
  6: ["terms_accepted"],
};

const MODULES = [
  "Students and admissions",
  "Teachers and staff",
  "Attendance",
  "Academics and timetable",
  "Exams and report cards",
  "Fees and receipts",
  "Parent and student portal",
  "Announcements",
];

export default function RegisterSchoolForm() {
  const [step, setStep] = useState(1);
  const [values, setValues] = useState(EMPTY_REGISTRATION);
  const [errors, setErrors] = useState<RegistrationErrors>({});
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [uploadingLogo, setUploadingLogo] = useState(false);
  const [done, setDone] = useState<Registered | null>(null);
  const [domain, setDomain] = useState<DomainDraft>(EMPTY_DOMAIN);
  const [domainCheck, setDomainCheck] = useState<DomainCheck>({ state: "idle", result: null, message: "" });
  const [domainErrors, setDomainErrors] = useState<{ slug?: string; custom_domain?: string }>({});
  const [takenSlugs, setTakenSlugs] = useState<string[]>([]);
  const [showPassword, setShowPassword] = useState(false);
  const instituteType = "school";

  function setField<K extends keyof SchoolRegistrationValues>(key: K, value: SchoolRegistrationValues[K]) {
    setValues((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: undefined }));
  }

  async function onLogoFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setUploadingLogo(true);
    setFormError("");
    setErrors((current) => ({ ...current, logo: undefined }));
    try {
      const body = new FormData();
      body.set("file", file);
      const response = await fetch("/api/school-logos", { method: "POST", body });
      const data = (await response.json().catch(() => ({}))) as { logo?: string; detail?: string };
      if (!response.ok || typeof data.logo !== "string") {
        setErrors((current) => ({ ...current, logo: data.detail || "Unable to upload this logo." }));
        return;
      }
      setField("logo", data.logo);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Network error.";
      setErrors((current) => ({ ...current, logo: `Unable to upload this logo. (${message})` }));
    } finally {
      setUploadingLogo(false);
    }
  }

  function domainIssues() {
    const slug = domain.slugEdited ? domain.slug : defaultSlug(values.name);
    const nextDomainErrors: { slug?: string; custom_domain?: string } = {};
    const slugIssue = slugProblem(slug);
    if (slugIssue) nextDomainErrors.slug = slugIssue;
    else if (domainCheck.state === "done" && domainCheck.result?.slug === slug && !domainCheck.result.available) nextDomainErrors.slug = domainCheck.result.problem || "This address is taken. Choose another.";
    if (domain.type === "custom") {
      const customIssue = customDomainProblem(domain.custom_domain);
      if (customIssue) nextDomainErrors.custom_domain = customIssue;
    }
    return { slug, nextDomainErrors };
  }

  function validateStep(current: number): boolean {
    const all = validateRegistration(values);
    const fields = STEP_FIELDS[current] ?? [];
    const nextErrors: RegistrationErrors = {};
    for (const field of fields) {
      if (all[field]) nextErrors[field] = all[field];
    }
    setErrors((existing) => ({ ...existing, ...nextErrors }));
    if (current === 2) {
      const { nextDomainErrors } = domainIssues();
      setDomainErrors(nextDomainErrors);
      if (Object.keys(nextErrors).length > 0 || Object.keys(nextDomainErrors).length > 0) {
        setFormError("Fix the highlighted fields.");
        return false;
      }
    } else if (Object.keys(nextErrors).length > 0) {
      setFormError("Fix the highlighted fields.");
      return false;
    }
    setFormError("");
    return true;
  }

  function goNext() {
    if (!validateStep(step)) return;
    setStep((current) => Math.min(6, current + 1));
  }

  function goBack() {
    setFormError("");
    setStep((current) => Math.max(1, current - 1));
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (step < 6) {
      goNext();
      return;
    }
    const nextErrors = validateRegistration(values);
    setErrors(nextErrors);
    const { slug, nextDomainErrors } = domainIssues();
    setDomainErrors(nextDomainErrors);
    if (Object.keys(nextErrors).length > 0 || Object.keys(nextDomainErrors).length > 0) {
      const firstBad = ([2, 3, 6] as const).find((id) => (STEP_FIELDS[id] ?? []).some((field) => nextErrors[field]));
      if (firstBad) setStep(firstBad);
      else if (Object.keys(nextDomainErrors).length > 0) setStep(2);
      setFormError("Fix the highlighted fields.");
      return;
    }
    setSaving(true);
    setFormError("");
    let result;
    try {
      const customDomain = domain.type === "custom" ? domain.custom_domain.trim().toLowerCase() : "";
      const body = { ...registrationRequestBody(values), ...domainRequestFields(domain.type === "custom" ? { type: "custom", slug, custom_domain: customDomain } : { type: "default", slug }) };
      result = await api<RegistrationResult>("/schools/register", {
        method: "POST",
        body: JSON.stringify(body),
      });
    } catch {
      setFormError("Network error. Your entries are still here. Try again.");
      setSaving(false);
      return;
    }
    setSaving(false);
    if (!result.ok || result.data.status !== "pending_approval") {
      const fieldErrors = errorsFromApi(result.data);
      if (Object.keys(fieldErrors).length > 0) setErrors(fieldErrors);
      const message = apiErrorMessage(result.data, "Unable to submit this registration. Try again.");
      if (result.status === 409 && /school email|institute email/i.test(message)) {
        setErrors((current) => ({ ...current, support_email: message }));
        setStep(2);
      } else if (result.status === 409 && /already registered/i.test(message)) {
        setErrors((current) => ({ ...current, admin_email: message }));
        setStep(2);
      }
      if (result.status === 409 && /domain already in use|subdomain|address is taken/i.test(message)) {
        if (domain.type === "custom") setDomainErrors({ custom_domain: "Another institute already uses this domain." });
        else {
          setDomainErrors({ slug: `${knownBaseDomain() ? `${slug}.${knownBaseDomain()}` : schoolAddress(slug)} is taken.` });
          setTakenSlugs((list) => [...new Set([...list, slug])]);
        }
        setStep(2);
      } else if (/subdomain prefix|domain_type|^domain /i.test(message)) {
        setDomainErrors(domain.type === "custom" ? { custom_domain: message } : { slug: message });
        setStep(2);
      }
      setFormError(
        result.status >= 500 && /base domain is not configured/i.test(message)
          ? "Institute addresses aren't switched on on the server yet (its base domain isn't set). Choose Custom domain, or try again later."
          : message,
      );
      return;
    }
    const finalSlug = result.data.subdomain || slug;
    const customDomain = domain.type === "custom" ? domain.custom_domain.trim().toLowerCase() : null;
    let dns = result.data.domain_verification ?? null;
    if (domainsMock()) {
      saveSampleSite({ name: values.name, slug: finalSlug, tagline: values.tagline, logo: values.logo, address: values.address, city: values.city, phone: values.support_phone, email: values.support_email, custom_domain: customDomain });
      if (customDomain) dns = { txt_name: `_eschool-verify.${customDomain}`, txt_value: "shown in Settings → Domain after you sign in", cname_name: customDomain, cname_target: `${finalSlug}.${rootDomain()}` };
    }
    const here = typeof window === "undefined" ? undefined : { protocol: window.location.protocol, port: window.location.port };
    const base = knownBaseDomain() || displayRootDomain();
    const siteUrl = result.data.site_url || (result.data.hostname ? `https://${result.data.hostname}` : base ? schoolSiteUrl(finalSlug, base, here) : "");
    setDone({ slug: finalSlug, siteUrl, previewUrl: domainsMock() ? `/site/${finalSlug}` : siteUrl, customDomain, dns });
  }

  const reviewAddress = useMemo(
    () => [values.address, values.city, values.state, values.postal_code, values.country].map((part) => part.trim()).filter(Boolean).join(", "),
    [values],
  );

  if (done) {
    return (
      <section className="panel-card register-result">
        <h2>Your institute registration has been submitted successfully.</h2>
        <div className="domain-result">
          <p>
            {domainsMode() === "pending" ? (
              <>
                <strong>Your institute address:</strong> {done.siteUrl ? done.siteUrl.replace(/^https?:\/\//, "").replace(/\/$/, "") : `${done.slug} (the platform team adds the domain)`}
              </>
            ) : (
              <>
                <strong>Your institute website is ready:</strong>{" "}
                <a href={done.previewUrl} target="_blank" rel="noopener noreferrer">
                  {done.siteUrl.replace(/^https?:\/\//, "").replace(/\/$/, "")}
                </a>
              </>
            )}
          </p>
          {domainsMock() ? <p className="field-hint">Sample data: the link opens the site saved in this browser.</p> : null}
          {domainsMode() === "pending" ? (
            <p className="field-hint">
              This address is saved for your institute. The public website opens there once the platform switches institute websites on; after signing in you can preview it under
              Settings → Website & domain.
            </p>
          ) : null}
          {done.customDomain ? (
            <>
              <p>
                To use <strong>{done.customDomain}</strong>, add these records at your domain provider, then use <em>Settings → Domain → Check now</em> after signing in. Your
                website moves to {done.customDomain} only after the check succeeds.
              </p>
              {done.dns ? (
                <div className="table-wrap">
                  <table className="data-table domain-dns">
                    <thead>
                      <tr>
                        <th>Type</th>
                        <th>Name</th>
                        <th>Value</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>TXT</td>
                        <td><code>{done.dns.txt_name}</code></td>
                        <td><code>{done.dns.txt_value}</code></td>
                      </tr>
                      <tr>
                        <td>CNAME</td>
                        <td><code>{done.dns.cname_name}</code></td>
                        <td><code>{done.dns.cname_target}</code></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
        <p>
          This institute is pending approval. A platform administrator will review it. No subscription is
          started by this registration. After the institute is activated, sign in with the administrator
          email and password.
        </p>
        <div className="page-actions">
          <Link className="btn-pill btn-pill-green" href="/login">
            Go to sign in
          </Link>
          <Link className="btn-pill btn-pill-green-soft" href="/">
            Back to home
          </Link>
        </div>
      </section>
    );
  }

  return (
    <form className="register-wizard" onSubmit={onSubmit} noValidate>
      <ol className="register-steps" aria-label="Registration steps">
        {STEPS.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={`register-step${step === item.id ? " is-active" : ""}${step > item.id ? " is-done" : ""}`}
              onClick={() => {
                if (item.id < step) {
                  setFormError("");
                  setStep(item.id);
                }
              }}
              disabled={item.id > step}
              aria-current={step === item.id ? "step" : undefined}
            >
              <span>{item.id}</span>
              {item.label}
            </button>
          </li>
        ))}
      </ol>

      <section className="panel-card register-form">
        {formError ? <div className="alert alert-danger">{formError}</div> : null}

        {step === 1 ? (
          <div className="register-step-body">
            <header className="register-step-head">
              <h2>
                <IconBuilding width={20} height={20} /> Step 1: Institute Type
              </h2>
              <p>Choose the institute type for this workspace. InstituteEra currently runs School Management.</p>
            </header>
            <button type="button" className="register-type is-selected" aria-pressed="true">
              <span className="register-type-icon" aria-hidden>
                <IconBuilding width={22} height={22} />
              </span>
              <span className="register-type-badge">
                <IconCheck width={12} height={12} /> Selected
              </span>
              <strong>School Management</strong>
              <small>Primary, secondary and senior secondary school management.</small>
              <em>Modules included</em>
              <ul>
                {MODULES.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </button>
            <input type="hidden" name="institute_type" value={instituteType} />
          </div>
        ) : null}

        {step === 2 ? (
          <div className="register-step-body">
            <header className="register-step-head">
              <h2>Step 2: Information</h2>
              <p>Institute contact details, website address and the administrator account.</p>
            </header>
            <fieldset className="register-section">
              <legend>Institute information</legend>
              <div className="resource-fields">
                <TextField label="Institute name" required value={values.name} error={errors.name} maxLength={255} onChange={(value) => setField("name", value)} />
                <TextField label="Institute email address" required type="email" value={values.support_email} error={errors.support_email} maxLength={255} onChange={(value) => setField("support_email", value)} />
                <TextField label="Institute mobile number" required value={values.support_phone} error={errors.support_phone} maxLength={32} onChange={(value) => setField("support_phone", value)} />
                <TextField label="Institute tagline" value={values.tagline} error={errors.tagline} maxLength={255} onChange={(value) => setField("tagline", value)} />
                <div className="form-field field-span">
                  <label htmlFor="reg-logo-file">Institute logo</label>
                  <input id="reg-logo-file" type="file" accept="image/png,image/jpeg,image/webp,image/gif" disabled={uploadingLogo || saving} onChange={(event) => void onLogoFile(event)} />
                  <p className="field-hint">{uploadingLogo ? "Uploading logo…" : "Upload a PNG, JPEG, WEBP, or GIF up to 2 MB, or paste an image URL below."}</p>
                  <label className="logo-url-label" htmlFor="reg-logo">Logo URL</label>
                  <input id="reg-logo" value={values.logo} maxLength={255} placeholder="https://example.com/logo.png" aria-invalid={Boolean(errors.logo)} className={errors.logo ? "invalid" : undefined} onChange={(event) => setField("logo", event.target.value)} />
                  {errors.logo ? <p className="field-error">{errors.logo}</p> : null}
                  {values.logo.trim().startsWith("/") || /^https?:\/\//i.test(values.logo.trim()) ? <img className="logo-preview" src={values.logo.trim()} alt="" /> : null}
                </div>
              </div>
            </fieldset>
            <DomainStep name={values.name} city={values.city} value={domain} onChange={setDomain} check={domainCheck} onCheck={setDomainCheck} errors={domainErrors} taken={takenSlugs} />
            <fieldset className="register-section">
              <legend>Institute administrator</legend>
              <div className="resource-fields">
                <TextField label="Administrator first name" required value={values.admin_first_name} error={errors.admin_first_name} maxLength={128} onChange={(value) => setField("admin_first_name", value)} />
                <TextField label="Administrator last name" required value={values.admin_last_name} error={errors.admin_last_name} maxLength={128} onChange={(value) => setField("admin_last_name", value)} />
                <TextField label="Administrator email" required type="email" value={values.admin_email} error={errors.admin_email} maxLength={255} onChange={(value) => setField("admin_email", value)} />
                <TextField label="Administrator mobile number" required value={values.admin_mobile} error={errors.admin_mobile} maxLength={32} onChange={(value) => setField("admin_mobile", value)} />
                <TextField label="Password" required type={showPassword ? "text" : "password"} value={values.admin_password} error={errors.admin_password} maxLength={128} autoComplete="new-password" onChange={(value) => setField("admin_password", value)} />
                <TextField label="Confirm password" required type={showPassword ? "text" : "password"} value={values.confirm_password} error={errors.confirm_password} maxLength={128} autoComplete="new-password" onChange={(value) => setField("confirm_password", value)} />
              </div>
              <button className="link-btn" type="button" onClick={() => setShowPassword((visible) => !visible)}>
                {showPassword ? "Hide passwords" : "Show passwords"}
              </button>
            </fieldset>
          </div>
        ) : null}

        {step === 3 ? (
          <div className="register-step-body">
            <header className="register-step-head">
              <h2>Step 3: Address</h2>
              <p>Campus address used on records, receipts and the institute website.</p>
            </header>
            <div className="resource-fields">
              <TextField label="Institute address" required value={values.address} error={errors.address} maxLength={255} onChange={(value) => setField("address", value)} />
              <TextField label="City" required value={values.city} error={errors.city} maxLength={80} onChange={(value) => setField("city", value)} />
              <TextField label="State" required value={values.state} error={errors.state} maxLength={80} onChange={(value) => setField("state", value)} />
              <TextField label="Country" required value={values.country} error={errors.country} maxLength={80} onChange={(value) => setField("country", value)} />
              <TextField label="Postal code" required value={values.postal_code} error={errors.postal_code} maxLength={16} onChange={(value) => setField("postal_code", value)} />
            </div>
          </div>
        ) : null}

        {step === 4 ? (
          <div className="register-step-body">
            <header className="register-step-head">
              <h2>Step 4: Academic Config</h2>
              <p>Academic setup starts after the institute is approved and the administrator signs in.</p>
            </header>
            <ul className="register-ready-list">
              <li>Create the academic session and mark the current year.</li>
              <li>Add classes, sections, mediums, streams and subjects.</li>
              <li>Assign teachers, then admit students into those classes.</li>
              <li>Set the timetable, exams and grading after the roster is ready.</li>
            </ul>
          </div>
        ) : null}

        {step === 5 ? (
          <div className="register-step-body">
            <header className="register-step-head">
              <h2>Step 5: Subscription</h2>
              <p>This registration does not start billing or a paid plan.</p>
            </header>
            <div className="register-plan">
              <strong>Pending approval</strong>
              <p>A platform administrator reviews the institute, then assigns a subscription plan. After activation, the administrator can open Subscription & plans in the console.</p>
            </div>
          </div>
        ) : null}

        {step === 6 ? (
          <div className="register-step-body">
            <header className="register-step-head">
              <h2>Step 6: Review & Launch</h2>
              <p>Check the details, accept the terms, then submit the institute for approval.</p>
            </header>
            <dl className="register-review">
              <div><dt>Institute type</dt><dd>School Management</dd></div>
              <div><dt>Institute name</dt><dd>{values.name || "—"}</dd></div>
              <div><dt>Contact</dt><dd>{values.support_email} · {values.support_phone}</dd></div>
              <div><dt>Address</dt><dd>{reviewAddress || "—"}</dd></div>
              <div><dt>Website</dt><dd>{domain.type === "custom" ? domain.custom_domain || "—" : domain.slug || defaultSlug(values.name) || "—"}</dd></div>
              <div><dt>Administrator</dt><dd>{[values.admin_first_name, values.admin_last_name].filter(Boolean).join(" ") || "—"} · {values.admin_email || "—"}</dd></div>
              <div><dt>Subscription</dt><dd>Assigned after approval</dd></div>
            </dl>
            <fieldset className="register-section">
              <legend>Terms</legend>
              <label className="register-terms">
                <input type="checkbox" checked={values.terms_accepted} onChange={(event) => setField("terms_accepted", event.target.checked)} />
                <span>
                  I agree to the{" "}
                  <Link href="/terms" target="_blank" rel="noopener noreferrer">Terms and Conditions</Link>
                  {" "}and{" "}
                  <Link href="/privacy" target="_blank" rel="noopener noreferrer">Privacy Policy</Link>.
                </span>
              </label>
              {errors.terms_accepted ? <p className="field-error">{errors.terms_accepted}</p> : null}
            </fieldset>
          </div>
        ) : null}

        <div className="resource-actions register-wizard-actions">
          {step > 1 ? (
            <button className="btn-pill btn-pill-green-soft" type="button" onClick={goBack} disabled={saving || uploadingLogo}>
              Back
            </button>
          ) : (
            <Link className="btn-pill btn-pill-green-soft" href="/">
              Cancel
            </Link>
          )}
          {step < 6 ? (
            <button className="btn-pill btn-register-school" type="button" onClick={goNext} disabled={saving || uploadingLogo}>
              Continue
            </button>
          ) : (
            <button className="btn-pill btn-register-school" type="submit" disabled={saving || uploadingLogo}>
              {saving ? "Submitting…" : uploadingLogo ? "Uploading logo…" : "Register your institute"}
            </button>
          )}
        </div>
      </section>
    </form>
  );
}

function TextField({
  label,
  value,
  onChange,
  error,
  required,
  type = "text",
  maxLength,
  autoComplete,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  required?: boolean;
  type?: string;
  maxLength?: number;
  autoComplete?: string;
}) {
  const id = `reg-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <div className="form-field">
      <label htmlFor={id}>
        {label}
        {required ? " *" : ""}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        maxLength={maxLength}
        autoComplete={autoComplete}
        aria-invalid={Boolean(error)}
        className={error ? "invalid" : undefined}
        onChange={(event) => onChange(event.target.value)}
      />
      {error ? <p className="field-error">{error}</p> : null}
    </div>
  );
}

function errorsFromApi(data: unknown): RegistrationErrors {
  if (!data || typeof data !== "object") return {};
  const detail = (data as { detail?: unknown }).detail;
  if (!Array.isArray(detail)) return {};
  const errors: RegistrationErrors = {};
  for (const item of detail) {
    if (!item || typeof item !== "object") continue;
    const loc = (item as { loc?: unknown }).loc;
    const msg = (item as { msg?: unknown }).msg;
    if (!Array.isArray(loc) || typeof msg !== "string") continue;
    const field = String(loc[loc.length - 1] || "");
    if (field in EMPTY_REGISTRATION) {
      errors[field as keyof SchoolRegistrationValues] = msg.replace(/^Value error,\s*/i, "");
    }
  }
  return errors;
}

"use client";

import { useState } from "react";

export const MIN_PASSWORD = 8;
export const MISMATCH = "Passwords do not match.";

/** Problems with a new password and its confirmation (empty object when it may be saved). */
export function newPasswordProblems(password: string, confirm: string, min = MIN_PASSWORD): { password?: string; confirm?: string } {
  const problems: { password?: string; confirm?: string } = {};
  if (password.length < min) problems.password = `Use at least ${min} characters.`;
  else if (password !== password.trim()) problems.password = "Don't start or end the password with a space.";
  else if (password.length > 128) problems.password = "Use 128 characters or fewer.";
  if (!confirm) problems.confirm = "Type the password again.";
  else if (confirm !== password) problems.confirm = MISMATCH;
  return problems;
}

/** True when the pair may be saved: long enough and both the same. */
export function passwordsReady(password: string, confirm: string, min = MIN_PASSWORD): boolean {
  return Object.keys(newPasswordProblems(password, confirm, min)).length === 0;
}

/** A single password input with its own Show/Hide button (e.g. "Current password"). */
export function PasswordInput({
  id,
  label,
  value,
  onChange,
  autoComplete = "current-password",
  required = true,
  error,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete?: string;
  required?: boolean;
  error?: string;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="form-field">
      <label htmlFor={id}>
        {label}
        {required ? " *" : ""}
      </label>
      <div className="password-pair-input">
        <input
          id={id}
          type={visible ? "text" : "password"}
          autoComplete={autoComplete}
          maxLength={128}
          value={value}
          className={error ? "invalid" : undefined}
          aria-invalid={Boolean(error)}
          onChange={(event) => onChange(event.target.value)}
        />
        <button type="button" className="link-btn" aria-pressed={visible} aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`} onClick={() => setVisible((v) => !v)}>
          {visible ? "Hide" : "Show"}
        </button>
      </div>
      {error ? <p className="field-error">{error}</p> : null}
    </div>
  );
}

const ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789";

/** A random password without look-alike characters (0/O, 1/l/I). */
export function generatePassword(length = 12): string {
  const bytes = new Uint32Array(length);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (n) => ALPHABET[n % ALPHABET.length]).join("");
}

/**
 * New password + Confirm password, with one Show/Hide for both. "Passwords do not match"
 * appears under the confirmation as soon as it differs; forms save only when
 * passwordsReady(password, confirm) is true. Generate (optional) fills both and shows them.
 */
export function NewPasswordFields({
  id,
  label = "New password",
  password,
  confirm,
  onPasswordChange,
  onConfirmChange,
  passwordError,
  confirmError,
  hint,
  generate = false,
  min = MIN_PASSWORD,
  span = false,
}: {
  id: string;
  label?: string;
  password: string;
  confirm: string;
  onPasswordChange: (value: string) => void;
  onConfirmChange: (value: string) => void;
  passwordError?: string;
  confirmError?: string;
  hint?: string;
  generate?: boolean;
  min?: number;
  span?: boolean;
}) {
  const [visible, setVisible] = useState(false);
  const [copied, setCopied] = useState(false);
  const liveMismatch = confirm !== "" && confirm !== password ? MISMATCH : "";
  const shownConfirmError = confirmError || liveMismatch;
  const matched = confirm !== "" && confirm === password && password.length >= min;

  async function copy() {
    try {
      await navigator.clipboard.writeText(password);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setVisible(true); // clipboard blocked: show it so it can be copied by hand
    }
  }

  const fieldClass = `form-field${span ? " field-span" : ""}`;
  return (
    <>
      <div className={fieldClass}>
        <label htmlFor={id}>{label} *</label>
        <div className="password-pair-input">
          <input
            id={id}
            type={visible ? "text" : "password"}
            autoComplete="new-password"
            maxLength={128}
            value={password}
            className={passwordError ? "invalid" : undefined}
            aria-invalid={Boolean(passwordError)}
            aria-describedby={`${id}-hint`}
            onChange={(event) => onPasswordChange(event.target.value)}
          />
          <button type="button" className="link-btn" aria-pressed={visible} aria-label={visible ? "Hide passwords" : "Show passwords"} onClick={() => setVisible((v) => !v)}>
            {visible ? "Hide" : "Show"}
          </button>
          {generate ? (
            <>
              <button
                type="button"
                className="link-btn"
                onClick={() => {
                  const next = generatePassword();
                  onPasswordChange(next);
                  onConfirmChange(next);
                  setVisible(true);
                }}
              >
                Generate
              </button>
              <button type="button" className="link-btn" disabled={!password} onClick={() => void copy()}>
                {copied ? "Copied" : "Copy"}
              </button>
            </>
          ) : null}
        </div>
        {passwordError ? (
          <p className="field-error" id={`${id}-hint`}>
            {passwordError}
          </p>
        ) : (
          <p className="field-hint" id={`${id}-hint`}>
            {hint ?? `At least ${min} characters.`}
          </p>
        )}
      </div>
      <div className={fieldClass}>
        <label htmlFor={`${id}-confirm`}>Confirm password *</label>
        <div className="password-pair-input">
          <input
            id={`${id}-confirm`}
            type={visible ? "text" : "password"}
            autoComplete="new-password"
            maxLength={128}
            value={confirm}
            className={shownConfirmError ? "invalid" : undefined}
            aria-invalid={Boolean(shownConfirmError)}
            aria-describedby={`${id}-confirm-hint`}
            onChange={(event) => onConfirmChange(event.target.value)}
          />
        </div>
        {shownConfirmError ? (
          <p className="field-error" id={`${id}-confirm-hint`} role="alert">
            {shownConfirmError}
          </p>
        ) : matched ? (
          <p className="field-hint password-match" id={`${id}-confirm-hint`}>
            ✓ Passwords match
          </p>
        ) : (
          <p className="field-hint" id={`${id}-confirm-hint`}>
            Type the same password again.
          </p>
        )}
      </div>
    </>
  );
}

"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { api, apiErrorMessage } from "@/lib/api";
import { NewPasswordFields, PasswordInput, passwordsReady } from "@/components/ui/NewPassword";

export default function ChangePasswordPage() {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    if (!currentPassword || !newPassword || !confirmPassword) {
      setError("Enter your current password, a new password, and the confirmation.");
      return;
    }
    if (newPassword.length < 8) {
      setError("The new password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (newPassword === currentPassword) {
      setError("Choose a different password.");
      return;
    }
    setSaving(true);
    setError("");
    const result = await api<{ message?: string }>("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
    });
    setSaving(false);
    if (!result.ok) {
      setError(apiErrorMessage(result.data, "Unable to change your password."));
      return;
    }
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setNotice(result.data.message || "Password changed.");
  }

  return (
    <div>
      <h1 className="profile-title">Change password</h1>
      <form className="panel-card profile-form" style={{ maxWidth: 520 }} onSubmit={onSubmit}>
        {error ? <div className="alert alert-danger" role="alert">{error}</div> : null}
        {notice ? <div className="alert alert-success">{notice}</div> : null}
        <PasswordInput id="current-password" label="Current password" value={currentPassword} onChange={setCurrentPassword} />
        <NewPasswordFields
          id="new-password"
          password={newPassword}
          confirm={confirmPassword}
          onPasswordChange={setNewPassword}
          onConfirmChange={setConfirmPassword}
          passwordError={newPassword && newPassword === currentPassword ? "Choose a different password from your current one." : undefined}
        />
        <button className="profile-submit" type="submit" disabled={saving || !currentPassword || !passwordsReady(newPassword, confirmPassword) || newPassword === currentPassword}>
          {saving ? "Saving…" : "Change password"}
        </button>
        <p className="school-empty-note">
          <Link href="/settings">Back to profile</Link>
        </p>
      </form>
    </div>
  );
}

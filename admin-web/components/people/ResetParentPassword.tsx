"use client";

import { useState } from "react";
import { FormModal } from "@/components/ui/FormModal";
import { NewPasswordFields, newPasswordProblems } from "@/components/ui/NewPassword";
import { useToast } from "@/components/ui/Toasts";
import { peopleService } from "@/lib/people";

/**
 * "Reset password" for a parent/guardian: a dialog with New password + Confirm password
 * (Show/Hide, Generate, Copy) that calls POST /school-admin/parents/{id}/reset-password
 * (backend 708c70d, which also signs the parent out of the app).
 */
export function ResetParentPassword({ parent, variant = "link" }: { parent: { id: number; name: string }; variant?: "link" | "button" }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<{ password?: string; confirm?: string; form?: string }>({});
  const [saving, setSaving] = useState(false);

  function close() {
    setOpen(false);
    setPassword("");
    setConfirm("");
    setErrors({});
  }

  async function submit() {
    const problems = newPasswordProblems(password, confirm);
    if (problems.password || problems.confirm) {
      setErrors(problems);
      return;
    }
    setSaving(true);
    try {
      await peopleService("parents").resetParentPassword(parent.id, password);
      toast("success", `Password changed for ${parent.name}. Share it with them privately, with your school code.`);
      close();
    } catch (caught) {
      setErrors({ form: caught instanceof Error ? caught.message : "Unable to reset the parent's password." });
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <button type="button" className={variant === "button" ? "btn-pill" : "link-btn"} onClick={() => setOpen(true)}>
        Reset password<span className="acad-sr"> for {parent.name}</span>
      </button>
      {open ? (
        <FormModal
          title={`Reset password for ${parent.name}`}
          description="They sign in to the InstituteEra Student app (Parent) or instituteera.com/student with your school code, their email and this password. Any open app session is signed out."
          error={errors.form}
          saving={saving}
          submitLabel="Reset password"
          onSubmit={() => void submit()}
          onClose={close}
        >
          <NewPasswordFields
            id={`parent-${parent.id}-password`}
            password={password}
            confirm={confirm}
            onPasswordChange={(v) => {
              setPassword(v);
              setErrors((e) => ({ ...e, password: undefined }));
            }}
            onConfirmChange={(v) => {
              setConfirm(v);
              setErrors((e) => ({ ...e, confirm: undefined }));
            }}
            passwordError={errors.password}
            confirmError={errors.confirm}
            generate
            span
          />
        </FormModal>
      ) : null}
    </>
  );
}

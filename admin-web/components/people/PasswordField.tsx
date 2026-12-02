"use client";

import { NewPasswordFields } from "@/components/ui/NewPassword";

export { generatePassword } from "@/components/ui/NewPassword";

/**
 * Sign-in password for a new account (parent, staff): password + confirmation, with Show,
 * Generate (fills both) and Copy. The value only lives in the form until it's submitted; the
 * admin copies it to hand over to the person.
 */
export function PasswordField({
  id,
  label,
  value,
  onChange,
  confirm,
  onConfirmChange,
  error,
  confirmError,
  hint,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  confirm: string;
  onConfirmChange: (value: string) => void;
  error?: string;
  confirmError?: string;
  hint: string;
}) {
  return (
    <NewPasswordFields
      id={id}
      label={label}
      password={value}
      confirm={confirm}
      onPasswordChange={onChange}
      onConfirmChange={onConfirmChange}
      passwordError={error}
      confirmError={confirmError}
      hint={hint}
      generate
    />
  );
}

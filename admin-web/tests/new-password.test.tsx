import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ChangePasswordPage from "@/app/(admin)/settings/password/page";
import { NewPasswordFields, newPasswordProblems, passwordsReady } from "@/components/ui/NewPassword";
import { EMPTY_SCHOOL_FORM, validateSchool } from "@/lib/schoolForm";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/password",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(cleanup);

function Harness({ generate = false }: { generate?: boolean }) {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  return (
    <form>
      <NewPasswordFields id="np" password={password} confirm={confirm} onPasswordChange={setPassword} onConfirmChange={setConfirm} generate={generate} />
      <button type="submit" disabled={!passwordsReady(password, confirm)}>
        Reset password
      </button>
    </form>
  );
}

describe("new password + confirm password", () => {
  it("checks length and that both match", () => {
    expect(newPasswordProblems("short", "short")).toEqual({ password: "Use at least 8 characters." });
    expect(newPasswordProblems("longenough1", "")).toEqual({ confirm: "Type the password again." });
    expect(newPasswordProblems("longenough1", "longenough2")).toEqual({ confirm: "Passwords do not match." });
    expect(passwordsReady("longenough1", "longenough1")).toBe(true);
  });

  it("says when they don't match, and enables Reset only when they do", () => {
    render(<Harness />);
    const button = screen.getByRole("button", { name: "Reset password" });
    fireEvent.change(screen.getByLabelText("New password *"), { target: { value: "Secret-123" } });
    fireEvent.change(screen.getByLabelText("Confirm password *"), { target: { value: "Secret-12" } });
    expect(screen.getByRole("alert").textContent).toBe("Passwords do not match.");
    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Confirm password *"), { target: { value: "Secret-123" } });
    expect(screen.queryByText("Passwords do not match.")).toBeNull();
    expect(screen.getByText("✓ Passwords match")).toBeTruthy();
    expect(button.hasAttribute("disabled")).toBe(false);
  });

  it("shows and hides both passwords with one button", () => {
    render(<Harness />);
    const fields = [screen.getByLabelText("New password *"), screen.getByLabelText("Confirm password *")] as HTMLInputElement[];
    expect(fields.map((f) => f.type)).toEqual(["password", "password"]);
    fireEvent.click(screen.getByRole("button", { name: "Show passwords" }));
    expect(fields.map((f) => f.type)).toEqual(["text", "text"]);
    fireEvent.click(screen.getByRole("button", { name: "Hide passwords" }));
    expect(fields.map((f) => f.type)).toEqual(["password", "password"]);
  });

  it("Generate fills both fields with the same password", () => {
    render(<Harness generate />);
    fireEvent.click(screen.getByRole("button", { name: "Generate" }));
    const [a, b] = [screen.getByLabelText("New password *"), screen.getByLabelText("Confirm password *")] as HTMLInputElement[];
    expect(a.value.length).toBe(12);
    expect(b.value).toBe(a.value);
    expect(screen.getByRole("button", { name: "Reset password" }).hasAttribute("disabled")).toBe(false);
  });
});

describe("forms that set a password", () => {
  it("Change password: current password has Show, and Save waits for a matching new password", () => {
    render(<ChangePasswordPage />);
    const save = screen.getByRole("button", { name: "Change password" });
    expect(screen.getByRole("button", { name: "Show current password" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Current password *"), { target: { value: "Old-pass-1" } });
    fireEvent.change(screen.getByLabelText("New password *"), { target: { value: "New-pass-1" } });
    fireEvent.change(screen.getByLabelText("Confirm password *"), { target: { value: "New-pass-2" } });
    expect(save.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Confirm password *"), { target: { value: "New-pass-1" } });
    expect(save.hasAttribute("disabled")).toBe(false);
  });

  it("Super Admin's new school: the admin password must be confirmed", () => {
    const base = { ...EMPTY_SCHOOL_FORM, name: "Green Valley", code: "GV01", address: "1 Road", support_email: "a@b.co", support_phone: "9876543210", admin_first_name: "Asha", admin_last_name: "Rao", admin_password: "Secret-123" };
    expect(validateSchool({ ...base, admin_password_confirm: "" }, "create").admin_password_confirm).toBe("Type the password again.");
    expect(validateSchool({ ...base, admin_password_confirm: "Secret-124" }, "create").admin_password_confirm).toBe("Passwords do not match.");
    expect(validateSchool({ ...base, admin_password_confirm: "Secret-123" }, "create").admin_password_confirm).toBeUndefined();
  });
});

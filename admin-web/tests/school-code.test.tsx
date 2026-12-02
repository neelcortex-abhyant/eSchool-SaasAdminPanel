import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CopyText } from "@/components/ui/CopyText";
import { STUDENT_LOGIN_BY_ADMISSION_NO, StudentSignInDetails } from "@/components/school/appSignIn";

afterEach(cleanup);
afterEach(() => vi.unstubAllGlobals());

describe("school code shown with Copy", () => {
  it("copies the code to the clipboard", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(<CopyText value="GREENVALLEY3F2A" label="School code" />);
    expect(screen.getByText("GREENVALLEY3F2A")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy School code" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("GREENVALLEY3F2A"));
    expect(await screen.findByRole("button", { name: "Copy School code" })).toBeTruthy();
    expect(screen.getByText("Copied")).toBeTruthy();
  });

  it("shows a dash when there is no code", () => {
    render(<CopyText value={null} />);
    expect(screen.getByText("—")).toBeTruthy();
  });
});

describe("student app sign-in details", () => {
  it("gives the school code and the login the server accepts today", () => {
    render(<StudentSignInDetails schoolCode="QASUNRISE1" admissionNo="ADM20260001" email="diya@example.com" />);
    expect(screen.getByText("QASUNRISE1")).toBeTruthy();
    if (STUDENT_LOGIN_BY_ADMISSION_NO) expect(screen.getByText("ADM20260001")).toBeTruthy();
    else expect(screen.getByText("diya@example.com")).toBeTruthy();
  });

  it("says plainly when a student has no way to sign in yet", () => {
    render(<StudentSignInDetails schoolCode="QASUNRISE1" admissionNo="ADM20260001" email={null} />);
    const text = document.body.textContent ?? "";
    if (!STUDENT_LOGIN_BY_ADMISSION_NO) expect(text).toMatch(/has no email, so they can't sign in to the app yet/);
  });
});

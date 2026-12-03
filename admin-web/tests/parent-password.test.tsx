import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ResetParentPassword } from "@/components/people/ResetParentPassword";
import { ToastProvider } from "@/components/ui/Toasts";
import { newPasswordProblems } from "@/components/ui/NewPassword";

const resetParentPassword = vi.fn(async () => undefined);
vi.mock("@/lib/people", async (original) => ({
  ...(await original<typeof import("@/lib/people")>()),
  peopleService: () => ({ resetParentPassword }),
}));

afterEach(cleanup);
afterEach(() => resetParentPassword.mockClear());

function open() {
  render(
    <ToastProvider>
      <ResetParentPassword parent={{ id: 42, name: "Ravi Patel" }} />
    </ToastProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Reset password for Ravi Patel/ }));
}

describe("Parents → Reset password", () => {
  it("won't save until both passwords match", async () => {
    open();
    fireEvent.change(screen.getByLabelText("New password *"), { target: { value: "Parent-123" } });
    fireEvent.change(screen.getByLabelText("Confirm password *"), { target: { value: "Parent-12" } });
    expect(screen.getByText("Passwords do not match.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reset password" }));
    expect(resetParentPassword).not.toHaveBeenCalled();
  });

  it("calls Nitish's parent reset route with the password when they match", async () => {
    open();
    fireEvent.change(screen.getByLabelText("New password *"), { target: { value: "Parent-123" } });
    fireEvent.change(screen.getByLabelText("Confirm password *"), { target: { value: "Parent-123" } });
    fireEvent.click(screen.getByRole("button", { name: "Reset password" }));
    await waitFor(() => expect(resetParentPassword).toHaveBeenCalledWith(42, "Parent-123"));
    expect(await screen.findByText(/Password changed for Ravi Patel/)).toBeTruthy();
  });

  it("refuses a password that starts or ends with a space (the server trims it)", () => {
    expect(newPasswordProblems(" Parent-123", " Parent-123").password).toMatch(/space/);
  });
});

describe("live parent password route", () => {
  it("POSTs {password} to /school-admin/parents/{id}/reset-password", async () => {
    const { httpPeopleService } = await import("@/lib/people/http");
    const { invalidateApiCache } = await import("@/lib/api");
    invalidateApiCache();
    window.localStorage.setItem("v1_access_token", "t");
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ parent_id: 42, user_id: 42, reset: true }), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await httpPeopleService.resetParentPassword(42, "Parent-123");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/school-admin\/parents\/42\/reset-password$/);
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ password: "Parent-123" });
    vi.unstubAllGlobals();
  });
});

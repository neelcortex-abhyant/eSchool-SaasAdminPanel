import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import DeleteAccountPage from "@/app/(marketing)/delete-account/page";
import SiteFooter from "@/components/marketing/SiteFooter";
import { ACCOUNT_DELETION, deletionMailto } from "@/lib/marketing/accountDeletion";

vi.mock("next/navigation", () => ({
  usePathname: () => "/delete-account",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(cleanup);

describe("Delete account page (Google Play 'Delete account URL')", () => {
  it("names both apps and gives the steps, what is deleted and what is kept", () => {
    render(<DeleteAccountPage />);
    const text = document.body.textContent ?? "";
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Delete your InstituteEra account");
    expect(text).toContain("InstituteEra (staff app)");
    expect(text).toContain("InstituteEra Student");
    expect(screen.getByRole("heading", { name: "How to request deletion" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "What is deleted" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "What may be kept, and for how long" })).toBeTruthy();
    expect(screen.getByRole("link", { name: ACCOUNT_DELETION.privacyEmail }).getAttribute("href")).toBe(deletionMailto(ACCOUNT_DELETION.privacyEmail));
  });

  it("prefills the deletion email with what we need to find the account", () => {
    const body = decodeURIComponent(deletionMailto("privacy@example.com").split("body=")[1]);
    expect(body).toMatch(/School code:[\s\S]*Full name:[\s\S]*Role/);
  });

  it("is linked from the site footer", () => {
    render(<SiteFooter />);
    expect(screen.getByRole("link", { name: "Delete account" }).getAttribute("href")).toBe("/delete-account");
  });
});

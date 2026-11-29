/**
 * Account deletion page (/delete-account): the "Delete account URL" for both apps' Google Play
 * listings. Accounts are created by schools in the admin panel, so deletion goes through the school
 * or the privacy contact. Fill in the [bracketed] values (they match docs/PRIVACY_POLICY_DRAFT.md)
 * before publishing; the page tells visitors it's being finalised while ACCOUNT_DELETION_DRAFT is true.
 */
export const ACCOUNT_DELETION_DRAFT = true;

export const ACCOUNT_DELETION = {
  privacyEmail: "[privacy email]",
  confirmWithinDays: "[7]",
  completeWithinDays: "[30]",
  backupDays: "[30]",
  legalRetention: "[the period the law requires]",
  apps: ["InstituteEra (staff app)", "InstituteEra Student (students and parents)"],
};

export function deletionMailto(email: string): string {
  const subject = "Account deletion request";
  const body = ["Please delete my InstituteEra account.", "", "School code:", "Full name:", "Role (student, parent, teacher or staff):", "Email or GR number used to sign in:"].join("\n");
  return `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

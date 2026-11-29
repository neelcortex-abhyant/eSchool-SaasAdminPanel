import type { Metadata } from "next";
import Link from "next/link";
import { PublicShell } from "@/components/marketing/PublicShell";
import { ACCOUNT_DELETION as D, ACCOUNT_DELETION_DRAFT, deletionMailto } from "@/lib/marketing/accountDeletion";

export const metadata: Metadata = { title: "Delete your account — InstituteEra" };

export default function DeleteAccountPage() {
  return (
    <PublicShell>
      <article className="panel-card legal-doc">
        <h1>Delete your InstituteEra account</h1>
        {ACCOUNT_DELETION_DRAFT ? <p className="alert alert-info">This page is being finalised. Contact us if you have a question about it.</p> : null}
        <p>
          This page explains how to ask for your account and its data to be deleted in the InstituteEra apps ({D.apps.join(" and ")}) and on instituteera.com. Accounts are created by your school, so a request can go
          through the school or straight to us.
        </p>

        <section>
          <h2>How to request deletion</h2>
          <ol>
            <li>
              <strong>Ask your school.</strong> Contact your school office or school administrator and ask them to delete your account. They can do this in the InstituteEra admin panel.
            </li>
            <li>
              <strong>Or email us</strong> at{" "}
              <a href={deletionMailto(D.privacyEmail)}>{D.privacyEmail}</a> from the email address registered with your school. Include your school code, your full name, your role (student, parent, teacher or staff) and the email or GR
              number you sign in with. A parent or guardian can ask for a child&apos;s account.
            </li>
          </ol>
          <p>
            We confirm your request within {D.confirmWithinDays} days and complete it within {D.completeWithinDays} days. We may tell your school, because the school manages your records.
          </p>
        </section>

        <section>
          <h2>What is deleted</h2>
          <ul>
            <li>Your sign-in account and password</li>
            <li>Your profile and contact details (name, email, phone number, address, photo)</li>
            <li>Files and photos you uploaded, and your messages</li>
            <li>Your device&apos;s notification token</li>
          </ul>
        </section>

        <section>
          <h2>What may be kept, and for how long</h2>
          <ul>
            <li>
              Records the school or the law requires, such as fee payments and receipts, and academic records (attendance, marks, report cards), kept for {D.legalRetention} and then deleted.
            </li>
            <li>Backups, which are overwritten within {D.backupDays} days.</li>
          </ul>
        </section>

        <p className="legal-links">
          <Link href="/privacy">Privacy Policy</Link> · <Link href="/terms">Terms and Conditions</Link> · <Link href="/#contact">Contact</Link>
        </p>
      </article>
    </PublicShell>
  );
}

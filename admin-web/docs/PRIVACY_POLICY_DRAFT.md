# InstituteEra Privacy Policy: DRAFT for owner approval

> **Status: draft, not published.** It was written from what the apps and backend actually do (checked on 29 Nov 2026). Before it goes live:
> - fill in every **[bracketed]** item;
> - have the business owner approve it, ideally after a quick review by a lawyer familiar with India's Digital Personal Data Protection Act, 2023 (DPDP Act).
> This draft is not legal advice.

**Last updated:** [date of approval]

This policy explains how **[Legal name of the business]** ("InstituteEra", "we") handles personal data in:
- the InstituteEra apps: **InstituteEra** (staff, `com.instituteera.instituteera`) and **InstituteEra Student** (students and parents, `com.instituteera.student`);
- the website **instituteera.com**, including the admin panel and the student/parent portal.

## 1. Who is responsible

InstituteEra provides school management software to schools.
- **Data about students, parents and staff** is entered and managed by **their school**. The school decides what is collected and why; we process it on the school's behalf.
- **Questions about your records** (corrections, deletion, who can see them): contact your school first. We help schools answer them.
- **Data we collect for our own purposes** (school registration, demo requests, platform administrators' accounts): we are responsible for it.

**Contact:**
- Email: [privacy contact email, e.g. privacy@instituteera.com]
- Address: [registered address]
- Grievance officer: [name, email]

## 2. What we collect

| Who | Data | Where it comes from |
| --- | --- | --- |
| Students | Name, GR/admission number, roll number, class and section, date of birth, gender, photo, address, email, mobile number; attendance; homework and submissions; exam lists and marks; fees, installments, payments and receipts; announcements addressed to them | The school; uploads the student makes |
| Parents / guardians | Name, email, mobile number, address, occupation, link to their children; payments they make | The school; the parent |
| Teachers and staff | Name, email, mobile, photo, role, timetable, attendance (including QR punches), leave, payroll and payslips, tasks | The school; the staff member |
| Bus drivers (staff app) | **Location**, only while a trip the driver started is running and the app is open on screen | The driver's phone |
| School administrators | Name, email, mobile, school details, subscription and billing records | The administrator |
| Everyone who signs in | School code, login identifier, password (stored only as a one-way hash), sign-in tokens, the device's push notification token, IP address and basic request logs | The app or website |
| Website visitors | Information typed into the registration, contact or demo-request forms | The visitor |

**We do not:**
- use advertising IDs;
- show ads;
- sell personal data;
- use the data to build advertising profiles.

## 3. Device permissions

| Permission | App | Why |
| --- | --- | --- |
| Camera | Both | Take a profile photo, photograph documents or homework to upload, and (staff) scan the school's attendance QR code |
| Location | Staff app only | Check the staff member is at school when marking QR attendance, and share a bus's position during a trip the driver starts (only while the app is open) |
| Notifications | Both | School announcements, reminders and messages |
| Photos / files | Both | Files you choose to attach (the app sees only what you pick) |

You can turn these permissions off in the phone's settings. The related feature then stops working, and the rest of the app still works.

## 4. Why we use it

- To run the school's services: attendance, timetables, homework, exams and results, fees and receipts, announcements, payroll, leave, transport.
- To sign people in and keep accounts secure: rate limits, session expiry, audit logs of administrative actions.
- To send notifications the school or the app triggers.
- To provide support and fix problems.
- To meet legal obligations, for example tax and accounting records for subscription payments.

## 5. Who we share it with

**The school** that holds the record, and the people the school authorises (its administrators and teachers). A parent sees their own children's data; a student sees their own.

**Service providers that host or deliver the service for us:**
- **Render** (application servers)
- **Neon** (database)
- **Netlify** (website hosting)
- **Google Firebase Cloud Messaging** (push notifications)
- **[email provider]** (account emails)
- **[payment gateway, e.g. Razorpay]** (online payments), when a school or parent pays online. Card or UPI details are entered with the payment provider; we do not store them.

**Authorities**, when the law requires it.

We do not sell or rent personal data.

## 6. Children

InstituteEra Student is used by school students, including **children under 18**.
- Children's accounts are created by their school. Consent is obtained by the school from the parent or guardian, as the DPDP Act requires; schools agree to do this when they use InstituteEra.
- We do not track children's behaviour, show them targeted advertising, or use their data for any purpose other than the school's services.
- A parent can ask the school (or us) to see, correct or delete their child's data.

## 7. How long we keep it

- **While the school uses InstituteEra:** we keep the data as long as the school needs it.
- **When a school leaves:** we delete or return its data within **[90] days**, unless the law requires us to keep some records longer (for example payment records).
- **Backups:** they are overwritten within **[30] days**.
- **Server logs:** kept for **[30–90] days**.

## 8. Security

- Data travels over **HTTPS**.
- Passwords are stored only as one-way hashes.
- Sign-in tokens expire and are checked on every request.
- Each school's data is kept separate, and access is limited by role.
- No system is perfectly secure. If a breach affects your data, we will inform the school, and where required the Data Protection Board of India and affected people, as the law requires.

## 9. Your rights

Under the DPDP Act you can:
- ask what data is held about you;
- have it corrected or completed;
- have it erased when it is no longer needed;
- withdraw consent;
- name someone to exercise these rights for you;
- complain to our grievance officer and then to the Data Protection Board of India.

**How to use them:**
- **Students and parents:** contact your school first, or write to [privacy contact email].
- **Deleting your account:** ask your school, or email [privacy contact email] with your school code and the account's email.

## 10. Changes

If we change this policy, we will update the date at the top. Where the change is significant, we will tell schools and show a notice in the apps.

## 11. Contact

- Privacy contact: [email]
- Grievance officer: [name, email]
- Address: [registered address]

---

### Notes for the owner (delete before publishing)

1. **Fill in the brackets:** legal entity, address, contact email, grievance officer, email provider, payment gateway, retention periods.
2. **Facts I checked in the code:**
   - Apps: no ads and no analytics SDKs; no advertising ID.
   - Staff app location: used for QR attendance checks and driver trips (foreground only since the code-4 build).
   - Payments: through gateways such as Razorpay (the backend supports Razorpay, Stripe, Paystack and Flutterwave). Name the one(s) you actually use.
   - Push notifications: currently go through the vendor's Firebase project. Move to your own before launch; this policy assumes your own.
3. **Play Console:** the "Data safety" answers must match this policy (collected: personal info, photos, app activity/records, approximate/precise location for the staff app; not shared for ads; encrypted in transit; deletion on request).
4. **Where it goes once approved:**
   - the website's Privacy page (`lib/marketing/legal.ts`, then set `LEGAL_DRAFT = false`);
   - the Play listing URL https://instituteera.com/privacy;
   - the apps' "Privacy Policy" links, which read the school-settings `privacy_policy` text from the backend, so Nitish or the school can fill it there.

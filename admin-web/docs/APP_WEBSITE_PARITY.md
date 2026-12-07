# Apps vs website: features and theme (5 Dec 2026)

This compares the two InstituteEra apps with the website (instituteera.com):

- **Student app** (`com.instituteera.student`) vs the student/parent portal (`/student`).
- **Staff app** (`com.instituteera.instituteera`) vs what staff and admins do on the website.

Backend: Nitish's API on HostDzire (`api.instituteera.com`, release `5f077df`).

## Server support

| App | Routes it calls | Working on the server | Still placeholders or missing |
| --- | --- | --- | --- |
| Student / parent | 106 | **105** | `parent/add-fees-transaction` (parents paying online) |
| Staff | 138 | **123** | See the staff table below |

## Student app vs student portal

**Same** means both have it. **App only** means the app has more than the website.

| Feature | Website `/student` | Student app | Backed by |
| --- | --- | --- | --- |
| Sign in (school code + admission number or email + password) | Yes | Yes. **Label differs**: the app says "GR Number" | `POST /api/student/login`, `/api/parent/login` |
| Home dashboard | Profile banner, attendance calendar, today's classes, latest notices | Different layout (vendor's: profile header, subjects, slider) | `attendance`, `timetable?day=`, `announcements` |
| Subjects | Yes | Yes | `student/subjects`, `parent/subjects` |
| Homework / assignments | List with status | List, details, **submit** (app only) | `student/assignments`, `student/homework`, `parent/assignments` |
| Timetable | Weekly, today highlighted | Yes | `student/timetable`, `parent/timetable` |
| Noticeboard | Yes | Yes | `student/announcements`, `parent/announcements` |
| Attendance | Month view | Yes (calendar) | `student/attendance`, `parent/attendance` |
| Exams | List | List + details + **online exams** (app only) | `get-exam-list`, `get-online-exam-*` |
| Results | Published results | Yes, plus report cards | `exam-marks`, `offline-exams/*/result`, report-cards |
| Fees | Totals, installments, payments | Yes, plus **pay** (parent payment step missing on the server) | `student/fees/*`, `parent/fees*` |
| Teachers | Yes | Yes | `/teachers` |
| Holidays | Yes | Yes | `/holidays` |
| Guardian details | Yes | Yes (profile) | `student/guradian-details` |
| Notifications | Yes | Yes + push | `/notifications` |
| Parent: switch child | Yes | Yes | `parent/get-data` |
| Chats, diary, gallery, transport, certificates, leaves, lessons | "Soon" | **App only** | various, all live |

**Conclusion:** the student app already has every website feature and more. What differs is the **look**, the **home dashboard layout**, and the login label.

## Staff app vs website

| Area | Website | Staff app | Note |
| --- | --- | --- | --- |
| School admin and super admin | Full admin panel | Opens the **same website admin panel** inside the app (WebView), plus Juli's native admin screens | Same features by design |
| Teacher work (attendance, timetable, homework, lessons, exams, marks, diary, online classes, announcements) | Not on the website (teachers use the app) | Yes | App only |
| Staff self-service (leave, payslips, attendance, QR punch, expenses, tasks) | Not on the website | Yes | App only |

**Staff app routes still placeholders on the server** (those screens show errors until Nitish ports them):
- staff leave requests and approvals: `staff/leave-request`, `staff/leave-approve`, `staff-leaves-details`
- sending and deleting notifications: `staff/notification`, `staff/notification-delete`
- users by role: `users-by-role`
- transport: expenses, attendance, trip location
- editing people from the app (`staff/student|teacher|staff/update`): **missing**

**Conclusion:** the staff app needs no new features from the website. The website's staff features are the admin panel, which the app already embeds. The gaps are server placeholders, which are Nitish's work.

## Theme: website tokens to apply in both apps

| Token | Website (`app/globals.css`) | Student app today | Staff app today |
| --- | --- | --- | --- |
| Primary (buttons, active) | **#FBBF24** amber, **dark text #1F2937** on it | #B45309, white text | #B45309, white text |
| Primary hover / strong | #F59E0B | — | — |
| Primary ink (links) | #B45309 | — | — |
| Page background | #FEFCE8 cream | #FEFCE8 | #FEFCE8 |
| Card / surface | #FFFFFF | #FFFFFF | #FFFFFF |
| Text | #171717 / charcoal #1F2937 | #1F2937 | #1F2937 |
| Muted text | #4B5563 | #374151 | #374151 |
| Danger | #DC2626 | #DC2626 | #DC2626 |
| Font | **Inter** | Poppins | Poppins |
| Corners | 10–18 px, pill buttons | rounded | rounded |

**The work:** switch both apps to amber #FBBF24 with dark text and the Inter font. White text sits on the main colour in about 200 places across the two apps; each needs to change to dark text so it stays readable.

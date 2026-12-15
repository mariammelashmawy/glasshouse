# Glasshouse: from prototype to functional app. Stage 1: scope and stack

Sources: `Glasshouse_App.html` (latest prototype) and `FINALLLLMOISSS.pdf` (write-up, 17 Dec 2026).

## 1. How the prototype works today

- One HTML file: styles, a small 3D renderer (no libraries) and the whole app in plain JavaScript, plus English/Arabic text tables (~115 KB).
- **All data lives in one object in the browser** (`localStorage`). It is filled by a `seed()` function with demo data. Every button changes that object and saves it again. Nothing leaves the browser: each person who opens it sees their own copy, and nobody else sees their changes.
- **"Today" is fixed at 24 Nov 2026** (`TODAY` constant). Delays, reminders and due dates are all computed from it.
- Logins are checked against passwords stored in plain text inside the page.

## 2. Scope: everything the functional app must do (= the prototype)

Final menus per role. Each role also opens sub-screens from buttons: milestones timeline, 3D view, receipts, map, survey and so on.

| Role (demo login) | Menu |
|---|---|
| Entrance | Language choice (EN/AR, full right-to-left) · one login (ID or email + password) · Face ID step or code · Sign up → New property owner (owner ID + access code → details → password → Face ID) or Kandil employee (request access) · Guest entry |
| Guest (prospective buyer) | Virtual site visit · Available units |
| Owner (OWN-1047 Omar, OWN-1063 Rana) | My villa · My units · Milestones · Site photos · Drone flight · Virtual site visit · Contact company · Approvals · Payments |
| Sales (SLS-118) | New owners (from CRM + Add owner) · Owner accounts · Units · Virtual site visit · Customer inbox · Payment terms · Satisfaction |
| Engineer on site (ENG-204, ENG-311) | My villas · Report progress (several same-type units, predefined options, photos) · Delays (reason + extra days) · Chief Engineer chat · My reports |
| Chief Engineer (CHF-001) | Review reports · Standards · Projects · Project blueprints · Compliance · 3D site inspection · Engineers |
| Finance (FIN-207) | Payments register · Add cheques · Owner lookup · Payment terms (view) |
| Management (MD-001) | Dashboard (i button on every number, Trust Score) · Each villa · Projects (add project) · Delays · Change requests · Reports (copy summary) · Access management (approve staff, roles) |

Size: about 45 screens, 38 forms and 80 different buttons.

The business rules that run inside the page today must move to the server. These are the main ones:
- progress % = sum of the weights of confirmed milestones
- weights must total 100%
- milestone dates and delivery date = start date + months
- delay detection the day after a planned date passes, the 14-day buffer, then the owner notice
- installment notices 1 month and 5 days before the due date, and a receipt when paid
- plan caps on cheques
- access codes expire after 1 month and are replaced when Sales sends a new one
- only the owner closes a request
- change request → Management decision → owner accepts or declines the extra cost
- milestone survey, with a follow-up when the rating is 2 stars or less
- Trust Score = 70% on time + 30% reply speed
- photo seal (SHA-256)
- guests only see Available units

## 3. What is mocked today and how each part becomes real

| Part | Prototype | Functional app |
|---|---|---|
| Data | Browser `localStorage`, one copy per visitor | PostgreSQL database shared by everyone, tables following the ERD in section 5 of the write-up |
| Login | Plain-text passwords in the page | Server login, hashed passwords and access codes, tokens, role checked on every API call |
| Every button | Changes the local object | Calls a documented API endpoint; the server applies the rule and saves |
| "Today" | Fixed 24 Nov 2026 | Real date (see question 1) |
| Delays and reminders | Computed when the page opens | Server job that runs daily (and on login) |
| Uploaded photos | Kept in the browser only | Stored in file storage; sealed (SHA-256) on the server |
| Seed site photos, drone flight, virtual visit, 3D | Drawn by the 3D renderer | Kept exactly as they are (as stated in the write-up: demo now, real 360° build in Phase 2) |
| CRM contracts | Fixed list in the seed | Stored in the database, fed by a documented CRM import endpoint (no real CRM) |
| Emails / SMS with access codes | A message on screen | See question 3 |
| Face ID | "Demo scan" button | See question 2 |
| Phone calls | Simulated call screen | Kept as in the prototype |

## 4. Proposed stack and hosting

- **Frontend:** the prototype's own HTML, CSS, 3D renderer and screens, unchanged in look. Only its data layer changes: it loads data from the API after login and sends every action to the API. This is the safest way to keep it identical. Hosted as a static site.
- **Backend:** Python + FastAPI. It generates the Swagger page (`/docs`) automatically, with an Authorize button. SQLAlchemy with PostgreSQL. A `/health` endpoint. Automated tests (pytest) for the rules in section 2.
- **Database:** PostgreSQL on Supabase (free). File storage for uploaded photos is also on Supabase (1 GB free).
- **Database link for the doctor:** a hosted, password-protected **pgweb** viewer connected with a **read-only** database user. He browses every table in the browser and can't change anything. (Supabase's own read-only dashboard access needs a paid plan.)
- **Hosting:** Render, set up from one `render.yaml` file: the API, the static frontend and pgweb. All free. The free API sleeps after 15 minutes without traffic, so I'll add a free keep-alive ping. Alternatively, pay $7 for one month of Render Starter during the review.
- **Code:** a GitHub repository, with the README, `REVIEWER_GUIDE.md`, the seed and reset scripts, and the tests.

### Limit in my workspace
My workspace can't reach Render, Vercel or Supabase (only GitHub and package registries). I can build and test everything here and push it to GitHub. **The deployment itself needs your accounts** (see question 4).

## 4b. How each persona accesses Glasshouse (added 15 Dec, the instructor's point)

One codebase: a responsive web app that can also be **installed on a phone as an app (PWA)**, with its own home-screen icon, full screen and no browser bar. This fits the write-up ("runs in any browser and on phones"). Native iOS/Android store apps stay in the Phase 1 plan of the proposal (the mobile developer in 8.1); the functional app for the bonus is the installable web app.

| Persona | Main device | How they open it | Why | What the build must support |
|---|---|---|---|---|
| Owner (customer) | Phone | Installed app (PWA) from the link in the access-code email; also any browser on a laptop | Checks progress and payments anywhere; abroad owners | Phone layout, Face ID through passkeys, notifications list, works in Arabic RTL |
| Guest (prospective buyer) | Phone or laptop | Web page, no install, no account (link or QR code at the branch / in ads) | Must be zero effort | Fast first load, the virtual site visit on touch and mouse |
| Sales | Laptop at the branch; tablet or big screen to show buyers | Web app in the browser | Long forms, tables, inbox | Desktop layout; virtual visit on a branch screen or video call |
| Engineer on site | Rugged site phone (Kandil buys 6, write-up 8.6) | Installed app (PWA) | Works on site, one hand, photos | Camera capture, GPS from the phone, photo seal, phone layout, fingerprint/Face ID |
| Chief Engineer | Laptop in the office; phone for alerts | Web app | Reviews photos, standards, blueprints, 3D inspection need a big screen | Desktop layout, 3D with mouse |
| Finance | Office laptop | Web app | Registers and tables | Desktop layout |
| Management | Laptop; phone or tablet for quick checks | Web app, also installable | Dashboard in the office, decisions on the go | Desktop dashboard that still works on a phone |
| Instructor (reviewer) | Laptop | The three links | Review and testing | Swagger and DB viewer in the browser |

Not in the functional app (stated as limits): native store apps, push notifications to the lock screen, and offline reporting for engineers with no signal. These are Phase 1 (native) and Phase 2 items in the proposal.

## 5. Stages after your OK

1. ✅ Scope and stack (this document)
2. Database (ERD tables) + backend API with Swagger + seed/reset + tests
3. Connect the prototype's screens to the API (look unchanged), screen by screen and role by role
4. Deployment (with your accounts)
5. Full test on the live links as every role, compared screen by screen with the prototype, plus the reviewer guide

## 6. Decisions (15 Dec 2026)

1. **Today's date: the real date.** The demo data is re-dated relative to the day it is seeded or reset, so the same situations exist when the instructor tests (for example Rana Adel's villa is late).
2. **Face ID: real, using passkeys** (Face ID / Touch ID / fingerprint in the browser through WebAuthn), with the code as the fallback, as in the prototype.
3. **Access-code emails: real**, sent through Brevo's free email API (300 a day, no domain needed: a team Gmail address is verified as the sender). Every email is also logged in the database (NOTIFICATION / outbox). SMS stays simulated and is labeled as simulated. The demo owners' email addresses are changed to `@example.com` (a reserved domain that never receives mail), so seed data never emails real strangers; real emails go to owners that Sales adds during testing (for example the instructor's own address).
4. **Deployment: I deploy myself.** The team creates the GitHub, Render and Supabase accounts and allows the hosting sites in Claude's settings (Settings > Capabilities).

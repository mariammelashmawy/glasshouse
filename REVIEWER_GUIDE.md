# Glasshouse: reviewer guide

Glasshouse is a **functional application**, not a prototype. Every screen of the team's prototype now reads from and writes to
a real PostgreSQL database through a documented REST API. Every change is saved on the server and seen by every other user.

## The links

| What | Link | Access |
|---|---|---|
| **Front end (the app)** | https://mariammelashmawy.github.io/glasshouse/ | Demo accounts below |
| **Back end (Swagger)** | https://mariammelashmawy.github.io/glasshouse/docs/ | Try any endpoint; login steps are at the top of the page |
| **Database (read-only)** | https://mariammelashmawy.github.io/glasshouse/db/ | Opens directly, no password (read-only database user) |
| **Source code (GitHub)** | https://github.com/mariammelashmawy/glasshouse | Public repository |
| **Original prototype** | https://mariammelashmawy.github.io/glasshouse/prototype/ | The team's prototype on its own demo data, for comparison |

The website is hosted on **GitHub Pages**. Everything behind it runs on **Supabase**: the back end is a Supabase Edge Function
(`https://jeazmrexdxjnbiwpftaq.supabase.co/functions/v1/api`), the data is in Supabase PostgreSQL, photos are in Supabase Storage,
and the daily job is a Supabase `pg_cron` schedule.

The app is in English and Arabic (full right-to-left). It works in any browser on a laptop or a phone, and it can be installed
on a phone like an app: open the link, then *Add to Home Screen*.

## Demo accounts

| User type | Login | Password |
|---|---|---|
| Customer (property owner), Omar Hassan, 2 villas | `OWN-1047` | `Omar#2026` |
| Customer with a delayed villa, Rana Adel | `OWN-1063` | `Rana#2026` |
| Sales | `SLS-118` | `Glass#2026` |
| Engineer on site | `ENG-204` | `Glass#2026` |
| Chief Engineer | `CHF-001` | `Glass#2026` |
| Finance | `FIN-207` | `Glass#2026` |
| Management of the company | `MD-001` | `Glass#2026` |
| Prospective buyer (guest) | On the login page: **Thinking of buying? Visit the site** | none |

**Second login step (Face ID).** After the password, Glasshouse asks for Face ID. You can either:
- use your device's Face ID, Touch ID, Windows Hello or fingerprint. The first login sets up a passkey; later logins use it.
- press **Can't use Face ID? Use a code instead**. Real users get the code by email. The demo accounts use made-up email
  addresses, so their code is shown on screen: press **Fill in**, then **Verify and log in**.

The password alone gives no access to any data; the server refuses it until the second step is done.

## Five-minute test script

1. **Delays are found automatically.** Log in as **Rana** (`OWN-1063`) → **Milestones**. Milestone 3 is shown as late, with the
   engineer's reason and the new expected date. Nobody entered this: the server compares every unit's planned dates with today's
   date (Cairo) every day, and tells the owner after the 14-day buffer.
2. **Contact company, where only the owner closes a request.** Log in as **Omar** → **Contact company** → send a question.
   Log out, log in as **Sales** → **Customer inbox** → the question is there. Add an internal note to Finance, then reply.
   Back as Omar: the reply is there and the internal note is not. Only Omar can close the request; Sales has no close button,
   and the API refuses it (403).
3. **Progress is checked against the standard automatically.** Log in as the **Chief Engineer** → **Review reports**. Glasshouse
   has checked every report against the unit-type standard (quality checks ticked, sealed photos, GPS on the site, current standard
   version, previous milestone confirmed). KH-V08 is compliant: press **Confirm stage**; the owner's progress and milestones update.
   TG-V09 is not compliant (one quality check not done): Glasshouse has written the comment, which the Chief Engineer can edit and
   send, so a person stays accountable. **Compliance dashboard** shows the checks passed, what is not compliant and overall progress.
   To send a new report, log in as the **Engineer** → **Report progress**: choose what was done, tick the stage's quality checks and
   add a photo (sealed with a SHA-256 fingerprint).
4. **Selling a unit sends a real email.** As **Sales** → **New owners** → **Add owner**: choose an Available unit, a plan and a
   contract number, and enter a new customer **with your own email address**. You receive the real access-code email. The unit
   becomes Sold, and the code works once and expires after one month. On the login page, press **Sign up → New property owner**
   to create the account with it.
5. **Change requests, with Sales as the link to the owner.** As **Management** → **Change requests** → approve the façade-colour
   request with an extra cost. The decision goes to Sales, not to the owner. As **Sales** → **Customer inbox** → open the request
   and press **Send to the owner** (the reply is written by Glasshouse and can be edited). As **Omar** → **Approvals**: the decision
   now appears; accept or decline the cost. Every step is stored as evidence.
6. **Finance only tracks.** As **Finance** → **Payments register** → *Mark received* on an installment: a receipt is created and
   the owner is notified. Payment terms are set by Sales (or come from the ERP), not by Finance.
7. **Database.** Open the database link: the ER diagram, generated from the live tables, then any table, such as `unit_milestone`,
   `request`, `message`, `installment` or `outbox`. Your test actions from steps 1–6 are visible there.

Before a demo, Management can restore the original demo data: `POST /admin/reset-demo` in Swagger. It calls the database
function `reset_demo()`, which reloads the demo data re-dated to today.

## Architecture

```mermaid
flowchart LR
  U["Browser / phone app (PWA) on GitHub Pages<br/>the prototype's screens + API layer"] -- HTTPS, JSON --> API["Glasshouse API<br/>Supabase Edge Function (TypeScript)<br/>Swagger page documents it"]
  API -- SQL --> DB[("Supabase PostgreSQL")]
  API -- photos --> ST["Supabase Storage<br/>site-photos"]
  API -- email --> BR["Brevo (real email)"]
  CRON["Supabase pg_cron, daily 06:00 Cairo<br/>delays, reminders, expired codes"] --> API
  V["Database page /db"] -- read-only user --> DB
```

- **Database:** the 27 entities of the proposal's ERD (section 5), with the same composite keys, plus 6 supporting tables:
  `crm_contract`, `passkey`, `outbox`, `staff_note`, `chief_chat` and `setting`.
- **Security:**
  - Passwords, access codes and CRM codes are stored only as bcrypt hashes and never sent to the browser.
  - Every endpoint checks the role; owners receive only their own data and guests only Available units.
  - Face ID uses WebAuthn passkeys: the face never leaves the phone; the server keeps only a public key.
  - The database viewer uses a separate PostgreSQL user that can only `SELECT`, with read-only transactions.
- **Business rules run on the server:**
  - progress = weights of confirmed milestones; weights must total 100%
  - milestone dates = start + months
  - delay detection and 14-day buffer
  - installment reminders 1 month and 5 days before
  - access codes expire after 1 month
  - plan caps on cheques
  - only the owner closes a request
  - extra costs need the owner's acceptance; Management's decisions reach the owner through Sales
  - engineer reports are checked against the standard automatically; only compliant reports can be confirmed

## Tests

- `backend/tests/test_rules.py`: 31 automated tests of the rules and permissions, run over HTTP against the Supabase function
  (`GH_BASE=…`). Last live run, 16 Dec 2026: 31/31 pass.
- `frontend/e2e_actions.py`: a real Chrome browser performs 26 actions across all roles, including phone-size screens for the
  owner and the engineer, and checks the database result. Last live run on the GitHub Pages site, 16 Dec 2026: 26/26 pass.
- `frontend/e2e.py`: opens every menu of every role (no JavaScript errors), and tests the real passkey setup and sign-in with
  Chrome's virtual authenticator.

## What is simulated, and why

| Part | In this functional app |
|---|---|
| **SMS** | Logged in the `outbox` table but not sent (SMS costs money). Emails are real. |
| **CRM and ERP** | Kandil's CRM is represented by the `crm_contract` table (signed contracts waiting for access); there is no live CRM or ERP to connect to. Sales can switch payment terms between "from the ERP" and "entered in Glasshouse". |
| **Drone flights, 360° captures, virtual site visit** | Shown with the prototype's built-in 3D renderer from each unit's real milestone status. Real drone and 360° footage are Phase 2 in the proposal. |
| **Payments** | By design, Glasshouse never takes payments (proposal 3.1). Finance records cheques and receipts. |
| **Demo data** | The demo data is re-dated so that "today" is the day it was loaded; the same situations, such as Rana's late villa, always exist. |

Source code (public): https://github.com/mariammelashmawy/glasshouse

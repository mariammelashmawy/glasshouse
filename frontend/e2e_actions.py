"""Browser test of the actions: as each role, use the prototype's own screens (forms and buttons) and check the result
came back from the database. Run against a freshly reset database: python3 e2e_actions.py <base-url>"""
import asyncio
import sys

from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8077"
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok)); print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)


async def login(b, user, pw, mobile=False):
    pg = await b.new_page(viewport={"width": 390, "height": 844} if mobile else {"width": 1280, "height": 900}, is_mobile=mobile, has_touch=mobile)
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)[:160])); pg.errs = errs
    await pg.goto(BASE + "/"); await pg.wait_for_timeout(2500)
    if await pg.query_selector('[data-a="lang"][data-l="en"]'):
        await pg.click('[data-a="lang"][data-l="en"]'); await pg.wait_for_timeout(400)
    await pg.fill("#lid", user); await pg.fill("#lpw", pw); await pg.click('form[data-f="login"] button.primary'); await pg.wait_for_timeout(3000)
    await pg.click('[data-a="faceCode"]'); await pg.wait_for_timeout(2500)
    await pg.click('[data-a="fillCode"]'); await pg.click('form[data-f="faceCode"] button.primary'); await pg.wait_for_timeout(9000)
    return pg


async def nav(pg, v):
    await pg.evaluate(f"document.querySelector('.nav button[data-v=\"{v}\"]').click()"); await pg.wait_for_timeout(1500)


async def submit(pg, form_sel, values, button=None):
    """Fill a form of the prototype by field name and submit it the way a user would."""
    ok = await pg.evaluate("""([sel, vals, btn]) => { const f = document.querySelector(sel); if (!f) return false;
      for (const [k, v] of Object.entries(vals)) { const el = f.elements[k]; if (!el) continue;
        if (el.length && !el.tagName) { [...el].forEach(x => { if (x.type === 'checkbox' || x.type === 'radio') x.checked = (x.value == v || (Array.isArray(v) && v.includes(x.value))) }) }
        else if (el.type === 'checkbox') el.checked = !!v; else el.value = v; }
      const b = btn ? f.querySelector(btn) : null; f.requestSubmit(b || undefined); return true }""", [form_sel, values, button])
    await settle(pg)
    return ok


async def click(pg, sel):
    ok = await pg.evaluate(f"(()=>{{const e=document.querySelector('{sel}'); if(!e) return false; e.click(); return true}})()")
    await settle(pg)
    return ok


async def settle(pg):
    """Wait until the app has finished the action and reloaded the data (instead of a fixed pause)."""
    await pg.wait_for_timeout(400)
    await pg.wait_for_function("typeof busy !== 'undefined' && !busy", timeout=30000)
    await pg.wait_for_timeout(300)


async def state(pg):
    return await pg.evaluate("S")


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

        # Owner (phone size): Contact company, accept an extra cost, rate a milestone
        pg = await login(b, "OWN-1047", "Omar#2026", mobile=True)
        await nav(pg, "contact")
        n0 = len((await state(pg))["tickets"])
        await submit(pg, 'form[data-f="ticket"]', {"ty": "question", "v": "KH-V07", "s": "Test from the browser", "t": "When will the first floor be plastered?"})
        s = await state(pg); check("Owner sends a question in Contact company (phone)", len(s["tickets"]) == n0 + 1 and s["tickets"][0]["subject"] == "Test from the browser")
        await nav(pg, "approvals")
        ok = await click(pg, '[data-a="xacc"][data-d="approved"]') or await click(pg, '[data-a="xdec"][data-d="approved"]')
        s = await state(pg); check("Owner accepts the extra cost of the pool", ok and any(x["title"].startswith("Add a private pool") and x["cust"] == "approved" for x in s["extras"]))
        await nav(pg, "home")
        ok = await submit(pg, 'form[data-f="survey"]', {"r": "4", "c": "Clear updates"})
        s = await state(pg); check("Owner rates a confirmed milestone", ok and any(x["comment"] == "Clear updates" for x in s["surveys"]))
        w = await pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2")
        check("Owner screens fit a phone (no sideways scrolling)", w)
        check("No JavaScript errors (owner)", not pg.errs, "; ".join(pg.errs[:2])); await pg.close()

        # Sales: reply in the inbox, internal note, add a new owner to an Available unit
        pg = await login(b, "SLS-118", "Glass#2026")
        tid = (await state(pg))["tickets"][0]["id"]
        await nav(pg, "inbox"); await pg.evaluate(f"ui.open={tid!r};render()"); await pg.wait_for_timeout(800)
        await submit(pg, f'form[data-f="tfwd"][data-id="{tid}"]', {"to": "engineer", "t": "Please confirm the plastering date."})
        s = await state(pg); t = next(x for x in s["tickets"] if x["id"] == tid)
        check("Sales sends an internal note (hidden from the owner)", any(f["text"].startswith("Please confirm") for f in t["fwd"]))
        await submit(pg, f'form[data-f="treply"][data-id="{tid}"]', {"t": "We will plaster the first floor next month."})
        s = await state(pg); t = next(x for x in s["tickets"] if x["id"] == tid)
        check("Sales replies to the owner", t["status"] == "replied" and t["thread"][-1]["text"].startswith("We will plaster"))
        await nav(pg, "newowners")
        ok = await submit(pg, 'form[data-f="addOwnerF"]', {"u": "KH-V10", "p": "P6Q", "w": "new", "c": "KP-2026-0901", "pr": "7650000", "n": "Laila Hamdy", "nid": "29801010112345", "ph": "01001112233", "em": "laila.hamdy@example.com"})
        s = await state(pg); v = next(x for x in s["villas"] if x["id"] == "KH-V10")
        code_shown = await pg.evaluate("!!(ui.modal&&ui.modal.code)")
        check("Sales adds a new owner to an Available unit (unit becomes Sold, access code shown once)", ok and v["status"] == "sold" and code_shown)
        check("No JavaScript errors (sales)", not pg.errs, "; ".join(pg.errs[:2])); await pg.close()

        # Engineer (phone size): progress report
        pg = await login(b, "ENG-204", "Glass#2026", mobile=True)
        await nav(pg, "report")
        await pg.evaluate("ui.sel='KH-V07';render()"); await pg.wait_for_timeout(500)
        ok = await submit(pg, 'form[data-f="report2"], form[data-f="report"]', {"v": "KH-V07", "o": "2", "k": "update", "pct": "50", "n": "Half done"})
        s = await state(pg); check("Engineer sends a progress report from the phone", ok and any(r["villa"] == "KH-V07" and r["status"] == "review" for r in s["reports"]))
        w = await pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2")
        check("Engineer screens fit a phone (no sideways scrolling)", w)
        check("No JavaScript errors (engineer)", not pg.errs, "; ".join(pg.errs[:2])); await pg.close()

        # Chief Engineer: confirm one report, return another
        pg = await login(b, "CHF-001", "Glass#2026")
        await nav(pg, "review")
        rid = await pg.evaluate("document.querySelector('[data-a=\"confirm\"]').dataset.id")
        await click(pg, '[data-a="confirm"]')
        s = await state(pg); check("Chief Engineer confirms a report", next(r for r in s["reports"] if r["id"] == rid)["status"] == "confirmed")
        ok = await submit(pg, 'form[data-f="autoReturn"]', {})   # the comment Glasshouse wrote for a non-compliant report
        s = await state(pg); check("Chief Engineer sends the comment Glasshouse wrote for a non-compliant report", ok and any(r["status"] == "returned" and (r["comment"] or "").startswith("Not compliant with") for r in s["reports"]))
        await nav(pg, "compliance")
        txt = await pg.evaluate("document.querySelector('main, .main').innerText")
        check("Compliance dashboard shows problems and progress (no quality-check score)", all(x in txt for x in ("Not compliant now", "Overall progress", "Unit by unit")) and "Quality checks passed" not in txt)
        check("No JavaScript errors (chief)", not pg.errs, "; ".join(pg.errs[:2])); await pg.close()

        # Finance: mark a due installment received
        pg = await login(b, "FIN-207", "Glass#2026")
        await nav(pg, "register")
        iid = await pg.evaluate("(document.querySelector('[data-a=\"ipaid\"]')||{dataset:{}}).dataset.id")
        await click(pg, '[data-a="ipaid"]')
        s = await state(pg); check("Finance marks an installment received (receipt created)", bool(iid) and next(i for i in s["inst"] if i["id"] == iid)["receipt"] is not None)
        check("No JavaScript errors (finance)", not pg.errs, "; ".join(pg.errs[:2])); await pg.close()

        # Management: decide the façade colour change request
        pg = await login(b, "MD-001", "Glass#2026")
        await nav(pg, "extraM")
        ok = await submit(pg, 'form[data-f="mdecF"]', {"a": "12000", "n": "Approved, paint cost."}, button='button[value="approved"]')
        s = await state(pg); check("Management approves a change request with an extra cost", ok and any(x["mgmt"] == "approved" and x["amount"] == 12000 for x in s["extras"]))
        txt = await pg.evaluate("document.querySelector('main, .main').innerText")
        check("Management sees the decision waiting for Sales", "Waiting for Sales" in txt)
        check("No JavaScript errors (management)", not pg.errs, "; ".join(pg.errs[:2])); await pg.close()

        # Sales is the link to owners: the owner sees the decision only after Sales sends it
        pg = await login(b, "OWN-1047", "Omar#2026"); s = await state(pg)
        x = next((x for x in s["extras"] if x["amount"] is None and x["mgmt"] == "pending"), None)
        check("Owner does not see Management's decision before Sales sends it", x is not None); await pg.close()
        pg = await login(b, "SLS-118", "Glass#2026")
        await nav(pg, "inbox")
        await pg.evaluate("document.querySelectorAll('details.tk').forEach(d => d.open = true)")
        ok = await submit(pg, 'form[data-f="xrelay"]', {})
        check("Sales sends Management's decision to the owner (reply written by Glasshouse)", ok)
        check("No JavaScript errors (sales relay)", not pg.errs, "; ".join(pg.errs[:2])); await pg.close()
        pg = await login(b, "OWN-1047", "Omar#2026"); s = await state(pg)
        check("Owner now sees the decision and the extra cost", any(x["mgmt"] == "approved" and x["amount"] == 12000 and x["cust"] == "pending" for x in s["extras"])); await pg.close()

        # Guest: sees only Available units
        pg = await b.new_page(); await pg.goto(BASE + "/"); await pg.wait_for_timeout(2500)
        if await pg.query_selector('[data-a="lang"][data-l="en"]'):
            await pg.click('[data-a="lang"][data-l="en"]'); await pg.wait_for_timeout(400)
        await click(pg, '[data-a="guest"]')
        s = await state(pg); check("Guest sees only Available units and no owners", all(v["status"] == "available" for v in s["villas"]) and not s["owners"])
        await pg.close(); await b.close()
    print(f"\n{sum(ok for _, ok in RESULTS)}/{len(RESULTS)} passed")

if __name__ == "__main__":
    asyncio.run(main())

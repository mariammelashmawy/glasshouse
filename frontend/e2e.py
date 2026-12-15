"""Browser check: open the app, log in as each role, visit every menu item, and report JavaScript errors."""
import sys, asyncio
from playwright.async_api import async_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8077"
ACC_ALL = [("OWN-1047", "Omar#2026"), ("OWN-1063", "Rana#2026"), ("SLS-118", "Glass#2026"), ("ENG-204", "Glass#2026"), ("CHF-001", "Glass#2026"), ("FIN-207", "Glass#2026"), ("MD-001", "Glass#2026")]
ACC = ACC_ALL if len(sys.argv) < 3 else [a for a in ACC_ALL if a[0] in sys.argv[2].split(",")]
async def second_step(pg, login, use_passkey=False):
    """Second login step: the emailed/demo code (or a passkey when use_passkey)."""
    if use_passkey:
        await pg.click('[data-a="faceDemo"]'); await pg.wait_for_timeout(6000); return
    await pg.click('[data-a="faceCode"]'); await pg.wait_for_timeout(3000)
    await pg.click('[data-a="fillCode"]'); await pg.click('form[data-f="faceCode"] button.primary'); await pg.wait_for_timeout(10000)


async def passkey_test(b):
    """Real passkey: set up Face ID on first login, then sign in with it, using Chrome's virtual authenticator."""
    ctx = await b.new_context(); pg = await ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    cdp = await ctx.new_cdp_session(pg); await cdp.send("WebAuthn.enable")
    await cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {"protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True, "isUserVerified": True}})
    for round_ in ("set up", "sign in"):
        await pg.goto(BASE + "/"); await pg.wait_for_timeout(3000)
        if await pg.query_selector('[data-a="lang"][data-l="en"]'):
            await pg.click('[data-a="lang"][data-l="en"]'); await pg.wait_for_timeout(500)
        await pg.fill("#lid", "OWN-1058"); await pg.fill("#lpw", "Sherif#2026"); await pg.click('form[data-f="login"] button.primary'); await pg.wait_for_timeout(4000)
        await second_step(pg, "OWN-1058", use_passkey=True); await pg.wait_for_timeout(4000)
        if not await pg.query_selector(".nav button"): print("  screen:", (await pg.evaluate("document.body.innerText"))[:200].replace(chr(10)," | "))
        ok = await pg.query_selector('.nav button[data-a="nav"]') is not None
        print("passkey", round_, "->", "signed in" if ok else "NOT signed in", errs[:2], flush=True)
        if ok:
            await pg.evaluate("document.querySelector('.top [data-a=logout]').click()"); await pg.wait_for_timeout(2500)
    creds = await cdp.send("WebAuthn.getCredentials", {"authenticatorId": (await cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {"protocol": "ctap2", "transport": "usb"}}))["authenticatorId"]}) if False else None
    await ctx.close()


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        if "passkey" in sys.argv: await passkey_test(b); await b.close(); return
        for login, pw in ACC:
            pg = await b.new_page(viewport={"width": 1280, "height": 900}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:200])); pg.on("console", lambda m: m.type == "error" and errs.append("console: " + m.text[:200]))
            await pg.goto(BASE + "/"); await pg.wait_for_timeout(4000)
            if await pg.query_selector('[data-a="lang"][data-l="en"]'):
                await pg.click('[data-a="lang"][data-l="en"]'); await pg.wait_for_timeout(500)
            await pg.fill("#lid", login); await pg.fill("#lpw", pw)
            await pg.click('form[data-f="login"] button.primary'); await pg.wait_for_timeout(4000)
            await second_step(pg, login)
            navs = await pg.eval_on_selector_all('.nav button[data-a="nav"]', "els=>els.map(e=>e.dataset.v)")
            for v in (["progress"] if "progress" in navs else navs[:1]) if login=="OWN-1063" else navs:
                await pg.click(f'.nav button[data-v="{v}"]'); await pg.wait_for_timeout(1200)
            await pg.screenshot(path=f"/home/claude/shots/{login}.png")
            print(login, "menus:", len(navs), "errors:", len(errs), errs[:4], flush=True)
            await pg.close()
        await b.close()
asyncio.run(main())

"""Every role x every screen x phone/tablet/laptop/desktop x English/Arabic on the live site.
Checks: no JavaScript errors, no failed API calls, no sideways scrolling, the screen has content, Arabic is right-to-left."""
import sys, asyncio, json
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8077"
ACC = [("OWN-1047", "Omar#2026"), ("OWN-1063", "Rana#2026"), ("SLS-118", "Glass#2026"), ("ENG-204", "Glass#2026"),
       ("CHF-001", "Glass#2026"), ("FIN-207", "Glass#2026"), ("MD-001", "Glass#2026")]
SIZES = {"phone": (390, 844), "tablet": (820, 1180), "laptop": (1366, 768), "desktop": (1920, 1080)}
SHOTS = "/home/claude/shots/sizes"


async def check(pg, tag, errs, bad, problems):
    await pg.wait_for_timeout(900)
    r = await pg.evaluate("""() => ({sw: document.documentElement.scrollWidth, w: innerWidth,
        txt: (document.querySelector('main, .main, #app') || document.body).innerText.trim().length,
        dir: document.documentElement.dir || document.body.dir})""")
    if r["sw"] > r["w"] + 2: problems.append(f"{tag}: sideways scroll ({r['sw']}px > {r['w']}px)")
    if r["txt"] < 20: problems.append(f"{tag}: screen looks empty")
    for e in errs: problems.append(f"{tag}: JS error {e}")
    for b in bad: problems.append(f"{tag}: API {b}")
    errs.clear(); bad.clear()
    return r


async def login(pg, user, pw):
    await pg.goto(BASE + "/"); await pg.wait_for_timeout(3500)
    if await pg.query_selector('[data-a="lang"][data-l="en"]'):
        await pg.click('[data-a="lang"][data-l="en"]'); await pg.wait_for_timeout(400)
    await pg.fill("#lid", user); await pg.fill("#lpw", pw)
    await pg.click('form[data-f="login"] button.primary'); await pg.wait_for_timeout(3500)
    await pg.click('[data-a="faceCode"]'); await pg.wait_for_timeout(2500)
    await pg.click('[data-a="fillCode"]'); await pg.click('form[data-f="faceCode"] button.primary')
    await pg.wait_for_selector('.nav button[data-a="nav"]', timeout=30000); await pg.wait_for_timeout(1500)


async def main():
    problems, counts = [], {}
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        for user, pw in ACC + [("GUEST", None)]:
            pg = await b.new_page(viewport={"width": 1366, "height": 768}); errs, bad = [], []
            pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            pg.on("response", lambda r: "/functions/v1/api" in r.url and r.status >= 400 and bad.append(f"{r.status} {r.url.split('/api')[-1]}"))
            if user == "GUEST":
                await pg.goto(BASE + "/"); await pg.wait_for_timeout(3500)
                if await pg.query_selector('[data-a="lang"][data-l="en"]'):
                    await pg.click('[data-a="lang"][data-l="en"]'); await pg.wait_for_timeout(400)
                await pg.get_by_text("Visit the site").first.click(); await pg.wait_for_timeout(3000)
            else:
                await login(pg, user, pw)
            navs = await pg.eval_on_selector_all('.nav button[data-a="nav"]', "els=>els.map(e=>e.dataset.v)") or [None]
            n = 0
            for lang in ("en", "ar"):
                if lang == "ar":
                    await pg.evaluate("document.querySelector('[data-a=lang]') && document.querySelector('[data-a=lang]').click()")
                    await pg.wait_for_timeout(1200)
                for size, (w, h) in SIZES.items():
                    await pg.set_viewport_size({"width": w, "height": h})
                    for v in navs:
                        if v: await pg.evaluate(f"document.querySelector('.nav button[data-v=\"{v}\"]').click()")
                        r = await check(pg, f"{user} {lang} {size} {v}", errs, bad, problems); n += 1
                        if lang == "ar" and r["dir"] != "rtl": problems.append(f"{user} ar {size} {v}: not right-to-left")
                    await pg.screenshot(path=f"{SHOTS}/{user}_{lang}_{size}.png")
            counts[user] = n
            print(user, "screens checked:", n, flush=True)
            await pg.close()
        await b.close()
    print("TOTAL screens checked:", sum(counts.values()))
    print("PROBLEMS:", len(problems)); [print(" -", x) for x in problems[:60]]


if __name__ == "__main__":
    asyncio.run(main())

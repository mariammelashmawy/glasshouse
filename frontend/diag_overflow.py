"""Find which elements stick out past the screen edge. Usage: diag_overflow.py BASE 'USER:PW:lang:WxH:view,view' ..."""
import sys, asyncio
from playwright.async_api import async_playwright
sys.path.insert(0, ".")
from e2e_sizes import login  # noqa

JS = """() => { const W = innerWidth, out = [];
  for (const el of document.querySelectorAll('body *')) { const r = el.getBoundingClientRect();
    if (r.width && (r.right > W + 2 || r.left < -2)) {
      let p = el.parentElement, clipped = false;
      while (p && p !== document.body) { const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'hidden' || o === 'scroll') { clipped = true; break; } p = p.parentElement; }
      if (!clipped) out.push(`${el.tagName.toLowerCase()}.${[...el.classList].join('.')} [${Math.round(r.left)}..${Math.round(r.right)}] pos=${getComputedStyle(el).position} "${(el.innerText||el.value||'').slice(0,40).replace(/\\n/g,' ')}"`); } }
  return out.filter((x,i,a)=>true).slice(-10); }"""


async def main():
    BASE = sys.argv[1]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        for spec in sys.argv[2:]:
            user, pw, lang, size, views = spec.split(":")
            w, h = map(int, size.split("x"))
            pg = await b.new_page(viewport={"width": 1366, "height": 768})
            if BASE.startswith("proto:"):
                await pg.goto(BASE[6:]); await pg.wait_for_timeout(2000)
            else:
                await login(pg, user, pw)
            if lang == "ar":
                await pg.evaluate("document.querySelector('[data-a=lang]').click()"); await pg.wait_for_timeout(1000)
            await pg.set_viewport_size({"width": w, "height": h})
            for v in views.split(","):
                await pg.evaluate(f"document.querySelector('.nav button[data-v=\"{v}\"]').click()"); await pg.wait_for_timeout(1000)
                print(f"== {user} {lang} {size} {v}")
                for x in await pg.evaluate(JS): print("   ", x)
            await pg.close()
        await b.close()

asyncio.run(main())

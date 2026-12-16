"""Builds the functional app page from the team's prototype, unchanged except for these documented replacements:
  1. 'today' is no longer frozen: it comes from the server (Cairo date).
  2. Data is no longer read from the browser's storage: it is loaded from the API (api-layer.js).
  3. Ticking a check in the 3D inspection is saved through the API.
  4. The login-screen drawing shows a lit, nearly finished house (fixed, guests do not receive owners' progress).
     The left column stays in view on wide screens so the drawing is seen without scrolling (user request 16 Dec).
  5. Sales sees when an access code was sent, not the code itself (codes are stored only as hashes).
  6. "Use a code instead" is also offered when setting up Face ID (for laptops without Face ID or a fingerprint reader).
  7. The Face ID screen is real: "Demo scan" becomes "Use Face ID" (passkeys); the code is emailed (test accounts see it on screen).
  8. Layout fix (approved by the team, 16 Dec): no sideways scrolling. On phones (under 700px wide) columns may shrink to the
     screen width; in Arabic the 7 hidden labels no longer sit 9999px off-screen (right-to-left pages could scroll to them).
     Laptop and tablet layouts are unchanged.
  9. "Open camera" removed from the Face ID screen (approved by the team, 16 Dec): real Face ID uses the device's own
     Face ID / fingerprint (passkey), so "Use Face ID" is the main button and the screen text no longer asks for a photo.
Then appends api-layer.js and the files that make it installable on a phone (PWA)."""
import pathlib, sys
API_BASE = sys.argv[1] if len(sys.argv) > 1 else ""   # e.g. https://<ref>.supabase.co/functions/v1/api ; empty = same site
OUT = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
src = pathlib.Path(__file__).with_name("prototype.html").read_text(encoding="utf-8")
layer = pathlib.Path(__file__).with_name("api-layer.js").read_text(encoding="utf-8")
R = [
    ('const TODAY="2026-11-24";', 'let TODAY="2026-11-24";'),
    ('let S; try{S=JSON.parse(localStorage.getItem(KEY))}catch(e){S=null}', 'let S=null;'),
    ('comp[key]=!comp[key];save();toast(comp[key]?T("Check marked as passed"):T("Check unmarked"));render()', 'comp[key]=!comp[key];GH.tick(v.id,key,comp[key])'),
    ('villaSVG(villa("KH-V07").ms)', 'villaSVG(MS.map((_,i)=>i<8?"done":i===8?"progress":"todo"))'),  # welcome drawing: a lit, nearly finished house (user request 16 Dec)
    ('<b class="gold" dir="ltr">${o.code}</b>', '<b class="gold" dir="ltr">${o.codeSent?T("sent on {d}",{d:fmt(o.codeSent)}):"—"}</b>'),
    ('<label class="btn primary" for="cam">${T("Open camera")}</label><input id="cam" type="file" accept="image/*" capture="user" style="position:absolute;left:-9999px"><button class="btn" data-a="faceDemo">${T("Demo scan")}</button>',
     '<button class="btn primary" data-a="faceDemo">${T("Use Face ID")}</button>'),
    ('T("Take a clear photo of your face. Next time, Glasshouse will recognise you.")', 'T("Use your phone\'s Face ID or your laptop\'s fingerprint or Windows Hello. Next time, Glasshouse will recognise you.")'),
    ('T("Look at your camera to confirm it\'s you, {n}.",{n:esc(F.name)})', 'T("Use Face ID or your fingerprint to confirm it\'s you, {n}.",{n:esc(F.name)})'),
    ('${F.enrol?"":`<button class="btn sm ghost" data-a="faceCode">', '${`<button class="btn sm ghost" data-a="faceCode">'),
    ('${T("Prototype code")}', '${F.demo?T("Demo code (test accounts only)"):""}'),
    ('T("Press Fill in, then Continue. On the Face ID screen press Demo scan, or use the code shown here.")', 'T("Press Fill in, then Continue. On the Face ID screen use Face ID or a fingerprint, or choose a code instead: test accounts see the code on screen.")'),
    ('<meta name="viewport" content="width=device-width, initial-scale=1">',
     '<meta name="viewport" content="width=device-width, initial-scale=1">\n<link rel="manifest" href="manifest.webmanifest">\n'
     '<meta name="theme-color" content="#0C1519">\n<meta name="apple-mobile-web-app-capable" content="yes">\n'
     '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">\n<link rel="apple-touch-icon" href="icon-192.png">\n<script>window.GLASSHOUSE_API = "' + API_BASE + '";</script>'),
]
FIX_CSS = """
@media (min-width:981px){.ent-art{position:sticky;top:0;height:100vh;align-self:start;justify-content:flex-start;gap:clamp(14px,3.2vh,36px)}.ent-art .villa{margin:auto -10px 0;max-height:46vh}.ent-art .villa svg{max-height:46vh}.ent-title{font-size:clamp(40px,6vh,58px)}}
/* 8. No sideways scrolling (see build.py) */
[style*="left:-9999px"]{left:auto!important;width:1px!important;height:1px!important;overflow:hidden!important;clip-path:inset(50%)!important;white-space:nowrap!important}
@media (max-width:700px){
  .main>*,.grid2>*,.grid3>*,.stack>*,.split>*,.glass>*,.row>*,form>*{min-width:0}
  .grid2{grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr))}
  .grid3{grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr))}
  select,.input{max-width:100%;min-width:0}
  .pill{white-space:normal;max-width:100%}
  .grid2[style*="grid-template-columns"]:not([style*="columns:1fr 1fr"]){grid-template-columns:minmax(0,1fr)!important}
  .main{overflow-wrap:anywhere}
  .main table{overflow-wrap:normal}
}
"""
# 10. Management dashboard: "Villas on time" is a share of villas, so it shows a % (user request 16 Dec).
R.append(('const bar=(l,v,h,k)=>`<div><div class="row between"><span class="hint">${l}${ib(k)}</span><b class="num">${num(v)}</b></div>',
          'const bar=(l,v,h,k,u="")=>`<div><div class="row between"><span class="hint">${l}${ib(k)}</span><b class="num">${num(v)}${u}</b></div>'))
R.append((',d:num(BUFFER)}),"onTime")}', ',d:num(BUFFER)}),"onTime","%")}'))
R.append(("</style>", FIX_CSS + "</style>"))
for a, b in R:
    assert src.count(a) == 1, f"expected exactly one: {a[:60]}"
    src = src.replace(a, b)
i = src.rindex("</script>")
src = src[:i] + "\n" + layer + "\n" + src[i:]
out = OUT or pathlib.Path(__file__).resolve().parents[1] / "backend" / "public"
out.mkdir(exist_ok=True)
(out / "index.html").write_text(src, encoding="utf-8")
print("built", out / "index.html", len(src) // 1024, "KB")

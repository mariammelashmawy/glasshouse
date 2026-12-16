"""Builds the functional app page from the team's prototype, unchanged except for these documented replacements:
  1. 'today' is no longer frozen: it comes from the server (Cairo date).
  2. Data is no longer read from the browser's storage: it is loaded from the API (api-layer.js).
  3. Ticking a check in the 3D inspection is saved through the API.
  4. The login-screen drawing falls back to a fixed drawing when that unit is not in the guest data.
  5. Sales sees when an access code was sent, not the code itself (codes are stored only as hashes).
  6. "Use a code instead" is also offered when setting up Face ID (for laptops without Face ID or a fingerprint reader).
  7. The Face ID screen is real: "Demo scan" becomes "Use Face ID" (passkeys); the code is emailed (test accounts see it on screen).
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
    ('villaSVG(villa("KH-V07").ms)', 'villaSVG((villa("KH-V07")||{ms:MS.map((_,i)=>i<5?"done":i===5?"progress":"todo")}).ms)'),
    ('<b class="gold" dir="ltr">${o.code}</b>', '<b class="gold" dir="ltr">${o.codeSent?T("sent on {d}",{d:fmt(o.codeSent)}):"—"}</b>'),
    ('${T("Demo scan")}', '${T("Use Face ID")}'),
    ('${F.enrol?"":`<button class="btn sm ghost" data-a="faceCode">', '${`<button class="btn sm ghost" data-a="faceCode">'),
    ('${T("Prototype code")}', '${F.demo?T("Demo code (test accounts only)"):""}'),
    ('T("Press Fill in, then Continue. On the Face ID screen press Demo scan, or use the code shown here.")', 'T("Press Fill in, then Continue. On the Face ID screen use Face ID or a fingerprint, or choose a code instead: test accounts see the code on screen.")'),
    ('<meta name="viewport" content="width=device-width, initial-scale=1">',
     '<meta name="viewport" content="width=device-width, initial-scale=1">\n<link rel="manifest" href="manifest.webmanifest">\n'
     '<meta name="theme-color" content="#0C1519">\n<meta name="apple-mobile-web-app-capable" content="yes">\n'
     '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">\n<link rel="apple-touch-icon" href="icon-192.png">\n<script>window.GLASSHOUSE_API = "' + API_BASE + '";</script>'),
]
for a, b in R:
    assert src.count(a) == 1, f"expected exactly one: {a[:60]}"
    src = src.replace(a, b)
i = src.rindex("</script>")
src = src[:i] + "\n" + layer + "\n" + src[i:]
out = OUT or pathlib.Path(__file__).resolve().parents[1] / "backend" / "public"
out.mkdir(exist_ok=True)
(out / "index.html").write_text(src, encoding="utf-8")
print("built", out / "index.html", len(src) // 1024, "KB")

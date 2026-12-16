"""Builds the GitHub Pages website in ./site: the app (the prototype's screens + API layer), the Swagger page (/docs)
and the read-only database page (/db), all talking to the Supabase Edge Function."""
import json, os, pathlib, shutil, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
API = sys.argv[1] if len(sys.argv) > 1 else "https://jeazmrexdxjnbiwpftaq.supabase.co/functions/v1/api"
SITE = ROOT / "site"
shutil.rmtree(SITE, ignore_errors=True); SITE.mkdir()
subprocess.run([sys.executable, str(ROOT / "frontend" / "build.py"), API, str(SITE)], check=True)
pub = ROOT / "backend" / "public"
for f in ["icon-192.png", "icon-512.png", "favicon.ico", "sw.js"]:
    shutil.copy(pub / f, SITE / f)
man = json.loads((pub / "manifest.webmanifest").read_text())
man["start_url"] = "./"; man["scope"] = "./"
for i in man["icons"]: i["src"] = i["src"].lstrip("/")
(SITE / "manifest.webmanifest").write_text(json.dumps(man))
(SITE / ".nojekyll").write_text("")
# Database page: same page as before, pointed at the function
(SITE / "db").mkdir()
db = (pub / "db" / "index.html").read_text().replace('fetch(p, {', 'fetch(window.GLASSHOUSE_API + p, {').replace("<script>\nlet PW", f'<script>window.GLASSHOUSE_API = "{API}";</script>\n<script>\nlet PW')
db = db.replace("https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js", "mermaid.min.js")  # served from the site, no CDN
shutil.copy(ROOT / "scripts" / "vendor" / "mermaid" / "mermaid.min.js", SITE / "db" / "mermaid.min.js")
(SITE / "db" / "index.html").write_text(db)
# Swagger page: the OpenAPI document generated from the API's definitions, served by the Supabase function
sys.path.insert(0, str(ROOT / "backend")); os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
from app.main import app  # noqa: E402
spec = app.openapi()
spec["servers"] = [{"url": API, "description": "Glasshouse API on Supabase Edge Functions"}]
spec["info"]["description"] = spec["info"]["description"].replace("Backend of **Glasshouse**", "Backend of **Glasshouse** (runs on Supabase: Edge Functions + PostgreSQL)")
(SITE / "docs").mkdir()
(SITE / "docs" / "openapi.json").write_text(json.dumps(spec))
for f in ("swagger-ui-bundle.js", "swagger-ui.css"):  # served from the site itself, no CDN
    shutil.copy(ROOT / "scripts" / "vendor" / "swagger-ui" / f, SITE / "docs" / f)
(SITE / "docs" / "index.html").write_text("""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Glasshouse API – Swagger</title><link rel="stylesheet" href="swagger-ui.css"><link rel="icon" href="../favicon.ico"></head>
<body><div id="swagger"></div><script src="swagger-ui-bundle.js"></script>
<script>SwaggerUIBundle({ url: "openapi.json", dom_id: "#swagger", deepLinking: true, persistAuthorization: true, tryItOutEnabled: false });</script></body></html>""")
# The team's original prototype (runs on its own demo data in the browser), at /prototype/.
(SITE / "prototype").mkdir()
proto = (ROOT / "frontend" / "prototype.html").read_text()
assert proto.count('const KEY="glasshouse-kandil-v12"') == 1
proto = proto.replace('const KEY="glasshouse-kandil-v12"', 'const KEY="glasshouse-prototype-v12"')  # own storage, never mixed with the app
(SITE / "prototype" / "index.html").write_text(proto)
print("site built:", sorted(str(p.relative_to(SITE)) for p in SITE.rglob("*") if p.is_file()))

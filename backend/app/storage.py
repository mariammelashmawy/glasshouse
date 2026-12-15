"""Site photos are stored in Supabase Storage (bucket 'site-photos'). Without storage settings (local tests),
the photo is kept as a data URL so the app still works."""
import base64
import os

import httpx

BUCKET = "site-photos"


def save_photo(data: bytes, path: str, content_type: str | None) -> str:
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_KEY")
    ctype = content_type or "image/jpeg"
    if not url or not key:
        return f"data:{ctype};base64," + base64.b64encode(data).decode()
    r = httpx.post(f"{url}/storage/v1/object/{BUCKET}/{path}", content=data, timeout=30,
                   headers={"Authorization": f"Bearer {key}", "apikey": key, "Content-Type": ctype, "x-upsert": "true"})
    r.raise_for_status()
    return f"{url}/storage/v1/object/public/{BUCKET}/{path}"

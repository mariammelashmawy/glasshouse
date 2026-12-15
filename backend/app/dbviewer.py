"""Read-only database viewer for the instructor (/db). It connects with a separate PostgreSQL user that only has
SELECT rights (glasshouse_viewer, read-only transactions), runs only fixed queries (no SQL typed by the user),
and needs the reviewer password."""
import os
import secrets

from fastapi import APIRouter, Header, HTTPException, Query
from sqlalchemy import create_engine, inspect, select, func, or_, cast, String, text
from sqlalchemy.pool import NullPool

from .db import engine as main_engine
from .models import Base

router = APIRouter(prefix="/dbviewer", include_in_schema=False)
ERD = {"branch", "project", "project_branch", "unit_type", "project_type", "standard_milestone", "check_item", "unit", "unit_milestone",
       "compliance", "progress_report", "photo", "site_capture", "delay", "survey", "owner", "payment_plan", "plan_type", "contract",
       "installment", "request", "message", "change_request", "notification", "staff", "role", "role_permission"}
AREAS = [("Projects and branches", ["branch", "project", "project_branch"]),
         ("Engineering and progress", ["unit_type", "project_type", "standard_milestone", "check_item", "unit", "unit_milestone", "compliance",
                                       "progress_report", "photo", "site_capture", "delay", "survey"]),
         ("Owners, contracts and payment terms", ["owner", "payment_plan", "plan_type", "contract"]),
         ("Finance", ["installment"]),
         ("Owner contact and notifications", ["request", "message", "change_request", "notification"]),
         ("Staff and access", ["staff", "role", "role_permission"]),
         ("Supporting tables (not in the ERD)", ["crm_contract", "staff_note", "chief_chat", "passkey", "outbox", "setting"])]
_engine = None


def viewer_engine():
    global _engine
    if _engine is None:
        url = os.environ.get("DB_VIEWER_URL")
        if url:
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
            _engine = create_engine(url, poolclass=NullPool, connect_args={"prepare_threshold": None,
                                                                         "options": "-c default_transaction_read_only=on"})
        else:
            _engine = main_engine  # local development only
    return _engine


def check(pw):
    want = os.environ.get("VIEWER_PASSWORD", "review")
    if not pw or not secrets.compare_digest(pw, want):
        raise HTTPException(401, "Wrong reviewer password.")


@router.get("/tables")
def tables(x_viewer_password: str = Header(None)):
    check(x_viewer_password)
    out = []
    with viewer_engine().connect() as c:
        for area, names in AREAS:
            for n in names:
                t = Base.metadata.tables[n]
                fks = {e.parent.name: f"{e.column.table.name}.{e.column.name}" for e in t.foreign_keys}
                rows = c.execute(select(func.count()).select_from(t)).scalar()
                out.append({"name": n, "area": area, "erd": n in ERD, "rows": rows, "doc": (t.comment or ""),
                            "columns": [{"name": col.name, "type": str(col.type).split("(")[0], "pk": col.primary_key,
                                         "fk": fks.get(col.name), "unique": bool(col.unique)} for col in t.columns]})
        who = c.execute(text("select current_user, current_setting('transaction_read_only')")).one()
    return {"tables": out, "connected_as": who[0], "read_only": who[1] == "on"}


@router.get("/tables/{name}")
def rows(name: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), q: str = "", x_viewer_password: str = Header(None)):
    check(x_viewer_password)
    t = Base.metadata.tables.get(name)
    if t is None:
        raise HTTPException(404, "No such table.")
    stmt = select(t)
    if q:
        stmt = stmt.where(or_(*[cast(col, String).ilike(f"%{q}%") for col in t.columns]))
    with viewer_engine().connect() as c:
        total = c.execute(select(func.count()).select_from(stmt.subquery())).scalar()
        res = c.execute(stmt.order_by(*t.primary_key.columns).offset(offset).limit(limit))
        data = [[_cell(v) for v in r] for r in res]
    return {"columns": [col.name for col in t.columns], "rows": data, "total": total, "offset": offset}


def _cell(v):
    if v is None or isinstance(v, (int, float, bool, str)):
        return v if not (isinstance(v, str) and v.startswith("data:")) else v[:40] + "…"
    return str(v)


@router.get("/erd")
def erd(x_viewer_password: str = Header(None)):
    """Mermaid ER diagram generated from the live table definitions."""
    check(x_viewer_password)
    lines = ["erDiagram"]
    for n in sorted(ERD):
        t = Base.metadata.tables[n]
        cols = []
        for col in t.columns:
            k = ",".join(x for x in ["PK" if col.primary_key else "", "FK" if col.foreign_keys else "", "UK" if col.unique else ""] if x)
            cols.append(f"    {str(col.type).split('(')[0].replace(' ', '_')} {col.name}{' ' + k if k else ''}")
        lines.append(f"  {n.upper()} {{"); lines += cols; lines.append("  }")
    seen = set()
    for n in sorted(ERD):
        for fk in Base.metadata.tables[n].foreign_key_constraints:
            p = fk.referred_table.name
            if p in ERD and (p, n) not in seen and p != n:
                seen.add((p, n)); lines.append(f"  {p.upper()} ||--o{{ {n.upper()} : has")
    return {"mermaid": "\n".join(lines)}

"""Automated tests of Glasshouse's business rules and permissions (pytest).
Run:  cd backend && DATABASE_URL=postgresql://... python3 -m pytest -q   (defaults to a local SQLite file)"""
import os
import pytest
from fastapi.testclient import TestClient

GH_BASE = os.environ.get("GH_BASE")  # test the Supabase Edge Function over HTTP instead of the Python app
if GH_BASE:
    import httpx
    c = httpx.Client(base_url=GH_BASE, timeout=90)
    def reset_database():
        if os.environ.get("GH_RESET_SQL"):  # local: call the SQL function directly
            import psycopg
            with psycopg.connect(os.environ["GH_RESET_SQL"], autocommit=True) as k:
                k.execute("select reset_demo()")
        else:
            assert c.post("/admin/reset-demo", headers=login("MD-001", "Glass#2026")).status_code == 200
else:
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
    from app.db import reset_database  # noqa: E402
    from app.main import app  # noqa: E402
    c = TestClient(app)


def login(user, pw):
    pend = {"Authorization": "Bearer " + c.post("/auth/login", json={"login": user, "password": pw}).json()["token"]}
    d = c.post("/auth/second-step/code/send", headers=pend).json()
    t = c.post("/auth/second-step/code/verify", headers=pend, json={"code": d["demo_code"], "challenge_token": d["challenge_token"]}).json()["token"]
    return {"Authorization": "Bearer " + t}


@pytest.fixture(autouse=True)
def fresh():
    reset_database()
    global OM, RA, SL, EN, CH, FI, MD
    OM, RA, SL, EN, CH, FI, MD = (login("OWN-1047", "Omar#2026"), login("OWN-1063", "Rana#2026"), login("SLS-118", "Glass#2026"),
                                  login("ENG-204", "Glass#2026"), login("CHF-001", "Glass#2026"), login("FIN-207", "Glass#2026"), login("MD-001", "Glass#2026"))


def state(h):
    return c.get("/state", headers=h).json()


# ---- login and access ----
def test_wrong_password_rejected():
    assert c.post("/auth/login", json={"login": "OWN-1047", "password": "nope"}).status_code == 401


def test_password_alone_is_not_enough():
    pend = {"Authorization": "Bearer " + c.post("/auth/login", json={"login": "OWN-1047", "password": "Omar#2026"}).json()["token"]}
    assert c.get("/state", headers=pend).status_code == 401


def test_wrong_second_step_code_rejected():
    pend = {"Authorization": "Bearer " + c.post("/auth/login", json={"login": "OWN-1047", "password": "Omar#2026"}).json()["token"]}
    d = c.post("/auth/second-step/code/send", headers=pend).json()
    assert c.post("/auth/second-step/code/verify", headers=pend, json={"code": "000000", "challenge_token": d["challenge_token"]}).status_code == 400


def test_expired_access_code_rejected():
    r = c.post("/auth/signup/check-code", json={"owner_id": "OWN-1080", "access_code": "774120"})
    assert r.status_code == 400 and "expired" in r.json()["detail"]


def test_signup_requires_matching_national_id():
    r = c.post("/auth/signup/complete", json={"owner_id": "OWN-1071", "access_code": "660431", "national_id": "11111111111111", "password": "Khaled#2026"})
    assert r.status_code == 400


def test_owner_sees_only_own_data():
    s = state(OM)
    assert {v["id"] for v in s["villas"]} == {"KH-V07", "TG-V11"}
    assert all(i["owner"] == "OWN-1047" for i in s["inst"]) and all(t["owner"] == "OWN-1047" for t in s["tickets"])
    assert [o["id"] for o in s["owners"]] == ["OWN-1047"] and s["crm"] == []


def test_guest_sees_only_available_units():
    s = c.get("/state/guest").json()
    assert s["villas"] and all(v["status"] == "available" for v in s["villas"]) and s["owners"] == [] and s["inst"] == []


def test_state_never_contains_secrets():
    txt = c.get("/state", headers=MD).text
    assert "password" not in txt and "$2b$" not in txt and "660431" not in txt


@pytest.mark.parametrize("who,path,body", [("OM", "/finance/installments/x|1/received", None), ("SL", "/mgmt/projects", {}),
                                           ("EN", "/sales/sell", {}), ("FI", "/chief/standards/A/publish", None), ("OM", "/admin/reset-demo", None)])
def test_roles_cannot_do_other_roles_actions(who, path, body):
    assert c.post(path, headers=globals()[who], json=body).status_code == 403


# ---- Contact company ----
def test_only_owner_closes_request():
    tid = c.post("/owner/requests", headers=OM, json={"unit": "KH-V07", "type": "question", "subject": "Q", "text": "Hi"}).json()["id"]
    assert c.post(f"/requests/{tid}/close", headers=SL).status_code == 403
    assert c.post(f"/requests/{tid}/close", headers=OM).json()["status"] == "closed"


def test_owner_cannot_write_in_another_owners_request():
    tid = c.post("/owner/requests", headers=OM, json={"unit": "KH-V07", "type": "question", "subject": "Q", "text": "Hi"}).json()["id"]
    assert c.post(f"/requests/{tid}/reply", headers=RA, json={"text": "x"}).status_code == 403


def test_owner_cannot_open_request_on_someone_elses_unit():
    assert c.post("/owner/requests", headers=OM, json={"unit": "TG-V03", "type": "question", "subject": "Q", "text": "Hi"}).status_code == 403


def test_internal_note_hidden_from_owner():
    tid = c.post("/owner/requests", headers=OM, json={"unit": "KH-V07", "type": "question", "subject": "Q", "text": "Hi"}).json()["id"]
    c.post(f"/requests/{tid}/internal-note", headers=SL, json={"to": "finance", "text": "secret note"})
    assert "secret note" not in c.get("/state", headers=OM).text
    assert "secret note" in c.get("/state", headers=SL).text


# ---- change requests ----
def test_change_request_with_cost_needs_owner_acceptance():
    tid = c.post("/owner/requests", headers=OM, json={"unit": "KH-V07", "type": "change", "subject": "Marble stairs", "text": "Please"}).json()["id"]
    r = c.post(f"/mgmt/change-requests/x:{tid}/decide", headers=MD, json={"decision": "approved", "extra_cost": 50000, "note": ""}).json()
    assert r["owner_answer"] == "pending"
    # Sales is the link to owners: the owner does not see the decision until Sales sends it
    x = next(x for x in state(OM)["extras"] if x["ticket"] == tid)
    assert x["mgmt"] == "pending" and x["amount"] is None
    assert c.post(f"/change-requests/x:{tid}/owner-answer", headers=OM, json={"answer": "rejected"}).status_code == 400
    assert c.post(f"/sales/change-requests/{tid}/send-decision", headers=MD, json={"text": "x"}).status_code == 403
    assert c.post(f"/sales/change-requests/{tid}/send-decision", headers=SL, json={"text": "Approved, EGP 50,000."}).status_code == 200
    x = next(x for x in state(OM)["extras"] if x["ticket"] == tid)
    assert x["mgmt"] == "approved" and x["amount"] == 50000
    assert c.post(f"/change-requests/x:{tid}/owner-answer", headers=OM, json={"answer": "rejected"}).json()["owner_answer"] == "rejected"


# ---- progress, standards and delays ----
def test_confirming_complete_report_adds_milestone_weight():
    rid = next(r["id"] for r in state(CH)["reports"] if r["status"] == "review" and r["villa"] == "KH-V08")
    r = c.post(f"/chief/reports/{rid}/confirm", headers=CH).json()
    assert r["progress_pct"] == 5 + 10 + 20 + 10 + 10  # Type A weights of milestones 1-5


def test_non_compliant_report_cannot_be_confirmed():
    r = next(r for r in state(CH)["reports"] if r["status"] == "review" and r["villa"] == "TG-V09")
    assert r["comp"]["ok"] is False
    assert any(i["ok"] is False and i["p"]["c"] == "Walls straight within 3 mm per metre" for i in r["comp"]["items"])
    assert c.post(f"/chief/reports/{r['id']}/confirm", headers=CH).status_code == 400
    assert c.post(f"/chief/reports/{r['id']}/return", headers=CH, json={"comment": "Not compliant: walls"}).json()["status"] == "returned"


def test_compliant_report_needs_all_checks_photos_on_site():
    # stage finished without photos: not compliant
    assert c.post("/engineer/reports", headers=EN, data={"unit": "KH-V07", "option": "4", "checks": "0,1,2"}).status_code == 200
    r = next(r for r in state(CH)["reports"] if r["status"] == "review" and r["villa"] == "KH-V07")
    assert r["comp"]["ok"] is False and any(i["k"] == "No site photos attached." for i in r["comp"]["items"])
    assert c.post(f"/chief/reports/{r['id']}/return", headers=CH, json={"comment": "Add photos"}).status_code == 200
    # all checks, a sealed photo taken on the Kandil Heights site: compliant, and the Chief can confirm it
    jpg = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")
    d = c.post("/engineer/reports", headers=EN, data={"unit": "KH-V07", "option": "4", "checks": "0,1,2", "latitude": "30.0262", "longitude": "31.4913"},
               files={"photos": ("site.jpg", jpg, "image/jpeg")})
    assert d.status_code == 200, d.text
    r = next(r for r in state(CH)["reports"] if r["status"] == "review" and r["villa"] == "KH-V07")
    assert r["comp"]["ok"] is True, r["comp"]
    assert c.post(f"/chief/reports/{r['id']}/confirm", headers=CH).status_code == 200


def test_engineer_reports_only_own_units():
    assert c.post("/engineer/reports", headers=EN, data={"unit": "TG-V03", "option": "1"}).status_code == 403


def test_weights_must_total_100():
    r = c.put("/chief/standards/A/milestones", headers=CH, json={"names": ["m"] * 10, "weights": [9] * 10, "months": [1] * 10})
    assert r.status_code == 400 and "100%" in r.json()["detail"]


def test_new_months_move_delivery_date():
    before = next(v for v in state(CH)["villas"] if v["id"] == "KH-V07")["delivery"]
    c.put("/chief/standards/A/milestones", headers=CH, json={"names": [f"M{i}" for i in range(10)], "weights": [10] * 10, "months": [5] * 10})
    after = next(v for v in state(CH)["villas"] if v["id"] == "KH-V07")["delivery"]
    assert after != before and after.startswith(str(int(next(v for v in state(CH)["villas"] if v["id"] == "KH-V07")["start"][:4]) + 4))


def test_delay_detected_and_owner_told_after_buffer():
    s = state(MD)
    assert s["delayLog"]["TG-V03:2"]["told"] is True        # 32 days late > 14-day buffer
    assert s["delayLog"]["TG-V15:1"]["told"] is False       # 13 days late: still inside the buffer
    assert any("passed its planned date" in n["k"] for n in state(RA)["notices"])


def test_blueprint_units_start_available_with_plan():
    c.post("/chief/projects/TG/blueprint", headers=CH, json={"type_id": "C", "count": 2, "first_plot": 40, "start": "2027-01-15"})
    v = next(v for v in state(CH)["villas"] if v["id"] == "TG-V40")
    assert v["status"] == "available" and v["owner"] is None and v["ms"] == ["todo"] * 10 and v["delivery"] > "2027-01-15"


# ---- selling and payments ----
def test_unit_sold_once_and_plan_rules():
    body = {"unit": "KH-V10", "contract": "KP-2026-0999", "plan": "P6Q", "price": 7650000, "owner": "OWN-1047"}
    assert c.post("/sales/sell", headers=SL, json=body).status_code == 200
    assert c.post("/sales/sell", headers=SL, json={**body, "contract": "KP-2026-0998"}).json()["detail"] == "This unit is already sold."
    assert c.post("/sales/sell", headers=SL, json={**body, "unit": "TG-V06", "contract": "X1", "plan": "P10Q"}).status_code == 400


def test_new_owner_gets_code_and_can_sign_up():
    d = c.post("/sales/sell", headers=SL, json={"unit": "KH-V10", "contract": "KP-2026-0999", "plan": "P6Q", "price": 7650000, "owner": "new",
                                               "name": "Laila Hamdy", "national_id": "29801010112345", "mobile": "01001112233", "email": "laila@example.com"}).json()
    assert d["access_code"] and d["email_status"].startswith("skipped")
    r = c.post("/auth/signup/complete", json={"owner_id": d["owner_id"], "access_code": d["access_code"], "national_id": "29801010112345", "password": "Laila#2026"})
    assert r.status_code == 200


def test_finance_cheques_capped_by_plan():
    r = c.post("/finance/cheques", headers=FI, json={"unit": "KH-V03", "bank": "Banque du Caire", "first_number": "1", "amount": 1000, "first_date": "2027-01-01", "count": 60})
    assert r.status_code == 400 and "allows up to" in r.json()["detail"]


def test_marking_received_creates_receipt_and_notice():
    iid = next(i["id"] for i in state(FI)["inst"] if i["status"] == "due" and i["owner"] == "OWN-1047")
    assert c.post(f"/finance/installments/{iid}/received", headers=FI).json()["receipt"].startswith("GH-RC-")
    assert any("Payment received" in n["k"] for n in state(OM)["notices"])


def test_reset_endpoint_restores_demo_data():
    c.post("/owner/requests", headers=OM, json={"unit": "KH-V07", "type": "question", "subject": "Q", "text": "Hi"})
    r = c.post("/admin/reset-demo", headers=MD)
    assert r.status_code == 200
    assert len(c.get("/state", headers=login("MD-001", "Glass#2026")).json()["tickets"]) == 7

"""Demo data: the prototype's seed() moved into the database.
Every date is shifted so that the prototype's 'today' (24 Nov 2026) becomes the day the data is loaded,
so the same situations (a late villa, cheques due soon, reports waiting) exist whenever it is reset."""
from datetime import date, datetime, timedelta, time
from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from . import models as M
from .security import hash_secret

PROTO_TODAY = date(2026, 11, 24)
MS = ["Excavation", "Foundations", "Concrete structure", "Masonry", "MEP rough-in", "Plastering",
      "Façade & glazing", "Interior finishing", "Landscaping", "Ready for delivery"]
CHECKS = {
    0: ["Plot boundaries marked by the surveyor", "Excavation depth matches the soil report", "Dug-out soil removed from site"],
    1: ["Rebar inspected before the pour", "Concrete cube tests at 7 and 28 days", "Waterproofing layer under the base"],
    2: ["Rebar inspected before every pour", "Column sizes match the drawings", "Slab levels within ±5 mm"],
    3: ["Block type and size as specified", "Openings match the drawings", "Walls straight within 3 mm per metre"],
    4: ["Pipes pressure-tested", "Electrical points match the layout", "Air-conditioning drains sloped correctly"],
    5: ["Plaster thickness 15–20 mm", "Corner beads on all edges", "No cracks or hollow spots"],
    6: ["Glass units sealed and labelled", "Frame anchors every 60 cm", "Stone cladding fixed and aligned"],
    7: ["Floor tiles level and grouted", "Kitchen and bathrooms fitted as specified", "Doors close and lock correctly"],
    8: ["Planting as in the landscape plan", "Pool tested for leaks", "Paths and lighting installed"],
    9: ["Snag list closed", "All keys and manuals ready", "Final cleaning done"],
}
TYPES = {
    "A": ("Type A", "Standalone villa", 420, 3, [5, 10, 20, 10, 10, 10, 10, 15, 5, 5], [2, 4, 9, 4, 4, 4, 4, 7, 3, 3],
          ["Ceiling height 3.4 m (ground), 3.2 m (first)", "Double-glazed Low-E façade, bronze frames", "Raft foundation, 80 cm",
           "Marble flooring 60×120 in reception", "Private pool shell 4×9 m"]),
    "B": ("Type B", "Twin house", 310, 2, [5, 10, 20, 12, 10, 10, 8, 15, 5, 5], [2, 4, 8, 4, 4, 4, 4, 6, 3, 3],
          ["Ceiling height 3.2 m", "Double-glazed façade, graphite frames", "Strip foundations", "Porcelain flooring 60×60",
           "Shared party wall, 25 cm acoustic block"]),
    "C": ("Type C", "Townhouse", 240, 2, [5, 10, 25, 10, 10, 10, 8, 12, 5, 5], [2, 4, 8, 4, 4, 4, 3, 6, 2, 2],
          ["Ceiling height 3.0 m", "Double-glazed street façade", "Strip foundations", "Porcelain flooring 60×60",
           "Roof terrace with waterproofing"]),
}
ROLES = [("owner", "Customer (property owner)", "العميل (مالك الوحدة)"), ("sales", "Sales", "المبيعات"),
         ("engineer", "Engineer on site", "مهندس الموقع"), ("chief", "Chief Engineer", "كبير المهندسين"),
         ("finance", "Finance", "المالية"), ("mgmt", "Management of the company", "إدارة الشركة")]


def seed(db: Session, today: date | None = None):
    if not today:
        from .state import today as cairo_today
        today = cairo_today()
    shift = today - PROTO_TODAY
    D = lambda s: (date.fromisoformat(s) + shift) if s else None
    DT = lambda s: datetime.fromisoformat(s) + shift if s else None
    add = db.add

    for r in ROLES:
        add(M.Role(role_id=r[0], name_en=r[1], name_ar=r[2]))
    db.flush()
    for b in [("NC", "New Cairo branch", "90th Street, Fifth Settlement", 30.02618, 31.49127),
              ("SZ", "Sheikh Zayed branch", "Arkan Plaza", 30.04592, 30.97348)]:
        add(M.Branch(branch_id=b[0], name=b[1], address=b[2], latitude=b[3], longitude=b[4]))
    pw = hash_secret("Glass#2026")
    staff = [("SLS-118", "Nour Adel", "sales", "NC", None, "nour.adel@kandil.com", "0100 555 1180"),
             ("ENG-204", "Eng. Karim Fathy", "engineer", None, "KH", "karim.fathy@kandil.com", "0100 555 2041"),
             ("ENG-311", "Eng. Youssef Samir", "engineer", None, "TG", "youssef.samir@kandil.com", "0100 555 3112"),
             ("CHF-001", "Eng. Laila Mansour", "chief", None, None, "laila.mansour@kandil.com", "0100 555 0010"),
             ("FIN-207", "Dina Ragab", "finance", None, None, "dina.ragab@kandil.com", "0100 555 2070"),
             ("MD-001", "Tarek Kandil", "mgmt", None, None, "tarek.kandil@kandil.com", "0100 555 0001")]
    for e, n, r, br, pj, em, ph in staff:
        add(M.Staff(employee_no=e, name=n, role_id=r, branch_id=br, project_id=pj, email=em, mobile=ph,
                    password_hash=pw, face_enrolled=False, active=True, last_login=today))
    add(M.Staff(employee_no="ENG-322", name="Eng. Mariam Salah", role_id="engineer", email="mariam.salah@kandil.com",
                password_hash=pw, active=False, requested_on=D("2026-11-22")))
    db.flush()

    for tid, (name, desc, area, ver, w, dur, specs) in TYPES.items():
        add(M.UnitType(type_id=tid, name=name, description=desc, area_m2=area, version=ver, specs=specs))
        db.flush()
        for i, m in enumerate(MS):
            add(M.StandardMilestone(type_id=tid, seq=i, name=m, weight_pct=w[i], months=dur[i]))
        db.flush()
        for i, cs in CHECKS.items():
            for k, c in enumerate(cs):
                add(M.CheckItem(type_id=tid, seq=i, check_no=k, text=c))
    db.flush()

    for pid, name, city, br, start, deliv, lat, lng in [
            ("KH", "Kandil Heights", "New Cairo", "NC", "2024-11-01", "2028-12-31", 30.02618, 31.49127),
            ("TG", "The Groves", "Sheikh Zayed", "SZ", "2025-06-01", "2029-09-30", 30.04592, 30.97348)]:
        add(M.Project(project_id=pid, name=name, city=city, start_date=D(start), delivery_date=D(deliv),
                      latitude=lat, longitude=lng, added_by="MD-001"))
        db.flush()
        add(M.ProjectBranch(project_id=pid, branch_id=br, since=D(start)))
        for t in "ABC":
            add(M.ProjectType(project_id=pid, type_id=t))

    plans = [("CASH", "Cash, paid in full", 100, 0, 1, 0, 0, "ABC"), ("P4M", "4 years, every month", 15, 4, 1, 48, 5, "BC"),
             ("P6Q", "6 years, every 3 months", 10, 6, 3, 24, 7, "ABC"), ("P8Q", "8 years, every 3 months", 5, 8, 3, 32, 7, "ABC"),
             ("P10Q", "10 years, every 3 months", 5, 10, 3, 40, 7, "AB")]
    for pid, n, dn, y, ev, mx, gr, ts in plans:
        add(M.PaymentPlan(plan_id=pid, name=n, down_pct=dn, years=y, every_months=ev, max_installments=mx, grace_days=gr))
        db.flush()
        for t in ts:
            add(M.PlanType(plan_id=pid, type_id=t))

    owners = [("OWN-1047", "Omar Hassan", "28803120101234", "01001234567", "omar.hassan@example.com", "Omar#2026", True, "2025-01-12", "2026-11-22", None, None, dict(call=True, walk=True, first=True, face=True)),
              ("OWN-1052", "Nadine Farouk", "29107250102345", "01009876543", "nadine.f@example.com", "Nadine#2026", True, "2025-02-03", "2026-11-12", None, None, dict(call=True, walk=True, first=True, face=True)),
              ("OWN-1058", "Sherif Mostafa", "28501010103456", "01117654321", "sherif.m@example.com", "Sherif#2026", True, "2024-10-21", "2026-11-20", None, None, dict(call=True, walk=True, first=True, face=True)),
              ("OWN-1063", "Rana Adel", "29304150104567", "01223344556", "rana.adel@example.com", "Rana#2026", True, "2025-06-09", "2026-11-18", None, None, dict(call=True, walk=False, first=True, face=True)),
              ("OWN-1080", "Hany Lotfy", "29208080104455", "01277788899", "hany.lotfy@example.com", None, False, "2026-10-12", None, "774120", "2026-10-12", dict(call=True, walk=False, first=False, face=False)),
              ("OWN-1071", "Khaled Mahmoud", "28909090105678", "01556677889", "khaled.m@example.com", None, False, "2025-07-30", None, "660431", "2026-11-10", dict(call=True, walk=False, first=False, face=False))]
    for oid, n, nid, ph, em, p, act, since, last, code, sent, onb in owners:
        add(M.Owner(owner_id=oid, name=n, national_id=nid, mobile=ph, email=em, password_hash=hash_secret(p) if p else None,
                    active=act, since=D(since), last_login=D(last), access_code_hash=hash_secret(code) if code else None,
                    code_sent_on=D(sent), onboarding=onb))
    db.flush()

    # villas: id, contract, project, type, engineer, owner, milestones done n (+ state of current), cpct, start, slip, planned, price, plan
    villas = [("KH-V07", "KP-2025-0147", "KH", "A", "ENG-204", "OWN-1047", 5, "progress", 60, "2025-02-01", 20, 60, 7500000, "P6Q"),
              ("KH-V08", "KP-2025-0162", "KH", "A", "ENG-204", "OWN-1052", 4, "review", 100, "2025-02-15", 45, 65, 7200000, "P6Q"),
              ("KH-V12", "KP-2026-0702", "KH", "B", "ENG-204", None, 3, "progress", 30, "2025-07-01", 10, 40, 5600000, "P6Q"),
              ("KH-V15", "KP-2024-0981", "KH", "C", "ENG-204", "OWN-1058", 7, "progress", 40, "2024-11-01", 0, 70, 4600000, "P8Q"),
              ("TG-V03", "KP-2025-0415", "TG", "A", "ENG-311", "OWN-1063", 2, "progress", 35, "2025-07-23", 60, 35, 7900000, "P8Q"),
              ("TG-V04", "KP-2026-0718", "TG", "B", "ENG-311", None, 2, "progress", 50, "2025-09-01", 15, 25, 5500000, "P8Q"),
              ("TG-V09", "KP-2025-0533", "TG", "B", "ENG-311", "OWN-1071", 3, "review", 100, "2025-06-01", 5, 35, 5400000, "P6Q"),
              ("TG-V15", "KP-2026-0731", "TG", "B", "ENG-311", None, 1, "progress", 40, "2026-05-12", 5, 15, 5300000, "P8Q"),
              ("KH-V03", "KP-2026-0755", "KH", "B", "ENG-204", "OWN-1080", 3, "progress", 20, "2025-07-15", 5, 0, 5650000, "P6Q"),
              ("KH-V10", None, "KH", "A", "ENG-204", None, 4, "progress", 40, "2025-03-01", 8, 0, 7650000, None),
              ("TG-V06", None, "TG", "C", "ENG-311", None, 2, "progress", 60, "2025-10-15", 5, 0, 4350000, None),
              ("TG-V12", None, "TG", "A", "ENG-311", None, 1, "progress", 50, "2026-06-01", 0, 0, 8100000, None),
              ("TG-V11", "KP-2025-0588", "TG", "C", "ENG-311", "OWN-1047", 2, "progress", 30, "2025-12-01", 10, 20, 4200000, "P4M")]
    base = {"KH": [30.02618, 31.49127], "TG": [30.04592, 30.97348]}
    cnt = {"KH": 0, "TG": 0}
    signed = {"KP-2025-0147": "2025-01-12", "KP-2025-0162": "2025-02-03", "KP-2026-0702": "2026-11-20", "KP-2024-0981": "2024-10-21",
              "KP-2025-0415": "2025-06-09", "KP-2026-0718": "2026-11-21", "KP-2025-0533": "2025-05-20", "KP-2026-0731": "2026-11-23",
              "KP-2026-0755": "2026-10-12", "KP-2025-0588": "2025-06-01"}
    for vid, con, pj, t, eng, own, n, st, cpct, start, slip, planned, price, plan in villas:
        k = cnt[pj]; cnt[pj] += 1
        dur = TYPES[t][5]
        s = D(start)
        add(M.Unit(unit_id=vid, project_id=pj, type_id=t, owner_id=own, engineer_no=eng, branch_id="NC" if pj == "KH" else "SZ",
                   plot_no=vid.split("-")[1], status="sold" if con else "available", start_date=s,
                   delivery_date=s + relativedelta(months=sum(dur)),
                   latitude=round(base[pj][0] + (k % 3) * 0.00042 - (k // 3) * 0.00038, 5),
                   longitude=round(base[pj][1] + (k % 3) * 0.00051, 5), list_price=price, current_pct=cpct,
                   slip_days=slip, planned_pct=planned))
        db.flush()
        c = 0
        for i in range(10):
            ps = s + relativedelta(months=c); c += dur[i]; pe = s + relativedelta(months=c)
            status = "done" if i < n else (st if i == n else "todo")
            add(M.UnitMilestone(unit_id=vid, type_id=t, seq=i, planned_start=ps, planned_date=pe, status=status,
                                pct_done=100 if status == "done" else (cpct if i == n else 0)))
        db.flush()
        for i in range(n):  # compliance ticks for confirmed stages
            for k2 in range(len(CHECKS[i])):
                if vid == "TG-V03" and i == 1 and k2 == 1:
                    continue
                add(M.Compliance(unit_id=vid, type_id=t, seq=i, check_no=k2, ticked_by="CHF-001", ticked_on=today - timedelta(days=30)))
        if con and own:
            add(M.Contract(contract_no=con, unit_id=vid, owner_id=own, plan_id=plan, price=price, signed_on=D(signed[con]),
                           added_by="SLS-118", source="crm"))
    db.flush()

    # contracts already signed in the CRM whose owners have no Glasshouse access yet (Sales > New owners)
    crm_codes = {"crm1": "552901", "crm2": "448210", "crm3": "317205"}
    for cid, name, nid, ph, em, vid, sg in [("crm1", "Salma Ezz", "29502020106789", "01112223344", "salma.ezz@example.com", "KH-V12", "2026-11-20"),
                                            ("crm2", "Rana Adel", "29304150104567", "01223344556", "rana.adel@example.com", "TG-V04", "2026-11-21"),
                                            ("crm3", "Omar Hassan", "28803120101234", "01001234567", "omar.hassan@example.com", "TG-V15", "2026-11-23")]:
        u = db.get(M.Unit, vid)
        add(M.CrmContract(crm_id=cid, name=name, national_id=nid, mobile=ph, email=em, unit_id=vid,
                          contract_no={"KH-V12": "KP-2026-0702", "TG-V04": "KP-2026-0718", "TG-V15": "KP-2026-0731"}[vid],
                          signed_on=D(sg), imported_at=datetime.combine(D(sg), time(9)), code_hash=hash_secret(crm_codes[cid])))
        u.status = "sold"  # signed in the CRM; Sales links it to the owner in Glasshouse

    # installments (same rules as the prototype)
    banks = {"OWN-1047": "Commercial International Bank (CIB)", "OWN-1052": "National Bank of Egypt (NBE)", "OWN-1058": "QNB Al Ahli",
             "OWN-1063": "Banque Misr", "OWN-1071": "HSBC Bank Egypt", "OWN-1080": "Banque du Caire"}
    first_due = {"KH-V03": "2026-12-15", "KH-V07": "2025-02-28", "KH-V08": "2025-03-10", "KH-V15": "2024-12-01",
                 "TG-V03": "2025-08-22", "TG-V09": "2025-07-05", "TG-V11": "2025-06-20"}
    chq = {"KH-V03": 660120, "KH-V07": 100231, "KH-V08": 220410, "KH-V15": 330910, "TG-V03": 440990, "TG-V09": 550770}
    plan_by = {p[0]: p for p in plans}
    rc = 1000
    for vid, con, pj, t, eng, own, n, st, cpct, start, slip, planned, price, plan in villas:
        if not own:
            continue
        p = plan_by[plan]; mx = p[5]; amt = round(price * (1 - p[2] / 100) / mx / 10) * 10
        method = "transfer" if vid == "TG-V11" else "cheque"
        d0 = date.fromisoformat(first_due[vid])
        for k in range(1, mx + 1):
            due_p = d0 + relativedelta(months=p[4] * (k - 1))
            status, recv, receipt = "due", None, None
            if due_p < PROTO_TODAY:
                rc += 1; status, recv, receipt = "paid", due_p + shift, f"GH-RC-{rc}"
            if vid == "KH-V08" and due_p == date(2026, 9, 10):
                status, recv, receipt = "notcovered", None, None
            add(M.Installment(contract_no=con, seq=k, due_date=due_p + shift, amount=amt, method=method,
                              cheque_no=str(chq[vid] + k) if method == "cheque" else None,
                              bank=banks[own] if method == "cheque" else None, status=status, received_on=recv,
                              receipt_no=receipt, recorded_by="FIN-207" if status != "due" else None, notices_sent=[]))
    db.flush()

    # progress reports. Demo photos are drawn on screen by the 3D renderer; their records (time, GPS on site, seal)
    # are seeded so the automatic compliance check judges them like real ones. TG-V09 is left with one quality check
    # not ticked, to show a non-compliant report and the comment Glasshouse writes for the Chief Engineer.
    import hashlib
    missing = {("TG-V09", 3): {2}}
    for vid, i, kind, pct, note, dt, status, by, conf, comment in [
            ("KH-V08", 4, "complete", 100, "Electrical conduits and plumbing risers installed on both floors. Pressure test passed at 10 bar.", "2026-11-21", "review", "ENG-204", None, None),
            ("TG-V09", 3, "complete", 100, "Block work finished including the 25 cm acoustic party wall. Openings checked against drawings.", "2026-11-22", "review", "ENG-311", None, None),
            ("KH-V07", 5, "update", 60, "Plastering 60% done on the ground floor. First floor starts Sunday.", "2026-11-19", "confirmed", "ENG-204", "2026-11-20", None),
            ("KH-V07", 4, "complete", 100, "MEP rough-in complete. All circuits tested.", "2026-10-30", "confirmed", "ENG-204", "2026-11-02", None),
            ("TG-V03", 2, "update", 35, "Ground-floor columns poured. Waiting for concrete for the first slab.", "2026-11-14", "returned", "ENG-311", None, "Add the cube test results for the last pour.")]:
        u = db.get(M.Unit, vid)
        add(M.ProgressReport(unit_id=vid, type_id=u.type_id, seq=i, sent_at=DT(dt + "T10:00:00"), engineer_no=by, option=kind,
                             pct=pct, note=note, status=status, reviewed_by="CHF-001" if conf or comment else None,
                             reviewed_on=D(conf) if conf else (D("2026-11-15") if comment else None), comment=comment,
                             checks_done=[k for k in range(3) if k not in missing.get((vid, i), set())] if kind == "complete" else [0],
                             std_version=db.get(M.UnitType, u.type_id).version))
        db.flush()
        pj = db.get(M.Project, u.project_id)
        for k in range(3):
            add(M.Photo(unit_id=vid, type_id=u.type_id, seq=i, sent_at=DT(dt + "T10:00:00"), photo_no=k, file_url=None,
                        taken_at=DT(dt + "T09:%02d:00" % (20 + k * 7)), latitude=round(pj.latitude + 0.0004 * k, 5),
                        longitude=round(pj.longitude - 0.0003 * k, 5),
                        sha256=hashlib.sha256(f"{vid}-{i}-{dt}-{k}".encode()).hexdigest()))

    # owner requests (Contact company), messages and change requests
    tickets = [("OWN-1052", "KH-V08", "complaint", "Not told about the cheque problem", "2026-11-12 10:05", "replied", "2026-11-13 09:30", None,
                [("OWN-1052", "I only found out about the cheque issue from my bank. I would like to be told directly.", "2026-11-12 10:05", False, None),
                 ("SLS-118", "Sorry, Ms. Nadine. From now on Glasshouse sends you a notice the same day a cheque is not covered. We will contact you today to arrange the payment.", "2026-11-13 09:30", False, None),
                 ("SLS-118", "Ms. Nadine's cheque 220416 was not covered. Please confirm the amount due so I can call her today.", "2026-11-13 09:31", True, "finance")], None),
               ("OWN-1047", "KH-V07", "complaint", "Site gate closed during my visit", "2026-10-28 18:20", "closed", "2026-10-29 11:00", "2026-10-30 08:41",
                [("OWN-1047", "I visited on Friday and the gate was closed with no notice.", "2026-10-28 18:20", False, None),
                 ("SLS-118", "Sorry for the trouble. Site visits are now booked through Contact company and the gate team is told the day before.", "2026-10-29 11:00", False, None),
                 ("OWN-1047", "Thank you, that works.", "2026-10-30 08:40", False, None)], None),
               ("OWN-1063", "TG-V03", "complaint", "Work stopped for weeks", "2026-11-16 12:10", "replied", "2026-11-19 10:15", None,
                [("OWN-1063", "Nobody is working on my villa. What is happening?", "2026-11-16 12:10", False, None),
                 ("SLS-118", "Owner asks why TG-V03 stopped. Please confirm the restart date.", "2026-11-16 12:30", True, "engineer"),
                 ("SLS-118", "The concrete supplier delayed deliveries. The site engineer expects work to restart in about three weeks. You can see the delay and the new date in Milestones.", "2026-11-19 10:15", False, None)], None),
               ("OWN-1047", "KH-V07", "question", "Window openings and plastering", "2026-11-15 09:12", "closed", "2026-11-15 10:40", "2026-11-15 12:00",
                [("OWN-1047", "Will the first-floor plastering affect the window openings we discussed?", "2026-11-15 09:12", False, None),
                 ("SLS-118", "Owner asks if plastering changes the window openings.", "2026-11-15 09:20", True, "engineer"),
                 ("SLS-118", "No. The site engineer confirmed the openings are fixed by the Type A standard. Frames go in after plastering, in the façade milestone.", "2026-11-15 10:40", False, None)], None),
               ("OWN-1047", "KH-V07", "change", "Change the façade colour to sand beige", "2026-11-20 16:00", "open", None, None,
                [("OWN-1047", "I would like the outside walls in sand beige instead of the standard white.", "2026-11-20 16:00", False, None)],
                ("pending", None, None, None, None, "na", None)),
               ("OWN-1058", "KH-V15", "change", "Move the staircase skylight 40 cm", "2026-11-08 13:00", "closed", "2026-11-10 12:00", "2026-11-11 09:00",
                [("OWN-1058", "To line it up with my roof terrace layout.", "2026-11-08 13:00", False, None),
                 ("SLS-118", "Your change request was approved. Extra cost: EGP 22,000.", "2026-11-10 12:00", False, None)],
                ("approved", 22000, "Approved after the Chief Engineer checked the roof slab.", "2026-11-10", "MD-001", "approved", "2026-11-11")),
               ("OWN-1047", "KH-V07", "change", "Add a private pool in the rear garden", "2026-10-05 19:30", "replied", "2026-10-20 12:00", None,
                [("OWN-1047", "A 4 × 8 m pool in the rear garden.", "2026-10-05 19:30", False, None),
                 ("SLS-118", "Your change request was approved. Extra cost: EGP 380,000. Please accept or decline it in Approvals.", "2026-10-20 12:00", False, None)],
                ("approved", 380000, "Approved. Four extra piles are needed because of soft soil; they are included in the cost.", "2026-10-20", "MD-001", "pending", None))]
    for own, vid, typ, subj, opened, status, first, closed, msgs, cr in tickets:
        op = DT(opened.replace(" ", "T"))
        add(M.Request(owner_id=own, opened_at=op, unit_id=vid, type=typ, subject=subj, status=status,
                      first_reply_at=DT(first.replace(" ", "T")) if first else None, closed_at=DT(closed.replace(" ", "T")) if closed else None))
        db.flush()
        for snd, txt, tm, internal, to in msgs:
            add(M.Message(owner_id=own, opened_at=op, sent_at=DT(tm.replace(" ", "T")), sender_no=snd, text=txt, internal=internal, to_role=to))
        if cr:
            dec, amt, note, dd, by, ans, ad = cr
            add(M.ChangeRequest(owner_id=own, opened_at=op, title=subj, decision=dec, extra_cost=amt, note=note,
                                decided_on=D(dd), decided_by=by, owner_answer=ans, answered_on=D(ad), sent_to_owner_on=D(dd)))
    db.flush()

    # delay reported on site for TG-V03 (material supply)
    add(M.Delay(unit_id="TG-V03", type_id="A", seq=2, detected_on=D("2026-11-15"), days_late=21, reason="Material supply delay",
                extra_days=21, reason_by="ENG-311"))

    for eng, snd, kind, txt, dur, tm in [("ENG-204", "engineer", "text", "KH-V08 MEP is ready for your review. Pressure test sheet attached to the report.", None, "2026-11-21T13:05"),
                                          ("ENG-204", "chief", "text", "Thanks Karim, I'll review it today.", None, "2026-11-21T13:20"),
                                          ("ENG-311", "engineer", "call", None, "4 min", "2026-11-15T08:40"),
                                          ("ENG-311", "chief", "text", "Please add the cube test results for TG-V03 before I confirm.", None, "2026-11-15T09:02")]:
        add(M.ChiefChat(engineer_no=eng, sender=snd, kind=kind, text=txt, duration=dur, sent_at=DT(tm)))

    # notifications to owners and notes to staff
    for own, vid, k, p, dt, rd in [("OWN-1047", "KH-V07", "Stage confirmed: {s}. Your villa is now {p}% complete.", {"s": "MEP rough-in", "p": 55}, "2026-11-02", True),
                                   ("OWN-1047", "KH-V07", "Your change request \"{t}\" was approved. Extra cost: {a}. Please accept or decline it in Approvals.", {"t": "Add a private pool in the rear garden", "a": 380000}, "2026-10-20", False),
                                   ("OWN-1052", "KH-V08", "Cheque {c} was not covered. Please arrange the payment; for any question, use Contact company.", {"c": "220416"}, "2026-09-11", False)]:
        add(M.Notification(owner_id=own, sent_at=DT(dt + "T09:00:00"), kind=k[:30], unit_id=vid, text=k, params=p, read=rd))
    for to, k, p, dt in [("chief", "{n} reports are waiting for your review.", {"n": 2}, "2026-11-22"),
                         ("mgmt", "New staff registration waiting for approval: {n}.", {"n": "Eng. Mariam Salah"}, "2026-11-22"),
                         ("sales", "{n} newly signed owners from the CRM need Glasshouse access.", {"n": 2}, "2026-11-21")]:
        add(M.StaffNote(to=to, text=k, params=p, sent_on=D(dt)))

    # milestone satisfaction surveys
    sv = [("OWN-1047", "KH-V07", 0, 5, ""), ("OWN-1047", "KH-V07", 1, 5, "Very clear updates."), ("OWN-1047", "KH-V07", 2, 4, ""),
          ("OWN-1047", "KH-V07", 3, 4, ""), ("OWN-1052", "KH-V08", 1, 4, ""), ("OWN-1052", "KH-V08", 2, 3, "Took longer than promised."),
          ("OWN-1052", "KH-V08", 3, 2, "I was not told about the delay early enough."), ("OWN-1058", "KH-V15", 4, 5, "The engineer answers fast."),
          ("OWN-1058", "KH-V15", 5, 5, ""), ("OWN-1058", "KH-V15", 6, 4, "Love seeing the photos."), ("OWN-1063", "TG-V03", 0, 4, ""),
          ("OWN-1063", "TG-V03", 1, 2, "Work stopped for weeks."), ("OWN-1047", "TG-V11", 0, 5, "")]
    for k, (own, vid, i, sc, cm) in enumerate(sv):
        u = db.get(M.Unit, vid)
        add(M.Survey(survey_id=k + 1, answered_at=DT("2026-01-10T12:00:00") + timedelta(days=k * 24), unit_id=vid, type_id=u.type_id,
                     seq=i, owner_id=own, score=sc, comment=cm, followed_up_by="SLS-118" if k == 6 else None))

    # access management matrix (Management > Access management)
    mods = ["Projects", "Standards", "Units", "Progress reports", "Owner accounts", "Contact company", "Change requests",
            "Payment terms", "Installments", "Dashboard", "Access management"]
    lv = {"owner": "own own own own own own own own own none none", "sales": "view view full view full full view full view view none",
          "engineer": "view view own own none none view none none none none", "chief": "view full full full none view view none none view none",
          "finance": "none none view none view view view view full view none", "mgmt": "full view view view view view full view view full full"}
    for r, s in lv.items():
        for m, l in zip(mods, s.split()):
            add(M.RolePermission(role_id=r, module=m, level=l))

    for k, v in {"company": {"bank": "Commercial International Bank (CIB)", "holder": "Kandil Properties S.A.E.", "account": "1000 2345 6789 01",
                             "iban": "EG38 0010 0123 0000 0100 0234 5678 9", "swift": "CIBEEGCX"},
                 "integration": {"crm": True, "erp": False, "migrated": {"date": str(D("2025-01-08")), "units": 9, "contracts": 6, "owners": 5, "cheques": 118}},
                 "survey_due": [{"owner": "OWN-1047", "unit": "KH-V07", "seq": 4}, {"owner": "OWN-1058", "unit": "KH-V15", "seq": 6}],
                 "seeded_on": str(today)}.items():
        add(M.Setting(key=k, value=v))
    db.commit()

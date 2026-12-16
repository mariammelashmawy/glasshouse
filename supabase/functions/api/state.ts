// What each screen reads (the prototype's `S` object), built from the database and FILTERED BY ROLE.
// Owners only get their own units/payments/requests/notices; guests only Available units. No passwords or codes.
import { Tx, complianceCtx, evaluateReport, isoT, today } from "./lib.ts";

export const ticketId = (r: any) => `${r.owner_id}|${isoT(r.opened_at)}`;
export const reportId = (r: any) => `${r.unit_id}|${r.seq}|${isoT(r.sent_at)}`;
export const instId = (i: any) => `${i.contract_no}|${i.seq}`;
export const alertId = (d: any) => `${d.unit_id}|${d.seq}|${d.detected_on}`;
const ts = (t: string | null) => (t ? t.slice(0, 16) : null);
const ds = (t: string | null) => (t ? t.slice(0, 10) : null);

export async function buildState(db: Tx, role: string, uid: string | null) {
  const settings: Record<string, any> = {};
  for (const s of await db`select key, value from setting`) settings[s.key] = s.value;
  const setting = (k: string, d: any = null) => (k in settings ? settings[k] : d);

  let units = await db`select * from unit order by unit_id`;
  const contracts: Record<string, any> = {};
  for (const c of await db`select * from contract`) contracts[c.unit_id] = c;
  const crmRows = await db`select * from crm_contract`;
  const ums: Record<string, any[]> = {};
  for (const m of await db`select unit_id, seq, status from unit_milestone order by unit_id, seq`) (ums[m.unit_id] ||= []).push(m);
  if (role === "owner") units = units.filter((u: any) => u.owner_id === uid);
  else if (role === "guest") units = units.filter((u: any) => u.status === "available");
  const ids = new Set(units.map((u: any) => u.unit_id)), mine = (x: string) => ids.has(x);

  const villas = units.map((u: any) => {
    const c = contracts[u.unit_id], crm = crmRows.find((x: any) => x.unit_id === u.unit_id);
    return { id: u.unit_id, contract: c ? c.contract_no : crm ? crm.contract_no : null, project: u.project_id, type: u.type_id, eng: u.engineer_no,
      owner: u.owner_id, ms: (ums[u.unit_id] || []).map(m => m.status), cpct: u.current_pct, start: u.start_date, slip: u.slip_days,
      planned: u.planned_pct, delivery: u.delivery_date, price: Number(c ? c.price : u.list_price || 0), plan: c ? c.plan_id : null,
      status: u.status, branch: u.branch_id, lat: u.latitude, lng: u.longitude, plot: u.plot_no };
  });

  const types: Record<string, any> = {};
  const sms = await db`select * from standard_milestone order by type_id, seq`;
  for (const t of await db`select * from unit_type order by type_id`) {
    const sm = sms.filter((m: any) => m.type_id === t.type_id);
    types[t.type_id] = { name: t.name, desc: t.description, area: `${t.area_m2} m²`, version: t.version, w: sm.map((m: any) => m.weight_pct),
      dur: sm.map((m: any) => m.months), names: sm.map((m: any) => m.name), specs: t.specs || [] };
  }
  const pb: Record<string, string[]> = {}, pt: Record<string, string[]> = {};
  for (const x of await db`select * from project_branch`) (pb[x.project_id] ||= []).push(x.branch_id);
  for (const x of await db`select * from project_type`) (pt[x.project_id] ||= []).push(x.type_id);
  const projects = (await db`select * from project order by project_id`).map((p: any) => ({ id: p.project_id, name: p.name, loc: p.city,
    branches: pb[p.project_id] || [], types: (pt[p.project_id] || []).sort(), start: p.start_date, delivery: p.delivery_date, lat: p.latitude, lng: p.longitude, addedBy: p.added_by }));
  const branches = (await db`select * from branch order by branch_id`).map((b: any) => ({ id: b.branch_id, name: b.name, addr: b.address,
    project: Object.keys(pb).find(p => pb[p].includes(b.branch_id)) || null, lat: b.latitude, lng: b.longitude }));
  const planTypes: Record<string, string[]> = {};
  for (const x of await db`select * from plan_type`) (planTypes[x.plan_id] ||= []).push(x.type_id);
  const plans = (await db`select * from payment_plan order by plan_id`).map((p: any) => ({ id: p.plan_id, name: p.name, down: p.down_pct, years: p.years,
    every: p.every_months, max: p.max_installments, grace: p.grace_days, types: (planTypes[p.plan_id] || []).sort(), source: p.source }));

  const staffRows = await db`select * from staff order by employee_no`;
  const staff = staffRows.filter((s: any) => s.active || !s.requested_on).map((s: any) => ({ emp: s.employee_no, name: s.name, role: s.role_id, branch: s.branch_id,
    email: s.email, phone: s.mobile, project: s.project_id, active: s.active, face: s.face_enrolled, last: s.last_login }));
  const pendingStaff = role === "mgmt" ? staffRows.filter((s: any) => !s.active && s.requested_on).map((s: any) => ({ id: s.employee_no, emp: s.employee_no,
    name: s.name, email: s.email, role: s.role_id, date: s.requested_on })) : [];
  const owners = role === "guest" ? [] : (await db`select * from owner order by owner_id`).filter((o: any) => role !== "owner" || o.owner_id === uid).map((o: any) => ({
    id: o.owner_id, name: o.name, nid: o.national_id, phone: o.mobile, email: o.email, active: o.active, face: o.face_enrolled, codeSent: o.code_sent_on,
    since: o.since, last: o.last_login, onb: o.onboarding || {} }));

  const byContract: Record<string, any> = {};
  for (const c of Object.values(contracts)) byContract[c.contract_no] = c;
  const inst: any[] = [];
  if (role !== "guest") for (const i of await db`select * from installment order by contract_no, seq`) {
    const c = byContract[i.contract_no]; if (!c || (role === "owner" && !mine(c.unit_id))) continue;
    const plan = plans.find((p: any) => p.id === c.plan_id);
    inst.push({ id: instId(i), owner: c.owner_id, villa: c.unit_id, n: i.seq, of: plan ? plan.max : null, due: i.due_date, amount: Number(i.amount), method: i.method,
      chequeNo: i.cheque_no, bank: i.bank, status: i.status, paidOn: i.received_on, receipt: i.receipt_no, sent: i.notices_sent || [] });
  }

  const tickets: any[] = [], extras: any[] = [];
  if (role !== "guest") {
    const reqs = await db`select * from request order by opened_at desc`;
    const msgs = await db`select * from message order by sent_at`;
    const crs = await db`select * from change_request`;
    for (const r of reqs) {
      if (role === "owner" && r.owner_id !== uid) continue;
      const m = msgs.filter((x: any) => x.owner_id === r.owner_id && x.opened_at === r.opened_at);
      const cr = crs.find((x: any) => x.owner_id === r.owner_id && x.opened_at === r.opened_at);
      const tid = ticketId(r);
      tickets.push({ id: tid, owner: r.owner_id, villa: r.unit_id, type: r.type, subject: r.subject,
        thread: m.filter((x: any) => !x.internal).map((x: any) => ({ from: x.sender_no === r.owner_id ? "owner" : "cs", by: x.sender_no === r.owner_id ? null : x.sender_no, text: x.text, time: ts(x.sent_at) })),
        fwd: role === "owner" ? [] : m.filter((x: any) => x.internal).map((x: any) => ({ to: x.to_role, text: x.text, date: ds(x.sent_at), by: x.sender_no })),
        status: r.status, date: ds(r.opened_at), first: ds(r.first_reply_at), closed: ds(r.closed_at), x: cr ? "x:" + tid : null });
      if (cr) {
        const first = m.find((x: any) => x.sender_no === r.owner_id);
        extras.push({ id: "x:" + tid, villa: r.unit_id, owner: r.owner_id, title: cr.title, reason: first ? first.text : "", ticket: tid, date: ds(r.opened_at),
          mgmt: cr.decision, amount: cr.extra_cost === null ? null : Number(cr.extra_cost), note: cr.note, decided: cr.decided_on, by: cr.decided_by, cust: cr.owner_answer, cdate: cr.answered_on,
          sent: cr.sent_to_owner_on });
        // the owner sees Management's decision only once Sales has sent it (Sales is the link to owners)
        if (role === "owner" && !cr.sent_to_owner_on) Object.assign(extras[extras.length - 1], { mgmt: "pending", amount: null, note: null, decided: null, by: null, cust: "na" });
      }
    }
  }

  const reports: any[] = [];
  if (role !== "guest") {
    const photos = await db`select unit_id, seq, sent_at, photo_no, file_url, sha256 from photo order by photo_no`;
    const cctx = ["chief", "engineer", "mgmt"].includes(role) ? await complianceCtx(db) : null;
    for (const r of await db`select * from progress_report order by sent_at desc`) {
      if (role === "owner" && (!mine(r.unit_id) || r.status !== "confirmed")) continue;
      const ph = photos.filter((p: any) => p.unit_id === r.unit_id && p.seq === r.seq && p.sent_at === r.sent_at);
      reports.push({ id: reportId(r), villa: r.unit_id, ms: r.seq, kind: r.option, pct: r.pct, note: r.note, photos: ph.filter((p: any) => p.file_url).map((p: any) => p.file_url),
        seals: ph.map((p: any) => p.sha256), count: Math.max(ph.length, 2), date: ds(r.sent_at), status: r.status, by: r.engineer_no,
        confirmed: r.status === "confirmed" ? r.reviewed_on : null, comment: r.comment, checks: r.checks_done || [], stdv: r.std_version,
        comp: cctx && r.status !== "confirmed" ? evaluateReport(r, cctx) : null });
    }
  }

  const alerts: any[] = [], delayLog: Record<string, any> = {};
  for (const d of await db`select * from delay order by detected_on`) {
    if ((role === "owner" || role === "guest") && !mine(d.unit_id)) continue;
    if (d.reason) alerts.push({ id: alertId(d), villa: d.unit_id, ms: d.seq, reason: d.reason, days: d.extra_days || d.days_late, date: d.detected_on, status: "new", by: d.reason_by });
    delayLog[`${d.unit_id}:${d.seq}`] = { date: d.detected_on, days: d.days_late, told: !!d.owner_notified_on };
  }
  const compliance: Record<string, Record<string, boolean>> = {};
  for (const c of await db`select unit_id, seq, check_no from compliance`) {
    if ((role === "owner" || role === "guest") && !mine(c.unit_id)) continue;
    (compliance[c.unit_id] ||= {})[`${c.seq}.${c.check_no}`] = true;
  }
  for (const u of units) compliance[u.unit_id] ||= {};

  const notices = role === "owner" ? (await db`select * from notification where owner_id=${uid} order by sent_at desc`).map((n: any) => ({
    to: n.owner_id, villa: n.unit_id, k: n.text, p: n.params || {}, date: ds(n.sent_at), read: n.read })) : [];
  const staffNotes = role !== "owner" && role !== "guest" ? (await db`select * from staff_note order by id desc`).filter((n: any) => n.to === role || n.to === uid)
    .map((n: any) => ({ to: n.to, k: n.text, p: n.params || {}, date: n.sent_on })) : [];
  const surveys = role === "guest" ? [] : (await db`select * from survey order by answered_at`).filter((s: any) => role !== "owner" || s.owner_id === uid).map((s: any) => ({
    id: `${s.survey_id}|${isoT(s.answered_at)}`, owner: s.owner_id, villa: s.unit_id, ms: s.seq, score: s.score, comment: s.comment || "", date: ds(s.answered_at), followed: !!s.followed_up_by }));
  const surveyDue = role === "guest" ? [] : (setting("survey_due", []) as any[]).filter(x => role !== "owner" || x.owner === uid).map(x => ({ owner: x.owner, villa: x.unit, ms: x.seq }));
  const chiefChat = role === "engineer" || role === "chief" ? (await db`select * from chief_chat order by sent_at`).filter((c: any) => role === "chief" || c.engineer_no === uid)
    .map((c: any) => ({ eng: c.engineer_no, from: c.sender, kind: c.kind, text: c.text, dur: c.duration, time: ts(c.sent_at) })) : [];
  const crm = role === "sales" || role === "mgmt" ? crmRows.map((c: any) => ({ id: c.crm_id, name: c.name, nid: c.national_id, phone: c.mobile, email: c.email,
    villa: c.unit_id, contract: c.contract_no, signed: c.signed_on })) : [];

  return { today: today(), seq: 0, projects, branches, integration: setting("integration", {}), company: setting("company", {}), plans, types, staff, pendingStaff,
    villas, owners, crm, inst, notices, staffNotes, reports, extras, tickets, alerts, delayLog, chiefChat, compliance, surveys, surveyDue,
    scheduled: setting("scheduled", []), messages: [], complaints: [] };
}

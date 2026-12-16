// Every action a user can take, with role checks, the prototype's rules and the notices it sends; plus the daily jobs.
import type { Hono } from "npm:hono@4.6.14";
import {
  BUFFER, CHIEF, CODE_DAYS, ENG, FIN, MGMT, OPTS, OWNER, SALES, STAFF, Tx, User, accessCodeMessage, addDays, addMonths, bad, cairoNow, curIndex,
  currentUser, daysBetween, fromT, getOr404, hash, checkHash, isoT, msName, need, newCode, notify, pctOf, putSetting, recomputePlan, sendEmail, setting,
  sha256hex, sql, staffNote, today, unitMs, complianceCtx, evaluateReport,
} from "./lib.ts";
import { ticketId } from "./state.ts";

const ok = (c: any, x: unknown) => c.json(x);
const body = async (c: any) => { try { return await c.req.json() } catch { return {} } };
const str = (x: unknown) => (x === undefined || x === null ? "" : String(x)).trim();

// ---------- automatic jobs ----------
export async function autoJobs(db: Tx, force = false) {
  const t = today();
  if (!force && (await setting(db, "auto_jobs_ran")) === t) return;
  // expired access codes are replaced automatically
  for (const o of await db`select * from owner where active = false and code_sent_on is not null`) {
    if (daysBetween(o.code_sent_on, t) <= CODE_DAYS) continue;
    const code = newCode();
    await db`update owner set access_code_hash=${hash(code)}, code_sent_on=${t} where owner_id=${o.owner_id}`;
    const [u] = await db`select unit_id from unit where owner_id=${o.owner_id} limit 1`;
    await accessCodeMessage(db, o, u ? u.unit_id : null, code, true);
    await notify(db, o.owner_id, u ? u.unit_id : null, "Your access code expired, so Glasshouse sent you a new one by email and SMS. The old code no longer works.");
  }
  // delays: found the day after a planned date passes; the owner is told after the buffer
  for (const u of await db`select * from unit`) {
    const ms = await unitMs(db, u.unit_id);
    if (!ms.length || ms.every((m: any) => m.status === "done")) continue;
    const i = curIndex(ms), m = ms[i];
    if (!m.planned_date || m.status === "review") continue;
    const over = daysBetween(m.planned_date, t);
    if (over <= 0) continue;
    let [d] = await db`select * from delay where unit_id=${u.unit_id} and seq=${i} order by detected_on desc limit 1`;
    const name = await msName(db, u.type_id, i);
    if (!d) {
      [d] = await db`insert into delay (unit_id, type_id, seq, detected_on, days_late) values (${u.unit_id}, ${u.type_id}, ${i}, ${t}, ${over}) returning *`;
      await staffNote(db, MGMT, "Delay detected on {v}: milestone {n}, {s}, {d} days late. The owner will be told automatically after the {b}-day buffer unless it is finished first.", { v: u.unit_id, n: i + 1, s: name, d: over, b: BUFFER });
      await staffNote(db, u.engineer_no, "Delay detected on {v}: milestone {n}, {s}, {d} days late. Choose the reason in Delays.", { v: u.unit_id, n: i + 1, s: name, d: over });
    }
    await db`update delay set days_late=${over} where unit_id=${d.unit_id} and seq=${d.seq} and detected_on=${d.detected_on}`;
    if (over > BUFFER && u.owner_id && !d.owner_notified_on) {
      await db`update delay set owner_notified_on=${t} where unit_id=${d.unit_id} and seq=${d.seq} and detected_on=${d.detected_on}`;
      if (d.reason) await notify(db, u.owner_id, u.unit_id, "Milestone {n}, {s}, of unit {v} passed its planned date {d} days ago and is not finished yet. Reason: {r}. New expected date for this milestone: {e}.",
        { n: i + 1, s: name, v: u.unit_id, d: over, r: d.reason, e: "@d:" + addDays(d.detected_on, d.extra_days || 0) });
      else await notify(db, u.owner_id, u.unit_id, "Milestone {n}, {s}, of unit {v} passed its planned date {d} days ago and is not finished yet. The site team is confirming the reason. You will be told within 48 hours.",
        { n: i + 1, s: name, v: u.unit_id, d: over });
      await staffNote(db, MGMT, "The owner of {v} was told about the delay on milestone {n}, {s}, now {d} days late.", { v: u.unit_id, n: i + 1, s: name, d: over });
    }
  }
  // installment notices one month and five days before
  const co = await setting(db, "company", {});
  for (const i of await db`select i.*, c.owner_id, c.unit_id, p.max_installments from installment i join contract c on c.contract_no=i.contract_no left join payment_plan p on p.plan_id=c.plan_id where i.status='due'`) {
    const d = daysBetween(t, i.due_date), sent: string[] = [...(i.notices_sent || [])];
    if (d > 5 && d <= 30 && !sent.includes("30")) {
      sent.push("30");
      await notify(db, i.owner_id, i.unit_id, "In one month: installment {n} of {of} for unit {v} is due on {d}. Amount: {a}.", { n: i.seq, of: i.max_installments, v: i.unit_id, d: "@d:" + i.due_date, a: Number(i.amount) }, `inst30:${i.contract_no}:${i.seq}`);
    }
    if (d >= 0 && d <= 5 && !sent.includes("5")) {
      sent.push("5");
      if (i.method === "cheque") await notify(db, i.owner_id, i.unit_id, "In {x} days: cheque {c} ({b}) for unit {v} will be presented on {d}. Amount: {a}. Please make sure the funds are in your account.",
        { x: d, c: i.cheque_no, b: i.bank, v: i.unit_id, d: "@d:" + i.due_date, a: Number(i.amount) }, `inst5:${i.contract_no}:${i.seq}`);
      else await notify(db, i.owner_id, i.unit_id, "In {x} days: installment {n} for unit {v} is due on {d}. Amount: {a}. Transfer to {h}, {bk}, account {ac}, IBAN {ib}.",
        { x: d, n: i.seq, v: i.unit_id, d: "@d:" + i.due_date, a: Number(i.amount), h: co.holder, bk: co.bank, ac: co.account, ib: co.iban }, `inst5:${i.contract_no}:${i.seq}`);
    }
    if (sent.length !== (i.notices_sent || []).length) await db`update installment set notices_sent=${db.json(sent)} where contract_no=${i.contract_no} and seq=${i.seq}`;
  }
  await putSetting(db, "auto_jobs_ran", t);
}

// ---------- shared lookups ----------
function splitTicket(tid: string) { const i = tid.indexOf("|"); return [tid.slice(0, i), fromT(tid.slice(i + 1))] }
async function loadRequest(db: Tx, tid: string, u: User) {
  const [o, op] = splitTicket(tid.replace(/^x:/, ""));
  const r = await getOr404(db, db`select * from request where owner_id=${o} and opened_at=${op}`, "Request");
  if (u.role === OWNER && r.owner_id !== u.id) bad("This request belongs to another owner.", 403);
  return r;
}
async function addMessage(db: Tx, r: any, sender: string, text: string, internal = false, toRole: string | null = null) {
  let t = cairoNow();
  for (let k = 0; k < 60; k++) {
    const [x] = await db`select 1 from message where owner_id=${r.owner_id} and opened_at=${r.opened_at} and sent_at=${t}`;
    if (!x) break; t = fromT(new Date(new Date(isoT(t) + "Z").getTime() + 1000).toISOString());
  }
  await db`insert into message (owner_id, opened_at, sent_at, sender_no, text, internal, to_role) values (${r.owner_id}, ${r.opened_at}, ${t}, ${sender}, ${text}, ${internal}, ${toRole})`;
}
async function defaultPlan(db: Tx, typeId: string) {
  const pts = (await db`select plan_id from plan_type where type_id=${typeId}`).map((x: any) => x.plan_id);
  return pts.includes("P6Q") ? "P6Q" : pts[0] || null;
}
async function checkPlan(db: Tx, planId: string, unit: any) {
  const p = await getOr404(db, db`select * from payment_plan where plan_id=${planId}`, "Payment plan");
  const [ok_] = await db`select 1 from plan_type where plan_id=${planId} and type_id=${unit.type_id}`;
  if (!ok_) { const [t] = await db`select name from unit_type where type_id=${unit.type_id}`; bad(`The ${p.name} plan is not allowed for ${t.name} units. Choose another plan.`) }
  return p;
}
async function newOwner(db: Tx, name: string, nid: string, phone: string, email: string) {
  const [{ n }] = await db`select count(*)::int n from owner`;
  let k = n + 1081, oid = `OWN-${k}`;
  while ((await db`select 1 from owner where owner_id=${oid}`).length) { k++; oid = `OWN-${k}` }
  const code = newCode();
  const [o] = await db`insert into owner (owner_id, name, national_id, mobile, email, active, access_code_hash, code_sent_on, since, onboarding, face_enrolled, language)
    values (${oid}, ${name}, ${nid}, ${phone}, ${email.toLowerCase()}, false, ${hash(code)}, ${today()}, ${today()}, ${db.json({ call: false, walk: false, first: false, face: false })}, false, 'en') returning *`;
  return { o, code };
}
async function linkCrm(db: Tx, cr: any, o: any, planId: string | null, by: string | null) {
  const [unit] = await db`select * from unit where unit_id=${cr.unit_id}`;
  await db`insert into contract (contract_no, unit_id, owner_id, plan_id, price, signed_on, added_by, source) values (${cr.contract_no}, ${unit.unit_id}, ${o.owner_id}, ${planId || await defaultPlan(db, unit.type_id)}, ${unit.list_price || 0}, ${cr.signed_on}, ${by}, 'crm')`;
  await db`update unit set owner_id=${o.owner_id}, status='sold' where unit_id=${unit.unit_id}`;
  await db`delete from crm_contract where crm_id=${cr.crm_id}`;
  await notify(db, o.owner_id, unit.unit_id, "Unit {v} was added to your account.", { v: unit.unit_id });
  await staffNote(db, unit.engineer_no, "{n} is now connected to {v}.", { n: o.name, v: unit.unit_id });
  await staffNote(db, FIN, "New contract {c} on {v}: record the cheques.", { c: cr.contract_no, v: unit.unit_id });
  return { owner_id: o.owner_id, name: o.name, unit: unit.unit_id, added_to_existing_account: true };
}
function splitReport(rid: string) { const [unit, seq, ...rest] = rid.split("|"); return [unit, Number(seq), fromT(rest.join("|"))] as const }
async function loadInst(db: Tx, iid: string) {
  const [c, s] = iid.split("|");
  const i = await getOr404(db, db`select * from installment where contract_no=${c} and seq=${Number(s)}`, "Installment");
  const [con] = await db`select * from contract where contract_no=${c}`;
  return { i, con };
}
async function savePhoto(data: Uint8Array, path: string, ctype: string) {
  const url = Deno.env.get("SUPABASE_URL"), key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!url || !key) return `data:${ctype};base64,` + btoa(String.fromCharCode(...data));
  const r = await fetch(`${url}/storage/v1/object/site-photos/${path}`, { method: "POST", body: data,
    headers: { authorization: `Bearer ${key}`, apikey: key, "content-type": ctype, "x-upsert": "true" } });
  if (!r.ok) bad(`The photo could not be stored (${r.status}).`);
  return `${url}/storage/v1/object/public/site-photos/${path}`;
}

export function registerActions(app: Hono) {
  // every action runs in one database transaction, as the signed-in user
  const act = (roles: string[], fn: (c: any, u: User, db: Tx) => Promise<unknown>) => async (c: any) => {
    const u = await currentUser(c.req.header("authorization")); need(u, ...roles);
    return ok(c, await sql.begin((db: any) => fn(c, u, db)));
  };

  // ---------- Owner ----------
  app.post("/owner/requests", act([OWNER], async (c, u, db) => {
    const b = await body(c), [unit] = await db`select * from unit where unit_id=${str(b.unit)}`;
    if (!unit) bad("Unit not found.", 404); if (unit.owner_id !== u.id) bad("You can only write about your own units.", 403);
    if (!["question", "complaint", "change"].includes(b.type) || !str(b.subject) || !str(b.text)) bad("Choose the type and write a subject and a message.");
    const [r] = await db`insert into request (owner_id, opened_at, unit_id, type, subject, status) values (${u.id}, ${cairoNow()}, ${unit.unit_id}, ${b.type}, ${str(b.subject)}, 'open') returning *`;
    await addMessage(db, r, u.id, str(b.text));
    if (b.type === "change") {
      await db`insert into change_request (owner_id, opened_at, title, decision, owner_answer) values (${u.id}, ${r.opened_at}, ${str(b.subject)}, 'pending', 'na')`;
      await staffNote(db, MGMT, "New change request on {v}: {t}.", { v: unit.unit_id, t: str(b.subject) });
    }
    await staffNote(db, SALES, "New message from {n}: {s}.", { n: u.name, s: str(b.subject) });
    return { id: ticketId(r) };
  }));
  app.post("/requests/:tid/reply", act([OWNER, SALES], async (c, u, db) => {
    const r = await loadRequest(db, decodeURIComponent(c.req.param("tid")), u), b = await body(c);
    if (!str(b.text)) bad("Write a message."); if (r.status === "closed") bad("This request is closed.");
    await addMessage(db, r, u.id, str(b.text));
    if (u.role === OWNER) { await db`update request set status='open' where owner_id=${r.owner_id} and opened_at=${r.opened_at}`; await staffNote(db, SALES, "New message from {n}: {s}.", { n: u.name, s: r.subject }); return { status: "open" } }
    await db`update request set status='replied', first_reply_at=coalesce(first_reply_at, ${cairoNow()}) where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    await notify(db, r.owner_id, r.unit_id, "Customer service replied: {s}.", { s: r.subject });
    return { status: "replied" };
  }));
  app.post("/requests/:tid/close", act([OWNER], async (c, u, db) => {
    const r = await loadRequest(db, decodeURIComponent(c.req.param("tid")), u);
    await db`update request set status='closed', closed_at=${cairoNow()} where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    await staffNote(db, SALES, "{n} closed the request: {s}.", { n: u.name, s: r.subject });
    return { status: "closed" };
  }));
  app.post("/change-requests/:tid/owner-answer", act([OWNER], async (c, u, db) => {
    const r = await loadRequest(db, decodeURIComponent(c.req.param("tid")), u), b = await body(c);
    const [cr] = await db`select * from change_request where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    if (!cr) bad("Change request not found.", 404);
    if (cr.owner_answer !== "pending" || !["approved", "rejected"].includes(b.answer)) bad("There is no extra cost waiting for your answer.");
    if (!cr.sent_to_owner_on) bad("Customer service has not sent you the decision yet.");
    await db`update change_request set owner_answer=${b.answer}, answered_on=${today()} where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    const [unit] = await db`select * from unit where unit_id=${r.unit_id}`, p = { d: b.answer, v: r.unit_id, t: cr.title };
    await staffNote(db, MGMT, "Owner {d} the extra cost on {v}: {t}.", p); await staffNote(db, SALES, "Owner {d} the extra cost on {v}: {t}.", p);
    if (b.answer === "approved") {
      await staffNote(db, CHIEF, "Approved change on {v}: {t}. Add it to the site plan.", { v: r.unit_id, t: cr.title });
      await staffNote(db, unit.engineer_no, "Approved change on {v}: {t}. Add it to the site plan.", { v: r.unit_id, t: cr.title });
    }
    return { owner_answer: b.answer };
  }));
  app.post("/owner/surveys", act([OWNER], async (c, u, db) => {
    const b = await body(c), [unit] = await db`select * from unit where unit_id=${str(b.unit)}`;
    if (!unit) bad("Unit not found.", 404); if (unit.owner_id !== u.id) bad("You can only rate your own units.", 403);
    const score = Number(b.score); if (!(score >= 1 && score <= 5)) bad("score: choose 1 to 5 stars.");
    const [{ n }] = await db`select coalesce(max(survey_id),0)::int n from survey`;
    await db`insert into survey (survey_id, answered_at, unit_id, type_id, seq, owner_id, score, comment) values (${n + 1}, ${cairoNow()}, ${unit.unit_id}, ${unit.type_id}, ${Number(b.milestone)}, ${u.id}, ${score}, ${str(b.comment)})`;
    const due = (await setting(db, "survey_due", [])).filter((x: any) => !(x.owner === u.id && x.unit === b.unit && x.seq === Number(b.milestone)));
    await putSetting(db, "survey_due", due);
    await staffNote(db, SALES, "New rating from {n}: {r} stars for {s} ({v}).", { n: u.name, r: score, s: await msName(db, unit.type_id, Number(b.milestone)), v: b.unit });
    return { status: "thank you" };
  }));
  app.post("/notifications/read", act([OWNER, ...STAFF], async (_c, u, db) => {
    if (u.role === OWNER) await db`update notification set read=true where owner_id=${u.id} and read=false`;
    return { status: "ok" };
  }));
  app.post("/owner/add-unit", act([OWNER], async (c, u, db) => {
    const b = await body(c), [o] = await db`select * from owner where owner_id=${u.id}`, uid = str(b.unit).toUpperCase();
    const [unit] = await db`select * from unit where unit_id=${uid}`;
    if (unit && unit.owner_id === o.owner_id) bad("This unit is already in your account.");
    const [cr] = await db`select * from crm_contract where unit_id=${uid}`;
    if (!cr || cr.contract_no !== str(b.contract).toUpperCase() || !checkHash(str(b.code), cr.code_hash)) bad("These details don't match a unit waiting for you. Check the unit number, contract number and code from Sales.");
    if (cr.national_id !== o.national_id) bad("This unit is registered under a different national ID. Contact Sales.");
    return await linkCrm(db, cr, o, null, null);
  }));

  // ---------- Sales ----------
  app.post("/sales/crm/:crm/create-owner", act([SALES], async (c, u, db) => {
    const b = await body(c), cr = await getOr404(db, db`select * from crm_contract where crm_id=${c.req.param("crm")}`, "Signed contract");
    const [unit] = await db`select * from unit where unit_id=${cr.unit_id}`;
    if (b.plan) await checkPlan(db, b.plan, unit);
    const [ex] = await db`select * from owner where national_id=${cr.national_id}`;
    if (ex) return await linkCrm(db, cr, ex, b.plan || null, u.id);
    const { o, code } = await newOwner(db, cr.name, cr.national_id, cr.mobile, cr.email);
    await db`insert into contract (contract_no, unit_id, owner_id, plan_id, price, signed_on, added_by, source) values (${cr.contract_no}, ${unit.unit_id}, ${o.owner_id}, ${b.plan || await defaultPlan(db, unit.type_id)}, ${unit.list_price}, ${cr.signed_on}, ${u.id}, 'crm')`;
    await db`update unit set owner_id=${o.owner_id}, status='sold' where unit_id=${unit.unit_id}`;
    await db`delete from crm_contract where crm_id=${cr.crm_id}`;
    await staffNote(db, unit.engineer_no, "{n} is now connected to {v}.", { n: o.name, v: unit.unit_id });
    const email = await accessCodeMessage(db, o, unit.unit_id, code);
    return { owner_id: o.owner_id, name: o.name, email: o.email, unit: unit.unit_id, contract: cr.contract_no, access_code: code, email_status: email,
      note: "The code is shown once here; Glasshouse stores only its hash." };
  }));
  app.post("/sales/sell", act([SALES], async (c, u, db) => {
    const b = await body(c), [unit] = await db`select * from unit where unit_id=${str(b.unit)}`;
    if (!unit) bad("Unit not found.", 404); if (unit.status === "sold") bad("This unit is already sold.");
    const con = str(b.contract).toUpperCase();
    if ((await db`select 1 from contract where contract_no=${con}`).length || (await db`select 1 from crm_contract where contract_no=${con}`).length) bad("This contract number is already linked to another unit.");
    await checkPlan(db, str(b.plan), unit);
    const price = Number(b.price); if (!(price > 0)) bad("price: enter the sale price.");
    let o: any, code: string | null = null;
    if ((b.owner || "new") === "new") {
      const nid = str(b.national_id).replace(/\D/g, "");
      if (str(b.name).split(/\s+/).length < 2 || nid.length !== 14 || !str(b.email).includes("@")) bad("Enter the new customer's full name, 14-digit national ID and email.");
      [o] = await db`select * from owner where national_id=${nid}`;
      if (!o) ({ o, code } = await newOwner(db, str(b.name), nid, str(b.mobile).replace(/\D/g, ""), str(b.email)));
    } else o = await getOr404(db, db`select * from owner where owner_id=${b.owner}`, "Owner");
    await db`insert into contract (contract_no, unit_id, owner_id, plan_id, price, signed_on, added_by, source) values (${con}, ${unit.unit_id}, ${o.owner_id}, ${b.plan}, ${price}, ${today()}, ${u.id}, 'glasshouse')`;
    await db`update unit set owner_id=${o.owner_id}, status='sold' where unit_id=${unit.unit_id}`;
    await staffNote(db, unit.engineer_no, "{n} is now connected to {v}.", { n: o.name, v: unit.unit_id });
    await staffNote(db, FIN, "New contract {c} on {v}: record the cheques.", { c: con, v: unit.unit_id });
    let email = null;
    if (code) email = await accessCodeMessage(db, o, unit.unit_id, code);
    else await notify(db, o.owner_id, unit.unit_id, "Unit {v} was added to your account.", { v: unit.unit_id });
    return { owner_id: o.owner_id, name: o.name, email: o.email, unit: unit.unit_id, contract: con, plan: b.plan, access_code: code, email_status: email, added_to_existing_account: code === null };
  }));
  app.post("/sales/owners/:id/resend-code", act([SALES], async (c, _u, db) => {
    const o = await getOr404(db, db`select * from owner where owner_id=${c.req.param("id")}`, "Owner");
    if (o.active) bad("This owner already activated the account.");
    const code = newCode(); await db`update owner set access_code_hash=${hash(code)}, code_sent_on=${today()} where owner_id=${o.owner_id}`;
    const [unit] = await db`select unit_id from unit where owner_id=${o.owner_id} limit 1`;
    const st = await accessCodeMessage(db, o, unit ? unit.unit_id : null, code, true);
    await staffNote(db, SALES, "New access code sent to {n}. The old code no longer works.", { n: o.name });
    const [con] = unit ? await db`select contract_no from contract where unit_id=${unit.unit_id}` : [];
    return { owner_id: o.owner_id, name: o.name, unit: unit ? unit.unit_id : null, contract: con ? con.contract_no : null, national_id: o.national_id, mobile: o.mobile, access_code: code, email_status: st };
  }));
  app.post("/sales/owners/:id/password-reset", act([SALES], async (c, _u, db) => {
    const o = await getOr404(db, db`select * from owner where owner_id=${c.req.param("id")}`, "Owner");
    return { email_status: await sendEmail(db, o.email, "Reset your Glasshouse password", `<p>Dear ${o.name},</p><p>Kandil Properties Sales asked Glasshouse to reset your password. Ask Sales for a new access code to set a new password.</p>`) };
  }));
  app.post("/sales/owners/:id/onboarding", act([SALES], async (c, _u, db) => {
    const b = await body(c), o = await getOr404(db, db`select * from owner where owner_id=${c.req.param("id")}`, "Owner");
    const onb = { ...(o.onboarding || {}), [str(b.step)]: !!b.done };
    await db`update owner set onboarding=${db.json(onb)} where owner_id=${o.owner_id}`;
    return onb;
  }));
  app.post("/requests/:tid/internal-note", act([SALES], async (c, u, db) => {
    const r = await loadRequest(db, decodeURIComponent(c.req.param("tid")), u), b = await body(c);
    await addMessage(db, r, u.id, str(b.text), true, str(b.to));
    const [unit] = await db`select * from unit where unit_id=${r.unit_id}`;
    await staffNote(db, b.to === "engineer" ? unit.engineer_no : str(b.to), "Customer service needs your input on {v}: {t}", { v: unit.unit_id, t: str(b.text) });
    return { status: "sent" };
  }));
  app.post("/sales/surveys/:sid/followed", act([SALES], async (c, u, db) => {
    const [i, at] = decodeURIComponent(c.req.param("sid")).split("|"), b = await body(c);
    const r = await db`update survey set followed_up_by=${b.done ? u.id : null} where survey_id=${Number(i)} and answered_at=${fromT(at)} returning 1`;
    if (!r.length) bad("Rating not found.", 404);
    return { followed: !!b.done };
  }));
  const savePlan = async (db: Tx, id: string, b: any) => {
    const down = Number(b.down), years = Number(b.years), every = Number(b.every), grace = Number(b.grace);
    if (!(down >= 0 && down <= 100 && years >= 0 && years <= 15 && every >= 1 && every <= 12 && grace >= 0 && grace <= 60)) bad("Check the plan: down payment 0–100%, up to 15 years, every 1–12 months, grace up to 60 days.");
    const max = years ? Math.round(years * 12 / every) : 0;
    await db`update payment_plan set down_pct=${down}, years=${years}, every_months=${every}, grace_days=${grace}, max_installments=${max} where plan_id=${id}`;
    if (Array.isArray(b.types) && b.types.length) { await db`delete from plan_type where plan_id=${id}`; for (const t of b.types) await db`insert into plan_type (plan_id, type_id) values (${id}, ${t})` }
    return max;
  };
  app.put("/sales/plans/:id", act([SALES], async (c, _u, db) => {
    await getOr404(db, db`select 1 from payment_plan where plan_id=${c.req.param("id")}`, "Plan");
    return { plan: c.req.param("id"), max_installments: await savePlan(db, c.req.param("id"), await body(c)) };
  }));
  app.post("/sales/plans", act([SALES], async (c, _u, db) => {
    const b = await body(c); if (!str(b.name)) bad("Give the plan a name.");
    const [{ n }] = await db`select count(*)::int n from payment_plan`; let k = n + 1, id = `P${k}`;
    while ((await db`select 1 from payment_plan where plan_id=${id}`).length) { k++; id = `P${k}` }
    await db`insert into payment_plan (plan_id, name, source) values (${id}, ${str(b.name)}, 'glasshouse')`;
    await savePlan(db, id, b); return { plan: id };
  }));
  app.put("/sales/terms-source", act([SALES], async (c, _u, db) => {
    const b = await body(c), v = { ...(await setting(db, "integration", {})), erp: b.source === "erp" };
    await putSetting(db, "integration", v); return v;
  }));

  // ---------- Engineer on site ----------
  app.post("/engineer/reports", act([ENG], async (c, u, db) => {
    const f = await c.req.parseBody({ all: true });
    const option = Number(f.option); if (!(option >= 0 && option <= 4)) bad("option: choose one of the predefined options (0–4).");
    const [note, pct] = OPTS[option];
    const also = ([] as any[]).concat(f.also ?? []).map(String);
    const ids = [String(f.unit), ...also.filter(x => x !== String(f.unit))];
    const units = [];
    for (const id of ids) { const [x] = await db`select * from unit where unit_id=${id}`; if (!x) bad("Unit not found.", 404); units.push(x) }
    if (units.some(x => x.engineer_no !== u.id)) bad("You can only report on your own units.", 403);
    if (new Set(units.map(x => x.type_id)).size > 1) bad("Report several units at once only when they are the same type.");
    const files = ([] as any[]).concat(f.photos ?? []).filter((p: any) => p && typeof p === "object" && p.name);
    const datas = await Promise.all(files.map(async (p: File) => new Uint8Array(await p.arrayBuffer())));
    let t = cairoNow();   // a report is keyed by unit, stage and second: if that second is taken (double tap), use the next one
    for (let n = 0; n < 5 && (await db`select 1 from progress_report where sent_at=${t} and unit_id = any(${db.array(ids)})`).length; n++) {
      const d = new Date(t.replace(" ", "T") + "Z"); d.setUTCSeconds(d.getUTCSeconds() + 1); t = d.toISOString().slice(0, 19).replace("T", " ");
    }
    const stamp = t.replace(/[-: ]/g, "");
    const lat = f.latitude ? Number(f.latitude) : null, lng = f.longitude ? Number(f.longitude) : null;
    const checks = [...new Set(([] as any[]).concat(f.checks ?? []).flatMap((x: any) => String(x).split(",")).filter(x => x !== "").map(Number).filter(n => Number.isInteger(n) && n >= 0 && n < 50))];
    for (const x of units) {
      const ms = await unitMs(db, x.unit_id), i = curIndex(ms);
      const [ty] = await db`select version from unit_type where type_id=${x.type_id}`;
      await db`insert into progress_report (unit_id, type_id, seq, sent_at, engineer_no, option, pct, note, status, checks_done, std_version) values (${x.unit_id}, ${x.type_id}, ${i}, ${t}, ${u.id}, ${pct === 100 ? "complete" : "update"}, ${pct}, ${note}, 'review', ${db.json(checks)}, ${ty ? ty.version : null})`;
      for (let k = 0; k < datas.length; k++) {
        const url = await savePhoto(datas[k], `${x.unit_id}/${stamp}-${k}-${files[k].name}`, files[k].type || "image/jpeg");
        await db`insert into photo (unit_id, type_id, seq, sent_at, photo_no, file_url, taken_at, latitude, longitude, sha256) values (${x.unit_id}, ${x.type_id}, ${i}, ${t}, ${k}, ${url}, ${t}, ${lat}, ${lng}, ${await sha256hex(datas[k])})`;
      }
      if (pct === 100) await db`update unit_milestone set status='review' where unit_id=${x.unit_id} and seq=${i}`;
    }
    const ms0 = await unitMs(db, units[0].unit_id);
    await staffNote(db, CHIEF, "New report to review: {v}, {s}.", { v: ids.join(", "), s: await msName(db, units[0].type_id, curIndex(ms0)) });
    return { reports: units.length, photos_sealed: datas.length };
  }));
  app.post("/engineer/units/:id/delay-reason", act([ENG], async (c, u, db) => {
    const b = await body(c), unit = await getOr404(db, db`select * from unit where unit_id=${c.req.param("id")}`, "Unit");
    if (unit.engineer_no !== u.id) bad("You can only report on your own units.", 403);
    const extra = Number(b.extra_days); if (!str(b.reason) || !(extra >= 0 && extra <= 365)) bad("Choose the reason and the extra days (0–365).");
    const ms = await unitMs(db, unit.unit_id), i = curIndex(ms);
    const over = ms[i].planned_date ? Math.max(0, daysBetween(ms[i].planned_date, today())) : 0;
    let [d] = await db`select * from delay where unit_id=${unit.unit_id} and seq=${i} order by detected_on desc limit 1`;
    if (!d) [d] = await db`insert into delay (unit_id, type_id, seq, detected_on, days_late) values (${unit.unit_id}, ${unit.type_id}, ${i}, ${today()}, ${over}) returning *`;
    await db`update delay set reason=${str(b.reason)}, extra_days=${extra}, reason_by=${u.id} where unit_id=${d.unit_id} and seq=${d.seq} and detected_on=${d.detected_on}`;
    if (unit.owner_id && over > BUFFER) await notify(db, unit.owner_id, unit.unit_id, "Update on the delay of unit {v}, milestone {n}, {s}. Reason: {r}. New expected date for this milestone: {e}.",
      { v: unit.unit_id, n: i + 1, s: await msName(db, unit.type_id, i), r: str(b.reason), e: "@d:" + addDays(today(), extra) });
    await staffNote(db, MGMT, "Delay reason on {v}: {r}, {d} more days.", { v: unit.unit_id, r: str(b.reason), d: extra });
    return { status: "sent" };
  }));
  app.post("/chief-chat/:eng", act([ENG, CHIEF], async (c, u, db) => {
    const eng = c.req.param("eng"), b = await body(c);
    if (u.role === ENG && eng !== u.id) bad("Engineers can only use their own chat.", 403);
    await db`insert into chief_chat (engineer_no, sender, kind, text, sent_at) values (${eng}, ${u.role === ENG ? "engineer" : "chief"}, 'text', ${str(b.text)}, ${cairoNow()})`;
    await staffNote(db, u.role === ENG ? CHIEF : eng, "New message from {n}.", { n: u.name });
    return { status: "sent" };
  }));
  app.post("/chief-chat/:eng/call", act([ENG, CHIEF], async (c, u, db) => {
    const s = Number((await body(c)).seconds) || 0, dur = s < 60 ? `${s} s` : `${Math.round(s / 60)} min`;
    await db`insert into chief_chat (engineer_no, sender, kind, duration, sent_at) values (${c.req.param("eng")}, ${u.role === ENG ? "engineer" : "chief"}, 'call', ${dur}, ${cairoNow()})`;
    return { duration: dur };
  }));

  // ---------- Chief Engineer ----------
  app.post("/chief/reports/:rid/confirm", act([CHIEF], async (c, u, db) => {
    const [unitId, seq, at] = splitReport(decodeURIComponent(c.req.param("rid")));
    const unit = await getOr404(db, db`select * from unit where unit_id=${unitId}`, "Unit");
    const r = await getOr404(db, db`select * from progress_report where unit_id=${unitId} and seq=${seq} and sent_at=${at}`, "Report");
    if (r.status !== "review") bad("This report was already reviewed.");
    const ev = evaluateReport(r, await complianceCtx(db));
    if (!ev.ok) bad("This report is not compliant with the standard. Send the comment to the engineer instead.");
    for (const k of (Array.isArray(r.checks_done) ? r.checks_done : []))
      await db`insert into compliance (unit_id, type_id, seq, check_no, ticked_by, ticked_on) values (${unitId}, ${unit.type_id}, ${seq}, ${Number(k)}, ${u.id}, ${today()}) on conflict do nothing`;
    await db`update progress_report set status='confirmed', reviewed_by=${u.id}, reviewed_on=${today()} where unit_id=${unitId} and seq=${seq} and sent_at=${at}`;
    const ms = await unitMs(db, unitId);
    if (r.option === "complete") {
      await db`update unit_milestone set status='done', pct_done=100, actual_end=${today()} where unit_id=${unitId} and seq=${seq}`;
      await db`insert into compliance (unit_id, type_id, seq, check_no, ticked_by, ticked_on) select ${unitId}, type_id, seq, check_no, ${u.id}, ${today()} from check_item where type_id=${unit.type_id} and seq=${seq} on conflict do nothing`;
      if (seq + 1 < ms.length && ms[seq + 1].status === "todo") {
        await db`update unit_milestone set status='progress', actual_start=${today()} where unit_id=${unitId} and seq=${seq + 1}`;
        await db`update unit set current_pct=0 where unit_id=${unitId}`;
      }
      if (unit.owner_id) await putSetting(db, "survey_due", [...(await setting(db, "survey_due", [])), { owner: unit.owner_id, unit: unitId, seq }]);
    } else {
      await db`update unit set current_pct=${r.pct} where unit_id=${unitId}`;
      await db`update unit_milestone set pct_done=${r.pct} where unit_id=${unitId} and seq=${seq}`;
    }
    const p = await pctOf(db, unit), name = await msName(db, unit.type_id, seq);
    if (unit.owner_id) {
      if (r.option === "complete") await notify(db, unit.owner_id, unitId, "Stage confirmed: {s}. Your villa is now {p}% complete.", { s: name, p });
      else await notify(db, unit.owner_id, unitId, "New update on {s}: {t}", { s: name, t: (r.note || "").slice(0, 80) });
    }
    await staffNote(db, r.engineer_no, "Confirmed: {v}, {s}.", { v: unitId, s: name });
    return { status: "confirmed", progress_pct: p };
  }));
  app.post("/chief/reports/:rid/return", act([CHIEF], async (c, u, db) => {
    const [unitId, seq, at] = splitReport(decodeURIComponent(c.req.param("rid"))), b = await body(c);
    const unit = await getOr404(db, db`select * from unit where unit_id=${unitId}`, "Unit");
    const r = await getOr404(db, db`select * from progress_report where unit_id=${unitId} and seq=${seq} and sent_at=${at}`, "Report");
    await db`update progress_report set status='returned', comment=${str(b.comment)}, reviewed_by=${u.id}, reviewed_on=${today()} where unit_id=${unitId} and seq=${seq} and sent_at=${at}`;
    if (r.option === "complete") await db`update unit_milestone set status='progress' where unit_id=${unitId} and seq=${seq} and status='review'`;
    await staffNote(db, r.engineer_no, "Returned: {v}, {s}. {c}", { v: unitId, s: await msName(db, unit.type_id, seq), c: str(b.comment) });
    return { status: "returned" };
  }));
  app.post("/chief/units/:id/compliance", act([CHIEF], async (c, u, db) => {
    const b = await body(c), unit = await getOr404(db, db`select * from unit where unit_id=${c.req.param("id")}`, "Unit");
    const [seq, k] = str(b.key).split(".").map(Number);
    if (b.passed) await db`insert into compliance (unit_id, type_id, seq, check_no, ticked_by, ticked_on) values (${unit.unit_id}, ${unit.type_id}, ${seq}, ${k}, ${u.id}, ${today()}) on conflict do nothing`;
    else await db`delete from compliance where unit_id=${unit.unit_id} and seq=${seq} and check_no=${k}`;
    return { passed: !!b.passed };
  }));
  app.post("/chief/units/:id/compliance/:seq/all", act([CHIEF], async (c, u, db) => {
    const unit = await getOr404(db, db`select * from unit where unit_id=${c.req.param("id")}`, "Unit");
    await db`insert into compliance (unit_id, type_id, seq, check_no, ticked_by, ticked_on) select ${unit.unit_id}, type_id, seq, check_no, ${u.id}, ${today()} from check_item where type_id=${unit.type_id} and seq=${Number(c.req.param("seq"))} on conflict do nothing`;
    return { status: "ok" };
  }));
  app.post("/chief/standards/:t/specs", act([CHIEF], async (c, _u, db) => {
    const t = await getOr404(db, db`select * from unit_type where type_id=${c.req.param("t")}`, "Standard"), specs = [...(t.specs || []), str((await body(c)).spec)];
    await db`update unit_type set specs=${db.json(specs)} where type_id=${t.type_id}`; return specs;
  }));
  app.delete("/chief/standards/:t/specs/:i", act([CHIEF], async (c, _u, db) => {
    const t = await getOr404(db, db`select * from unit_type where type_id=${c.req.param("t")}`, "Standard"), specs = [...(t.specs || [])], i = Number(c.req.param("i"));
    if (i >= 0 && i < specs.length) specs.splice(i, 1);
    await db`update unit_type set specs=${db.json(specs)} where type_id=${t.type_id}`; return specs;
  }));
  app.post("/chief/standards/:t/publish", act([CHIEF], async (c, _u, db) => {
    const [t] = await db`update unit_type set version=version+1 where type_id=${c.req.param("t")} returning *`;
    if (!t) bad("Standard not found.", 404);
    await staffNote(db, ENG, "{t} standard updated to version {n}.", { t: t.name, n: t.version });
    return { version: t.version };
  }));
  app.put("/chief/standards/:t/milestones", act([CHIEF], async (c, _u, db) => {
    const tid = c.req.param("t"), b = await body(c), t = await getOr404(db, db`select * from unit_type where type_id=${tid}`, "Standard");
    const names: string[] = b.names || [], w: number[] = b.weights || [], m: number[] = b.months || [], n = names.length;
    if (!n || w.length !== n || m.length !== n) bad("Give every milestone a name, a weight and a number of months.");
    if (names.some(x => !str(x))) bad("Give every milestone a name.");
    const sum = w.reduce((a, x) => a + Number(x), 0); if (sum !== 100) bad(`The weights add up to ${sum}%. They must add up to 100%.`);
    if (w.some(x => x < 0) || m.some(x => x < 1)) bad("Weights can't be negative and each milestone needs at least 1 month.");
    const old = await db`select * from standard_milestone where type_id=${tid} order by seq`;
    const units = await db`select * from unit where type_id=${tid}`;
    for (let i = 0; i < n; i++) {
      if (old.find((o: any) => o.seq === i)) await db`update standard_milestone set name=${str(names[i])}, weight_pct=${w[i]}, months=${m[i]} where type_id=${tid} and seq=${i}`;
      else {
        await db`insert into standard_milestone (type_id, seq, name, weight_pct, months) values (${tid}, ${i}, ${str(names[i])}, ${w[i]}, ${m[i]})`;
        for (const [k, txt] of ["Work matches the specs in the standard", "Photos show the finished work", "Site is clean and safe"].entries())
          await db`insert into check_item (type_id, seq, check_no, text) values (${tid}, ${i}, ${k}, ${txt})`;
        for (const x of units) {
          const ms = await unitMs(db, x.unit_id), st = ms.length && ms.every((q: any) => q.status === "done") ? "progress" : "todo";
          await db`insert into unit_milestone (unit_id, type_id, seq, status, pct_done) values (${x.unit_id}, ${tid}, ${i}, ${st}, 0)`;
        }
      }
    }
    for (const o of old.filter((o: any) => o.seq >= n)) {
      for (const tbl of ["compliance", "photo", "progress_report", "delay", "survey", "unit_milestone", "check_item"])
        await db`delete from ${db(tbl)} where type_id=${tid} and seq=${o.seq}`;
      await db`delete from standard_milestone where type_id=${tid} and seq=${o.seq}`;
    }
    const [tt] = await db`update unit_type set version=version+1 where type_id=${tid} returning *`;
    for (const x of units) await recomputePlan(db, x);
    await staffNote(db, ENG, "{t} standard updated to version {n}.", { t: t.name, n: tt.version });
    await staffNote(db, SALES, "{t} standard updated: expected delivery is now {m} months after start.", { t: t.name, m: m.reduce((a, x) => a + Number(x), 0) });
    return { version: tt.version, delivery_months: m.reduce((a, x) => a + Number(x), 0) };
  }));
  app.post("/chief/standards", act([CHIEF], async (c, _u, db) => {
    const b = await body(c); if (!str(b.name) || !str(b.description) || !(Number(b.area_m2) > 0)) bad("Enter the name, description and area of the new standard.");
    const used = new Set((await db`select type_id from unit_type`).map((x: any) => x.type_id));
    const tid = [..."DEFGHIJKLMNOPQRSTUVWXYZ"].find(x => !used.has(x))!;
    await db`insert into unit_type (type_id, name, description, area_m2, version, specs) values (${tid}, ${str(b.name)}, ${str(b.description)}, ${Number(b.area_m2)}, 1, ${db.json([])})`;
    await db`insert into standard_milestone (type_id, seq, name, weight_pct, months) select ${tid}, seq, name, weight_pct, months from standard_milestone where type_id='A'`;
    await db`update standard_milestone set weight_pct = (array[5,10,20,10,10,10,10,15,5,5])[seq+1], months = (array[2,4,8,4,4,4,4,6,3,3])[seq+1] where type_id=${tid}`;
    await db`insert into check_item (type_id, seq, check_no, text) select ${tid}, seq, check_no, text from check_item where type_id='A'`;
    return { type_id: tid };
  }));
  app.post("/chief/projects/:p/blueprint", act([CHIEF], async (c, _u, db) => {
    const b = await body(c), p = await getOr404(db, db`select * from project where project_id=${c.req.param("p")}`, "Project");
    await getOr404(db, db`select 1 from unit_type where type_id=${str(b.type_id)}`, "Standard");
    const count = Number(b.count), first = Number(b.first_plot) || 1;
    if (!(count >= 1 && count <= 50) || !/^\d{4}-\d{2}-\d{2}$/.test(str(b.start))) bad("Enter 1–50 units and a start date.");
    const [eng] = (await db`select employee_no from staff where role_id='engineer' and project_id=${p.project_id} and active=true limit 1`).length
      ? await db`select employee_no from staff where role_id='engineer' and project_id=${p.project_id} and active=true limit 1`
      : await db`select employee_no from staff where role_id='engineer' and active=true limit 1`;
    const [br] = await db`select branch_id from project_branch where project_id=${p.project_id} limit 1`;
    const sm = await db`select seq from standard_milestone where type_id=${str(b.type_id)} order by seq`;
    let added = 0;
    for (let k = 0; k < count; k++) {
      const n = first + k, uid = `${p.project_id}-V${String(n).padStart(2, "0")}`;
      if ((await db`select 1 from unit where unit_id=${uid}`).length) continue;
      const [unit] = await db`insert into unit (unit_id, project_id, type_id, engineer_no, branch_id, plot_no, status, start_date, latitude, longitude, current_pct, slip_days, planned_pct)
        values (${uid}, ${p.project_id}, ${str(b.type_id)}, ${eng ? eng.employee_no : null}, ${br ? br.branch_id : null}, ${`V${String(n).padStart(2, "0")}`}, 'available', ${str(b.start)},
        ${Math.round(((p.latitude || 30.03) + (n % 3) * 0.00042 - Math.floor(n / 3) * 0.00038) * 1e5) / 1e5}, ${Math.round(((p.longitude || 31.2) + (n % 3) * 0.00051) * 1e5) / 1e5}, 0, 0, 0) returning *`;
      for (const m of sm) await db`insert into unit_milestone (unit_id, type_id, seq, status, pct_done) values (${uid}, ${str(b.type_id)}, ${m.seq}, 'todo', 0)`;
      await recomputePlan(db, unit); added++;
    }
    await db`insert into project_type (project_id, type_id) values (${p.project_id}, ${str(b.type_id)}) on conflict do nothing`;
    await staffNote(db, SALES, "{n} new units in {p} are available to sell.", { n: added, p: p.name });
    return { added };
  }));

  // ---------- Finance ----------
  app.post("/finance/installments/:id/received", act([FIN], async (c, u, db) => {
    const { i, con } = await loadInst(db, decodeURIComponent(c.req.param("id")));
    const [{ n }] = await db`select count(*)::int n from installment where receipt_no is not null`, rc = `GH-RC-${n + 5001}`;
    await db`update installment set status='paid', received_on=${today()}, receipt_no=${rc}, recorded_by=${u.id} where contract_no=${i.contract_no} and seq=${i.seq}`;
    await notify(db, con.owner_id, con.unit_id, "Payment received: installment {n} for unit {v}, {a}. Your receipt {r} is in Payments.", { n: i.seq, v: con.unit_id, a: Number(i.amount), r: rc });
    return { receipt: rc };
  }));
  app.post("/finance/installments/:id/not-covered", act([FIN], async (c, u, db) => {
    const { i, con } = await loadInst(db, decodeURIComponent(c.req.param("id")));
    await db`update installment set status='notcovered', recorded_by=${u.id} where contract_no=${i.contract_no} and seq=${i.seq}`;
    await notify(db, con.owner_id, con.unit_id, "Cheque {c} was not covered. Please arrange the payment; for any question, use Contact company.", { c: i.cheque_no || con.unit_id });
    return { status: "notcovered" };
  }));
  app.post("/finance/installments/:id/notice", act([FIN], async (c, _u, db) => {
    const { i, con } = await loadInst(db, decodeURIComponent(c.req.param("id"))), b = await body(c), co = await setting(db, "company", {});
    const base = { n: i.seq, v: con.unit_id, d: "@d:" + i.due_date, a: Number(i.amount) };
    const k = ({ remind: "Reminder: installment {n} for unit {v} is due on {d}. Amount: {a}.",
      bank: "Reminder: installment {n} for unit {v} is due on {d}. Amount: {a}. Transfer to {h}, {bk}, account {ac}, IBAN {ib}.",
      nc: "Payment for installment {n} of unit {v} was not covered. Please arrange the payment; for any question, use Contact company." } as any)[b.type || "remind"];
    if (!k) bad("Unknown notice type.");
    const p = b.type === "bank" ? { ...base, h: co.holder, bk: co.bank, ac: co.account, ib: co.iban } : b.type === "nc" ? { n: i.seq, v: con.unit_id } : base;
    const when = str(b.when) || "now";
    if (when === "now" || when <= today()) {
      await notify(db, con.owner_id, con.unit_id, k, p);
      await db`update installment set notices_sent=${db.json([...(i.notices_sent || []), "r"])} where contract_no=${i.contract_no} and seq=${i.seq}`;
      return { status: "sent" };
    }
    await putSetting(db, "scheduled", [...(await setting(db, "scheduled", [])), { to: con.owner_id, villa: con.unit_id, k, p, date: when, done: false }]);
    return { status: "scheduled" };
  }));
  app.post("/finance/cheques", act([FIN], async (c, u, db) => {
    const b = await body(c), [con] = await db`select * from contract where unit_id=${str(b.unit)}`;
    if (!con) bad("This unit has no contract yet.");
    const count = Number(b.count), amount = Number(b.amount);
    if (!(count >= 1 && count <= 60) || !(amount > 0) || !/^\d{4}-\d{2}-\d{2}$/.test(str(b.first_date))) bad("Enter the number of cheques, the amount and the first date.");
    const [p] = await db`select * from payment_plan where plan_id=${con.plan_id}`;
    const [{ have }] = await db`select count(*)::int have from installment where contract_no=${con.contract_no} and method='cheque'`;
    const left = Math.max(0, (p.max_installments || 0) - have);
    if (count > left) bad(`This plan allows up to ${p.max_installments} cheques. ${have} are recorded, so you can add up to ${left}.`);
    const [{ s }] = await db`select coalesce(max(seq),0)::int s from installment where contract_no=${con.contract_no}`;
    const num = Number(str(b.first_number).replace(/\D/g, "") || 0);
    for (let k = 0; k < count; k++)
      await db`insert into installment (contract_no, seq, due_date, amount, method, bank, cheque_no, status, recorded_by, notices_sent) values (${con.contract_no}, ${s + 1 + k}, ${addMonths(str(b.first_date), p.every_months * k)}, ${amount}, 'cheque', ${str(b.bank)}, ${String(num + k)}, 'due', ${u.id}, ${db.json([])})`;
    await notify(db, con.owner_id, con.unit_id, "{n} post-dated cheques were recorded for unit {v}.", { n: count, v: con.unit_id });
    await autoJobs(db, true);
    return { added: count };
  }));

  // ---------- Management ----------
  app.post("/mgmt/change-requests/:tid/decide", act([MGMT], async (c, u, db) => {
    const r = await loadRequest(db, decodeURIComponent(c.req.param("tid")), u), b = await body(c);
    const [cr] = await db`select * from change_request where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    if (!cr) bad("Change request not found.", 404); if (!["approved", "rejected"].includes(b.decision)) bad("Choose approve or reject.");
    const amt = b.decision === "approved" ? Math.max(0, Number(b.extra_cost) || 0) : null;
    const ans = b.decision === "approved" && (amt || 0) > 0 ? "pending" : "na";
    await db`update change_request set decision=${b.decision}, extra_cost=${amt}, note=${str(b.note)}, decided_on=${today()}, decided_by=${u.id}, owner_answer=${ans} where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    // Sales is the link between Kandil and the owner: Management's decision goes to Sales (internal note + notice);
    // Sales then sends it to the owner from the Customer inbox.
    const word = b.decision === "rejected" ? "rejected" : amt ? `approved with an extra cost of EGP ${amt.toLocaleString("en-US")}` : "approved at no extra cost";
    await addMessage(db, r, u.id, `Management ${word}.${str(b.note) ? " " + str(b.note) : ""} Please tell the owner.`, true, "sales");
    await staffNote(db, SALES, "Management {d} the change request on {v}: {t}. Tell the owner from the Customer inbox.", { d: b.decision, v: r.unit_id, t: cr.title });
    return { decision: b.decision, owner_answer: ans };
  }));
  app.post("/sales/change-requests/:tid/send-decision", act([SALES], async (c, u, db) => {
    const r = await loadRequest(db, decodeURIComponent(c.req.param("tid")), u), b = await body(c);
    const [cr] = await db`select * from change_request where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    if (!cr) bad("Change request not found.", 404);
    if (cr.decision === "pending") bad("Management has not decided this change request yet.");
    if (cr.sent_to_owner_on) bad("The decision was already sent to the owner.");
    const amt = cr.extra_cost === null ? 0 : Number(cr.extra_cost);
    let k: string, p: any;
    if (cr.decision === "rejected") { k = 'Your change request "{t}" was not approved. {r}'; p = { t: cr.title, r: cr.note || "" } }
    else if (amt) { k = 'Your change request "{t}" was approved. Extra cost: {a}. Please accept or decline it in Approvals.'; p = { t: cr.title, a: amt } }
    else { k = 'Your change request "{t}" was approved at no extra cost.'; p = { t: cr.title } }
    await db`update change_request set sent_to_owner_on=${today()} where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    await addMessage(db, r, u.id, str(b.text) || k.replace("{t}", cr.title).replace("{r}", cr.note || "").replace("{a}", "EGP " + amt.toLocaleString("en-US")));
    await db`update request set status='replied', first_reply_at=coalesce(first_reply_at, ${cairoNow()}) where owner_id=${r.owner_id} and opened_at=${r.opened_at}`;
    await notify(db, r.owner_id, r.unit_id, k, p);
    return { status: "sent to the owner" };
  }));
  app.post("/mgmt/projects", act([MGMT], async (c, u, db) => {
    const b = await body(c);
    if (!Array.isArray(b.types) || !b.types.length) bad("Choose at least one standard.");
    if (!str(b.name) || !str(b.city) || !/^\d{4}-\d{2}-\d{2}$/.test(str(b.start)) || !/^\d{4}-\d{2}-\d{2}$/.test(str(b.delivery))) bad("Enter the project name, city, start and delivery dates.");
    const letters = (str(b.name).replace(/[^A-Za-z]/g, "").slice(0, 2).toUpperCase()) || "PR";
    const [{ n }] = await db`select count(*)::int n from project`, [{ m }] = await db`select count(*)::int m from branch`;
    const pid = `${letters}${n + 1}`, bid = `B${m + 1}`;
    await db`insert into branch (branch_id, name, address, latitude, longitude) values (${bid}, ${str(b.branch_name)}, ${str(b.branch_address)}, ${Number(b.latitude) || 30.9}, ${Number(b.longitude) || 28.9})`;
    await db`insert into project (project_id, name, city, start_date, delivery_date, latitude, longitude, added_by) values (${pid}, ${str(b.name)}, ${str(b.city)}, ${str(b.start)}, ${str(b.delivery)}, ${Number(b.latitude) || 30.9}, ${Number(b.longitude) || 28.9}, ${u.id})`;
    await db`insert into project_branch (project_id, branch_id, since) values (${pid}, ${bid}, ${today()})`;
    for (const t of b.types) { await getOr404(db, db`select 1 from unit_type where type_id=${t}`, "Standard"); await db`insert into project_type (project_id, type_id) values (${pid}, ${t})` }
    await staffNote(db, SALES, "New project {p} added. Units will appear in Units once the blueprint is entered.", { p: str(b.name) });
    await staffNote(db, CHIEF, "Management added the project {p}. Enter its units in Project blueprints.", { p: str(b.name) });
    return { project_id: pid, branch_id: bid };
  }));
  app.post("/mgmt/staff/:e/approve", act([MGMT], async (c, _u, db) => {
    const role = str((await body(c)).role) || "engineer";
    const [s] = await db`update staff set role_id=${role}, active=true, requested_on=null, project_id=case when ${role}='engineer' and project_id is null then 'TG' else project_id end where employee_no=${c.req.param("e")} returning 1`;
    if (!s) bad("Staff request not found.", 404); return { status: "approved" };
  }));
  app.post("/mgmt/staff/:e/reject", act([MGMT], async (c, _u, db) => {
    const s = await getOr404(db, db`select * from staff where employee_no=${c.req.param("e")}`, "Staff request");
    if (s.active) bad("This employee already has access.");
    await db`delete from staff where employee_no=${s.employee_no}`; return { status: "rejected" };
  }));
  app.post("/mgmt/staff/:e/toggle", act([MGMT], async (c, u, db) => {
    if (c.req.param("e") === u.id) bad("You can't suspend your own access.");
    const [s] = await db`update staff set active = not active, requested_on = null where employee_no=${c.req.param("e")} returning active`;
    if (!s) bad("Employee not found.", 404); return { active: s.active };
  }));
}

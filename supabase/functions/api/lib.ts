// Shared helpers for the Glasshouse API (Supabase Edge Function). Mirrors backend/app (Python) rule for rule.
import postgres from "npm:postgres@3.4.5";
import bcrypt from "npm:bcryptjs@2.4.3";
import { SignJWT, jwtVerify } from "npm:jose@5.9.6";
import { HTTPException } from "npm:hono@4.6.14/http-exception";

const env = (k: string, d = "") => Deno.env.get(k) ?? d;
const DB_URL = env("GH_DB_URL") || env("SUPABASE_DB_URL");
const keep = (x: string) => x;
// dates and timestamps stay as text ("2026-12-16", "2026-12-16 09:00:00"), like the Python API returns them
export const sql = postgres(DB_URL, {
  max: 3, prepare: false, idle_timeout: 20, connect_timeout: 15,
  types: { date: { to: 1082, from: [1082], serialize: keep, parse: keep },
           ts: { to: 1114, from: [1114, 1184], serialize: keep, parse: (x: string) => x.slice(0, 19) },
           num: { to: 1700, from: [1700], serialize: (x: number) => String(x), parse: (x: string) => Number(x) } },
});
export type Tx = typeof sql;

export const SECRET = new TextEncoder().encode(env("JWT_SECRET", "dev-only-secret-change-me-in-production-0123456789"));
export const BUFFER = 14, CODE_DAYS = 30;
export const OPTS: [string, number][] = [["Work started on this milestone", 10], ["About a quarter done", 25], ["About half done", 50],
  ["About three quarters done", 75], ["Milestone complete, ready for the Chief Engineer", 100]];
export const OWNER = "owner", SALES = "sales", ENG = "engineer", CHIEF = "chief", FIN = "finance", MGMT = "mgmt";
export const STAFF = [SALES, ENG, CHIEF, FIN, MGMT];

export const bad = (msg: string, status: 400 | 401 | 403 | 404 = 400) => { throw new HTTPException(status, { message: msg }) };

// ---------- dates (Cairo) ----------
export function cairoNow(): string {  // "YYYY-MM-DD HH:MM:SS" in Cairo
  const p = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).formatToParts(new Date());
  const g = (t: string) => p.find(x => x.type === t)!.value;
  return `${g("year")}-${g("month")}-${g("day")} ${g("hour") === "24" ? "00" : g("hour")}:${g("minute")}:${g("second")}`;
}
export const today = () => cairoNow().slice(0, 10);
const toD = (s: string) => new Date(s.slice(0, 10) + "T00:00:00Z");
const fromD = (d: Date) => d.toISOString().slice(0, 10);
export const daysBetween = (a: string, b: string) => Math.round((toD(b).getTime() - toD(a).getTime()) / 86400000); // b - a
export const addDays = (s: string, n: number) => { const d = toD(s); d.setUTCDate(d.getUTCDate() + n); return fromD(d) };
export function addMonths(s: string, n: number) {  // same as dateutil.relativedelta(months=n): clamp to month end
  const d = toD(s), y = d.getUTCFullYear(), m = d.getUTCMonth() + n, day = d.getUTCDate();
  const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return fromD(new Date(Date.UTC(y, m, Math.min(day, last))));
}
export const isoT = (ts: string) => ts.replace(" ", "T");        // id form
export const fromT = (ts: string) => ts.replace("T", " ").slice(0, 19);

// ---------- secrets ----------
export const hash = (s: string) => bcrypt.hashSync(s, 10);
export const checkHash = (s: string, h?: string | null) => !!h && bcrypt.compareSync(s, h);
export const newCode = () => String(100000 + crypto.getRandomValues(new Uint32Array(1))[0] % 900000);
export async function sha256hex(data: Uint8Array | string) {
  const b = typeof data === "string" ? new TextEncoder().encode(data) : data;
  return [...new Uint8Array(await crypto.subtle.digest("SHA-256", b))].map(x => x.toString(16).padStart(2, "0")).join("");
}
export async function sign(payload: Record<string, unknown>, seconds: number) {
  return await new SignJWT(payload).setProtectedHeader({ alg: "HS256" }).setExpirationTime(Math.floor(Date.now() / 1000) + seconds).sign(SECRET);
}
export async function verify(tok: string) { return (await jwtVerify(tok, SECRET)).payload as Record<string, any> }

// ---------- who is calling ----------
export type User = { id: string; role: string; name: string };
export async function currentUser(auth: string | undefined, db: Tx = sql): Promise<User> {
  if (!auth || !auth.toLowerCase().startsWith("bearer ")) bad("Log in first: send the token from /auth/login as 'Bearer <token>'.", 401);
  let d: Record<string, any>;
  try { d = await verify(auth!.split(" ", 2)[1]) } catch { bad("Your session expired or the token is not valid. Please log in again.", 401) }
  if (d!.stage === "second-step") bad("Finish the second login step first (Face ID or the emailed code): see Auth → /auth/second-step.", 401);
  if (d!.role === OWNER) {
    const [o] = await db`select owner_id, name, active from owner where owner_id = ${d!.sub}`;
    if (!o || !o.active) bad("This owner account is not active.", 401);
    return { id: o.owner_id, role: OWNER, name: o.name };
  }
  const [s] = await db`select employee_no, name, role_id, active from staff where employee_no = ${d!.sub}`;
  if (!s || !s.active) bad("This employee account is not active.", 401);
  return { id: s.employee_no, role: s.role_id, name: s.name };
}
export function need(u: User, ...roles: string[]) { if (!roles.includes(u.role)) bad(`Only ${roles.join(", ")} can do this.`, 403) }

// ---------- notices, email ----------
export async function notify(db: Tx, owner: string, unit: string | null, k: string, p: Record<string, unknown> = {}, kind?: string) {
  let t = cairoNow(); const kd = (kind || k).slice(0, 30);
  for (let i = 0; i < 60; i++) {
    const [x] = await db`select 1 from notification where owner_id=${owner} and sent_at=${t} and kind=${kd}`;
    if (!x) break; t = fromT(new Date(new Date(isoT(t) + "Z").getTime() + 1000).toISOString());
  }
  await db`insert into notification (owner_id, sent_at, kind, unit_id, text, params, channels, read) values (${owner}, ${t}, ${kd}, ${unit}, ${k}, ${db.json(p as any)}, 'app', false)`;
}
export async function staffNote(db: Tx, to: string | null | undefined, k: string, p: Record<string, unknown> = {}) {
  if (to) await db`insert into staff_note ("to", text, params, sent_on) values (${to}, ${k}, ${db.json(p as any)}, ${today()})`;
}
export async function sendEmail(db: Tx, to: string | null, subject: string, html: string, secret?: string) {
  let status = !to || to.endsWith("@example.com") ? "skipped (example.com demo address)" : "sent";
  if (status === "sent") {
    const key = env("BREVO_API_KEY"), sender = env("BREVO_SENDER");
    if (!key || !sender) status = "not sent (email not configured)";
    else try {
      const r = await fetch("https://api.brevo.com/v3/smtp/email", { method: "POST", headers: { "api-key": key, "content-type": "application/json" },
        body: JSON.stringify({ sender: { name: "Glasshouse – Kandil Properties", email: sender }, to: [{ email: to }], subject, htmlContent: html }) });
      status = r.ok ? "sent" : `failed (${r.status})`;
    } catch (e) { status = `failed (${(e as Error).name})` }
  }
  const logged = secret ? html.replaceAll(secret, "••••" + secret.slice(-2)) : html;  // never store codes in clear
  await db`insert into outbox (channel, to_addr, subject, body, status, sent_at) values ('email', ${to}, ${subject}, ${logged}, ${status}, ${cairoNow()})`;
  return status;
}
export async function sendSms(db: Tx, to: string | null, text: string, secret?: string) {
  const t = secret ? text.replaceAll(secret, "••••" + secret.slice(-2)) : text;
  await db`insert into outbox (channel, to_addr, subject, body, status, sent_at) values ('sms', ${to}, null, ${t}, 'simulated (SMS costs money)', ${cairoNow()})`;
}
export async function accessCodeMessage(db: Tx, o: any, unitId: string | null, code: string, again = false) {
  const [c] = unitId ? await db`select contract_no from contract where unit_id=${unitId}` : [];
  const site = env("APP_LINK") || env("APP_URL");
  const html = `<p>Dear ${o.name},</p><p>${again ? "Here is your new access code" : "Welcome to Glasshouse, where you follow your home being built"} with Kandil Properties.</p>` +
    `<p>Owner ID: <b>${o.owner_id}</b><br>Access code: <b style='font-size:20px'>${code}</b>${unitId ? `<br>Unit: ${unitId}` : ""}${c ? `<br>Contract: ${c.contract_no}` : ""}</p>` +
    `<p>Open Glasshouse${site ? ` at <a href=${site}>${site}</a>` : ""}, press <b>Sign up</b> under the login, choose <b>New property owner</b> and enter your owner ID and this code. The code works once and expires in one month.</p><p>Kandil Properties</p>`;
  const st = await sendEmail(db, o.email, "Your Glasshouse access code" + (again ? " (new)" : ""), html, code);
  await sendSms(db, o.mobile, `Glasshouse: owner ID ${o.owner_id}, access code ${code}. Valid 1 month.`, code);
  return st;
}

// ---------- milestones ----------
export async function unitMs(db: Tx, unitId: string) { return await db`select * from unit_milestone where unit_id=${unitId} order by seq` }
export const curIndex = (ms: any[]) => { const i = ms.findIndex(m => m.status !== "done"); return i < 0 ? ms.length - 1 : i };
export async function msName(db: Tx, typeId: string, seq: number) {
  const [m] = await db`select name from standard_milestone where type_id=${typeId} and seq=${seq}`; return m ? m.name : `Milestone ${seq + 1}`;
}
export async function pctOf(db: Tx, unit: any) {
  const [r] = await db`select coalesce(sum(s.weight_pct),0)::int p from unit_milestone m join standard_milestone s on s.type_id=m.type_id and s.seq=m.seq where m.unit_id=${unit.unit_id} and m.status='done'`;
  return r.p as number;
}
export async function recomputePlan(db: Tx, unit: any) {
  const sm = await db`select seq, months from standard_milestone where type_id=${unit.type_id} order by seq`;
  let c = 0;
  for (const m of await unitMs(db, unit.unit_id)) {
    const months = (sm.find((s: any) => s.seq === m.seq) || { months: 1 }).months;
    const ps = addMonths(unit.start_date, c); c += months; const pe = addMonths(unit.start_date, c);
    await db`update unit_milestone set planned_start=${ps}, planned_date=${pe} where unit_id=${m.unit_id} and type_id=${m.type_id} and seq=${m.seq}`;
  }
  await db`update unit set delivery_date=${addMonths(unit.start_date, c)} where unit_id=${unit.unit_id}`;
}
export async function getOr404(db: Tx, q: Promise<any[]>, what: string) { const [x] = await q; if (!x) bad(`${what} not found.`, 404); return x }
export async function setting(db: Tx, key: string, dflt: any = null) { const [s] = await db`select value from setting where key=${key}`; return s ? s.value : dflt }
export async function putSetting(db: Tx, key: string, value: any) {
  await db`insert into setting (key, value) values (${key}, ${db.json(value)}) on conflict (key) do update set value = excluded.value`;
}

// ---- Automatic compliance check of a progress report against the Chief Engineer's standard ----
// Rules: (1) quality checks of the stage ticked by the engineer (all of them for "stage finished"),
// (2) sealed photos attached, (3) photos taken on the project site (GPS within 2 km), (4) made with the current
// version of the unit-type standard, (5) the previous milestone is confirmed. AI photo checking stays Phase 2.
export type CheckResult = { ok: boolean | null; k: string; p?: Record<string, unknown> };
export async function complianceCtx(db: Tx) {
  const checks = await db`select type_id, seq, check_no, text from check_item order by check_no`;
  const types = await db`select type_id, name, version from unit_type`;
  const ms = await db`select unit_id, seq, status from unit_milestone`;
  const units = await db`select u.unit_id, u.type_id, p.latitude, p.longitude from unit u join project p on p.project_id=u.project_id`;
  const photos = await db`select unit_id, seq, sent_at, latitude, longitude, sha256 from photo`;
  const names = await db`select type_id, seq, name from standard_milestone`;
  return { checks, types, ms, units, photos, names };
}
const km = (a: number, b: number, c: number, d: number) => {
  const R = 6371, r = Math.PI / 180, x = Math.sin((c - a) * r / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin((d - b) * r / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(x));
};
export function evaluateReport(r: any, ctx: Awaited<ReturnType<typeof complianceCtx>>) {
  const items: CheckResult[] = [];
  const u = ctx.units.find((x: any) => x.unit_id === r.unit_id), t = ctx.types.find((x: any) => x.type_id === r.type_id);
  const all = ctx.checks.filter((c: any) => c.type_id === r.type_id && c.seq === r.seq);
  const done: number[] = Array.isArray(r.checks_done) ? r.checks_done.map(Number) : [];
  if (r.option === "complete") {
    const miss = all.filter((c: any) => !done.includes(c.check_no));
    if (miss.length) miss.forEach((c: any) => items.push({ ok: false, k: "Not done: {c}", p: { c: c.text } }));
    else items.push({ ok: true, k: "All {n} quality checks of this stage are done.", p: { n: all.length } });
  } else items.push({ ok: true, k: "{d} of {n} quality checks of this stage done so far.", p: { d: all.filter((c: any) => done.includes(c.check_no)).length, n: all.length } });
  const ph = ctx.photos.filter((p: any) => p.unit_id === r.unit_id && p.seq === r.seq && p.sent_at === r.sent_at);
  if (ph.length) items.push({ ok: true, k: "{n} sealed photos (SHA-256).", p: { n: ph.length } });
  else items.push({ ok: false, k: "No site photos attached." });
  const geo = ph.filter((p: any) => p.latitude !== null && p.longitude !== null);
  if (ph.length && !geo.length) items.push({ ok: null, k: "Location not shared, so it could not be checked." });
  else if (geo.length && u) {
    const far = Math.max(...geo.map((p: any) => km(Number(p.latitude), Number(p.longitude), Number(u.latitude), Number(u.longitude))));
    if (far <= 2) items.push({ ok: true, k: "Photos taken on the project site ({m} m away).", p: { m: Math.round(far * 1000) } });
    else items.push({ ok: false, k: "Photos taken {d} km from the project site.", p: { d: Math.round(far * 10) / 10 } });
  }
  if (t) {
    if (r.std_version == null || Number(r.std_version) === Number(t.version)) items.push({ ok: true, k: "Made with the current {t} standard, version {n}.", p: { t: t.name, n: t.version } });
    else items.push({ ok: false, k: "Made with version {a} of the {t} standard; the current version is {b}.", p: { a: r.std_version, t: t.name, b: t.version } });
  }
  if (r.seq > 0) {
    const prev = ctx.ms.find((m: any) => m.unit_id === r.unit_id && m.seq === r.seq - 1);
    const nm = (ctx.names.find((n: any) => n.type_id === r.type_id && n.seq === r.seq - 1) || {}).name || "";
    if (prev && prev.status !== "done") items.push({ ok: false, k: "The previous milestone ({s}) is not confirmed yet.", p: { s: nm } });
    else items.push({ ok: true, k: "The previous milestone is confirmed." });
  }
  return { ok: !items.some(i => i.ok === false), items, version: t ? t.version : null, type: t ? t.name : null };
}

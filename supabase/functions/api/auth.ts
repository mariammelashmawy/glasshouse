// Login (one for all user types), owner sign-up with the access code, staff access requests, and the real second step:
// Face ID / fingerprint via passkeys (WebAuthn) or a one-time code sent by email.
import type { Hono } from "npm:hono@4.6.14";
import { generateAuthenticationOptions, generateRegistrationOptions, verifyAuthenticationResponse, verifyRegistrationResponse } from "npm:@simplewebauthn/server@11.0.0";
import { CODE_DAYS, Tx, bad, checkHash, daysBetween, hash, newCode, sendEmail, sha256hex, sign, sql, staffNote, today, verify } from "./lib.ts";

const DEMO = ["@example.com", "@kandil.com"];  // seeded demo accounts: codes are shown on screen instead of emailed
const body = async (c: any) => { try { return await c.req.json() } catch { return {} } };
const s = (x: unknown) => (x ?? "").toString().trim();
const pending = (sub: string, role: string) => sign({ sub, role, stage: "second-step" }, 600);
const full = (sub: string, role: string) => sign({ sub, role }, 12 * 3600);
const b64u = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64u = (x: string) => Uint8Array.from(atob(x.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((x.length + 3) % 4)), ch => ch.charCodeAt(0));

async function readPending(c: any) {
  const a = c.req.header("authorization") || "";
  let d: any; try { d = await verify(a.split(" ", 2)[1]) } catch { bad("Log in with your password first.", 401) }
  if (d.stage !== "second-step") bad("Log in with your password first.", 401);
  return d as { sub: string; role: string };
}
const userRow = async (db: Tx, sub: string, role: string) =>
  role === "owner" ? (await db`select owner_id id, name, email, face_enrolled, onboarding from owner where owner_id=${sub}`)[0]
                   : (await db`select employee_no id, name, email, face_enrolled from staff where employee_no=${sub}`)[0];
function rp(c: any) {
  const origin = c.req.header("origin") || Deno.env.get("APP_URL") || "http://localhost:8077";
  return { origin, id: new URL(origin).hostname };
}
async function finish(db: Tx, p: { sub: string; role: string }, method: string) {
  const u = await userRow(db, p.sub, p.role), face = u.face_enrolled || method === "passkey";
  if (p.role === "owner") await db`update owner set face_enrolled=${face}, onboarding=${db.json({ ...(u.onboarding || {}), face })} where owner_id=${p.sub}`;
  else await db`update staff set face_enrolled=${face} where employee_no=${p.sub}`;
  return { token: await full(p.sub, p.role), role: p.role, id: p.sub, name: u.name, method };
}
async function checkCode(db: Tx, ownerId: string, code: string) {
  const [o] = await db`select * from owner where owner_id=${s(ownerId).toUpperCase()}`;
  if (!o || o.active) bad("This owner ID has no waiting access code. If you already have an account, log in.");
  if (!o.code_sent_on || daysBetween(o.code_sent_on, today()) > CODE_DAYS) bad("This access code expired (codes last 1 month). Ask Sales to send you a new one.");
  if (!checkHash(s(code), o.access_code_hash)) bad("The access code is not correct.");
  return o;
}

export function registerAuth(app: Hono) {
  app.post("/auth/login", async c => {
    const b = await body(c), key = s(b.login);
    const [o] = await sql`select * from owner where owner_id=${key.toUpperCase()} or national_id=${key} or email=${key.toLowerCase()} limit 1`;
    if (o) {
      if (!o.active) bad("This account is not active yet. Press Sign up → New property owner and enter your access code.", 403);
      if (!checkHash(s(b.password), o.password_hash)) bad("The ID or password is not correct.", 401);
      await sql`update owner set last_login=${today()} where owner_id=${o.owner_id}`;
      return c.json({ token: await pending(o.owner_id, "owner"), role: "owner", id: o.owner_id, name: o.name, face_id_set_up: o.face_enrolled });
    }
    const [st] = await sql`select * from staff where employee_no=${key.toUpperCase()} or email=${key.toLowerCase()} limit 1`;
    if (st) {
      if (!st.active) bad("Your access request is waiting for approval by Management.", 403);
      if (!checkHash(s(b.password), st.password_hash)) bad("The ID or password is not correct.", 401);
      await sql`update staff set last_login=${today()} where employee_no=${st.employee_no}`;
      return c.json({ token: await pending(st.employee_no, st.role_id), role: st.role_id, id: st.employee_no, name: st.name, face_id_set_up: st.face_enrolled });
    }
    bad("The ID or password is not correct.", 401);
  });
  app.get("/auth/me", async c => {
    const { currentUser } = await import("./lib.ts");
    return c.json(await currentUser(c.req.header("authorization")));
  });
  app.post("/auth/signup/check-code", async c => {
    const b = await body(c), o = await checkCode(sql, b.owner_id, b.access_code);
    const units = await sql`select u.unit_id unit, u.project_id project, u.branch_id branch, c.contract_no contract from unit u left join contract c on c.unit_id=u.unit_id where u.owner_id=${o.owner_id}`;
    return c.json({ owner_id: o.owner_id, name: o.name, email: o.email, mobile: o.mobile, units });
  });
  app.post("/auth/signup/complete", async c => {
    const b = await body(c), o = await checkCode(sql, b.owner_id, b.access_code);
    if (s(b.national_id) !== o.national_id) bad("The national ID does not match the one Sales entered. Please check it or contact Sales.");
    if (s(b.password).length < 8) bad("password: use at least 8 characters.");
    await sql`update owner set password_hash=${hash(s(b.password))}, active=true, access_code_hash=null, last_login=${today()},
      onboarding=${sql.json({ ...(o.onboarding || {}), first: true })} where owner_id=${o.owner_id}`;
    return c.json({ token: await pending(o.owner_id, "owner"), role: "owner", id: o.owner_id, name: o.name, face_id_set_up: false });
  });
  app.post("/auth/staff-request", async c => {
    const b = await body(c), emp = s(b.employee_no).toUpperCase(), email = s(b.email).toLowerCase();
    if (!["sales", "engineer", "chief", "finance", "mgmt"].includes(b.role)) bad("Unknown role.");
    if (!emp || !s(b.name) || !email.includes("@") || s(b.password).length < 8) bad("Enter your employee ID, name, work email and a password of at least 8 characters.");
    if ((await sql`select 1 from staff where employee_no=${emp} or email=${email}`).length) bad("An account with this employee ID or email already exists.");
    await sql`insert into staff (employee_no, name, email, role_id, password_hash, active, requested_on, face_enrolled) values (${emp}, ${s(b.name)}, ${email}, ${b.role}, ${hash(s(b.password))}, false, ${today()}, false)`;
    await staffNote(sql, "mgmt", "New staff registration waiting for approval: {n}.", { n: s(b.name) });
    return c.json({ status: "waiting for Management approval" });
  });

  // ---- second step ----
  app.get("/auth/second-step/status", async c => {
    const p = await readPending(c);
    return c.json({ has_passkey: (await sql`select 1 from passkey where user_id=${p.sub}`).length > 0 });
  });
  app.post("/auth/second-step/passkey/options", async c => {
    // Passkeys belong to one device. The browser sends the passkey ids it created on THIS device (device_keys);
    // if one belongs to this account we ask for it (sign in), otherwise this device sets up its own (register).
    // Only the device's built-in Face ID / Touch ID / fingerprint / Windows Hello is used ("platform", transport "internal"),
    // so no QR code, security key or password-manager menu appears.
    const p = await readPending(c), r = rp(c);
    let b: any = {}; try { b = await c.req.json() } catch { /* no body */ }
    const mine: string[] = Array.isArray(b.device_keys) ? b.device_keys.filter((x: unknown) => typeof x === "string").slice(0, 20) : [];
    const keys = mine.length ? await sql`select credential_id from passkey where user_id=${p.sub} and credential_id = any(${sql.array(mine)})` : [];
    if (keys.length) {
      const o = await generateAuthenticationOptions({ rpID: r.id, userVerification: "required",
        allowCredentials: keys.map((k: any) => ({ id: k.credential_id, transports: ["internal"] as any })) });
      return c.json({ mode: "login", options: o, challenge_token: await sign({ k: "login", sub: p.sub, d: o.challenge }, 300) });
    }
    const u = await userRow(sql, p.sub, p.role);
    const o = await generateRegistrationOptions({ rpName: "Glasshouse – Kandil Properties", rpID: r.id, userID: new TextEncoder().encode(p.sub), userName: p.sub,
      userDisplayName: u.name, authenticatorSelection: { authenticatorAttachment: "platform", residentKey: "preferred", userVerification: "required" } });
    return c.json({ mode: "register", options: o, challenge_token: await sign({ k: "register", sub: p.sub, d: o.challenge }, 300) });
  });
  app.post("/auth/second-step/passkey/verify", async c => {
    const p = await readPending(c), r = rp(c), b = await body(c);
    let ch: any; try { ch = await verify(b.challenge_token) } catch { bad("This step expired. Please try again.") }
    if (ch.sub !== p.sub) bad("This step does not belong to your login.");
    try {
      if (ch.k === "register") {
        const v = await verifyRegistrationResponse({ response: b.credential, expectedChallenge: ch.d, expectedOrigin: r.origin, expectedRPID: r.id, requireUserVerification: true });
        if (!v.verified || !v.registrationInfo) bad("Face ID could not be checked. Try again or use a code instead.");
        const ci = v.registrationInfo!.credential;
        await sql`insert into passkey (credential_id, user_id, public_key, sign_count, created_on) values (${ci.id}, ${p.sub}, ${b64u(ci.publicKey)}, ${ci.counter}, ${today()})`;
      } else {
        const [k] = await sql`select * from passkey where credential_id=${b.credential?.id}`;
        if (!k || k.user_id !== p.sub) bad("This Face ID belongs to another account or device.");
        const v = await verifyAuthenticationResponse({ response: b.credential, expectedChallenge: ch.d, expectedOrigin: r.origin, expectedRPID: r.id, requireUserVerification: true,
          credential: { id: k.credential_id, publicKey: unb64u(k.public_key), counter: k.sign_count } });
        if (!v.verified) bad("Face ID could not be checked. Try again or use a code instead.");
        await sql`update passkey set sign_count=${v.authenticationInfo.newCounter} where credential_id=${k.credential_id}`;
      }
    } catch (e) { if ((e as any).status) throw e; bad(`Face ID could not be checked (${(e as Error).message}). Try again or use a code instead.`) }
    return c.json(await finish(sql, p, "passkey"));
  });
  app.post("/auth/second-step/code/send", async c => {
    const p = await readPending(c), u = await userRow(sql, p.sub, p.role), code = newCode();
    const demo = DEMO.some(d => (u.email || "").endsWith(d));
    if (!demo) await sendEmail(sql, u.email, "Your Glasshouse login code", `<p>Your Glasshouse login code is <b style='font-size:20px'>${code}</b>. It works for 5 minutes.</p>`, code);
    const email = u.email || "", at = email.indexOf("@");
    return c.json({ challenge_token: await sign({ k: "code", sub: p.sub, d: await sha256hex(code + Deno.env.get("JWT_SECRET")) }, 300),
      sent_to: email.slice(0, 2) + "•••" + (at >= 0 ? email.slice(at) : ""), demo_code: demo ? code : null });
  });
  app.post("/auth/second-step/code/verify", async c => {
    const p = await readPending(c), b = await body(c);
    let ch: any; try { ch = await verify(b.challenge_token) } catch { bad("This step expired. Please try again.") }
    if (ch.k !== "code" || ch.sub !== p.sub) bad("This step does not belong to your login.");
    if ((await sha256hex(s(b.code) + Deno.env.get("JWT_SECRET"))) !== ch.d) bad("The code is not correct.");
    return c.json(await finish(sql, p, "code"));
  });
}

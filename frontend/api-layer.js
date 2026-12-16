/* ===================================================================================================
   Glasshouse functional layer. The prototype's screens and drawing code above are unchanged.
   This layer (1) loads the data from the Glasshouse API instead of the browser, and (2) sends every
   action that changes data to the API, then reloads the data and redraws with the prototype's own render().
   =================================================================================================== */
const API = (window.GLASSHOUSE_API || "");  // set by the page: the Supabase Edge Function base URL
let TOKEN = null; try { TOKEN = sessionStorage.getItem("gh-token") } catch (e) {}
function setToken(t) { TOKEN = t; try { t ? sessionStorage.setItem("gh-token", t) : sessionStorage.removeItem("gh-token") } catch (e) {} }

async function api(method, path, body, isForm) {
  const h = {}; if (TOKEN) h.Authorization = "Bearer " + TOKEN; if (body && !isForm) h["Content-Type"] = "application/json";
  let r; try { r = await fetch(API + path, { method, headers: h, body: isForm ? body : (body ? JSON.stringify(body) : undefined) }) }
  catch (e) { throw new Error(T("No connection. Check your internet and try again.")) }
  let d = null; try { d = await r.json() } catch (e) {}
  if (r.status === 401 && TOKEN && path !== "/auth/login") { setToken(null); setSession(null); resetUi(); view = null; await loadState(); render(); throw new Error(T("Your session ended. Please log in again.")) }
  if (!r.ok) { const m = d && d.detail ? (typeof d.detail === "string" ? d.detail : d.detail.map(x => (x.loc ? x.loc.slice(-1)[0] + ": " : "") + x.msg).join(" · ")) : "Error " + r.status; const err = new Error(T(m)); err.status = r.status; throw err }
  return d;
}

/* demo accounts shown on the login screen (seeded test accounts only; real owners are never listed) */
const DEMO_OWNERS = [
  { id: "OWN-1047", name: "Omar Hassan", pw: "Omar#2026", active: true, units: ["KH-V07", "TG-V11"] },
  { id: "OWN-1063", name: "Rana Adel", pw: "Rana#2026", active: true, units: ["TG-V03"] },
  { id: "OWN-1052", name: "Nadine Farouk", pw: "Nadine#2026", active: true, units: ["KH-V08"] },
  { id: "OWN-1058", name: "Sherif Mostafa", pw: "Sherif#2026", active: true, units: ["KH-V15"] },
  { id: "OWN-1071", name: "Khaled Mahmoud", pw: null, active: false, code: "660431", nid: "28909090105678", phone: "01556677889", email: "khaled.m@example.com", units: ["TG-V09"] }];
const DEMO_STAFF_PW = "Glass#2026";

async function loadState() {
  const s = TOKEN ? await api("GET", "/state") : await api("GET", "/state/guest");
  if (!TOKEN && !(session && session.role === "guest")) {  // login screen: add the demo-account helper
    s.owners = DEMO_OWNERS.map(o => ({ id: o.id, name: o.name, pw: o.pw, active: o.active, code: o.code, codeSent: s.today, nid: o.nid, phone: o.phone, email: o.email, onb: {} }));
    s.staff = s.staff.map(x => ({ ...x, pw: DEMO_STAFF_PW, code: "000000" }));
    DEMO_OWNERS.forEach(o => o.units.forEach(u => { if (!s.villas.find(v => v.id === u)) s.villas.push({ id: u, owner: o.id, project: u.startsWith("KH") ? "KH" : "TG", branch: u.startsWith("KH") ? "NC" : "SZ", type: "A", contract: u === "TG-V09" ? "KP-2025-0533" : "", ms: MS.map(() => "todo"), status: "sold", demoOnly: true }) }));
  }
  S = s; S.seq = 1000; TODAY = s.today;
}

/* the prototype's local jobs are done by the server now */
autoNotices = function () {}; autoDelays = function () {}; autoCodes = function () {};
save = function () {};

let busy = false;
async function run(fn) {
  if (busy) return; busy = true; document.body.style.cursor = "progress";
  try { await fn() } catch (err) { ui.err = err.message; toast(err.message); render() }
  finally { busy = false; document.body.style.cursor = "" }
}
async function refresh(msg) { await loadState(); render(); if (msg) toast(msg) }

/* ---------- logging in ---------- */
signedIn = async function (role, id) {
  await loadState(); setSession({ role, id }); resetUi(); view = null; render(); window.scrollTo(0, 0);
};
async function doLogin(login, pw, onFail) {
  let d; try { d = await api("POST", "/auth/login", { login, password: pw }) } catch (e) { onFail(e.message); return }
  setToken(d.token);  // second-step token only: Face ID or the emailed code gives the full session
  startFace({ name: d.name, enrol: !d.face_id_set_up, codeLen: 6, codeVal: "", done: () => run(() => signedIn(d.role, d.id)) });
}

const A = {}, F = {};  // action and form overrides
document.addEventListener("click", e => {
  const t = e.target.closest("[data-a]"); if (!t) return; const h = A[t.dataset.a]; if (!h) return;
  e.stopImmediatePropagation(); if (t.type !== "checkbox") e.preventDefault();
  run(() => h(t, t.dataset.id, e));
}, true);
document.addEventListener("submit", e => {
  const f = e.target, h = F[f.dataset.f]; if (!h) return;
  e.preventDefault(); e.stopImmediatePropagation();
  const fd = new FormData(f), g = n => (fd.get(n) || "").toString().trim();
  run(() => h(f, g, fd, e));
}, true);
document.addEventListener("change", e => {
  if (e.target.dataset.a === "termsrc") { e.stopImmediatePropagation(); run(async () => { await api("PUT", "/sales/terms-source", { source: e.target.value === "erp" ? "erp" : "glasshouse" }); await refresh(e.target.value === "erp" ? T("Terms now come from the ERP finance module") : T("Terms are now entered in Glasshouse by Sales")) }) }
}, true);

/* ---------- second login step: real Face ID / fingerprint (passkeys), or an emailed code ---------- */
Object.assign(AR, { "This device has no Face ID or fingerprint set up. Use a code instead.": "هذا الجهاز لا يحتوي على بصمة وجه أو إصبع مفعّلة. استخدم رمزاً بدلاً من ذلك.", "Use Face ID": "استخدم بصمة الوجه", "Use your phone's Face ID or your laptop's fingerprint or Windows Hello. Next time, Glasshouse will recognise you.": "استخدم بصمة الوجه في هاتفك أو بصمة الإصبع أو Windows Hello في حاسوبك. في المرة القادمة سيتعرّف عليك Glasshouse.", "Use Face ID or your fingerprint to confirm it's you, {n}.": "استخدم بصمة الوجه أو بصمة الإصبع لتأكيد هويتك يا {n}.", "Demo code (test accounts only)": "رمز تجريبي (للحسابات التجريبية فقط)", "Code sent to {e}": "أُرسل الرمز إلى {e}",
  "This device can't use Face ID or a fingerprint here. Use a code instead.": "هذا الجهاز لا يدعم بصمة الوجه أو الإصبع هنا. استخدم رمزاً بدلاً منها.",
  "Press Fill in, then Continue. On the Face ID screen use Face ID or a fingerprint, or choose a code instead: test accounts see the code on screen.": "اضغط تعبئة ثم متابعة. في شاشة بصمة الوجه استخدم بصمة الوجه أو الإصبع، أو اختر رمزاً: الحسابات التجريبية ترى الرمز على الشاشة." });
const b64u = { enc: b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""),
  dec: s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), c => c.charCodeAt(0)).buffer };
const deviceKeys = { get: () => { try { return JSON.parse(localStorage.getItem("gh_passkeys") || "[]") } catch (e) { return [] } },
  add: id => { try { const k = deviceKeys.get().filter(x => x !== id); k.unshift(id); localStorage.setItem("gh_passkeys", JSON.stringify(k.slice(0, 20))) } catch (e) {} } };
async function passkeyStep() {
  // Face ID, Touch ID, a fingerprint or Windows Hello of THIS device only (no QR code / security key menus).
  let ok = !!window.PublicKeyCredential;
  try { ok = ok && await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable() } catch (e) { ok = false }
  if (!ok) { ui.face.state = "idle"; ui.err = T("This device has no Face ID or fingerprint set up. Use a code instead."); render(); return }
  ui.face.state = "scan"; ui.err = ""; render();
  try {
    const opts = () => api("POST", "/auth/second-step/passkey/options", { device_keys: deviceKeys.get() });
    let o; try { o = await opts() } catch (e) { if (!e.status || e.status < 500) throw e; await new Promise(r => setTimeout(r, 800)); o = await opts() }   // one retry on a momentary server error
    const op = o.options; let cred;
    op.hints = ["client-device"];
    if (o.mode === "register") {
      op.challenge = b64u.dec(op.challenge); op.user.id = b64u.dec(op.user.id); (op.excludeCredentials || []).forEach(c => c.id = b64u.dec(c.id));
      const c = await navigator.credentials.create({ publicKey: op });
      cred = { id: c.id, rawId: b64u.enc(c.rawId), type: c.type, response: { clientDataJSON: b64u.enc(c.response.clientDataJSON), attestationObject: b64u.enc(c.response.attestationObject), transports: c.response.getTransports ? c.response.getTransports() : [] } };
    } else {
      op.challenge = b64u.dec(op.challenge); (op.allowCredentials || []).forEach(c => c.id = b64u.dec(c.id));
      const c = await navigator.credentials.get({ publicKey: op });
      cred = { id: c.id, rawId: b64u.enc(c.rawId), type: c.type, response: { clientDataJSON: b64u.enc(c.response.clientDataJSON), authenticatorData: b64u.enc(c.response.authenticatorData), signature: b64u.enc(c.response.signature), userHandle: c.response.userHandle ? b64u.enc(c.response.userHandle) : null } };
    }
    const d = await api("POST", "/auth/second-step/passkey/verify", { credential: cred, challenge_token: o.challenge_token });
    deviceKeys.add(cred.id);
    setToken(d.token); ui.face.state = "ok"; render(); setTimeout(() => ui.face.done(), 600);
  } catch (e) {
    ui.face.state = "idle"; ui.err = e.name === "NotAllowedError" ? T("Face ID was cancelled. Try again or use a code instead.") : (e.message || String(e)); render();
  }
}
A.faceDemo = async () => passkeyStep();
runFace = function (img) { ui.face.img = img || null; run(passkeyStep) };
A.faceCode = async () => {
  const d = await api("POST", "/auth/second-step/code/send");
  Object.assign(ui.face, { code: true, codeLen: 6, chal: d.challenge_token, demo: !!d.demo_code, codeVal: d.demo_code || T("Code sent to {e}", { e: d.sent_to }) }); ui.err = ""; render();
};
A.fillCode = async () => { if (ui.face && ui.face.demo) fillOtp(ui.face.codeVal) };
F.faceCode = async () => {
  const d = await api("POST", "/auth/second-step/code/verify", { code: readOtp(), challenge_token: ui.face.chal });
  setToken(d.token); const done = ui.face.done; setTimeout(done, 0);  // after this action finishes
};

F.login = async (f, g) => { ui.v_lid = g("id"); await doLogin(g("id"), g("pw"), m => { ui.err = m; render() }) };
F.siOwner = async (f, g) => { ui.v_oid = g("oid"); await doLogin(g("oid"), g("pw"), m => { ui.err = m; render() }) };
F.siStaff = async (f, g) => { await doLogin(g("eid"), g("pw"), m => { ui.err = m; render() }) };
A.fillL = async (t, id) => { const o = DEMO_OWNERS.find(x => x.id === id); $("#lid").value = id; $("#lpw").value = o ? o.pw : DEMO_STAFF_PW };
A.logout = async () => { setToken(null); setSession(null); resetUi(); view = null; await loadState(); render(); window.scrollTo(0, 0) };
A.guest = async () => { setToken(null); setSession({ role: "guest", id: "guest" }); await loadState(); resetUi(); view = null; render(); window.scrollTo(0, 0) };
A.reset = async () => { await api("POST", "/admin/reset-demo"); await refresh(T("Demo data reset")) };

/* ---------- sign up (new property owner with the access code, or employee request) ---------- */
F.act1 = async (f, g) => {
  const R = ui.reg || (ui.reg = {}); R.oid = g("oid").toUpperCase().replace(/\s/g, ""); const code = readOtp();
  const d = await api("POST", "/auth/signup/check-code", { owner_id: R.oid, access_code: code });
  ui.regCode = code; ui.regInfo = d; ui.regId = d.owner_id; ui.step = 2; ui.err = ""; render();
};
F.act2 = async (f, g) => {
  const R = ui.reg; R.name = g("name"); R.nid = g("nid").replace(/\D/g, ""); R.phone = g("phone").replace(/\D/g, ""); R.email = g("email").toLowerCase(); R.lang = g("lang");
  if (R.name.split(" ").filter(Boolean).length < 2) { ui.err = T("Enter your full name, first and last name at least."); render(); return }
  if (R.nid.length !== 14) { ui.err = T("The national ID must be 14 digits."); render(); return }
  if (!/^01[0125]\d{8}$/.test(R.phone)) { ui.err = T("Enter an Egyptian mobile number: 11 digits starting with 010, 011, 012 or 015."); render(); return }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(R.email)) { ui.err = T("Enter a valid email address."); render(); return }
  ui.step = 3; ui.err = ""; render();
};
F.act3 = async (f, g) => {
  const R = ui.reg; R.project = g("project"); R.u = g("u").toUpperCase(); R.c = g("c").toUpperCase();
  if (!R.project) { ui.err = T("Choose the project you bought in."); render(); return }
  const ok = (ui.regInfo.units || []).find(x => x.unit === R.u && x.project === R.project && x.contract === R.c);
  if (!ok) { ui.err = T("We couldn't find this unit and contract under your account in that project. Check the unit number and contract number."); render(); return }
  R.branch = ok.branch; ui.step = 4; ui.err = ""; render();
};
F.act4 = async (f, g) => {
  const p1 = g("p1"), p2 = g("p2");
  if (p1.length < 8 || !/\d/.test(p1)) { ui.err = T("Use at least 8 characters, with a number."); render(); return }
  if (p1 !== p2) { ui.err = T("The two passwords don't match."); render(); return }
  const R = ui.reg;
  const d = await api("POST", "/auth/signup/complete", { owner_id: ui.regId, access_code: ui.regCode, national_id: R.nid, password: p1 });
  setToken(d.token);  // second-step token: set up Face ID now (or use a code), as in the prototype's step 4
  startFace({ enrol: true, name: R.name || ui.regInfo.name, codeLen: 6, codeVal: "", done: () => { setToken(null); ui.face = null; ui.flow = "done-owner"; ui.err = ""; render() } });
};
A.fillA1 = async (t, id) => { const o = DEMO_OWNERS.find(x => x.id === id); $("#aoid").value = id; fillOtp(o.code) };
A.fillA3 = async () => { const u = (ui.regInfo.units || [])[0]; if (!u) return; $("#rpj").value = u.project; $("#ru").value = u.unit; $("#rc").value = u.contract };
F.regStaff = async (f, g) => {
  await api("POST", "/auth/staff-request", { employee_no: g("e").toUpperCase(), name: g("n"), email: g("m").toLowerCase(), role: g("r"), password: g("p") });
  ui.flow = "done-staff"; render();
};

/* ---------- owner ---------- */
F.ticket = async (f, g) => {
  const d = await api("POST", "/owner/requests", { unit: g("v"), type: g("ty"), subject: g("s"), text: g("t") });
  ui.open = d.id; await refresh(T("Sent. Customer service will reply here."));
};
F.treply = async (f, g) => { if (!g("t")) return; await api("POST", `/requests/${encodeURIComponent(f.dataset.id)}/reply`, { text: g("t") }); ui.open = f.dataset.id; await refresh(T("Sent")) };
A.tclose = async (t, id) => { await api("POST", `/requests/${encodeURIComponent(id)}/close`); ui.open = null; await refresh(T("Thank you. The request is closed.")) };
A.xacc = A.xdec = async (t, id) => {
  const d = t.dataset.d; await api("POST", `/change-requests/${encodeURIComponent(id)}/owner-answer`, { answer: d });
  await refresh(d === "approved" ? T("Saved. Kandil Properties will add it to the site plan.") : T("Saved. The change will not be made."));
};
F.survey = async (f, g) => { await api("POST", "/owner/surveys", { unit: f.dataset.v, milestone: +f.dataset.ms, score: +g("r") || 5, comment: g("c") }); await refresh(T("Thank you. Your rating was sent.")) };
F.addunit = async (f, g) => {
  const u = g("u").toUpperCase(); await api("POST", "/owner/add-unit", { unit: u, contract: g("c").toUpperCase(), code: readOtp() });
  session.unit = u; setSession(session); ui.err = ""; await refresh(T("Unit {v} added to your account", { v: u }));
};
A.bell = async () => { ui.notes = !ui.notes; myNotes().forEach(n => n.read = true); render(); if (ui.notes) api("POST", "/notifications/read").catch(() => {}) };

/* ---------- sales ---------- */
A.create = A.create2 = async (t, id) => {
  const pl = ($("#pl" + id) || {}).value || null; const d = await api("POST", `/sales/crm/${encodeURIComponent(id)}/create-owner`, { plan: pl });
  await loadState();
  ui.modal = d.added_to_existing_account ? { kind: t.dataset.a === "create" ? "created" : "created2", add: true, name: d.owner_id && (owner(d.owner_id) || {}).name || "", villa: d.unit, plan: pl }
    : { kind: t.dataset.a === "create" ? "created" : "created2", name: d.name, email: d.email, oid: d.owner_id, villa: d.unit, contract: d.contract, phone: (owner(d.owner_id) || {}).phone, code: d.access_code, plan: pl };
  render();
};
async function sell(unitId, g) {
  const d = await api("POST", "/sales/sell", { unit: unitId, contract: g("c").toUpperCase(), plan: g("p"), price: +g("pr") || 0, owner: g("w") || "new",
    name: g("n"), national_id: g("nid"), mobile: g("ph"), email: g("em") });
  await loadState();
  ui.modal = d.added_to_existing_account ? { kind: "created2", add: true, name: d.name, villa: d.unit, plan: d.plan }
    : { kind: "created2", name: d.name, email: d.email, oid: d.owner_id, villa: d.unit, contract: d.contract, phone: g("ph"), code: d.access_code, plan: d.plan };
  ui.err = ""; render();
}
F.sellF = async (f, g) => sell(f.dataset.id, g);
F.addOwnerF = async (f, g) => { ui.errF = "ao"; if (!g("u")) { ui.err = T("Choose the unit that was sold."); render(); return } await sell(g("u"), g) };
A.resend = async (t, id) => {
  const d = await api("POST", `/sales/owners/${id}/resend-code`); await loadState();
  ui.modal = { kind: "created", name: d.name, villa: d.unit, contract: d.contract, nid: d.national_id, phone: d.mobile, code: d.access_code }; render();
};
A.resetpw = async (t, id) => { await api("POST", `/sales/owners/${id}/password-reset`); toast(T("Password reset link sent to the owner's email")) };
A.onb = async (t, id) => { await api("POST", `/sales/owners/${id}/onboarding`, { step: t.dataset.k, done: t.checked }); await loadState() };
F.tfwd = async (f, g) => { await api("POST", `/requests/${encodeURIComponent(f.dataset.id)}/internal-note`, { to: g("to"), text: g("t") }); ui.open = f.dataset.id; await refresh(T("Internal note sent. The owner does not see it.")) };
A.followed = async (t, id) => { await api("POST", `/sales/surveys/${encodeURIComponent(id)}/followed`, { done: t.checked }); await loadState() };
F.plan2 = async (f, g, fd) => { await api("PUT", `/sales/plans/${f.dataset.id}`, { down: +g("down"), years: +g("years"), every: +g("every"), grace: +g("grace"), types: fd.getAll("ty") }); await refresh(T("Terms saved")) };
F.newplan = async (f, g, fd) => { await api("POST", "/sales/plans", { name: g("n"), down: +g("down"), years: +g("years"), every: +g("every"), grace: +g("grace"), types: fd.getAll("ty") }); await refresh(T("Plan added")) };

/* ---------- engineer on site ---------- */
function dataUrlToBlob(u) { const [h, b] = u.split(","), m = (h.match(/:(.*?);/) || [])[1] || "image/jpeg", bin = atob(b), a = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i); return new Blob([a], { type: m }) }
function gps() { return new Promise(res => { if (!navigator.geolocation) return res(null); navigator.geolocation.getCurrentPosition(p => res(p.coords), () => res(null), { timeout: 4000, maximumAge: 60000 }) }) }
async function sendReport(unitId, option, also, checks) {
  const fd = new FormData(); fd.append("unit", unitId); fd.append("option", String(option)); (also || []).forEach(x => fd.append("also", x));
  if (checks && checks.length) fd.append("checks", checks.join(","));
  const c = await gps(); if (c) { fd.append("latitude", c.latitude); fd.append("longitude", c.longitude) }
  (pendingPhotos || []).forEach((p, k) => { if (typeof p === "string" && p.startsWith("data:")) fd.append("photos", dataUrlToBlob(p), `photo-${k + 1}.jpg`) });
  const d = await api("POST", "/engineer/reports", fd, true); pendingPhotos = []; return d;
}
F.report2 = async (f, g, fd) => {
  const ids = fd.getAll("also"), d = await sendReport(g("v") || ui.sel, +g("o"), ids, fd.getAll("chk")); await loadState();
  toast(d.reports > 1 ? T("{n} reports sent to the Chief Engineer", { n: num(d.reports) }) : T("Report sent to the Chief Engineer")); go("myreports");
};
F.report = async (f, g) => {
  const pct = +g("pct") || 0, opt = g("k") === "complete" ? 4 : pct >= 75 ? 3 : pct >= 50 ? 2 : pct >= 25 ? 1 : 0;
  await sendReport(g("v") || ui.sel, opt, []); await loadState(); toast(T("Report sent to the Chief Engineer")); go("myreports");
};
F.delayR = async (f, g) => {
  const v = villa(f.dataset.id); await api("POST", `/engineer/units/${f.dataset.id}/delay-reason`, { reason: g("r"), extra_days: +g("d") || 0 });
  ui.modal = null; await refresh(v && v.owner ? T("Reason sent. The owner and management were told.") : T("Reason sent to management."));
};
F.cmsg = async (f, g) => { if (!g("t")) return; await api("POST", `/chief-chat/${f.dataset.eng}`, { text: g("t") }); await refresh() };
A.endcall = async () => {
  const m = ui.modal || {}, s = Math.max(1, Math.round((Date.now() - (m.t0 || Date.now())) / 1000));
  if (m.eng) await api("POST", `/chief-chat/${m.eng}/call`, { seconds: s }); ui.modal = null; await refresh();
};

/* ---------- chief engineer ---------- */
A.confirm = async (t, id) => { const d = await api("POST", `/chief/reports/${encodeURIComponent(id)}/confirm`); const r = S.reports.find(y => y.id === id), v = r && villa(r.villa); await refresh(v && v.owner ? T("Confirmed. The owner can see it now.") : T("Confirmed.")) };
F.returnR = async (f, g) => { await api("POST", `/chief/reports/${encodeURIComponent(f.dataset.id)}/return`, { comment: g("c") }); ui.modal = null; await refresh(T("Returned to the engineer")) };
A.tick = async (t) => { await api("POST", `/chief/units/${t.dataset.v}/compliance`, { key: t.dataset.k, passed: t.checked }); await refresh() };
A.tickall = async (t) => { await api("POST", `/chief/units/${t.dataset.v}/compliance/${t.dataset.i}/all`); await refresh() };
const GH = { tick: (v, key, on) => run(async () => { await api("POST", `/chief/units/${v}/compliance`, { key, passed: on }); await refresh(on ? T("Check marked as passed") : T("Check unmarked")) }) };
F.spec = async (f, g) => { await api("POST", `/chief/standards/${ui.type || "A"}/specs`, { spec: g("s") }); await refresh() };
A.delspec = async (t) => { await api("DELETE", `/chief/standards/${ui.type || "A"}/specs/${t.dataset.k}`); await refresh() };
A.publish = async () => { const d = await api("POST", `/chief/standards/${ui.type || "A"}/publish`); await refresh(T("Version {n} published to all engineers", { n: num(d.version) })) };
F.weights = async (f, g) => {
  const tk = ui.type && S.types[ui.type] ? ui.type : "A"; msGrab(); const D = ui.msDraft;
  const names = D.names.map((x, i) => String(x || msName(i, tk)).trim()), w = names.map((_, i) => Math.max(0, +g("w" + i) || 0)), m = names.map((_, i) => Math.max(1, Math.round(+g("m" + i) || 1)));
  if (D.mode === "custom" && D.names.some(x => !String(x).trim())) { ui.err = T("Give every milestone a name."); render(); return }
  const sum = w.reduce((a, b) => a + b, 0); if (sum !== 100) { ui.err = T("The weights add up to {n}%. They must add up to 100%.", { n: num(sum) }); render(); return }
  await api("PUT", `/chief/standards/${tk}/milestones`, { names, weights: w, months: m });
  ui.msDraft = null; ui.err = ""; await refresh(T("Saved. Milestone dates and delivery dates of every {t} unit are updated.", { t: T(S.types[tk].name) }));
};
F.newtype = async (f, g) => { const d = await api("POST", "/chief/standards", { name: g("n"), description: g("d"), area_m2: parseInt(g("a"), 10) || 0 }); ui.type = d.type_id; await refresh(T("Standard added")) };
F.bpF = async (f, g) => {
  const d = await api("POST", `/chief/projects/${f.dataset.id}/blueprint`, { type_id: g("t"), count: Math.max(1, Math.min(50, +g("n") || 1)), first_plot: +g("f") || 1, start: g("s") });
  ui.err = ""; await refresh(T("{n} units added as Available", { n: num(d.added) }));
};

/* ---------- finance ---------- */
A.ipaid = async (t, id) => { await api("POST", `/finance/installments/${encodeURIComponent(id)}/received`); await refresh(T("Marked as received. Receipt sent to the owner.")) };
A.inc = async (t, id) => { await api("POST", `/finance/installments/${encodeURIComponent(id)}/not-covered`); await refresh(T("Saved. The owner has been told.")) };
F.sendnote = async (f, g) => {
  const when = g("w") === "date" && g("d") && g("d") > TODAY ? g("d") : "now";
  await api("POST", `/finance/installments/${encodeURIComponent(f.dataset.id)}/notice`, { type: g("t") || "remind", when });
  ui.modal = null; await refresh(when === "now" ? T("Notice sent to the owner") : T("Notice scheduled for {d}", { d: fmt(when) }));
};
F.cheque = async (f, g) => {
  const n = +g("q"); await api("POST", "/finance/cheques", { unit: g("v"), bank: g("b"), first_number: g("n"), amount: +g("a"), first_date: g("d"), count: n });
  ui.err = ""; await loadState(); toast(T("{n} cheques added. The owner has been told.", { n: num(n) })); go("register");
};

/* ---------- management ---------- */
A.mdec = async (t, id) => { const x = S.extras.find(y => y.id === id); await api("POST", `/mgmt/change-requests/${encodeURIComponent(id)}/decide`, { decision: t.dataset.d, extra_cost: (x && x.amount) || 0, note: "" }); await refresh(T("Decision saved")) };
F.newproj = async (f, g, fd) => {
  const tys = fd.getAll("ty"); if (!tys.length) { ui.err = T("Choose at least one standard."); render(); return }
  await api("POST", "/mgmt/projects", { name: g("n"), city: g("l"), branch_name: g("b"), branch_address: g("a"), start: g("s"), delivery: g("d"), latitude: +g("la") || 30.03, longitude: +g("ln") || 31.2, types: tys });
  ui.err = ""; await refresh(T("Project added"));
};
A.approveS = async (t, id) => { await api("POST", `/mgmt/staff/${id}/approve`, { role: ($("#ar" + id) || {}).value || "engineer" }); await refresh(T("Access approved")) };
A.rejectS = async (t, id) => { await api("POST", `/mgmt/staff/${id}/reject`); await refresh(T("Request rejected")) };
A.toggleS = async (t, id) => { await api("POST", `/mgmt/staff/${id}/toggle`); await refresh() };

/* ---------- start ---------- */
/* ---------- Automatic compliance check (team decision, 16 Dec) ----------
   The engineer ticks the stage's quality checks in the report. Glasshouse checks every report against the Chief
   Engineer's standard (checks, sealed photos, GPS on site, standard version, milestone order). The Chief Engineer only
   confirms a compliant report, or sends the comment Glasshouse wrote (and can edit it): a human stays accountable.
   The Compliance tab becomes a dashboard. */
const compT = it => T(it.k, Object.fromEntries(Object.entries(it.p || {}).map(([a, b]) => [a, typeof b === "string" ? T(b) : num(b)])));
const compIcon = ok => ok === true ? `<span style="color:var(--ok)" aria-hidden="true">✓</span>` : ok === false ? `<span style="color:var(--bad)" aria-hidden="true">✗</span>` : `<span style="color:var(--warn)" aria-hidden="true">•</span>`;
function compComment(c) {
  const bad = c.items.filter(i => i.ok === false);
  return [T("Not compliant with the {t} standard, version {n}:", { t: T(c.type || ""), n: num(c.version || 1) }), ...bad.map((i, k) => `${k + 1}. ${compT(i)}`), bad.length === 1 ? T("Please fix this and send the report again.") : T("Please fix these and send the report again.")].join("\n");
}
function compBox(c) {
  if (!c) return "";
  const n = c.items.filter(i => i.ok === false).length;
  return `<div class="glass padS stack" style="gap:6px;margin:10px 0;border-color:${c.ok ? "rgba(134,184,155,.45)" : "rgba(224,127,114,.5)"}">
    <div class="row between"><b style="font-weight:500">${T("Automatic compliance check")}</b>${c.ok ? `<span class="pill ok">${T("Compliant")}</span>` : `<span class="pill bad">${n === 1 ? T("Not compliant: 1 problem") : T("Not compliant: {n} problems", { n: num(n) })}</span>`}</div>
    ${c.items.map(i => `<div class="row" style="gap:8px;align-items:flex-start">${compIcon(i.ok)}<span>${esc(compT(i))}</span></div>`).join("")}
    <span class="hint">${T("Checked by Glasshouse against the {t} standard, version {n}.", { t: T(c.type || ""), n: num(c.version || 1) })}</span></div>`;
}
const _engReport = SCREENS.engineer.report;
SCREENS.engineer.report = () => {
  const r = _engReport(); const v = villa(ui.sel); if (!v) return r; const i = cur(v);
  const box = `<fieldset class="field" style="border:none;padding:0;margin:0"><legend class="hint" style="margin-bottom:6px">${T("Quality checks you did in this milestone (from the Chief Engineer's standard)")}</legend>${CHECKS[i].map((c, k) => `<label class="check"><input type="checkbox" name="chk" value="${k}"> ${T(c)}</label>`).join("")}<span class="hint">${T("For “Milestone complete”, every check must be done. Glasshouse checks the report against the standard before the Chief Engineer sees it.")}</span></fieldset>`;
  r[1] = T("Choose what was done, tick the quality checks you did and add photos. Time and GPS are added to the photos automatically. Glasshouse checks each report against the standard, then the Chief Engineer confirms it before the owner sees it.");
  r[2] = r[2].replace('<div class="field"><label for="rp">', box + '<div class="field"><label for="rp">');
  return r;
};
SCREENS.chief.review = () => {
  const rs = S.reports.filter(r => r.status === "review");
  return [T("Review reports"), T("Glasshouse checks every report against the unit-type standard. Confirm a compliant report, or send the comment Glasshouse wrote for a report that is not compliant. You can edit it first."), card(rs.map(r => {
    const v = villa(r.villa), t = S.types[v.type], c = r.comp;
    const ph = r.photos.length ? r.photos : [0, 1, 2].slice(0, Math.max(1, Math.min(3, r.count))).map(n => sitePhoto(v, r.ms, n + 3, fmt(r.date))).filter(Boolean);
    const actions = !c || c.ok
      ? `<div class="row"><button class="btn primary" data-a="confirm" data-id="${r.id}">${r.kind === "complete" ? T("Confirm stage") : T("Confirm update")}</button><button class="btn" data-a="return" data-id="${r.id}">${T("Return with comment")}</button><button class="btn ghost" data-a="inspect" data-id="${r.villa}">${ICON.cube} ${T("Inspect in 3D")}</button></div>`
      : `<form class="stack" data-f="autoReturn" data-id="${r.id}" style="gap:8px"><div class="field"><label for="ac-${esc(r.id)}">${T("Comment to the engineer, written by Glasshouse. You can edit it before sending.")}</label><textarea class="input" id="ac-${esc(r.id)}" name="c" rows="5" required>${esc(compComment(c))}</textarea></div>
         <div class="row"><button class="btn primary">${T("Send comment")}</button><button type="button" class="btn ghost" data-a="inspect" data-id="${r.villa}">${ICON.cube} ${T("Inspect in 3D")}</button></div></form>`;
    return `<div class="list-item"><div class="row between"><div><h3>${r.villa}: ${msName(r.ms, r)}</h3><p class="hint">${T("{t} standard, version {n}", { t: T(t.name), n: num(t.version) })}, ${esc(staff(r.by).name)}, ${fmt(r.date)}</p></div><span class="pill gold">${r.kind === "complete" ? T("Stage finished") : T("Progress update")}, ${num(r.pct)}%</span></div>
     <p>${esc(T(r.note))}</p><div class="thumbs">${ph.map(p => `<span style="position:relative;display:inline-block"><img src="${p}" alt="${T("Site photo")}" style="width:150px;height:112px">${sealBadge(regPh(p, r.villa, msName(r.ms, r), r.date))}</span>`).join("")}</div>
     ${compBox(c)}${actions}</div>`;
  }).join("") || `<p class="empty">${T("Nothing waiting for review.")}</p>`)];
};
F.autoReturn = async (f, g) => { await api("POST", `/chief/reports/${encodeURIComponent(f.dataset.id)}/return`, { comment: g("c") }); await refresh(T("Comment sent to the engineer")) };
SCREENS.chief.compliance = () => {
  const vs = S.villas; let passed = 0, total = 0;
  const rows = vs.map(v => {
    const comp = S.compliance[v.id] || {}, u = Math.min(cur(v), 9); let n = 0, t = 0;
    for (let i = 0; i <= u; i++) CHECKS[i].forEach((_, k) => { t++; if (comp[i + "." + k]) n++ });
    passed += n; total += t;
    const w = S.reports.find(r => r.villa === v.id && r.status === "review");
    return { v, n, t, w, p: pct(v), pl: plannedPct(v) };
  });
  const waiting = S.reports.filter(r => r.status === "review"), wOk = waiting.filter(r => r.comp && r.comp.ok).length, wBad = waiting.length - wOk;
  const avg = a => a.length ? Math.round(a.reduce((x, y) => x + y, 0) / a.length) : 0;
  const prog = avg(rows.map(x => x.p)), plan = avg(rows.map(x => x.pl)), pc = total ? Math.round(passed / total * 100) : 0;
  const problems = waiting.filter(r => r.comp && !r.comp.ok);
  const missed = {}; S.reports.filter(r => r.comp && r.status !== "confirmed").forEach(r => r.comp.items.filter(i => i.ok === false).forEach(i => { const k = compT(i); missed[k] = (missed[k] || 0) + 1 }));
  return [T("Compliance dashboard"), T("Glasshouse checks every report against the standards automatically. This page shows how the units stand: quality checks passed, what is not compliant and the overall progress."), `
  <div class="grid3">
   <div class="glass stat"><span class="l">${T("Quality checks passed")}</span><span class="v num">${num(passed)}/${num(total)}</span><div class="bar"><i style="width:${pc}%"></i></div><span class="hint">${T("{p}% of the checks due so far", { p: num(pc) })}</span></div>
   <button class="glass stat" data-a="nav" data-v="review" style="text-align:start;cursor:pointer"><span class="l">${T("Reports waiting for you")}</span><span class="v num">${num(waiting.length)}</span><span class="hint">${T("{a} compliant · {b} not compliant", { a: num(wOk), b: num(wBad) })}</span></button>
   <div class="glass stat"><span class="l">${T("Overall progress")}</span><span class="v num">${num(prog)}%</span><div class="bar"><i style="width:${prog}%"></i></div><span class="hint">${T("Planned by today: {p}%", { p: num(plan) })}</span></div></div>
  ${card(`<h3>${T("Not compliant now")}</h3>${problems.map(r => `<div class="list-item"><div class="row between"><b style="font-weight:500">${r.villa}: ${msName(r.ms, r)}</b><span class="pill bad">${T("Waiting for your comment")}</span></div>${r.comp.items.filter(i => i.ok === false).map(i => `<div class="row" style="gap:8px">${compIcon(false)}<span>${esc(compT(i))}</span></div>`).join("")}</div>`).join("") || `<p class="empty">${T("Every report waiting for you is compliant.")}</p>`}
    ${Object.keys(missed).length ? `<div class="hr" style="margin:12px 0"></div><h3>${T("Problems found in open reports")}</h3>${Object.entries(missed).sort((a, b) => b[1] - a[1]).map(([k, n]) => `<div class="row between"><span>${esc(k)}</span><span class="pill dim">${num(n)}</span></div>`).join("")}` : ""}`)}
  ${card(`<h3>${T("Unit by unit")}</h3><div class="tablewrap"><table><thead><tr><th>${T("Unit")}</th><th>${T("Milestone")}</th><th>${T("Progress")}</th><th>${T("Quality checks passed")}</th><th>${T("Report waiting")}</th></tr></thead><tbody>
    ${rows.map(x => `<tr><td>${x.v.id}</td><td>${num(Math.min(cur(x.v), 9) + 1)}. ${msName(Math.min(cur(x.v), 9), x.v)}</td><td>${num(x.p)}% <span class="hint">/ ${num(x.pl)}%</span></td><td>${num(x.n)}/${num(x.t)}</td><td>${x.w ? (x.w.comp && !x.w.comp.ok ? `<span class="pill bad">${T("Not compliant")}</span>` : `<span class="pill ok">${T("Compliant")}</span>`) : `<span class="hint">—</span>`}</td></tr>`).join("")}</tbody></table></div>`)}`];
};
NAV.chief = NAV.chief.map(([k, l]) => k === "compliance" ? [k, "Compliance dashboard"] : [k, l]);
Object.assign(AR, {
  "Cheque {c} was not covered. Please arrange the payment; for any question, use Contact company.": "لم يُصرف الشيك {c}. يرجى ترتيب الدفع؛ ولأي سؤال استخدم «التواصل مع الشركة».",
  "Payment for installment {n} of unit {v} was not covered. Please arrange the payment; for any question, use Contact company.": "لم يُغطَّ دفع القسط {n} للوحدة {v}. يرجى ترتيب الدفع؛ ولأي سؤال استخدم «التواصل مع الشركة».",
  "We will contact you today to arrange the payment.": "سنتواصل معك اليوم لترتيب الدفع.",
  "Automatic compliance check": "فحص المطابقة التلقائي", "Compliant": "مطابق", "Not compliant": "غير مطابق",
  "Not compliant: 1 problem": "غير مطابق: مشكلة واحدة", "Not compliant: {n} problems": "غير مطابق: {n} مشكلات",
  "Checked by Glasshouse against the {t} standard, version {n}.": "فحصه Glasshouse مقابل معيار {t}، الإصدار {n}.",
  "Not done: {c}": "لم يُنجز: {c}", "All {n} quality checks of this stage are done.": "تم إنجاز كل فحوص الجودة لهذه المرحلة ({n}).",
  "{d} of {n} quality checks of this stage done so far.": "تم إنجاز {d} من {n} من فحوص الجودة لهذه المرحلة حتى الآن.",
  "{n} sealed photos (SHA-256).": "{n} صور مختومة (SHA-256).", "No site photos attached.": "لا توجد صور من الموقع.",
  "Location not shared, so it could not be checked.": "لم تتم مشاركة الموقع، فلم يمكن فحصه.",
  "Photos taken on the project site ({m} m away).": "الصور مأخوذة في موقع المشروع (على بعد {m} م).",
  "Photos taken {d} km from the project site.": "الصور مأخوذة على بعد {d} كم من موقع المشروع.",
  "Made with the current {t} standard, version {n}.": "تم وفق معيار {t} الحالي، الإصدار {n}.",
  "Made with version {a} of the {t} standard; the current version is {b}.": "تم وفق الإصدار {a} من معيار {t}؛ الإصدار الحالي هو {b}.",
  "The previous milestone is confirmed.": "المرحلة السابقة مؤكدة.", "The previous milestone ({s}) is not confirmed yet.": "المرحلة السابقة ({s}) لم تُؤكد بعد.",
  "Not compliant with the {t} standard, version {n}:": "غير مطابق لمعيار {t}، الإصدار {n}:", "Please fix these and send the report again.": "يرجى إصلاح ذلك وإرسال التقرير مرة أخرى.", "Please fix this and send the report again.": "يرجى إصلاح ذلك وإرسال التقرير مرة أخرى.",
  "Comment to the engineer, written by Glasshouse. You can edit it before sending.": "تعليق للمهندس كتبه Glasshouse. يمكنك تعديله قبل الإرسال.",
  "Send comment": "أرسل التعليق", "Comment sent to the engineer": "أُرسل التعليق إلى المهندس",
  "Glasshouse checks every report against the unit-type standard. Confirm a compliant report, or send the comment Glasshouse wrote for a report that is not compliant. You can edit it first.": "يفحص Glasshouse كل تقرير مقابل معيار نوع الوحدة. أكّد التقرير المطابق، أو أرسل التعليق الذي كتبه Glasshouse للتقرير غير المطابق، ويمكنك تعديله أولاً.",
  "Quality checks you did in this milestone (from the Chief Engineer's standard)": "فحوص الجودة التي أنجزتها في هذه المرحلة (من معيار كبير المهندسين)",
  "For “Milestone complete”, every check must be done. Glasshouse checks the report against the standard before the Chief Engineer sees it.": "عند اختيار «المرحلة مكتملة» يجب إنجاز كل الفحوص. يفحص Glasshouse التقرير مقابل المعيار قبل أن يراه كبير المهندسين.",
  "Choose what was done, tick the quality checks you did and add photos. Time and GPS are added to the photos automatically. Glasshouse checks each report against the standard, then the Chief Engineer confirms it before the owner sees it.": "اختر ما تم إنجازه، وحدد فحوص الجودة التي أنجزتها، وأضف الصور. يُضاف الوقت والموقع إلى الصور تلقائياً. يفحص Glasshouse كل تقرير مقابل المعيار، ثم يؤكده كبير المهندسين قبل أن يراه المالك.",
  "Compliance dashboard": "لوحة المطابقة", "Glasshouse checks every report against the standards automatically. This page shows how the units stand: quality checks passed, what is not compliant and the overall progress.": "يفحص Glasshouse كل تقرير مقابل المعايير تلقائياً. تعرض هذه الصفحة وضع الوحدات: فحوص الجودة المجتازة، وما هو غير مطابق، والتقدم العام.",
  "Quality checks passed": "فحوص الجودة المجتازة", "{p}% of the checks due so far": "{p}% من الفحوص المستحقة حتى الآن", "Reports waiting for you": "تقارير بانتظارك",
  "{a} compliant · {b} not compliant": "{a} مطابق · {b} غير مطابق", "Overall progress": "التقدم العام", "Planned by today: {p}%": "المخطط حتى اليوم: {p}%",
  "Not compliant now": "غير المطابق الآن", "Waiting for your comment": "بانتظار تعليقك", "Every report waiting for you is compliant.": "كل التقارير التي بانتظارك مطابقة.",
  "Problems found in open reports": "المشكلات في التقارير المفتوحة", "Unit by unit": "وحدة وحدة", "Progress": "التقدم", "Report waiting": "تقرير بالانتظار"
});

/* ---------- Sales is the link to owners (team decision, 16 Dec) ----------
   Management's decision on a change request goes to Sales (internal note + notice), not to the owner.
   Sales sends it to the owner from the Customer inbox; only then does the owner see it in Approvals. */
function relayText(x) {
  if (x.mgmt === "rejected") return T("Your change request \"{t}\" was not approved. {r}", { t: x.title, r: x.note || "" }).trim();
  if (x.amount) return T("Your change request \"{t}\" was approved. Extra cost: {a}. Please accept or decline it in Approvals.", { t: x.title, a: egp(x.amount) });
  return T("Your change request \"{t}\" was approved at no extra cost.", { t: x.title });
}
const _ticketView = ticketView;
ticketView = function (t, side) {
  let h = _ticketView(t, side);
  if (side === "owner") return h;
  h = h.split(`${T("Internal note to {r}", { r: T(undefined) })}`).join(T("Management to Sales"));
  const x = t.x && S.extras.find(e => e.id === t.x);
  if (x && x.mgmt !== "pending" && !x.sent) h = h.replace(xWord(x), x.mgmt === "rejected" ? T("Not approved by Management. Not sent to the owner yet.") : x.amount ? T("Approved by Management with an extra cost of {a}. Not sent to the owner yet.", { a: egp(x.amount) }) : T("Approved by Management at no extra cost. Not sent to the owner yet."));
  if (side === "sales" && x && x.mgmt !== "pending" && !x.sent && t.status !== "closed") {
    const form = `<form class="glass padS stack" data-f="xrelay" data-id="${t.id}" style="gap:8px;margin-top:10px;border-color:rgba(205,176,122,.45)">
      <b style="font-weight:500">${T("Management decided. Send the decision to the owner")}</b>
      <label class="hint" for="xr-${esc(t.id)}">${T("Your reply to the owner, written by Glasshouse. You can edit it before sending.")}</label>
      <textarea class="input" id="xr-${esc(t.id)}" name="t" rows="3" required>${esc(relayText(x))}</textarea>
      <div class="row"><button class="btn primary sm">${T("Send to the owner")}</button></div></form>`;
    h = h.replace(/(<form class="row" data-f="treply")/, form + "$1");
  }
  return h;
};
F.xrelay = async (f, g) => { await api("POST", `/sales/change-requests/${encodeURIComponent(f.dataset.id)}/send-decision`, { text: g("t") }); ui.open = f.dataset.id; await refresh(T("Decision sent to the owner")) };
F.mdecF = async (f, g, fd, e) => {
  const d = (e.submitter && e.submitter.value) || "approved";
  await api("POST", `/mgmt/change-requests/${encodeURIComponent(f.dataset.id)}/decide`, { decision: d, extra_cost: Math.max(0, +g("a") || 0), note: g("n") });
  await refresh(T("Decision sent to Sales, who will tell the owner"));
};
SCREENS.mgmt.extraM = () => [T("Change requests"), T("Owner requests outside the unit-type standard, such as a different colour, closing the roof or adding a pool. You approve or reject each one and set any extra cost. Your decision goes to Sales, who tells the owner. Every decision is kept as a record."), card(S.extras.slice().sort((a, b) => (a.mgmt === "pending" ? 0 : 1) - (b.mgmt === "pending" ? 0 : 1) || b.date.localeCompare(a.date)).map(x => {
  const v = villa(x.villa), o = owner(x.owner || v.owner);
  return `<div class="list-item"><div class="row between"><div><h3>${x.villa}: ${esc(x.title)}</h3><span class="hint">${o ? esc(o.name) : ""}, ${fmt(x.date)} · ${T(S.types[v.type].name)}</span></div>${decPill(x.mgmt)}</div><p class="muted">${esc(x.reason)}</p>
   ${x.mgmt === "pending" ? `<form class="row" data-f="mdecF" data-id="${x.id}" style="align-items:flex-end"><div class="field"><label for="ma${x.id}">${T("Extra cost (EGP), 0 if none")}</label><input class="input num" id="ma${x.id}" name="a" type="number" min="0" step="500" value="0" style="width:160px"></div><div class="field" style="flex:1;min-width:200px"><label for="mn${x.id}">${T("Note for Sales (passed on to the owner)")}</label><input class="input" id="mn${x.id}" name="n"></div><button class="btn primary sm" name="d" value="approved">${T("Approve")}</button><button class="btn danger sm" name="d" value="rejected">${T("Reject")}</button></form>`
   : `<div class="kv"><div><span>${T("Decided")}</span>${fmt(x.decided)}, ${esc((staff(x.by) || {}).name || "")}</div><div><span>${T("Extra cost")}</span>${x.amount ? egp(x.amount) : T("None")}</div><div><span>${T("Owner told by Sales")}</span>${x.sent ? fmt(x.sent) : `<span class="pill warn" style="justify-self:start">${T("Waiting for Sales")}</span>`}</div><div><span>${T("Owner's answer")}</span>${x.cust === "na" ? "—" : decPill(x.cust)}</div></div>${x.note ? `<p class="gold">${esc(x.note)}</p>` : ""}`}</div>`;
}).join("") || `<p class="empty">${T("No requests.")}</p>`)];
Object.assign(AR, {
  "Management to Sales": "من الإدارة إلى المبيعات", "Management decided. Send the decision to the owner": "قررت الإدارة. أرسل القرار إلى المالك",
  "Your reply to the owner, written by Glasshouse. You can edit it before sending.": "ردك على المالك، كتبه Glasshouse. يمكنك تعديله قبل الإرسال.",
  "Send to the owner": "أرسل إلى المالك", "Decision sent to the owner": "أُرسل القرار إلى المالك",
  "Decision sent to Sales, who will tell the owner": "أُرسل القرار إلى المبيعات، وستُبلغ المالك",
  "Owner requests outside the unit-type standard, such as a different colour, closing the roof or adding a pool. You approve or reject each one and set any extra cost. Your decision goes to Sales, who tells the owner. Every decision is kept as a record.": "طلبات الملاك خارج معيار نوع الوحدة، مثل لون مختلف أو إغلاق السطح أو إضافة مسبح. توافق أو ترفض كل طلب وتحدد أي تكلفة إضافية. يذهب قرارك إلى المبيعات لتُبلغ المالك. يُحفظ كل قرار كسجل.",
  "Note for Sales (passed on to the owner)": "ملاحظة للمبيعات (تُبلغ للمالك)", "Not approved by Management. Not sent to the owner yet.": "لم توافق الإدارة. لم يُرسل إلى المالك بعد.", "Approved by Management with an extra cost of {a}. Not sent to the owner yet.": "وافقت الإدارة بتكلفة إضافية قدرها {a}. لم يُرسل إلى المالك بعد.", "Approved by Management at no extra cost. Not sent to the owner yet.": "وافقت الإدارة دون تكلفة إضافية. لم يُرسل إلى المالك بعد.", "Owner told by Sales": "أبلغت المبيعات المالك", "Waiting for Sales": "بانتظار المبيعات"
});

(async () => {
  try { await loadState() } catch (e) { toast(e.message) }
  if (session && session.role !== "guest" && !TOKEN) { setSession(null) }
  render();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();

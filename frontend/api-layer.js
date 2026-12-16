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
async function sendReport(unitId, option, also) {
  const fd = new FormData(); fd.append("unit", unitId); fd.append("option", String(option)); (also || []).forEach(x => fd.append("also", x));
  const c = await gps(); if (c) { fd.append("latitude", c.latitude); fd.append("longitude", c.longitude) }
  (pendingPhotos || []).forEach((p, k) => { if (typeof p === "string" && p.startsWith("data:")) fd.append("photos", dataUrlToBlob(p), `photo-${k + 1}.jpg`) });
  const d = await api("POST", "/engineer/reports", fd, true); pendingPhotos = []; return d;
}
F.report2 = async (f, g, fd) => {
  const ids = fd.getAll("also"), d = await sendReport(g("v") || ui.sel, +g("o"), ids); await loadState();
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
F.mdecF = async (f, g, fd, e) => {
  const d = (e.submitter && e.submitter.value) || "approved";
  await api("POST", `/mgmt/change-requests/${encodeURIComponent(f.dataset.id)}/decide`, { decision: d, extra_cost: Math.max(0, +g("a") || 0), note: g("n") });
  await refresh(T("Decision saved and the owner was told"));
};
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
(async () => {
  try { await loadState() } catch (e) { toast(e.message) }
  if (session && session.role !== "guest" && !TOKEN) { setSession(null) }
  render();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();

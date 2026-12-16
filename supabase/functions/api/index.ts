// Glasshouse API: one Supabase Edge Function. Same paths and bodies as the documented OpenAPI spec (Swagger page).
import { Hono } from "npm:hono@4.6.14";
import { cors } from "npm:hono@4.6.14/cors";
import { HTTPException } from "npm:hono@4.6.14/http-exception";
import postgres from "npm:postgres@3.4.5";
import { currentUser, need, sql, today } from "./lib.ts";
import { buildState } from "./state.ts";
import { autoJobs, registerActions } from "./actions.ts";
import { registerAuth } from "./auth.ts";

const app = new Hono().basePath("/api");
app.use("*", cors({ origin: (o) => o || "*", allowHeaders: ["authorization", "content-type", "x-viewer-password"], allowMethods: ["GET", "POST", "PUT", "DELETE", "OPTIONS"] }));
app.onError((err, c) => {
  if (err instanceof HTTPException) return c.json({ detail: err.message }, err.status);
  console.error(err);
  return c.json({ detail: "Something went wrong on the server. Please try again." }, 500);
});

app.get("/health", async c => {
  const [r] = await sql`select (select value from setting where key='seeded_on') seeded, version() v`;
  return c.json({ api: "up", database: "connected", engine: "postgresql", runs_on: "Supabase Edge Functions", demo_data_loaded_on: r.seeded, today: today() });
});
app.get("/state", async c => {
  const u = await currentUser(c.req.header("authorization"));
  await sql.begin((db: any) => autoJobs(db));
  return c.json(await buildState(sql, u.role, u.id));
});
app.get("/state/guest", async c => c.json(await buildState(sql, "guest", null)));
app.post("/admin/reset-demo", async c => {
  const u = await currentUser(c.req.header("authorization")); need(u, "mgmt");
  const [r] = await sql`select reset_demo() msg`;
  return c.json({ status: "demo data restored", today: today(), detail: r.msg });
});
app.get("/cron/daily", async c => {
  const want = Deno.env.get("CRON_SECRET");
  if (want && c.req.header("authorization") !== `Bearer ${want}`) return c.json({ detail: "Not allowed" }, 401);
  await sql.begin((db: any) => autoJobs(db, true));
  return c.json({ status: "ok" });
});

registerAuth(app);
registerActions(app);

// ---------- read-only database viewer (connects as the SELECT-only user glasshouse_viewer) ----------
const ERD = new Set(["branch", "project", "project_branch", "unit_type", "project_type", "standard_milestone", "check_item", "unit", "unit_milestone", "compliance",
  "progress_report", "photo", "site_capture", "delay", "survey", "owner", "payment_plan", "plan_type", "contract", "installment", "request", "message",
  "change_request", "notification", "staff", "role", "role_permission"]);
const AREAS: [string, string[]][] = [["Projects and branches", ["branch", "project", "project_branch"]],
  ["Engineering and progress", ["unit_type", "project_type", "standard_milestone", "check_item", "unit", "unit_milestone", "compliance", "progress_report", "photo", "site_capture", "delay", "survey"]],
  ["Owners, contracts and payment terms", ["owner", "payment_plan", "plan_type", "contract"]], ["Finance", ["installment"]],
  ["Owner contact and notifications", ["request", "message", "change_request", "notification"]], ["Staff and access", ["staff", "role", "role_permission"]],
  ["Supporting tables (not in the ERD)", ["crm_contract", "staff_note", "chief_chat", "passkey", "outbox", "setting"]]];
const TABLES = new Set(AREAS.flatMap(a => a[1]));
let viewerDb: any = null;
const vdb = () => viewerDb ||= (Deno.env.get("DB_VIEWER_URL") ? postgres(Deno.env.get("DB_VIEWER_URL")!, { max: 2, prepare: false, connection: { default_transaction_read_only: "on" } as any, types: { date: { to: 1082, from: [1082], serialize: (x: string) => x, parse: (x: string) => x }, ts: { to: 1114, from: [1114, 1184], serialize: (x: string) => x, parse: (x: string) => x.slice(0, 19) } } }) : sql);
function checkViewer(c: any) {
  const pw = c.req.header("x-viewer-password") || "", want = Deno.env.get("VIEWER_PASSWORD") || "review";
  if (pw.length !== want.length || !crypto.subtle || pw !== want) throw new HTTPException(401, { message: "Wrong reviewer password." });
}
async function columns(db: any) {
  const cols = await db`select c.table_name t, c.column_name n, c.data_type ty, c.ordinal_position o from information_schema.columns c where c.table_schema='public' order by c.table_name, c.ordinal_position`;
  const keys = await db`select tc.table_name t, kcu.column_name n, tc.constraint_type k, ccu.table_name rt, ccu.column_name rn
    from information_schema.table_constraints tc join information_schema.key_column_usage kcu on kcu.constraint_name=tc.constraint_name and kcu.table_schema=tc.table_schema
    left join information_schema.constraint_column_usage ccu on ccu.constraint_name=tc.constraint_name and tc.constraint_type='FOREIGN KEY'
    where tc.table_schema='public' and tc.constraint_type in ('PRIMARY KEY','FOREIGN KEY','UNIQUE')`;
  return { cols, keys };
}
app.get("/dbviewer/tables", async c => {
  checkViewer(c); const db = vdb(), { cols, keys } = await columns(db), out = [];
  for (const [area, names] of AREAS) for (const n of names) {
    const [{ rows }] = await db`select count(*)::int rows from ${db(n)}`;
    out.push({ name: n, area, erd: ERD.has(n), rows, columns: cols.filter((x: any) => x.t === n).map((x: any) => {
      const k = keys.filter((y: any) => y.t === n && y.n === x.n), fk = k.find((y: any) => y.k === "FOREIGN KEY");
      return { name: x.n, type: x.ty, pk: k.some((y: any) => y.k === "PRIMARY KEY"), fk: fk ? `${fk.rt}.${fk.rn}` : null, unique: k.some((y: any) => y.k === "UNIQUE") };
    }) });
  }
  const [w] = await db`select current_user u, current_setting('transaction_read_only') ro`;
  return c.json({ tables: out, connected_as: w.u, read_only: w.ro === "on" });
});
app.get("/dbviewer/tables/:name", async c => {
  checkViewer(c); const n = c.req.param("name"); if (!TABLES.has(n)) return c.json({ detail: "No such table." }, 404);
  const db = vdb(), off = Math.max(0, Number(c.req.query("offset")) || 0), lim = Math.min(200, Math.max(1, Number(c.req.query("limit")) || 50)), q = c.req.query("q") || "";
  const cols = (await db`select column_name n from information_schema.columns where table_schema='public' and table_name=${n} order by ordinal_position`).map((x: any) => x.n);
  const pk = (await db`select kcu.column_name n from information_schema.table_constraints tc join information_schema.key_column_usage kcu on kcu.constraint_name=tc.constraint_name
    where tc.table_schema='public' and tc.table_name=${n} and tc.constraint_type='PRIMARY KEY' order by kcu.ordinal_position`).map((x: any) => x.n);
  const where = q ? db`where ${db(n)}::text ilike ${"%" + q + "%"}` : db``;
  const [{ total }] = await db`select count(*)::int total from ${db(n)} ${where}`;
  const rows = await db`select * from ${db(n)} ${where} order by ${db.unsafe(pk.map((x: string) => `"${x}"`).join(",") || "1")} offset ${off} limit ${lim}`;
  const cell = (v: any) => v === null || v === undefined ? null : typeof v === "object" ? JSON.stringify(v) : typeof v === "string" && v.startsWith("data:") ? v.slice(0, 40) + "…" : v;
  return c.json({ columns: cols, rows: rows.map((r: any) => cols.map((k: string) => cell(r[k]))), total, offset: off });
});
app.get("/dbviewer/erd", async c => {
  checkViewer(c); const { cols, keys } = await columns(vdb()), lines = ["erDiagram"];
  for (const t of [...ERD].sort()) {
    lines.push(`  ${t.toUpperCase()} {`);
    for (const x of cols.filter((y: any) => y.t === t)) {
      const k = keys.filter((y: any) => y.t === t && y.n === x.n), tags = [k.some((y: any) => y.k === "PRIMARY KEY") && "PK", k.some((y: any) => y.k === "FOREIGN KEY") && "FK", k.some((y: any) => y.k === "UNIQUE") && "UK"].filter(Boolean).join(",");
      lines.push(`    ${String(x.ty).split(" ")[0].replace(/[^a-z]/gi, "_")} ${x.n}${tags ? " " + tags : ""}`);
    }
    lines.push("  }");
  }
  const seen = new Set<string>();
  for (const k of keys.filter((y: any) => y.k === "FOREIGN KEY" && ERD.has(y.t) && ERD.has(y.rt) && y.t !== y.rt)) {
    const key = `${k.rt}>${k.t}`; if (seen.has(key)) continue; seen.add(key); lines.push(`  ${k.rt.toUpperCase()} ||--o{ ${k.t.toUpperCase()} : has`);
  }
  return c.json({ mermaid: lines.join("\n") });
});

Deno.serve(app.fetch);

// O pacote que roda no iPhone (iosapp/StudioLibre/SaudeLocal.js, em contexto isolado e sem módulos, com o SQLite no lugar do D1)
// tem de dar o mesmo resultado dos módulos do Worker, na leitura e na coleta.
import fs from "node:fs";
import vm from "node:vm";
import zlib from "node:zlib";
import { DatabaseSync } from "node:sqlite";
import { responder } from "./continuity/saude_relatorios.js";
import { montarResumo, analisar, motivoAlerta, inicio } from "./continuity/saude_anomalias.js";
import { Leitor } from "./continuity/saude_relatorios.js";
import { ingerir as ingDiaria } from "./continuity/saude_diaria.js";
import { ingerir as ingHae } from "./continuity/saude_hae.js";

let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "\n" + d)); if (!ok) falhas++; };
const ler = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
const esquema = ler("../iosapp/StudioLibre/SaudeLocal.sql");
const novoBanco = () => { const b = new DatabaseSync(":memory:"); b.exec(esquema); return b; };
const d1 = (sqlite) => ({
  prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: sqlite.prepare(this.sql).all(...this.a) }; }, async run() { sqlite.prepare(this.sql).run(...this.a); return {}; } }; },
  async batch(cmds) { for (const c of cmds) sqlite.prepare(c.sql).run(...c.a); return []; },
});
const bind = (a) => a.map((v) => (v && typeof v === "object" && "b64" in v ? Buffer.from(v.b64, "base64") : v));
function aparelho(sqlite) {   // o mesmo contrato que o Swift expõe ao JavaScriptCore
  const ctx = vm.createContext({ __nativo: {
    consultar: (sql, p) => JSON.stringify(sqlite.prepare(sql).all(...bind(JSON.parse(p))).map((r) => Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v instanceof Uint8Array ? null : v])))),
    executar: (sql, p) => { sqlite.prepare(sql).run(...bind(JSON.parse(p))); },
    lote: (j) => { for (const [sql, p] of JSON.parse(j)) sqlite.prepare(sql).run(...bind(p)); },
    zlib: (b) => zlib.deflateSync(Buffer.from(b, "base64")).toString("base64"),
  } });
  vm.runInContext(ler("../iosapp/StudioLibre/SaudeLocal.js"), ctx);
  return (acao, ...args) => { ctx.__args = args; vm.runInContext(`studioRodar(${JSON.stringify(acao)}, ...__args)`, ctx); return new Promise((ok) => setImmediate(() => { const r = JSON.parse(ctx.__resultado); ok(r); })); };
}
const iguais = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const AGORA = new Date("2026-12-09T17:30:00Z");

// 1) leitura: banco de um relatório real
const fxR = JSON.parse(ler("./fixtures_saude_relatorios.json"));
function carregar(sqlite, banco) {
  const cols = (t) => sqlite.prepare(`PRAGMA table_info(${t})`).all().map((c) => c.name);
  for (const [t, linhas] of Object.entries(banco)) { const c0 = cols(t); for (const l of linhas) { const c = c0.filter((k) => k === "pessoa" || k in l); sqlite.prepare(`INSERT OR REPLACE INTO ${t} (${c.join(",")}) VALUES (${c.map(() => "?").join(",")})`).run(...c.map((k) => (k === "pessoa" ? "dono" : l[k]))); } }
}
const s1 = novoBanco(); carregar(s1, fxR.banco);
const rodar1 = aparelho(s1);
for (const chave of ["hoje", "agora", "tendencias", "sono", "atividade", "oxigenio", "recuperacao", "fc", "ecg", "treinos", "registro", "widget"]) {
  const esp = await responder(d1(s1), "dono", chave, 30, AGORA);
  const r = await rodar1("relatorio", "dono", chave, 30, AGORA.toISOString());
  confere(`leitura ${chave}: igual ao Worker`, !r.erro && iguais(r.ok, esp), JSON.stringify(r).slice(0, 400));
}
const resEsp = await montarResumo(new Leitor(d1(s1), "dono", AGORA));
const resGot = await rodar1("resumo", "dono", AGORA.toISOString());
confere("resumo do dia igual ao Worker", resGot.ok === resEsp, `${resGot.ok}\n---\n${resEsp}`);

const L0 = new Leitor(d1(s1), "dono", AGORA), m0 = motivoAlerta(await analisar(L0, L0.hoje));
const av = await rodar1("avisoDia", "dono", AGORA.toISOString());
confere("aviso do dia (resumo e alerta) igual ao Worker", av.ok && av.ok.resumo === inicio(await montarResumo(L0, L0.hoje)) && av.ok.alerta === (m0 ? inicio(m0) : null) && av.ok.hoje === L0.hoje, JSON.stringify(av));

// 2) coleta: o mesmo corpo do app, gravado no SQLite pelo pacote e pelo Worker, dá as mesmas linhas
const fxH = JSON.parse(ler("./fixtures_saude_hae.json")), fxD = JSON.parse(ler("./fixtures_saude_diaria.json"));
const cargas = [];
cargas.push(fxD.payload, fxD.payload2, fxH.dados);
confere("há cargas de coleta para comparar", cargas.length > 0);
const a = novoBanco(), b = novoBanco(), rodar2 = aparelho(b);
for (const p of cargas) { await ingDiaria(d1(a), "dono", p, AGORA); await ingHae(d1(a), "dono", p, AGORA); const r = await rodar2("ingerir", "dono", p, AGORA.toISOString()); if (r.erro) confere("coleta sem erro", false, r.erro); }
for (const t of ["saude_diaria", "saude_horas", "treinos", "ecg", "saude_eventos", "fc_hora", "ecg_ondas"]) {
  const q = (s) => s.prepare(`SELECT * FROM ${t} ORDER BY 1,2,3`).all().map((r) => JSON.stringify(r, (k, v) => (v instanceof Uint8Array ? Buffer.from(v).toString("base64") : v)));
  const x = q(a), y = q(b);
  confere(`coleta ${t}: ${x.length} linha(s) iguais às do Worker`, iguais(x, y), `${x.length} x ${y.length}`);
}
console.log(falhas ? `\n${falhas} falha(s).` : "\nTudo certo.");
process.exit(falhas ? 1 : 0);

// Os registros da pessoa (remédios, humor, sintomas, alimentação, ciclo, metas, lembretes, perfil) em JavaScript têm de dar as mesmas respostas do Python,
// tanto direto pelo módulo do Worker quanto pelo pacote que roda no aparelho (SaudeLocal.js). Fixture: scripts/gerar_fixtures_saude_registros.py.
import fs from "node:fs";
import vm from "node:vm";
import zlib from "node:zlib";
import { DatabaseSync } from "node:sqlite";
import { rotaApp, diasDaPosologia } from "./continuity/saude_registros.js";

let falhas = 0;
const confere = (n, ok, d = "") => { if (!ok) { falhas++; console.log("FALHA " + n + (d ? "\n" + d : "")); } return ok; };
const ler = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
const fx = JSON.parse(ler("./fixtures_saude_registros.json"));
const esquema = ler("../iosapp/StudioLibre/SaudeLocal.sql");
const AGORA = new Date("2026-12-09T17:30:00Z");
const canon = (v) => JSON.stringify(v, (k, x) => (x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.keys(x).sort().map((c) => [c, x[c]])) : x));

function banco() {
  const sqlite = new DatabaseSync(":memory:"); sqlite.exec(esquema);
  for (const [t, linhas] of Object.entries(fx.seed)) {
    const cols = sqlite.prepare(`PRAGMA table_info(${t})`).all().map((c) => c.name);
    for (const l of linhas) { const c = cols.filter((k) => k === "pessoa" || k in l); sqlite.prepare(`INSERT OR REPLACE INTO ${t} (${c.join(",")}) VALUES (${c.map(() => "?").join(",")})`).run(...c.map((k) => (k === "pessoa" ? "dono" : l[k]))); }
  }
  return sqlite;
}
const d1 = (sqlite) => ({ prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: sqlite.prepare(this.sql).all(...this.a) }; }, async run() { sqlite.prepare(this.sql).run(...this.a); return {}; } }; } });
const bind = (a) => a.map((v) => v);
function aparelho(sqlite) {   // o mesmo contrato que o Swift e o Kotlin expõem ao motor de JavaScript
  const ctx = vm.createContext({ __nativo: {
    consultar: (sql, p) => JSON.stringify(sqlite.prepare(sql).all(...bind(JSON.parse(p)))),
    executar: (sql, p) => { sqlite.prepare(sql).run(...bind(JSON.parse(p))); },
    lote: (j) => { for (const [sql, p] of JSON.parse(j)) sqlite.prepare(sql).run(...bind(p)); },
    zlib: (b) => zlib.deflateSync(Buffer.from(b, "base64")).toString("base64"),
  } });
  vm.runInContext(ler("../iosapp/StudioLibre/SaudeLocal.js"), ctx);
  return (acao, ...args) => { ctx.__args = args; vm.runInContext(`studioRodar(${JSON.stringify(acao)}, ...__args)`, ctx); return new Promise((ok) => setImmediate(() => ok(JSON.parse(ctx.__resultado)))); };
}

async function repetir(nome, chamar) {
  let n = 0;
  for (const [i, p] of fx.passos.entries()) {
    let got;
    try { got = { ok: await chamar(p.caminho, p.corpo) }; } catch (e) { got = { erro: String((e && e.message) || e) }; }
    const rot = `${nome} passo ${i} (${p.caminho} ${p.corpo ? JSON.stringify(p.corpo).slice(0, 90) : "leitura"})`;
    if (p.erro !== undefined) confere(rot + ": erro igual", got.erro === p.erro, `${got.erro}\n---\n${p.erro}`);
    else confere(rot + ": resposta igual", got.ok !== undefined && canon(got.ok) === canon(p.esperado), `${canon(got.ok).slice(0, 700)}\n---\n${canon(p.esperado).slice(0, 700)}`);
    n++;
  }
  console.log(`${nome}: ${n} passos conferidos`);
}

const s1 = banco();
await repetir("módulo do Worker", (c, corpo) => rotaApp(d1(s1), "dono", c, corpo, AGORA, -180));
const s2 = banco(), rodar = aparelho(s2);
await repetir("pacote do aparelho", async (c, corpo) => { const r = await rodar("rota", "dono", c, corpo ? JSON.stringify(corpo) : null, AGORA.toISOString(), -180); if (r.erro) throw new Error(r.erro); return r.ok; });
for (const [t, esp] of fx.posologias) confere(`posologia "${t}"`, diasDaPosologia(t) === esp, `${diasDaPosologia(t)} != ${esp}`);
console.log(falhas ? `\n${falhas} falha(s).` : "\nTudo certo.");
process.exit(falhas ? 1 : 0);

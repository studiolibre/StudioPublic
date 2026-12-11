// Hábitos, sugestões e agenda em JavaScript têm de dar as mesmas respostas do Python, direto pelo módulo do Worker e pelo pacote do aparelho (SaudeLocal.js).
// Fixture: scripts/gerar_fixtures_saude_documentos.py (relógio parado em 09/12/2026 e 24/12/2026, às 14h30 de Brasília).
import fs from "node:fs";
import vm from "node:vm";
import zlib from "node:zlib";
import { DatabaseSync } from "node:sqlite";
import { rotaDocumentos } from "./continuity/saude_documentos.js";

let falhas = 0;
const confere = (n, ok, d = "") => { if (!ok) { falhas++; console.log("FALHA " + n + (d ? "\n" + d : "")); } return ok; };
const ler = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
const fx = JSON.parse(ler("./fixtures_saude_documentos.json"));
const esquema = ler("../iosapp/StudioLibre/SaudeLocal.sql");
// A contagem de sugestões novas ao confirmar depende das regras clínicas (testadas em teste_saude_acompanhamento): aqui só vale o resto da resposta.
const semSug = (v) => (v && typeof v === "object" && "guardados" in v ? { ...v, sugestoes: 0 } : v);
const canon = (v) => JSON.stringify(v, (k, x) => (x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.keys(x).sort().map((c) => [c, x[c]])) : x));
const agoraDe = (dia) => new Date(`${dia}T17:30:00Z`);   // 14h30 em Brasília

function banco() {
  const sqlite = new DatabaseSync(":memory:"); sqlite.exec(esquema);
  for (const [t, linhas] of Object.entries(fx.seed)) {
    const cols = sqlite.prepare(`PRAGMA table_info(${t})`).all().map((c) => c.name);
    for (const l of linhas) { const c = cols.filter((k) => k === "pessoa" || k in l); sqlite.prepare(`INSERT OR REPLACE INTO ${t} (${c.join(",")}) VALUES (${c.map(() => "?").join(",")})`).run(...c.map((k) => (k === "pessoa" ? "dono" : l[k]))); }
  }
  return sqlite;
}
// Os dados dos dias seguintes (usados no passo de 24/12) entram como o Python os pôs: saude_diaria do intervalo.
const d1 = (sqlite) => ({ prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: sqlite.prepare(this.sql).all(...this.a) }; }, async run() { sqlite.prepare(this.sql).run(...this.a); return {}; } }; } });
function aparelho(sqlite) {
  const ctx = vm.createContext({ __nativo: {
    consultar: (sql, p) => JSON.stringify(sqlite.prepare(sql).all(...JSON.parse(p))),
    executar: (sql, p) => { sqlite.prepare(sql).run(...JSON.parse(p)); },
    lote: (j) => { for (const [sql, p] of JSON.parse(j)) sqlite.prepare(sql).run(...p); },
    zlib: (b) => zlib.deflateSync(Buffer.from(b, "base64")).toString("base64"),
  } });
  vm.runInContext(ler("../iosapp/StudioLibre/SaudeLocal.js"), ctx);
  return (acao, ...args) => { ctx.__args = args; vm.runInContext(`studioRodar(${JSON.stringify(acao)}, ...__args)`, ctx); return new Promise((ok) => setImmediate(() => ok(JSON.parse(ctx.__resultado)))); };
}
async function repetir(nome, sqlite, chamar) {
  let n = 0;
  for (const [i, p] of fx.passos.entries()) {
    let corpo = p.corpo;
    let got;
    try { got = { ok: await chamar(p.caminho, corpo) }; } catch (e) { got = { erro: String((e && e.message) || e) }; }
    const rot = `${nome} passo ${i} (${p.caminho} ${p.corpo ? JSON.stringify(p.corpo).slice(0, 80) : "leitura"})`;
    if (p.erro !== undefined) confere(rot + ": erro igual", got.erro === p.erro, `${got.erro}\n---\n${p.erro}`);
    else confere(rot + ": resposta igual", got.ok !== undefined && canon(semSug(got.ok)) === canon(semSug(p.esperado)), `${canon(got.ok === undefined ? got.erro : got.ok).slice(0, 1500)}\n---\n${canon(p.esperado).slice(0, 1500)}`);
    n++;
  }
  console.log(`${nome}: ${n} passos conferidos`);
}

const s1 = banco();
await repetir("módulo do Worker", s1, (c, corpo, dia) => rotaDocumentos(d1(s1), "dono", c, corpo, agoraDe("2026-12-09"), -180));
const s2 = banco(), rodar = aparelho(s2);
await repetir("pacote do aparelho", s2, async (c, corpo, dia) => { const r = await rodar("rota", "dono", c, corpo ? JSON.stringify(corpo) : null, agoraDe("2026-12-09").toISOString(), -180); if (r.erro) throw new Error(r.erro); return r.ok; });
console.log(falhas ? `\n${falhas} falha(s).` : "\nTudo certo.");
process.exit(falhas ? 1 : 0);

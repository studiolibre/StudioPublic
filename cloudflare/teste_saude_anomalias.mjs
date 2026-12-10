// Compara as anomalias em JS (saude_anomalias.js, sobre um D1 simulado com node:sqlite) com o Python
// (cloudflare/fixtures_saude_anomalias.json, gerado por scripts/gerar_fixtures_saude_anomalias.py).
import fs from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { Leitor } from "./continuity/saude_relatorios.js";
import { analisar, relatorioAnomalias, montarResumo } from "./continuity/saude_anomalias.js";
const fx = JSON.parse(fs.readFileSync(new URL("./fixtures_saude_anomalias.json", import.meta.url), "utf8"));
let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "\n" + d)); if (!ok) falhas++; };
const sqlite = new DatabaseSync(":memory:");
for (const m of ["0001_saude.sql", "0002_saude_hae.sql"]) sqlite.exec(fs.readFileSync(new URL(`./continuity/migrations/${m}`, import.meta.url), "utf8"));
const colunas = (t) => sqlite.prepare(`PRAGMA table_info(${t})`).all().map((c) => c.name);
for (const [tabela, linhas] of Object.entries(fx.banco)) {
  const cols = colunas(tabela);
  for (const l of linhas) { const c = cols.filter((k) => k === "pessoa" || k in l); sqlite.prepare(`INSERT OR REPLACE INTO ${tabela} (${c.join(",")}) VALUES (${c.map(() => "?").join(",")})`).run(...c.map((k) => (k === "pessoa" ? "dono" : l[k]))); }
}
const db = { prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: sqlite.prepare(this.sql).all(...this.a) }; } }; } };
const AGORA = new Date("2026-12-09T17:30:00Z");
for (const dia of fx.dias) {
  const esp = fx.esperado[dia], L = () => new Leitor(db, "dono", AGORA);
  const r = await analisar(L(), dia);
  const got = r.achados.map((a) => [a.chave, a.nivel, a.tipo ?? null, Math.round(a.z * 1e4) / 1e4]);
  const want = esp.achados.map((a) => [a[0], a[1], a[2], Math.round(a[3] * 1e4) / 1e4]);
  confere(`${dia}: achados`, JSON.stringify(got) === JSON.stringify(want), JSON.stringify(got) + "\n" + JSON.stringify(want));
  confere(`${dia}: combos e medidas analisadas`, JSON.stringify(r.combos.map((c) => c.chave)) === JSON.stringify(esp.combos) && r.analisadas === esp.analisadas, `${r.analisadas} x ${esp.analisadas}`);
  const t = await relatorioAnomalias(L(), dia);
  confere(`${dia}: relatório igual ao do Python`, t === esp.relatorio, `--- JS\n${t}\n--- Python\n${esp.relatorio}`);
  const rs = await montarResumo(L(), dia);
  confere(`${dia}: resumo do dia igual ao do Python`, rs === esp.resumo, `--- JS\n${rs}\n--- Python\n${esp.resumo}`);
}
const outra = await analisar(new Leitor(db, "ninguem", AGORA), "2026-12-09");
confere("a pessoa certa: sem dados de outra pessoa", outra.analisadas === 0 && outra.achados.length === 0);
console.log(falhas ? `\n${falhas} falha(s).` : "\nTudo certo.");
process.exit(falhas ? 1 : 0);

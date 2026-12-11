// O leitor de documentos por regras em JavaScript tem de dar o mesmo que o do Python (fixture: scripts/gerar_fixtures_saude_leitor.py, sem modelo, data parada em 09/12/2026).
import fs from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { extrair, fixarHoje, registrarTexto } from "./continuity/saude_leitor.js";

const fx = JSON.parse(fs.readFileSync(new URL("./fixtures_saude_leitor.json", import.meta.url), "utf8"));
fixarHoje(fx.hoje);
const canon = (v) => JSON.stringify(v, (k, x) => (x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.keys(x).sort().map((c) => [c, x[c]])) : x));
let falhas = 0, i = 0;
const confere = (n, ok, d = "") => { if (!ok) console.log("FALHA " + n + (d ? "\n" + d : "")); return ok; };
const mostrar = process.argv.includes("-v");
for (const c of fx.casos) {
  i++;
  let got;
  try { got = extrair(c.texto, c.ocr); } catch (e) { got = { erro: String(e.stack || e) }; }
  const a = canon(got), b = canon(c.esperado);
  if (a !== b) {
    falhas++;
    if (falhas <= 6) {
      const ka = Object.keys(c.esperado).filter((k) => canon(got[k]) !== canon(c.esperado[k]));
      console.log(`FALHA caso ${i} (ocr=${c.ocr}) campos: ${ka.join(",") || "?"}${got.erro ? "\n" + got.erro : ""}`);
      for (const k of ka.slice(0, 2)) console.log(`  ${k}\n   js: ${canon(got[k]).slice(0, 500)}\n   py: ${canon(c.esperado[k]).slice(0, 500)}`);
      if (mostrar) console.log(c.texto.slice(0, 600));
    }
  }
}
// Entrada: o documento vira pendente, a conferência o mostra e o mesmo arquivo não entra duas vezes.
{
  const sq = new DatabaseSync(":memory:"); sq.exec(fs.readFileSync(new URL("../iosapp/StudioLibre/SaudeLocal.sql", import.meta.url), "utf8"));
  const db = { prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: sq.prepare(this.sql).all(...this.a) }; }, async run() { sq.prepare(this.sql).run(...this.a); return {}; } }; } };
  const c = fx.casos.find((x) => x.esperado.tipo === "exame" && x.esperado.resultados.length && !x.ocr);
  const r1 = await registrarTexto(db, "local", { hash: "abc", nome: "pasta/exame.pdf", texto: c.texto, agora: new Date("2026-12-09T17:30:00Z") });
  const r2 = await registrarTexto(db, "local", { hash: "abc", nome: "exame.pdf", texto: c.texto });
  const l = sq.prepare("SELECT estado, tipo, arquivo, extraido FROM documentos_saude").all();
  const ok = !r1.duplicado && r2.duplicado && r2.id === r1.id && l.length === 1 && l[0].estado === "pendente" && l[0].arquivo === "exame.pdf" && canon(JSON.parse(l[0].extraido)) === canon(c.esperado);
  if (!confere("registrarTexto", ok, JSON.stringify([r1, r2, l.length]))) falhas++;
}
console.log(falhas ? `${falhas} de ${fx.casos.length} casos divergem.` : `Tudo certo (${fx.casos.length} casos).`);
process.exit(falhas ? 1 : 0);

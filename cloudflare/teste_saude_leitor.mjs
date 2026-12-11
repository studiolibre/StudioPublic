// O leitor de documentos por regras em JavaScript tem de dar o mesmo que o do Python (fixture: scripts/gerar_fixtures_saude_leitor.py, sem modelo, data parada em 09/12/2026).
import fs from "node:fs";
import { extrair, fixarHoje } from "./continuity/saude_leitor.js";

const fx = JSON.parse(fs.readFileSync(new URL("./fixtures_saude_leitor.json", import.meta.url), "utf8"));
fixarHoje(fx.hoje);
const canon = (v) => JSON.stringify(v, (k, x) => (x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.keys(x).sort().map((c) => [c, x[c]])) : x));
let falhas = 0, i = 0;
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
console.log(falhas ? `${falhas} de ${fx.casos.length} casos divergem.` : `Tudo certo (${fx.casos.length} casos).`);
process.exit(falhas ? 1 : 0);

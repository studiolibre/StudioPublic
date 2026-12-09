// Compara a porta em JS com o resultado do Python (cloudflare/fixtures_saude_diaria.json, gerado por studio_saude_diaria.registros).  node cloudflare/teste_saude_diaria.mjs
import fs from "node:fs";
import { registros, ingerir, arredondar } from "./continuity/saude_diaria.js";
const fx = JSON.parse(fs.readFileSync(new URL("./fixtures_saude_diaria.json", import.meta.url), "utf8"));
let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "  -> " + d)); if (!ok) falhas++; };
const mem = {};
const r1 = registros(fx.payload, mem);
confere("primeiro envio: mesmos registros do Python", JSON.stringify(r1) === JSON.stringify(fx.esperado), JSON.stringify(r1.filter((x, i) => JSON.stringify(x) !== JSON.stringify(fx.esperado[i]))).slice(0, 400));
const r2 = registros(fx.payload2, mem);
confere("segundo envio parcial: soma das horas, nunca diminui (como no Python)", JSON.stringify(r2) === JSON.stringify(fx.esperado2), JSON.stringify(r2));
confere("memória das horas igual à do Python", JSON.stringify(mem) === JSON.stringify(fx.memoria_final), JSON.stringify(mem));
confere("round do Python: metade vai para o par", arredondar(0.25, 1) === 0.2 && arredondar(0.35, 1) === 0.3 && arredondar(2.5, 0) === 2 && arredondar(3.5, 0) === 4);
confere("corpo vazio ou inválido não quebra", registros({}, {}).length === 0 && registros(null, {}).length === 0 && registros({ data: { metrics: "x" } }, {}).length === 0);

// D1 de mentira (SQLite em memória não está disponível aqui: guarda as chamadas)
const linhas = new Map(), horas = new Map();
const db = { prepare(sql) { return { sql, args: [], bind(...a) { this.args = a; return this; },
  async all() { if (sql.startsWith("SELECT chave")) { const [p, ...ch] = this.args; return { results: ch.filter((c) => horas.has(p + "|" + c)).map((c) => ({ chave: c, ...horas.get(p + "|" + c) })) }; } return { results: [] }; },
  async run() { return {}; } }; },
  async batch(cmds) { for (const c of cmds) { if (c.sql.startsWith("INSERT INTO saude_diaria")) { const [p, d, m, v, u] = c.args; linhas.set(`${p}|${d}|${m}`, { v, u }); } else if (c.sql.startsWith("INSERT INTO saude_horas")) { const [p, ch, h, dt] = c.args; horas.set(p + "|" + ch, { horas: h, dia_total: dt }); } } return []; } };
const n = await ingerir(db, "dono", fx.payload, new Date("2026-12-09T16:00:00Z"));
confere("ingestão grava os registros e a memória das horas", n === fx.esperado.length && linhas.size === fx.esperado.length && horas.size > 0);
await ingerir(db, "dono", fx.payload2, new Date("2026-12-09T16:05:00Z"));
confere("segunda ingestão acumula pelas horas guardadas (3000 passos como no Python)", linhas.get("dono|2026-12-08|passos").v === 3000);
await ingerir(db, "ana", fx.payload2, new Date("2026-12-09T16:05:00Z"));
confere("cada pessoa tem a sua memória e os seus dados", linhas.get("ana|2026-12-08|passos").v === 1200 && linhas.get("dono|2026-12-08|passos").v === 3000);
const kj = await (async () => { const l2 = []; const d2 = { prepare(sql) { return { sql, bind(...a) { this.a = a; return this; }, async all() { return { results: [] }; }, async run() { return {}; } }; }, async batch(c) { for (const x of c) l2.push(x); return []; } };
  await ingerir(d2, "dono", { data: { metrics: [{ name: "basal_energy_burned", units: "kJ", data: [{ date: "2026-12-08 08:00:00 -0300", qty: 418.4 }] }] } }); return l2.find((x) => x.sql.includes("saude_diaria") && x.a[2] === "x:basal_energy_burned"); })();
confere("energia em kJ é gravada em kcal", kj && Math.abs(kj.a[3] - 100) < 1e-9 && kj.a[4] === "kcal", JSON.stringify(kj && kj.a));
console.log(falhas ? `${falhas} falha(s)` : "Tudo certo.");
process.exit(falhas ? 1 : 0);

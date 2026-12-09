// Compara a porta em JS (saude_hae.js) com o resultado do Python (cloudflare/fixtures_saude_hae.json, gerado por scripts/gerar_fixtures_saude_hae.py).
import fs from "node:fs";
import zlib from "node:zlib";
import { dt, ecgDeHae, analisarOnda, eventosDeHae, fcPorHora, treinoDeHae, ingerir, classificacaoPt } from "./continuity/saude_hae.js";
const fx = JSON.parse(fs.readFileSync(new URL("./fixtures_saude_hae.json", import.meta.url), "utf8"));
let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "  -> " + d)); if (!ok) falhas++; };
const perto = (a, b, tol = 1e-9) => (a === null || b === null ? a === b : Math.abs(a - b) <= tol);
const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const COLS_JSON = new Set(["extra", "fc_serie", "rota"]);   // o Python grava com espaços e ".0"; vale o conteúdo
const mesmo = (k, a, b) => (COLS_JSON.has(k) ? igual(JSON.parse(a), JSON.parse(b)) : typeof b === "number" ? perto(a, b, 1e-6) : a === b);

for (const d of fx.datas) { const r = dt(d.entrada); confere("data " + d.entrada, r && r.dia === d.dia && r.epoch === d.epoch && (d.iso.length <= 19 || r.iso === d.iso), JSON.stringify(r)); }
fx.dados.ecg.forEach((e, i) => {
  const r = ecgDeHae(e), esp = fx.ecg[i];
  const ok = Object.keys(esp.analise).every((k) => typeof esp.analise[k] === "string" ? r.linha[k] === esp.analise[k] : perto(r.linha[k], esp.analise[k]));
  confere(`ECG ${i + 1}: mesma análise da forma de onda do Python`, ok, JSON.stringify(r.linha) + " vs " + JSON.stringify(esp.analise));
  confere(`ECG ${i + 1}: classificação ${esp.classificacao}`, r.linha.classificacao === esp.classificacao);
});
confere("ECG: classificações em português e inglês", classificacaoPt("Ritmo sinusal") === "Ritmo sinusal" && classificacaoPt("Inconclusive: Low Heart Rate") === "Inconclusivo (frequência cardíaca baixa)" && classificacaoPt("") === "Sem classificação");
confere("ECG sem dados não quebra", analisarOnda([], 512).picos === 0);
const evs = eventosDeHae(fx.dados);
confere("eventos iguais aos do Python", evs.length === fx.eventos.length && evs.every((e, i) => Object.keys(fx.eventos[i]).every((k) => mesmo(k, e[k], fx.eventos[i][k]))), JSON.stringify(evs).slice(0, 600));
const fc = fcPorHora(fx.dados);
confere("frequência por hora igual à do Python", igual(fc.linhas, fx.fc_hora), JSON.stringify(fc.linhas));
const tr = fx.dados.workouts.map((w) => treinoDeHae(w)).filter(Boolean);
confere("treinos: mesmos dois do Python (o inválido é recusado)", tr.length === fx.treinos.length);
fx.treinos.forEach((esp, i) => { const r = tr[i]; const dif = Object.keys(esp).filter((k) => k !== "atualizado" && !(k === "id" && !fx.dados.workouts[i].id) && !mesmo(k, r[k], esp[k])); confere(`treino ${i + 1}: mesmas colunas`, dif.length === 0, dif.map((k) => `${k}: ${r[k]} vs ${esp[k]}`).join("; ")); });

// D1 de mentira
const tabelas = {};
const db = { prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: [] }; }, async run() { return {}; } }; },
  async batch(cmds) { for (const c of cmds) { const t = /INSERT INTO (\w+)/.exec(c.sql)[1]; (tabelas[t] = tabelas[t] || []).push(c.a); } return []; } };
const res = await ingerir(db, "dono", { data: fx.dados }, new Date("2026-12-09T21:00:00Z"));
confere("resumo da ingestão", res.treinos === 2 && res.ecg === 2 && res.eventos === 6 && res.fc_horas === 3 && res.recusados === 1 && res.ecg_fibrilacao.length === 1, JSON.stringify(res));
confere("gravou ecg, ondas, eventos, treinos e fc_hora com a pessoa na chave", ["ecg", "ecg_ondas", "saude_eventos", "treinos", "fc_hora"].every((t) => (tabelas[t] || []).length > 0 && tabelas[t].every((a) => a[0] === "dono")), Object.keys(tabelas).join());
const onda = tabelas.ecg_ondas[0];
const ints = new Int16Array(zlib.inflateSync(Buffer.from(onda[3])).buffer.slice(0));
const volts = fx.dados.ecg[0].voltageMeasurements.map((p) => Math.round(p.voltage));
confere("onda comprimida volta igual (zlib, 16 bits)", ints.length === volts.length && volts.every((v, i) => ints[i] === v));
await ingerir(db, "ana", { data: { ecg: [fx.dados.ecg[0]] } }, new Date());
confere("outra pessoa grava na própria chave", tabelas.ecg.some((a) => a[0] === "ana"));
confere("corpo vazio ou inválido não quebra", (await ingerir(db, "dono", {})).ecg === 0 && (await ingerir(db, "dono", null)).treinos === 0 && (await ingerir(db, "dono", { data: { ecg: "x", workouts: [null, 3] } })).recusados >= 0);
console.log(falhas ? `${falhas} falha(s)` : "Tudo certo.");
process.exit(falhas ? 1 : 0);

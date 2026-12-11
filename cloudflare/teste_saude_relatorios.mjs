// Compara os relatórios de leitura em JS (saude_relatorios.js, sobre um D1 simulado com node:sqlite) com o texto do Python
// (cloudflare/fixtures_saude_relatorios.json, gerado por scripts/gerar_fixtures_saude_relatorios.py; data fixa 2026-12-09).
import fs from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { serieGrafico, ultimaNoite } from "./continuity/saude_graficos.js";
import { Leitor, relatorioHoje, relatorioEstadoAtual, relatorioTendencias, relatorioSono, relatorioAtividade, relatorioRecuperacao, relatorioFc, relatorioEcg, relatorioTreinos, relatorioEventos, relatorioOxigenio, resumoWidget, relatorio, responder, CHAVES_NUVEM, num, dur } from "./continuity/saude_relatorios.js";
const fx = JSON.parse(fs.readFileSync(new URL("./fixtures_saude_relatorios.json", import.meta.url), "utf8"));
let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "\n" + d)); if (!ok) falhas++; };

// D1 de mentira: as migrações reais, linhas com pessoa 'dono' (e uma de outra pessoa, que nunca pode aparecer).
const sqlite = new DatabaseSync(":memory:");
for (const m of ["0001_saude.sql", "0002_saude_hae.sql"]) { const f = new URL(`./continuity/migrations/${m}`, import.meta.url); if (fs.existsSync(f)) sqlite.exec(fs.readFileSync(f, "utf8")); }
const colunas = (t) => sqlite.prepare(`PRAGMA table_info(${t})`).all().map((c) => c.name);
for (const [tabela, linhas] of Object.entries(fx.banco)) {
  const cols = colunas(tabela);
  for (const pessoa of ["dono", "outra"]) for (const l of linhas) {
    if (pessoa === "outra" && tabela !== "saude_diaria") continue;
    const c = cols.filter((k) => k === "pessoa" || k in l);
    sqlite.prepare(`INSERT OR REPLACE INTO ${tabela} (${c.join(",")}) VALUES (${c.map(() => "?").join(",")})`).run(...c.map((k) => (k === "pessoa" ? pessoa : (pessoa === "outra" && k === "valor" ? l[k] * 3 : l[k]))));
  }
}
const db = { prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: sqlite.prepare(this.sql).all(...this.a) }; } }; } };
const AGORA = new Date("2026-12-09T17:30:00Z");   // 14h30 em -03:00

const L = () => new Leitor(db, "dono", AGORA);
const funcoes = { relatorio_hoje: () => relatorioHoje(L()), relatorio_estado_atual: () => relatorioEstadoAtual(L()), relatorio_tendencias: (d) => relatorioTendencias(L(), d), relatorio_sono: (d) => relatorioSono(L(), d),
  relatorio_atividade: (d) => relatorioAtividade(L(), d), relatorio_recuperacao: (d) => relatorioRecuperacao(L(), d), relatorio_fc: (d) => relatorioFc(L(), d), relatorio_ecg: (d) => relatorioEcg(L(), d),
  relatorio_treinos: (d, t) => relatorioTreinos(L(), d, t || ""), relatorio_eventos: (d) => relatorioEventos(L(), d), relatorio_oxigenio: (d) => relatorioOxigenio(L(), d) };
for (const [nome, [f, args]] of Object.entries(fx.casos)) {
  let r; try { r = await funcoes[f](...args); } catch (e) { r = "ERRO:" + e.stack; }
  const esp = fx.esperado[nome];
  confere(`relatório ${nome}`, r === esp, `--- JS\n${r}\n--- Python\n${esp}`);
}
for (const [k, esp] of Object.entries(fx.series)) {
  const [met, dias] = k.split("|"); const r = await serieGrafico(db, "dono", met, +dias, AGORA);
  confere(`série ${k}`, JSON.stringify(r) === JSON.stringify(esp), JSON.stringify(r) + "\n" + JSON.stringify(esp));
}
{ const n = await ultimaNoite(db, "dono", AGORA); confere("resumo da última noite", JSON.stringify(n) === JSON.stringify(fx.noite), JSON.stringify(n) + "\n" + JSON.stringify(fx.noite)); }
confere("última noite sem dados é vazia", JSON.stringify(await ultimaNoite(db, "ninguem", AGORA)) === "{}");
const w = await resumoWidget(L());
confere("widget traz a hora local de geração", w.gerado === "2026-12-09T14:30");
delete w.gerado;
confere("widget igual ao do Python", JSON.stringify(w) === JSON.stringify(fx.esperado.widget), JSON.stringify(w) + "\n" + JSON.stringify(fx.esperado.widget));
confere("a pessoa certa: nada de outra pessoa nos relatórios", !(await relatorioSono(new Leitor(db, "ninguem", AGORA), 90)));
const r = await relatorio(db, "dono", "hoje", 30, AGORA);
confere("relatorio(): título, texto e chave", r.chave === "hoje" && r.titulo === "Hoje" && r.texto.includes("Hoje:") && !!r.gerado);
confere("relatorio(): hora local de geração", r.gerado === "2026-12-09 14:30:00 -0300");
confere("responder(): relatório, widget e chave de fora", (await responder(db, "dono", "sono", 30, AGORA)).ok === true && (await responder(db, "dono", "widget", 30, AGORA)).noite.length === 7 && (await responder(db, "dono", "semana", 30, AGORA)) === null && CHAVES_NUVEM.has("coracao") && !CHAVES_NUVEM.has("semana"));
confere("relatorio(): chave desconhecida", (await relatorio(db, "dono", "xyz")) === null);
const vazio = await relatorio(db, "ninguem", "sono", 30, AGORA);
confere("relatorio(): sem dados diz o que fazer", vazio.texto === "Ainda não há dados suficientes para este relatório.");
confere("formatos pt-BR", num(1234.5, 1) === "1.234,5" && num(7.25, 1) === "7,2" && num(null) === "sem dado" && dur(548) === "9h08min" && dur(45) === "45min");
console.log(falhas ? `\n${falhas} falha(s).` : "\nTudo certo.");
process.exit(falhas ? 1 : 0);

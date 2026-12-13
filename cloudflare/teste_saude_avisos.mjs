// Testa os avisos do Health pela nuvem (saude_avisos.js) sobre um D1 simulado (node:sqlite) e um APNs de mentira.
import fs from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { registrarAparelho, enviarPush } from "./continuity/gateway_push.js";
import { rodarAvisosSaude, nuvemAssume, inicio } from "./continuity/saude_avisos.js";
const fx = JSON.parse(fs.readFileSync(new URL("./fixtures_saude_anomalias.json", import.meta.url), "utf8"));
let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "\n" + d)); if (!ok) falhas++; };
const sqlite = new DatabaseSync(":memory:");
for (const m of ["0001_saude.sql", "0002_saude_hae.sql", "0003_saude_avisos.sql", "0006_saude_conta.sql"]) sqlite.exec(fs.readFileSync(new URL(`./continuity/migrations/${m}`, import.meta.url), "utf8"));
const colunas = (t) => sqlite.prepare(`PRAGMA table_info(${t})`).all().map((c) => c.name);
for (const [tabela, linhas] of Object.entries(fx.banco)) {
  const cols = colunas(tabela);
  for (const l of linhas) { const c = cols.filter((k) => k === "pessoa" || k in l); sqlite.prepare(`INSERT OR REPLACE INTO ${tabela} (${c.join(",")}) VALUES (${c.map(() => "?").join(",")})`).run(...c.map((k) => (k === "pessoa" ? "dono" : l[k]))); }
}
const db = { prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: sqlite.prepare(this.sql).all(...this.a) }; }, async run() { sqlite.prepare(this.sql).run(...this.a); return {}; } }; } };
const par = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign"]);
const pkcs8 = Buffer.from(await crypto.subtle.exportKey("pkcs8", par.privateKey)).toString("base64");
const env = { SAUDE: db, APNS_KEY: `-----BEGIN PRIVATE KEY-----\n${pkcs8}\n-----END PRIVATE KEY-----`, APNS_KEY_ID: "KEY1", APNS_TEAM_ID: "TEAM1" };
const T1 = "a".repeat(64), T2 = "b".repeat(64);
const AGORA = new Date("2026-12-14T15:00:00Z");   // 12h local; o dia 14 tem sinais fora do normal em vários sistemas

confere("registra aparelho", (await registrarAparelho(db, "dono", { token: T1 }, AGORA)) && (await registrarAparelho(db, "dono", { token: T2, ambiente: "teste" }, AGORA)));
confere("recusa token inválido e pessoa inválida", !(await registrarAparelho(db, "dono", { token: "xyz" })) && !(await registrarAparelho(db, "a b", { token: T1 })));
confere("token muda de pessoa", (await registrarAparelho(db, "outra", { token: T2 }, AGORA)) && sqlite.prepare("SELECT pessoa FROM aparelhos WHERE token = ?").get(T2).pessoa === "outra");
await registrarAparelho(db, "dono", { token: T2, ambiente: "teste" }, AGORA);
confere("remover", (await registrarAparelho(db, "dono", { token: T2, acao: "remover" })) && !sqlite.prepare("SELECT 1 FROM aparelhos WHERE token = ?").get(T2));
for (let i = 0; i < 7; i++) await registrarAparelho(db, "max", { token: i.toString(16).repeat(40).slice(0, 40) }, new Date(AGORA.getTime() + i * 1000));
confere("no máximo 5 aparelhos por pessoa", sqlite.prepare("SELECT COUNT(*) n FROM aparelhos WHERE pessoa = 'max'").get().n === 5);
sqlite.prepare("DELETE FROM aparelhos WHERE pessoa = 'max'").run();

const envios = [];
let codigo = 200, motivo = "";
const buscar = async (url, op) => { envios.push({ url, op }); return { status: codigo, json: async () => ({ reason: motivo }) }; };

let r = await rodarAvisosSaude(env, new Date("2026-12-14T08:00:00Z"), buscar);   // 5h local
confere("antes das 7h não envia", !Object.keys(r).length && !envios.length);
r = await rodarAvisosSaude(env, AGORA, buscar);
confere("envia o resumo e o alerta", r.dono && r.dono.resumo === 1 && r.dono.alerta === 1 && envios.length === 2, JSON.stringify(r));
const corpos = envios.map((e) => JSON.parse(e.op.body));
confere("conteúdo: título, início do aviso e destino", corpos[0].aps.alert.title === "Saúde: resumo do dia" && corpos[0].destino === "resumo" && corpos[0].aps.alert.body.length > 20 && corpos[1].destino === "alertas" && corpos[1].aps["interruption-level"] === "time-sensitive");
confere("destino e cabeçalhos do APNs", envios[0].url === `https://api.push.apple.com/3/device/${T1}` && envios[0].op.headers["apns-topic"] === "io.studiolibre.studio" && /^bearer \S+\.\S+\.\S+$/.test(envios[0].op.headers.authorization));
envios.length = 0;
r = await rodarAvisosSaude(env, new Date(AGORA.getTime() + 3600000), buscar);
confere("uma vez por dia: não repete", !envios.length && !r.dono.resumo && !r.dono.alerta);
r = await rodarAvisosSaude(env, new Date("2026-12-18T15:00:00Z"), buscar);
confere("dias depois, sem dado recente: não envia", !envios.length && r.dono.motivo === "sem dados recentes");

// falha do APNs: não marca como enviado; token recusado sai da lista
sqlite.prepare("DELETE FROM avisos_saude").run();
codigo = 410;
r = await rodarAvisosSaude(env, AGORA, buscar);
confere("410 remove o token e não marca como enviado", r.dono.resumo === 0 && !sqlite.prepare("SELECT 1 FROM aparelhos WHERE token = ?").get(T1) && !sqlite.prepare("SELECT 1 FROM avisos_saude WHERE tipo = 'resumo'").get());
await registrarAparelho(db, "dono", { token: T1 }, AGORA);
codigo = 400; motivo = "BadDeviceToken";
await enviarPush(env, "dono", { titulo: "t", corpo: "c", destino: "resumo" }, buscar);
confere("BadDeviceToken remove o token", !sqlite.prepare("SELECT 1 FROM aparelhos WHERE token = ?").get(T1));
await registrarAparelho(db, "dono", { token: T1 }, AGORA);
codigo = 500; motivo = "";
await enviarPush(env, "dono", { titulo: "t", corpo: "c", destino: "resumo" }, buscar);
confere("erro temporário mantém o token", !!sqlite.prepare("SELECT 1 FROM aparelhos WHERE token = ?").get(T1));
confere("sem chave do APNs não envia", (await enviarPush({ SAUDE: db }, "dono", { titulo: "t", corpo: "c", destino: "x" }, buscar)).aceitos === 0);
const sem = await enviarPush(env, "ninguem", { titulo: "t", corpo: "c", destino: "x" }, buscar);
confere("sem aparelho da Apple não envia, mas o aviso fica na lista (o Android o busca)", sem.motivo === "sem aparelho" && sem.registrado === true && sqlite.prepare("SELECT COUNT(*) n FROM avisos_app WHERE pessoa = 'ninguem'").get().n === 1);

const agora = new Date("2026-12-14T15:00:00Z"), velho = new Date(agora.getTime() - 3600000).toISOString(), novo = new Date(agora.getTime() - 60000).toISOString();
confere("interruptor: fora só com sonda falha e contato antigo", nuvemAssume({}, true, velho, agora) && nuvemAssume({}, true, "", agora) && !nuvemAssume({}, false, velho, agora) && !nuvemAssume({}, true, novo, agora));
confere("interruptor: 1 sempre, 0 nunca", nuvemAssume({ AVISOS_SAUDE: "1" }, false, novo, agora) && !nuvemAssume({ AVISOS_SAUDE: "0" }, true, velho, agora));
confere("início do aviso corta em frase", inicio("Frase um. ".repeat(40), 60).endsWith(".") && inicio("curto") === "curto");
console.log(falhas ? `\n${falhas} falha(s).` : "\nTudo certo.");
process.exit(falhas ? 1 : 0);

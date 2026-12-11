// Conta do Health pela nuvem: pessoa, avisos já enviados e mensagem ao suporte com protocolo, sobre um D1 simulado (node:sqlite).
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { contaDoToken, registrarAvisoApp, listarAvisosApp, enviarMensagem, ErroSuporte } from "./continuity/saude_conta.js";
const db = new DatabaseSync(":memory:");
db.exec(readFileSync(new URL("./continuity/migrations/0006_saude_conta.sql", import.meta.url), "utf8"));
const d1 = { prepare(sql) { return { sql, a: [], bind(...a) { this.a = a; return this; }, async all() { return { results: db.prepare(this.sql).all(...this.a) }; }, async run() { db.prepare(this.sql).run(...this.a); return {}; } }; } };
let falhas = 0; const ok = (c, m) => { if (!c) { falhas++; console.log("FALHA:", m); } };
const agora = new Date("2026-12-09T15:00:00Z");
ok(contaDoToken({ pessoa: "dono" }).papel === "dono" && contaDoToken({ pessoa: "ana", email: "a@x.io", quem: "Ana" }).papel === "convidado", "papel");
for (let i = 0; i < 105; i++) await registrarAvisoApp(d1, "ana", { titulo: "T" + i, corpo: "c", destino: "resumo" }, agora);
await registrarAvisoApp(d1, "bia", { titulo: "outra", corpo: "", destino: "" }, agora);
let av = (await listarAvisosApp(d1, "ana")).avisos;
ok(av.length === 100 && av[0].titulo === "T104", "limite de 100 e ordem do mais recente");
ok((await listarAvisosApp(d1, "bia")).avisos.length === 1, "isolado por pessoa");
const reg = { pessoa: "ana", email: "ana@x.io", quem: "Ana" };
let r = await enviarMensagem(d1, {}, reg, { assunto: "duvida", mensagem: "Como vejo meus exames?" }, agora);
ok(/^HMD-20261209-[0-9A-F]{6}$/.test(r.protocolo) && r.enviado === false && r.texto.includes(r.protocolo) && r.texto.includes("ajuda@studiolibre.io"), "protocolo e texto sem envio");
let chamado = null;
const buscar = async (u, o) => { chamado = { u, o }; return { ok: true, status: 200, json: async () => ({ success: true }) }; };
r = await enviarMensagem(d1, { SUPORTE_TOKEN: "t", SUPORTE_CONTA: "c1", SUPORTE_DE: "ajuda@studiolibre.io" }, reg, { assunto: "problema", mensagem: "O app não abre meus laudos." }, agora, buscar);
ok(r.enviado && r.texto.includes("responde para ana@x.io") && chamado.u.includes("/accounts/c1/email/sending/send") && JSON.parse(chamado.o.body).reply_to === "ana@x.io", "envio por e-mail");
ok(db.prepare("SELECT estado FROM suporte_mensagens WHERE protocolo = ?").get(r.protocolo).estado === "enviada", "estado enviada");
for (const [c, esperado] of [[{ assunto: "xx", mensagem: "uma mensagem longa" }, "Escolha um assunto da lista."], [{ assunto: "duvida", mensagem: "curta" }, "A mensagem precisa ter pelo menos 10 caracteres."], [{ assunto: "duvida", mensagem: "x".repeat(4001) }, "A mensagem pode ter no máximo 4000 caracteres."]]) {
  try { await enviarMensagem(d1, {}, reg, c, agora); ok(false, "devia recusar " + esperado); } catch (e) { ok(e instanceof ErroSuporte && e.message === esperado, "mensagem de erro: " + esperado); }
}
for (let i = 0; i < 3; i++) await enviarMensagem(d1, {}, reg, { assunto: "outro", mensagem: "mais uma mensagem " + i + "aaaa" }, agora);
try { await enviarMensagem(d1, {}, reg, { assunto: "outro", mensagem: "uma sexta mensagem" }, agora); ok(false, "limite por hora"); } catch (e) { ok(e instanceof ErroSuporte && e.message.includes("5 mensagens"), "limite por hora"); }
r = await enviarMensagem(d1, {}, reg, { assunto: "outro", mensagem: "uma sexta mensagem" }, new Date(agora.getTime() + 3700_000));
ok(r.ok, "depois de uma hora libera");
console.log(falhas ? `${falhas} falha(s)` : "Tudo certo.");
process.exit(falhas ? 1 : 0);

// Teste do modelo leve da nuvem para o Perguntar do app.  node cloudflare/teste_modelo.mjs
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "modelo-"));
fs.writeFileSync(path.join(dir, "worker.mjs"), fs.readFileSync(new URL("./continuity/worker.js", import.meta.url), "utf8")
  .replace('import { DurableObject } from "cloudflare:workers";', "class DurableObject { constructor(ctx, env) { this.ctx = ctx; } }"));
for (const f of ["saude_diaria.js", "saude_hae.js", "saude_relatorios.js", "saude_anomalias.js", "saude_avisos.js", "gateway_push.js", "saude_conta.js", "gateway_util.js", "gateway_access.js", "saude_nuvem.js"]) fs.writeFileSync(path.join(dir, f), fs.readFileSync(new URL("./continuity/" + f, import.meta.url), "utf8"));
fs.writeFileSync(path.join(dir, "package.json"), '{"type":"module"}');
const W = await import(path.join(dir, "worker.mjs"));
let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "  -> " + d)); if (!ok) falhas++; };

const TOKEN = "sa_" + "a".repeat(30);
const hash = [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(TOKEN)))].map((b) => b.toString(16).padStart(2, "0")).join("");
const store = {};
const objeto = new W.Continuidade({ storage: { get: async (k) => store[k], put: async (k, v) => { store[k] = v; } } }, {});
const cont = { get: () => ({ tokenSaude: async (h) => (h === hash ? { servico: "health", pessoa: "ana" } : null), usarCota: (...a) => objeto.usarCota(...a) }), idFromName: (n) => n };
let chamadas = [], resposta = { response: "Você dormiu 7h." };
const AI = { run: async (modelo, corpo, opc) => { chamadas.push({ modelo, corpo, opc }); if (resposta instanceof Error) throw resposta; return resposta; } };
const env = (extra = {}) => ({ CONTAINER: cont, AI, ...extra });
const pedido = (corpo, token = TOKEN) => new Request("https://health.x.tech/api/app/v1/modelo", { method: "POST", headers: { Authorization: "Bearer " + token }, body: typeof corpo === "string" ? corpo : JSON.stringify(corpo) });

confere("modelo padrão é o gpt-oss-120b", (await (async () => { chamadas.length = 0; await W.modeloDaNuvem(pedido({ pergunta: "x", contexto: "y" }), env()); return chamadas[0].modelo; })()) === "@cf/openai/gpt-oss-120b");
confere("lê a resposta nos três formatos (response, choices e output sem o raciocínio)", W.textoDoModelo({ response: " a " }) === "a" && W.textoDoModelo({ choices: [{ message: { content: "b" } }] }) === "b" && W.textoDoModelo({ output: [{ type: "reasoning", content: [{ type: "reasoning_text", text: "pensando" }] }, { type: "message", content: [{ type: "output_text", text: "c" }] }] }) === "c" && W.textoDoModelo({}) === "");
let r = await W.modeloDaNuvem(pedido({ pergunta: "Como dormi?", contexto: "Sono: 7h" }), env());
let j = await r.json();
confere("responde com o texto do modelo", r.status === 200 && j.ok && j.texto === "Você dormiu 7h." && j.fonte === "nuvem", JSON.stringify(j));
chamadas.length = 0; resposta = { response: "O laudo diz que o exame mostra X." };
let ri = await W.modeloDaNuvem(pedido({ pergunta: "O que significa meu laudo?", contexto: "LAUDO: conclusão X", modo: "interpretar" }), env({ MODELO_INTERPRETAR: "@cf/grande" })), ji = await ri.json();
confere("interpretação: modelo configurado, texto de interpretação e aviso de que não é oficial nem diagnóstico", ri.status === 200 && ji.modo === "interpretar" && chamadas[0].modelo === "@cf/grande" && chamadas[0].corpo.messages[0].content.includes("Não dê diagnóstico") && ji.texto.includes("não é oficial e não é um diagnóstico"), JSON.stringify(ji));
chamadas.length = 0; resposta = { response: "Você dormiu 7h." };
r = await W.modeloDaNuvem(pedido({ pergunta: "Como dormi?", contexto: "Sono: 7h" }), env()); j = await r.json();
confere("usa o AI Gateway e o texto de sistema fixo", chamadas[0].opc.gateway.id === "studiolibre" && chamadas[0].corpo.messages[0].content.includes("somente o CONTEXTO"));
r = await W.modeloDaNuvem(pedido({ pergunta: "x", contexto: "y" }, "sa_" + "b".repeat(30)), env());
confere("token desconhecido: 503, nunca 401", r.status === 503);
r = await W.modeloDaNuvem(pedido({ pergunta: "", contexto: "y" }), env());
confere("pergunta vazia: 400", r.status === 400);
r = await W.modeloDaNuvem(pedido({ pergunta: "x", contexto: "y".repeat(24001) }), env());
confere("contexto grande demais: 400", r.status === 400);
r = await W.modeloDaNuvem(pedido("não é json"), env());
confere("corpo inválido: 400", r.status === 400);
r = await W.modeloDaNuvem(pedido({ pergunta: "x", contexto: "y" }), { ...env(), AI: undefined });
confere("sem modelo configurado: 503", r.status === 503);
resposta = new Error("falhou");
r = await W.modeloDaNuvem(pedido({ pergunta: "x", contexto: "y" }), env());
confere("falha do modelo: 502 com texto para a pessoa", r.status === 502 && (await r.json()).motivo.includes("não respondeu"));
resposta = { response: "ok" };
for (let i = 0; i < 3; i++) r = await W.modeloDaNuvem(pedido({ pergunta: "x", contexto: "y" }), env({ MODELO_COTA_DIA: "4" }));
confere("cota diária: a pergunta acima do limite recebe 429", r.status === 429, String(r.status));
// Conta pela nuvem: aparelho conhecido recebe a conta; desconhecido recebe 503 (nunca 401).
{
  const req = (path, token = TOKEN, init = {}) => new Request("https://health.x.tech" + path, { method: "GET", headers: { Authorization: "Bearer " + token }, ...init });
  const bd = { prepare: () => ({ bind: () => ({ all: async () => ({ results: [] }), run: async () => ({}) }) }) };
  let r = await W.contaDaNuvem(req("/api/app/v1/conta"), env({ SAUDE: bd }));
  let j = await r.json();
  confere("conta: aparelho conhecido", r.status === 200 && j.ok && j.papel === "convidado", JSON.stringify(j));
  r = await W.contaDaNuvem(req("/api/app/v1/conta", "sa_" + "z".repeat(30)), env({ SAUDE: bd }));
  confere("conta: aparelho desconhecido responde 503", r.status === 503);
  r = await W.contaDaNuvem(req("/api/app/v1/conta/avisos"), env({ SAUDE: bd }));
  confere("conta: avisos vazios", (await r.json()).avisos.length === 0);
  r = await W.contaDaNuvem(req("/api/app/v1/conta/ajuda", TOKEN, { method: "POST", body: JSON.stringify({ assunto: "xx", mensagem: "uma mensagem longa" }) }), env({ SAUDE: bd }));
  confere("conta: pedido inválido ao suporte responde 400 com o motivo", r.status === 400 && (await r.json()).motivo === "Escolha um assunto da lista.");
}
console.log(falhas ? `${falhas} falha(s)` : "Tudo certo.");
process.exit(falhas ? 1 : 0);

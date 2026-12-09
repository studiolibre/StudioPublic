// Teste do vigia: gravações no KV, aviso por e-mail e pelo app (APNs), token inválido, interruptor, rotas protegidas e caminho preso no Access.
//   node cloudflare/teste_vigia.mjs
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "vigia-"));
const fonte = fs.readFileSync(new URL("./vigia.js", import.meta.url), "utf8").replace('import { EmailMessage } from "cloudflare:email";', "class EmailMessage { constructor(...a) { this.a = a; } }");
fs.writeFileSync(path.join(dir, "vigia.mjs"), fonte);
const { default: vigia } = await import(path.join(dir, "vigia.mjs"));
const rodar = async (env) => { let p; await vigia.scheduled(null, env, { waitUntil: (x) => { p = x; } }); await p; };   // pelo agendamento, como a Cloudflare chama
let falhas = 0;
const confere = (n, ok) => { console.log((ok ? "OK    " : "FALHA ") + n); if (!ok) falhas++; };
class KV { constructor() { this.m = new Map(); this.gravacoes = 0; }
  async get(k) { return this.m.get(k) ?? null; } async put(k, v) { this.gravacoes++; this.m.set(k, v); } }

// Chave de prova no formato .p8 (PKCS8, P-256), como a da Apple.
const par = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
const pkcs8 = Buffer.from(await crypto.subtle.exportKey("pkcs8", par.privateKey)).toString("base64");
const PEM = `-----BEGIN PRIVATE KEY-----\n${pkcs8.match(/.{1,64}/g).join("\n")}\n-----END PRIVATE KEY-----\n`;
const TOKEN_A = "a".repeat(64), TOKEN_B = "b".repeat(64);

let status = 200, localizacao = null, apns = { status: 200, reason: "" };
const chamadas = [];
globalThis.fetch = async (url, init = {}) => {
  chamadas.push([String(url), init]);
  if (String(url).includes("push.apple.com")) return new Response(JSON.stringify(apns.reason ? { reason: apns.reason } : {}), { status: apns.status });
  if (status === 0) throw new Error("sem rota");
  return new Response("", { status, headers: localizacao ? { location: localizacao } : {} });
};
const enviados = [];
const novoEnv = (extra = {}) => ({ ESTADO: new KV(), EMAIL: { send: async (m) => enviados.push(m) }, ALERTA_DE: "v@x.tech", ALERTA_PARA: "eu@x.tech", ...extra });
const pushes = () => chamadas.filter(([u]) => u.includes("push.apple.com"));
const env = novoEnv();
const relogio = Date.now;
let agora = Date.now();
Date.now = () => agora;

// 1. Gravações no KV
await rodar(env);
confere("primeira rodada grava estado e hora", env.ESTADO.gravacoes === 2);
for (let i = 0; i < 30; i++) { agora += 2 * 60 * 1000; await rodar(env); }   // uma hora de rodadas iguais, de 2 em 2 minutos
confere("uma hora com tudo igual grava só o batimento (1 gravação a mais)", env.ESTADO.gravacoes === 3);
for (let i = 0; i < 720; i++) { agora += 2 * 60 * 1000; await rodar(env); }   // um dia inteiro
confere("um dia inteiro sem mudança grava cerca de 24 vezes", env.ESTADO.gravacoes <= 3 + 24 + 1);

// 2. Sondagem só em caminho que chega ao Mac
const alvos = chamadas.filter(([u]) => !u.includes("push.apple.com")).map(([u]) => u);
confere("todos os alvos são caminhos sem o login do Access", alvos.length > 0 && alvos.every((u) => /\/api\/app\/v1\/|\/rss$|\/webhook\//.test(u)));

// 3. Queda: e-mail (sem app configurado) depois de duas falhas
status = 503;
agora += 2 * 60 * 1000; await rodar(env);
const antesDaQueda = env.ESTADO.gravacoes;
confere("uma falha só não avisa", enviados.length === 0);
agora += 2 * 60 * 1000; await rodar(env);
confere("duas falhas seguidas avisam por e-mail e gravam o estado", enviados.length === 1 && env.ESTADO.gravacoes > antesDaQueda);
confere("sem chave da Apple, nenhum envio ao APNs", pushes().length === 0);
status = 200;
agora += 2 * 60 * 1000; await rodar(env);
confere("quando volta, avisa", enviados.length === 2);

// 4. Aviso pelo app Controls
const envApp = novoEnv({ APNS_KEY: PEM, APNS_KEY_ID: "ABC123DEFG", APNS_TEAM_ID: "TEAM123456", SYNC_SEGREDO: "segredo-de-teste" });
const req = (metodo, caminho, corpo, auth = "Bearer segredo-de-teste") => vigia.fetch(new Request("https://v.example" + caminho, { method: metodo, body: corpo === undefined ? undefined : JSON.stringify(corpo), headers: auth ? { authorization: auth } : {} }), envApp);
confere("PUT /aparelhos sem senha é recusado", (await req("PUT", "/aparelhos", [{ token: TOKEN_A }], null)).status === 401);
confere("PUT /aparelhos com senha errada é recusado", (await req("PUT", "/aparelhos", [{ token: TOKEN_A }], "Bearer outra")).status === 401);
confere("PUT /aparelhos recusa token que não é hexadecimal", (await req("PUT", "/aparelhos", [{ token: "zzzz" }])).status === 400);
confere("PUT /aparelhos recusa mais de 5 aparelhos", (await req("PUT", "/aparelhos", Array(6).fill({ token: TOKEN_A }))).status === 400);
confere("PUT /aparelhos guarda a lista", (await req("PUT", "/aparelhos", [{ token: TOKEN_A }, { token: TOKEN_B, ambiente: "teste" }])).status === 200 && JSON.parse(envApp.ESTADO.m.get("aparelhos")).length === 2);
const gravacoesLista = envApp.ESTADO.gravacoes;
await req("PUT", "/aparelhos", [{ token: TOKEN_A }, { token: TOKEN_B, ambiente: "teste" }]);
confere("a mesma lista de novo não grava", envApp.ESTADO.gravacoes === gravacoesLista);
confere("POST /teste sem senha é recusado", (await req("POST", "/teste", undefined, null)).status === 401);

chamadas.length = 0;
status = 503;
for (let i = 0; i < 2; i++) { agora += 2 * 60 * 1000; await rodar(envApp); }
const p = pushes();
confere("a queda chega aos dois aparelhos pelo APNs", p.length === 2);
confere("aparelho de teste usa o servidor de teste da Apple e o de produção, o de produção", p.some(([u]) => u === `https://api.sandbox.push.apple.com/3/device/${TOKEN_B}`) && p.some(([u]) => u === `https://api.push.apple.com/3/device/${TOKEN_A}`));
const h = p[0][1].headers, corpo = JSON.parse(p[0][1].body);
confere("tópico do app Controls e autenticação JWT", h["apns-topic"] === "io.studiolibre.controls" && /^bearer [\w-]+\.[\w-]+\.[\w-]+$/.test(h.authorization));
const [jcab, jcorpo, jass] = h.authorization.slice(7).split(".");
const desb64 = (s) => Buffer.from(s.replace(/-/g, "+").replace(/_/g, "/"), "base64");
confere("assinatura ES256 confere com a chave pública", desb64(jass).length === 64 && await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, par.publicKey, desb64(jass), new TextEncoder().encode(`${jcab}.${jcorpo}`)));
confere("JWT leva o identificador da chave e da equipe", JSON.parse(desb64(jcab)).kid === "ABC123DEFG" && JSON.parse(desb64(jcorpo)).iss === "TEAM123456");
confere("notificação urgente com título, texto e destino", corpo.aps["interruption-level"] === "time-sensitive" && corpo.aps.alert.title === "Serviço fora do ar" && corpo.aps.alert.body.includes("Nenhum serviço responde") && corpo.destino === "servicos");
confere("o aviso também sai por e-mail", enviados.length === 3);
confere("o resultado do aviso fica registrado", JSON.parse(envApp.ESTADO.m.get("ultimo_aviso")).app.join() === "200,200");

// 5. Token inválido sai da lista; outro erro da Apple não
chamadas.length = 0; apns = { status: 410, reason: "Unregistered" };
const r1 = await req("POST", "/teste");
confere("POST /teste com senha envia o aviso de prova", r1.status === 200);
confere("token que a Apple diz não existir mais (410) é removido", JSON.parse(envApp.ESTADO.m.get("aparelhos")).length === 0);
await req("PUT", "/aparelhos", [{ token: TOKEN_A }]);
apns = { status: 403, reason: "InvalidProviderToken" };
await req("POST", "/teste");
confere("erro de autenticação da Apple não apaga o aparelho", JSON.parse(envApp.ESTADO.m.get("aparelhos")).length === 1);
apns = { status: 400, reason: "BadDeviceToken" };
await req("POST", "/teste");
confere("BadDeviceToken remove o aparelho", JSON.parse(envApp.ESTADO.m.get("aparelhos")).length === 0);

// 6. Interruptor e falhas da Apple não impedem o e-mail
apns = { status: 200, reason: "" };
const envOff = novoEnv({ APNS_KEY: PEM, APNS_KEY_ID: "K", APNS_TEAM_ID: "T", SYNC_SEGREDO: "s", AVISO_APP: "0" });
envOff.ESTADO.m.set("aparelhos", JSON.stringify([{ token: TOKEN_A, ambiente: "producao" }]));
chamadas.length = 0; enviados.length = 0;
for (let i = 0; i < 2; i++) { agora += 2 * 60 * 1000; await rodar(envOff); }
confere("AVISO_APP=0 desliga o app e mantém o e-mail", pushes().length === 0 && enviados.length === 1);
const envRuim = novoEnv({ APNS_KEY: "lixo", APNS_KEY_ID: "K", APNS_TEAM_ID: "T", SYNC_SEGREDO: "s" });
envRuim.ESTADO.m.set("aparelhos", JSON.stringify([{ token: TOKEN_A }]));
enviados.length = 0;
for (let i = 0; i < 2; i++) { agora += 2 * 60 * 1000; await rodar(envRuim); }
confere("chave da Apple inválida não impede o e-mail", enviados.length === 1);

// 7. Caminho preso no Access conta como falha, não como "ok"
status = 302; localizacao = "https://studiolibre.cloudflareaccess.com/cdn-cgi/access/login/x";
const envAcc = novoEnv();
for (let i = 0; i < 2; i++) { agora += 2 * 60 * 1000; await rodar(envAcc); }
confere("redirecionamento do Access é acusado em vez de contar como no ar", JSON.parse(envAcc.ESTADO.m.get("estado")).Account.detalhe.includes("Access") && envAcc.ESTADO.m.get("ultimo_aviso") !== undefined);

Date.now = relogio;
console.log(falhas ? `${falhas} falha(s)` : "Tudo certo.");
process.exit(falhas ? 1 : 0);

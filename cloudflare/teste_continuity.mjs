// Teste do Worker de continuidade (failover do Mac para o contêiner).  node cloudflare/teste_continuity.mjs
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "continuity-"));
const fonte = fs.readFileSync(new URL("./continuity/worker.js", import.meta.url), "utf8")
  .replace('import { DurableObject } from "cloudflare:workers";', "class DurableObject { constructor(ctx, env) { this.ctx = ctx; } }");
fs.writeFileSync(path.join(dir, "worker.mjs"), fonte);
fs.writeFileSync(path.join(dir, "saude_diaria.js"), fs.readFileSync(new URL("./continuity/saude_diaria.js", import.meta.url), "utf8"));
fs.writeFileSync(path.join(dir, "saude_hae.js"), fs.readFileSync(new URL("./continuity/saude_hae.js", import.meta.url), "utf8"));
fs.writeFileSync(path.join(dir, "saude_relatorios.js"), fs.readFileSync(new URL("./continuity/saude_relatorios.js", import.meta.url), "utf8"));
for (const f of ["saude_anomalias.js", "saude_avisos.js", "gateway_push.js", "saude_conta.js", "gateway_util.js", "gateway_access.js", "saude_nuvem.js"]) fs.writeFileSync(path.join(dir, f), fs.readFileSync(new URL("./continuity/" + f, import.meta.url), "utf8"));
fs.writeFileSync(path.join(dir, "package.json"), '{"type":"module"}');
const W = await import(path.join(dir, "worker.mjs"));
let falhas = 0;
const confere = (n, ok, d = "") => { console.log((ok ? "OK    " : "FALHA ") + n + (ok || !d ? "" : "  -> " + d)); if (!ok) falhas++; };

// HTMLRewriter mínimo para o teste: injeta o texto logo depois de <body ...>
globalThis.HTMLRewriter = class { on(_s, h) { this.h = h; return this; }
  transform(resp) { const h = this.h; return new Response(new ReadableStream({ async start(c) { const t = await resp.text(); let ins = ""; h.element({ prepend: (x) => { ins = x; } });
    c.enqueue(new TextEncoder().encode(t.replace(/(<body[^>]*>)/, "$1" + ins))); c.close(); } }), resp); } };

let macStatus = 200, macLanca = false, chamadasMac = 0;
globalThis.fetch = async (req) => { chamadasMac++; if (macLanca) throw new Error("sem rota"); return new Response("do mac", { status: macStatus }); };
const ROTAS = JSON.stringify({ "finance.x.tech": 8016 });
const chamadasContainer = [];
const estadoDO = { contato: "", pausa: false, copia: "" };
const cont = { get: () => ({ registrarContato: async (i) => { estadoDO.contato = i; }, definirPausa: async (v) => { estadoDO.pausa = v; }, estadoNuvem: async () => ({ ...estadoDO }), fetch: async (req) => { chamadasContainer.push(req); return new Response("<html><body><h1>Finance</h1></body></html>", { headers: { "Content-Type": "text/html", "X-Studio-Copia": "2026-11-23T21:00:00+00:00" } }); } }), idFromName: (n) => n };
const env = (extra = {}) => ({ CONTINUIDADE: "1", ROTAS, CONTAINER: cont, ...extra });
const ctx = { waitUntil: (p) => { esperas.push(p); } };
const esperas = [];
const pedir = (url = "https://finance.x.tech/", init) => new Request(url, init);

let r = await W.default.fetch(pedir(), env(), ctx);
confere("com o Mac no ar só repassa ao Mac", (await r.text()) === "do mac" && chamadasContainer.length === 0);
r = await W.default.fetch(pedir("https://outro.tech/"), env({ ROTAS: "{}" }), ctx);
confere("site que não é do StudioLibre é repassado", (await r.text()) === "do mac");
r = await W.default.fetch(pedir(), env({ CONTINUIDADE: "0" }), ctx);
confere("interruptor desligado (CONTINUIDADE=0) nunca usa o contêiner", (await r.text()) === "do mac" && chamadasContainer.length === 0);
macStatus = 500;
r = await W.default.fetch(pedir(), env(), ctx);
confere("erro 500 do próprio site não troca para o contêiner", r.status === 500 && chamadasContainer.length === 0);

macStatus = 530;
r = await W.default.fetch(pedir(), env(), ctx);
let t = await r.text();
confere("túnel fora (530): atende pelo contêiner", chamadasContainer.length === 1 && t.includes("<h1>Finance</h1>"));
confere("a página leva o aviso de continuidade com a data da cópia", t.includes('role="status"') && t.includes("Modo de continuidade") && /20\/11\/2026|23\/11\/2026/.test(t) && t.includes("somente para leitura"), t);
confere("cabeçalho marca o modo e não vaza o da cópia", r.headers.get("X-Studio-Modo") === "continuidade" && !r.headers.get("X-Studio-Copia"));
const antes = chamadasMac;
r = await W.default.fetch(pedir(), env(), ctx);
confere("durante a pausa não sonda o Mac a cada requisição", chamadasMac === antes && chamadasContainer.length === 2);

r = await W.default.fetch(pedir("https://finance.x.tech/transacoes/nova", { method: "POST", body: "a=1" }), env(), ctx);
confere("envio (POST) em continuidade é recusado, somente leitura", r.status === 503 && (await r.text()).includes("somente para leitura") && chamadasContainer.length === 2);
r = await W.default.fetch(pedir("https://finance.x.tech/entrar", { method: "POST", body: "senha=x" }), env(), ctx);
confere("login (POST /entrar) continua permitido", chamadasContainer.length === 3 && r.status === 200);

// falha do contêiner
const quebrado = { CONTAINER: { idFromName: (n) => n, get: () => ({ fetch: async () => { throw new Error("O contêiner não respondeu a tempo."); } }) } };
r = await W.viaContainer(pedir(), env(quebrado), ctx);
t = await r.text();
confere("contêiner que não sobe mostra página de indisponibilidade em português", r.status === 503 && t.includes('lang="pt-BR"') && t.includes("indisponível") && t.includes("<h1>"));
confere("avisos escapam HTML", !W.aviso('<script>x</script>').includes("<script>"));

// --- páginas de fora do ar, painel e Access ---
macStatus = 200;
const FORA = JSON.stringify({ "chat.x.tech": "Chat" });
const envN = (extra = {}) => env({ FORA, PAINEL: "controls.x.tech", STUDIO_CFACCESS_AUD: "aud1", STUDIO_CFACCESS_EQUIPE: "equipe", ...extra });
W.reiniciarMemoria();
r = await W.default.fetch(pedir("https://chat.x.tech/"), envN(), ctx);
confere("chat com o Mac no ar é repassado", (await r.text()) === "do mac");
await Promise.all(esperas);
confere("o último contato com o Mac é registrado", estadoDO.contato !== "");
macLanca = true;
r = await W.default.fetch(pedir("https://chat.x.tech/"), envN(), ctx);
t = await r.text();
confere("chat fora do ar mostra página própria (503, pt-BR, h1, status)", r.status === 503 && t.includes('lang="pt-BR"') && t.includes("<h1>Chat indisponível") && t.includes('role="status"') && t.includes("Último contato"), t);
confere("a página lista os sites em leitura", t.includes("finance.x.tech") && chamadasContainer.length === 3);

// Access: gera um par RSA e um JWKS falso
const par = await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"]);
const jwk = { ...(await crypto.subtle.exportKey("jwk", par.publicKey)), kid: "k1" };
const b64 = (b) => Buffer.from(b).toString("base64url");
const jwt = async (corpo, chave = par.privateKey) => { const h = b64(JSON.stringify({ alg: "RS256", kid: "k1" })), c = b64(JSON.stringify(corpo));
  return `${h}.${c}.${b64(await crypto.subtle.sign("RSASSA-PKCS1-v1_5", chave, new TextEncoder().encode(h + "." + c)))}`; };
const buscaCerts = async () => new Response(JSON.stringify({ keys: [jwk] }));
const futuro = Math.floor(Date.now() / 1000) + 600;
const comJwt = async (corpo, extra) => pedir("https://controls.x.tech/", { headers: { "Cf-Access-Jwt-Assertion": await jwt(corpo), ...(extra || {}) } });
const eA = envN({ BUSCAR: buscaCerts });
confere("Access: token válido passa", await W.verificarAccess(await comJwt({ aud: ["aud1"], exp: futuro }), eA, buscaCerts));
confere("Access: AUD errado é recusado", !(await W.verificarAccess(await comJwt({ aud: ["outro"], exp: futuro }), eA, buscaCerts)));
confere("Access: token vencido é recusado", !(await W.verificarAccess(await comJwt({ aud: ["aud1"], exp: 1 }), eA, buscaCerts)));
const outra = await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"]);
const falso = pedir("https://controls.x.tech/", { headers: { "Cf-Access-Jwt-Assertion": await jwt({ aud: ["aud1"], exp: futuro }, outra.privateKey) } });
confere("Access: assinatura falsa é recusada", !(await W.verificarAccess(falso, eA, buscaCerts)));
confere("Access: nome de equipe com formato estranho é recusado (nada de endereço fora de cloudflareaccess.com)", !(await W.verificarAccess(await comJwt({ aud: ["aud1"], exp: futuro }), envN({ STUDIO_CFACCESS_EQUIPE: "evil.com/x" }), buscaCerts)));
confere("Access: sem cabeçalho ou sem configuração é recusado", !(await W.verificarAccess(pedir("https://controls.x.tech/"), eA, buscaCerts)) && !(await W.verificarAccess(await comJwt({ aud: ["aud1"], exp: futuro }), envN({ STUDIO_CFACCESS_AUD: "" }), buscaCerts)));

// painel
W.reiniciarMemoria(); macLanca = true;
r = await W.default.fetch(pedir("https://controls.x.tech/"), eA, ctx);
confere("painel sem login do Access: 403", r.status === 403);
r = await W.default.fetch(await comJwt({ aud: ["aud1"], exp: futuro }), eA, ctx);
t = await r.text();
confere("painel com Access mostra estado e botão de pausa", r.status === 200 && t.includes("fora do ar") && t.includes("Pausar a continuidade") && t.includes("<h1>Nuvem do StudioLibre"), t);
const post = async (extra) => pedir("https://controls.x.tech/continuidade/pausa", { method: "POST", body: new URLSearchParams({ pausar: "1" }), headers: { "Cf-Access-Jwt-Assertion": await jwt({ aud: ["aud1"], exp: futuro }), ...(extra || {}) } });
r = await W.default.fetch(await post({ Origin: "https://malicioso.tech" }), eA, ctx);
confere("pausa vinda de outra origem é recusada", r.status === 403 && estadoDO.pausa === false);
r = await W.default.fetch(await post({ Origin: "https://controls.x.tech" }), eA, ctx);
confere("pausa pelo painel grava e redireciona", r.status === 303 && estadoDO.pausa === true);
macLanca = false; macStatus = 200;
const antesC = chamadasContainer.length;
r = await W.default.fetch(pedir("https://finance.x.tech/"), envN(), ctx);
confere("com a pausa ligada só repassa ao Mac", (await r.text()) === "do mac" && chamadasContainer.length === antesC);
macLanca = true; W.reiniciarMemoria();
try { await W.default.fetch(pedir("https://finance.x.tech/"), envN(), ctx); } catch (e) { /* o repasse falha como falharia sem o Worker */ }
confere("com a pausa ligada e o Mac fora, não liga o contêiner", chamadasContainer.length === antesC);
macLanca = false; W.reiniciarMemoria();
r = await W.default.fetch(await (async () => pedir("https://controls.x.tech/continuidade", { headers: { "Cf-Access-Jwt-Assertion": await jwt({ aud: ["aud1"], exp: futuro }) } }))(), eA, ctx);
t = await r.text();
confere("/continuidade responde pela nuvem mesmo com o Mac no ar e mostra a pausa", r.status === 200 && t.includes("no ar") && t.includes("pausada") && t.includes("Retomar a continuidade"), t);
r = await W.default.fetch(pedir("https://controls.x.tech/continuidade"), eA, ctx);
confere("/continuidade sem Access: 403 mesmo com o Mac no ar", r.status === 403);
r = await W.default.fetch(pedir("https://controls.x.tech/outra", { method: "POST", body: "a=1" }), eA, ctx);
confere("POST do Controls do Mac passa direto ao Mac", (await r.text()) === "do mac");
// consumo do mês
W.reiniciarMemoria();
const respPaygo = (corpo, status = 200) => async (url, init) => { respPaygo.visto = { url, auth: init.headers.Authorization }; return new Response(JSON.stringify(corpo), { status }); };
let cm = await W.consumoMes({ STUDIO_CF_LEITURA_TOKEN: "tk", CLOUDFLARE_ACCOUNT_ID: "ct" }, respPaygo({ result: [
  { ServiceName: "Workers Standard", BilledCost: 5 }, { ServiceName: "Containers", BilledCost: 1.25 }, { ServiceName: "Containers", BilledCost: 0.5 }] }));
confere("consumo: soma por serviço, ordena e traz o teto", cm.ok && cm.total === 6.75 && cm.itens[0].servico === "Workers Standard" && cm.itens[1].custo === 1.75 && cm.teto === 15, JSON.stringify(cm));
confere("consumo: usa a conta e o token de leitura", respPaygo.visto.url.includes("/accounts/ct/billing/usage/paygo") && respPaygo.visto.auth === "Bearer tk");
let bl = W.blocoConsumo(cm);
confere("consumo: bloco com caption, scope, valores em reais-dólar e sem alerta abaixo de 80%", bl.includes("<caption>Consumo faturável") && bl.includes('scope="row">Containers') && bl.includes("US$ 6,75") && !bl.includes("perto do teto"), bl);
confere("consumo: perto do teto avisa", W.blocoConsumo({ ok: true, total: 13, itens: [], teto: 15 }).includes("perto do teto"));
W.reiniciarMemoria();
confere("consumo: sem token explica o que falta", (await W.consumoMes({}, respPaygo({}))).erro.includes("não configurado"));
W.reiniciarMemoria();
confere("consumo: 403 vira aviso de permissão", (await W.consumoMes({ STUDIO_CF_LEITURA_TOKEN: "tk", CLOUDFLARE_ACCOUNT_ID: "ct" }, respPaygo({}, 403))).erro.includes("Faturamento"));
W.reiniciarMemoria();
confere("consumo: API não liberada (404) explica sem inventar valor", (await W.consumoMes({ STUDIO_CF_LEITURA_TOKEN: "tk", CLOUDFLARE_ACCOUNT_ID: "ct" }, respPaygo({}, 404))).erro.includes("beta"));
W.reiniciarMemoria();
confere("o token de leitura não é repassado ao contêiner", !fonte.slice(fonte.indexOf("const SEGREDOS"), fonte.indexOf("const PORTA_SAUDE")).includes("LEITURA_TOKEN"));
// avisos da Cloudflare
W.reiniciarMemoria();
const respAv = (corpo, status = 200) => async (url, init) => { respAv.url = url; return new Response(JSON.stringify(corpo), { status }); };
const E2 = { STUDIO_CF_LEITURA_TOKEN: "tk", CLOUDFLARE_ACCOUNT_ID: "ct" };
W.reiniciarMemoria();
let av = await W.avisosCloudflare(E2, respAv({ result: [
  { name: "Origem fora", alert_type: "health_check_status_notification", alert_body: "O Mac <b>caiu</b>", sent: "2026-11-23T21:00:00Z" },
  { alert_type: "universal_ssl_event_type", sent: "2026-11-23T22:00:00Z", description: "Certificado" }] }));
confere("avisos: lê o histórico, ordena do mais novo e usa o endereço certo", av.ok && av.itens[0].nome === "universal_ssl_event_type" && av.itens[1].nome === "Origem fora" && respAv.url.includes("/accounts/ct/alerting/v3/history"), JSON.stringify(av));
let ba = W.blocoAvisos(av);
confere("avisos: tabela com caption e scope, com HTML escapado", ba.includes("<caption>Últimos avisos") && ba.includes('scope="row">') && !ba.includes("<b>caiu") && ba.includes("&lt;b&gt;caiu"), ba);
confere("avisos: lista vazia e erro explicam sem inventar", W.blocoAvisos({ ok: true, itens: [] }).includes("Nenhum aviso") && W.blocoAvisos({ ok: false, erro: "x" }).includes("x"));
W.reiniciarMemoria();
confere("avisos: 403 vira aviso de permissão", (await W.avisosCloudflare(E2, respAv({}, 403))).erro.includes("Notificações"));
W.reiniciarMemoria();
confere("avisos: sem token explica o que falta", (await W.avisosCloudflare({}, respAv({}))).erro.includes("não configurado"));
// O contêiner só aceita HTTP: o pedido repassado a ele usa http, o mesmo host e o caminho original.
{
  const vistos = [];
  const ctxDO = { storage: { put: async () => {}, get: async () => new Map() }, waitUntil() {},
    container: { running: true, monitor: async () => {}, setInactivityTimeout() {},
      getTcpPort: (porta) => ({ fetch: async (r, init) => { const u = typeof r === "string" ? r : r.url; if (typeof r !== "string") vistos.push({ porta, url: u, proto: r.headers.get("x-forwarded-proto"), metodo: r.method }); return new Response("ok", { headers: { "X-Studio-Copia": "2026-12-09" } }); } }) } };
  const co = new W.Continuidade(ctxDO, { ROTAS });
  const r = await co.fetch(new Request("https://finance.x.tech/painel?a=1", { method: "GET" }));
  const v = vistos[0] || {};
  confere("contêiner recebe o pedido em http, com o host e o caminho originais", r.status === 200 && v.porta === 8016 && v.url === "http://finance.x.tech/painel?a=1" && v.proto === "https", JSON.stringify(v));
}
// Fila da coleta do app Health: Mac fora -> guarda e responde 202; cron reenvia quando o Mac volta.
{
  const mem = new Map();
  const st = { async list({ prefix }) { return new Map([...mem].filter(([k]) => k.startsWith(prefix)).sort()); },
    async put(o) { for (const [k, v] of Object.entries(o)) mem.set(k, v); }, async delete(ks) { for (const k of ks) mem.delete(k); }, async get(k) { return mem.get(k); } };
  const co = new W.Continuidade({ storage: st, waitUntil() {}, container: {} }, { COLETA_HOST: "health.x.tech" });
  const cdo = { CONTAINER: { idFromName: (n) => n, get: () => co } };
  const E = { CONTINUIDADE: "1", ROTAS: JSON.stringify({ "health.x.tech": 8013 }), ...cdo };
  const tok = "Bearer sa_" + "a".repeat(30);
  const post = (corpo = '{"data":{}}', h = {}) => new Request("https://health.x.tech/api/app/v1/coletar", { method: "POST", headers: { "Content-Type": "application/json", Authorization: tok, ...h }, body: corpo });
  W.reiniciarMemoria(); macStatus = 200; macLanca = false;
  let r = await W.default.fetch(post(), E, ctx);
  confere("coleta com o Mac no ar vai direto ao Mac", (await r.text()) === "do mac" && mem.size === 0);
  W.reiniciarMemoria(); macLanca = true;
  r = await W.default.fetch(post('{"data":{"x":1}}'), E, ctx);
  const j = await r.json();
  confere("coleta com o Mac fora é guardada e responde 202", r.status === 202 && j.ok === true && j.enfileirado === true && mem.size >= 2);
  r = await W.default.fetch(new Request("https://health.x.tech/api/app/v1/coletar", { method: "POST", body: "{}" }), E, ctx);
  confere("coleta sem token de app não entra na fila", mem.size === 2 && r.status !== 202);
  const grande = "x".repeat(1000000);
  await W.default.fetch(post(grande), E, ctx);
  confere("envio grande é dividido em pedaços", [...mem.keys()].filter((k) => k.startsWith("fila:c:")).length >= 4);
  macLanca = true;
  confere("cron com o Mac fora mantém a fila", (await co.esvaziar()) === 0 && (await co.tamanhoFila()) === 2);
  macLanca = false; macStatus = 200;
  const vistos = [];
  const f0 = globalThis.fetch; globalThis.fetch = async (u, init) => { vistos.push({ u: String(u), corpo: init.body.length, re: new Headers(init.headers).get("X-Studio-Reenvio"), auth: new Headers(init.headers).get("authorization") }); return new Response("{}", { status: 200 }); };
  confere("cron com o Mac no ar reenvia tudo com o mesmo token e esvazia", (await co.esvaziar()) === 2 && vistos.length === 2 && vistos[0].u === "https://health.x.tech/api/app/v1/coletar" && vistos[0].re === "1" && vistos[0].auth === tok && vistos[1].corpo === 1000000 && mem.size === 0);
  globalThis.fetch = f0;
  macStatus = 200; macLanca = true; W.reiniciarMemoria();
  for (let i = 0; i < 52; i++) await co.enfileirar({}, "{}");
  confere("fila cheia recusa (50 itens)", (await co.tamanhoFila()) === 50);
  r = await W.default.fetch(post(), E, ctx);
  confere("fila cheia devolve indisponível, e o app guarda a janela", r.status === 503);
}
// App Controls com o Mac fora: a nuvem responde situação, continuidade e consumo; nunca 401; hashes publicados com a senha da continuidade.
{
  const mem = new Map();
  const st = { async list({ prefix }) { return new Map([...mem].filter(([k]) => k.startsWith(prefix))); }, async put(k, v) { if (typeof k === "object") for (const [a, b] of Object.entries(k)) mem.set(a, b); else mem.set(k, v); },
    async get(k) { return Array.isArray(k) ? new Map(k.filter((x) => mem.has(x)).map((x) => [x, mem.get(x)])) : mem.get(k); }, async delete() {} };
  const co = new W.Continuidade({ storage: st, waitUntil() {}, container: {} }, {});
  const E = { CONTINUIDADE: "1", ROTAS: "{}", PAINEL: "controls.x.tech", STUDIO_CONTINUIDADE_SENHA: "segredo-da-continuidade", CONTAINER: { idFromName: (n) => n, get: () => co },
    BUSCAR: async () => new Response("{}", { status: 404 }) };
  const token = "sa_" + "k".repeat(40);
  const hash = [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token)))].map((b) => b.toString(16).padStart(2, "0")).join("");
  const app = (sub, init = {}, tk = token) => new Request("https://controls.x.tech/api/app/v1/" + sub, { ...init, headers: { Authorization: "Bearer " + tk, ...(init.headers || {}) } });
  W.reiniciarMemoria(); macLanca = true;
  let r = await W.default.fetch(app("conta"), E, ctx);
  confere("Controls sem hashes publicados: 503 (nunca 401, para o app não apagar o login)", r.status === 503 && (await r.json()).ok === false);
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { method: "POST", headers: { "X-Studio-Senha": "errada" }, body: "{}" }), E, ctx);
  confere("publicar hashes com senha errada é recusado", r.status === 403);
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { method: "POST", headers: { "X-Studio-Senha": "segredo-da-continuidade" }, body: JSON.stringify({ tokens: { [hash]: { pessoa: "dono", servico: "controls", papel: "dono", quem: "Murilo", email: "a@b.c" } } }) }), E, ctx);
  confere("publicar hashes com a senha certa grava", r.status === 200 && (await r.json()).tokens === 1);
  r = await W.default.fetch(app("conta"), E, ctx);
  let j = await r.json();
  confere("conta: dono reconhecido e só as telas que a nuvem atende", r.status === 200 && j.papel === "dono" && j.nome === "Murilo" && j.telas.map((t) => t.chave).join() === "resumo,servicos" && r.headers.get("X-Studio-Modo") === "continuidade");
  r = await W.default.fetch(app("resumo"), E, ctx); j = await r.json();
  confere("resumo diz que o servidor principal está fora e que a nuvem atende em leitura", j.ok && j.no_ar === 0 && j.fora_do_ar.length === 1 && j.texto.includes("somente leitura"));
  r = await W.default.fetch(app("servicos"), E, ctx); j = await r.json();
  confere("serviços: Mac fora do ar e nuvem no ar", j.servicos.length === 2 && j.servicos[0].no_ar === false && j.servicos[1].no_ar === true);
  r = await W.default.fetch(app("nuvem"), E, ctx); j = await r.json();
  confere("nuvem: formato que o app espera, com o consumo explicado quando indisponível", j.ok && j.teto === 15 && Array.isArray(j.limites) && Array.isArray(j.consumo) && typeof j.consumo_erro === "string" && j.consumo_erro.length > 0 && j.ligado === true);
  r = await W.default.fetch(app("usuarios"), E, ctx);
  confere("o que depende do Mac responde 503 com motivo", r.status === 503 && (await r.json()).motivo.includes("fora do ar"));
  r = await W.default.fetch(app("conta", {}, "sa_" + "z".repeat(40)), E, ctx);
  confere("token desconhecido também recebe 503, não 401", r.status === 503);
  macLanca = false; W.reiniciarMemoria();
  r = await W.default.fetch(app("conta"), E, ctx);
  confere("com o Mac no ar a conta vem do Mac", (await r.text()) === "do mac");
}
// Fase 2: entrada, troca e saída de aparelhos do Controls pela nuvem (TOKENS_NUVEM=1).
{
  const mem = new Map();
  const st = { async list({ prefix }) { return new Map([...mem].filter(([k]) => k.startsWith(prefix))); }, async put(k, v) { if (typeof k === "object") for (const [a, b] of Object.entries(k)) mem.set(a, b); else mem.set(k, v); },
    async get(k) { return mem.get(k); }, async delete(k) { mem.delete(k); } };
  const co = new W.Continuidade({ storage: st, waitUntil() {}, container: {} }, {});
  const E = { CONTINUIDADE: "1", ROTAS: "{}", PAINEL: "controls.x.tech", TOKENS_NUVEM: "1", STUDIO_CONTINUIDADE_SENHA: "segredo-da-continuidade",
    STUDIO_CFACCESS_AUD: "aud1", STUDIO_CFACCESS_EQUIPE: "equipe", STUDIO_CFACCESS_EMAILS: "dono@x.tech", CONTAINER: { idFromName: (n) => n, get: () => co }, BUSCAR: buscaCerts };
  const comAccess = async (email) => new Request("https://controls.x.tech/app/entrar", { headers: { "Cf-Access-Jwt-Assertion": await jwt({ aud: ["aud1"], exp: futuro, email }) } });
  macLanca = false;
  let r = await W.default.fetch(new Request("https://controls.x.tech/app/entrar"), E, ctx);
  confere("entrada sem Access é recusada (403)", r.status === 403);
  r = await W.default.fetch(await comAccess("outro@x.tech"), E, ctx);
  confere("entrada de e-mail que não é dono é recusada", r.status === 403);
  r = await W.default.fetch(await comAccess("DONO@x.tech"), E, ctx);
  const loc = r.headers.get("Location") || "";
  const codigo = loc.split("codigo=")[1];
  confere("entrada do dono redireciona ao app com código de uso único", r.status === 302 && loc.startsWith("studiolibre://entrada?codigo=") && codigo.length > 20);
  const trocar = (c, a = "iPhone") => W.default.fetch(new Request("https://controls.x.tech/api/app/v1/trocar", { method: "POST", body: JSON.stringify({ codigo: c, aparelho: a }) }), E, ctx);
  r = await trocar("inventado");
  confere("troca com código inválido é 401 só na troca (não apaga login existente)", r.status === 401);
  r = await trocar(codigo, "iPhone do teste");
  let j = await r.json();
  confere("troca devolve token sa_ e grava só o hash", r.status === 200 && /^sa_[A-Za-z0-9_-]{20,}$/.test(j.token) && JSON.stringify([...mem.values()]).indexOf(j.token) < 0);
  const token = j.token;
  r = await trocar(codigo);
  confere("o código só vale uma vez", r.status === 401);
  const app = (sub, tk) => new Request("https://controls.x.tech/api/app/v1/" + sub, { headers: { Authorization: "Bearer " + tk } });
  macLanca = true; W.reiniciarMemoria();
  r = await W.default.fetch(app("conta", token), E, ctx); j = await r.json();
  confere("com o Mac parado, o token criado pela nuvem abre a conta", r.status === 200 && j.papel === "dono");
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { headers: { "X-Studio-Senha": "segredo-da-continuidade" } }), E, ctx); j = await r.json();
  confere("o Mac consegue baixar os hashes emitidos pela nuvem", r.status === 200 && Object.keys(j.tokens).length === 1 && j.revogados.length === 0);
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { headers: { "X-Studio-Senha": "errada" } }), E, ctx);
  confere("baixar hashes com senha errada é recusado", r.status === 403);
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { method: "POST", headers: { "X-Studio-Senha": "segredo-da-continuidade" }, body: JSON.stringify({ tokens: { [Object.keys(j.tokens)[0]]: { pessoa: "dono" }, h2: { pessoa: "dono", servico: "controls", papel: "dono" } } }) }), E, ctx);
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { headers: { "X-Studio-Senha": "segredo-da-continuidade" } }), E, ctx); j = await r.json();
  confere("o envio do Mac mescla: acrescenta o novo e não substitui o da nuvem", Object.keys(j.tokens).length === 2);
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/sair", { method: "POST", headers: { Authorization: "Bearer " + token } }), E, ctx);
  confere("sair revoga o token", r.status === 200);
  r = await W.default.fetch(app("conta", token), E, ctx);
  confere("token revogado deixa de valer (503 sem Mac: nunca 401 por engano)", r.status === 503);
  r = await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { headers: { "X-Studio-Senha": "segredo-da-continuidade" } }), E, ctx); j = await r.json();
  confere("o hash revogado fica na lista de revogados para o Mac apagar", j.revogados.length === 1 && Object.keys(j.tokens).length === 1);
  // Mac no ar que ainda não conhece o aparelho da nuvem: 401 do Mac vira 503; token desconhecido continua 401
  const tk2 = (await (await trocar((await (await W.default.fetch(await comAccess("dono@x.tech"), E, ctx)).headers.get("Location")).split("codigo=")[1])).json()).token;
  macLanca = false; W.reiniciarMemoria();
  const f1 = globalThis.fetch; globalThis.fetch = async () => new Response("{}", { status: 401 });
  r = await W.default.fetch(app("conta", tk2), E, ctx);
  confere("Mac no ar que ainda não sincronizou o aparelho novo: 503, nunca 401", r.status === 503);
  r = await W.default.fetch(app("conta", "sa_" + "q".repeat(40)), E, ctx);
  confere("token que ninguém conhece continua recebendo o 401 do Mac", r.status === 401);
  globalThis.fetch = f1;
  // interruptor desligado: o Mac volta a ser a fonte e as rotas vão ao Mac
  macLanca = false; W.reiniciarMemoria();
  r = await W.default.fetch(await comAccess("dono@x.tech"), { ...E, TOKENS_NUVEM: "0" }, ctx);
  const tx0 = await r.text(); confere("TOKENS_NUVEM=0 devolve a entrada ao Mac", tx0 === "do mac", r.status + " " + tx0.slice(0, 80));
}
// Entrada, troca e saída de aparelhos do Health pela nuvem (TOKENS_SAUDE_NUVEM=1): dono e convidado com o Health liberado.
{
  const mem = new Map();
  const st = { async list({ prefix }) { return new Map([...mem].filter(([k]) => k.startsWith(prefix))); }, async put(k, v) { if (typeof k === "object") for (const [a, b] of Object.entries(k)) mem.set(a, b); else mem.set(k, v); },
    async get(k) { return mem.get(k); }, async delete(k) { mem.delete(k); } };
  const co = new W.Continuidade({ storage: st, waitUntil() {}, container: {} }, {});
  const E = { CONTINUIDADE: "1", ROTAS: JSON.stringify({ "health.x.tech": "saude" }), TOKENS_SAUDE_NUVEM: "1",
    STUDIO_CFACCESS_AUD: "aud1", STUDIO_CFACCESS_EQUIPE: "equipe", STUDIO_CFACCESS_EMAILS: "dono@x.tech", STUDIO_CFACCESS_CONVIDADOS: "ana@x.tech=saude+jogos;beto@x.tech=jogos", CONTAINER: { idFromName: (n) => n, get: () => co }, BUSCAR: buscaCerts };
  const comAccess = async (email) => new Request("https://health.x.tech/app/entrar", { headers: { "Cf-Access-Jwt-Assertion": await jwt({ aud: ["aud1"], exp: futuro, email, name: "Ana Souza" }) } });
  const trocar = (c) => W.default.fetch(new Request("https://health.x.tech/api/app/v1/trocar", { method: "POST", body: JSON.stringify({ codigo: c, aparelho: "iPhone" }) }), E, ctx);
  macLanca = false;
  let r = await W.default.fetch(await comAccess("beto@x.tech"), E, ctx);
  confere("convidado sem o Health liberado é recusado", r.status === 403);
  r = await W.default.fetch(await comAccess("ana@x.tech"), E, ctx);
  let codigo = (r.headers.get("Location") || "").split("codigo=")[1];
  confere("convidado com o Health recebe o código", r.status === 302 && codigo && codigo.length > 20);
  let j = await (await trocar(codigo)).json();
  const hash = [...(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(j.token)).then((b) => new Uint8Array(b)))].map((x) => x.toString(16).padStart(2, "0")).join("");
  const reg = (await co.tokenSaude(hash));
  confere("o token do convidado é do Health, com pessoa própria e nome da conta", reg && reg.servico === "health" && /^p[0-9a-f]{12}$/.test(reg.pessoa) && reg.papel === "convidado" && reg.email === "ana@x.tech" && reg.quem === "Ana Souza");
  confere("o token do Health não abre o Controls", !(await co.tokenControls(hash)));
  r = await W.default.fetch(await comAccess("dono@x.tech"), E, ctx);
  j = await (await trocar((r.headers.get("Location") || "").split("codigo=")[1])).json();
  const h2 = [...(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(j.token)).then((b) => new Uint8Array(b)))].map((x) => x.toString(16).padStart(2, "0")).join("");
  confere("o dono entra como dono", (await co.tokenSaude(h2)).pessoa === "dono");
  r = await W.default.fetch(new Request("https://health.x.tech/api/app/v1/sair", { method: "POST", headers: { Authorization: "Bearer " + j.token } }), E, ctx);
  confere("sair revoga o token do Health", r.status === 200 && !(await co.tokenSaude(h2)));
  r = await W.default.fetch(await comAccess("dono@x.tech"), { ...E, TOKENS_SAUDE_NUVEM: "0" }, ctx);
  confere("TOKENS_SAUDE_NUVEM=0 devolve a entrada ao Mac", (await r.text()) === "do mac");
}
// Fase 3a: a coleta do Health é gravada no D1 pela nuvem (token de Health conhecido), em paralelo ao Mac.
{
  const mem = new Map();
  const st = { async list({ prefix }) { return new Map([...mem].filter(([k]) => k.startsWith(prefix))); }, async put(k, v) { if (typeof k === "object") for (const [a, b] of Object.entries(k)) mem.set(a, b); else mem.set(k, v); },
    async get(k) { return mem.get(k); }, async delete(k) { mem.delete(k); } };
  const co = new W.Continuidade({ storage: st, waitUntil() {}, container: {} }, {});
  const tk = "sa_" + "h".repeat(40), tkC = "sa_" + "c".repeat(40);
  const hx = async (t) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, "0")).join("");
  const diaria = new Map();
  const db = { prepare(sql) { return { sql, a: [], bind(...x) { this.a = x; return this; }, async all() { return { results: [] }; }, async run() { return {}; } }; },
    async batch(cs) { for (const c of cs) if (c.sql.startsWith("INSERT INTO saude_diaria")) diaria.set(c.a.slice(0, 3).join("|"), c.a[3]); return []; } };
  const E = { CONTINUIDADE: "1", ROTAS: JSON.stringify({ "health.x.tech": 8013 }), COLETA_HOST: "health.x.tech", SAUDE_D1: "1", SAUDE: db, STUDIO_CONTINUIDADE_SENHA: "segredo-da-continuidade", PAINEL: "controls.x.tech", CONTAINER: { idFromName: (n) => n, get: () => co } };
  await W.default.fetch(new Request("https://controls.x.tech/api/app/v1/nuvem/tokens", { method: "POST", headers: { "X-Studio-Senha": "segredo-da-continuidade" }, body: JSON.stringify({ tokens: { [await hx(tk)]: { pessoa: "ana", servico: "health" }, [await hx(tkC)]: { pessoa: "dono", servico: "controls", papel: "dono" } } }) }), { ...E, TOKENS_NUVEM: "0" }, ctx);
  const corpo = JSON.stringify({ data: { metrics: [{ name: "step_count", units: "count", data: [{ date: "2026-12-08 08:00:00 -0300", qty: 900 }] }] } });
  const coleta = (t) => new Request("https://health.x.tech/api/app/v1/coletar", { method: "POST", headers: { Authorization: "Bearer " + t, "Content-Type": "application/json" }, body: corpo });
  macLanca = true; W.reiniciarMemoria();
  let r = await W.default.fetch(coleta(tk), E, ctx), j = await r.json();
  confere("com o Mac fora: enfileira para o Mac e grava na nuvem (202 com registros)", r.status === 202 && j.enfileirado === true && j.nuvem === 1 && diaria.get("ana|2026-12-08|passos") === 900, JSON.stringify(j));
  r = await W.default.fetch(coleta(tkC), E, ctx); j = await r.json();
  confere("token de Controls não grava saúde", r.status === 202 && j.nuvem === undefined && diaria.size === 1);
  r = await W.default.fetch(coleta("sa_" + "z".repeat(40)), E, ctx); j = await r.json();
  confere("token desconhecido não grava", j.nuvem === undefined && diaria.size === 1);
  r = await W.default.fetch(coleta(tk), { ...E, SAUDE_D1: "0" }, ctx); j = await r.json();
  confere("SAUDE_D1=0 desliga a gravação na nuvem", j.nuvem === undefined);
  macLanca = false; W.reiniciarMemoria();
  r = await W.default.fetch(coleta(tk), E, ctx);
  confere("com o Mac no ar a resposta é a dele e a nuvem também recebe", (await r.text()) === "do mac" && diaria.get("ana|2026-12-08|passos") === 900);
  // Fase 3b: leitura do Health pela nuvem (relatórios e widget calculados do D1).
  const leitura = (chave, t2 = tk) => new Request("https://health.x.tech/api/app/v1/" + chave, { method: "GET", headers: { Authorization: "Bearer " + t2 } });
  macLanca = true; W.reiniciarMemoria();
  r = await W.default.fetch(leitura("sono?dias=30"), E, ctx); j = await r.json();
  confere("Mac fora: o relatório de sono vem da nuvem", r.status === 200 && j.ok && j.chave === "sono" && j.titulo === "Sono" && r.headers.get("X-Studio-Fonte") === "nuvem", r.status + " " + JSON.stringify(j).slice(0, 200));
  r = await W.default.fetch(leitura("widget"), E, ctx); j = await r.json();
  confere("Mac fora: o widget vem da nuvem", j.ok && j.noite.length === 7 && j.dia_atual.length === 3 && !!j.gerado);
  r = await W.default.fetch(leitura("sono", tkC), E, ctx);
  confere("token de Controls não lê saúde pela nuvem", r.headers.get("X-Studio-Fonte") !== "nuvem");
  r = await W.default.fetch(leitura("semana"), E, ctx);
  confere("relatório que a nuvem não calcula não é respondido por ela", r.headers.get("X-Studio-Fonte") !== "nuvem");
  r = await W.default.fetch(leitura("sono"), { ...E, SAUDE_D1: "0" }, ctx);
  confere("SAUDE_D1=0 desliga a leitura pela nuvem", r.headers.get("X-Studio-Fonte") !== "nuvem");
  macLanca = false; W.reiniciarMemoria();
  r = await W.default.fetch(leitura("sono"), E, ctx);
  confere("Mac no ar e SAUDE_LEITURA=0: a resposta é a do Mac", (await r.text()) === "do mac");
  r = await W.default.fetch(leitura("sono"), { ...E, SAUDE_LEITURA: "1" }, ctx); j = await r.json();
  confere("SAUDE_LEITURA=1: a nuvem responde primeiro, mesmo com o Mac no ar", j.ok && r.headers.get("X-Studio-Fonte") === "nuvem");
  // Fase 3c: registro do aparelho para notificações (a nuvem guarda o token e repassa ao Mac) e cron dos avisos.
  const gravadosAp = [];
  const dbAp = { prepare(sql) { return { sql, a: [], bind(...x) { this.a = x; return this; }, async all() { return { results: [] }; }, async run() { gravadosAp.push([sql.slice(0, 30), ...this.a]); return {}; } }; }, async batch() { return []; } };
  const EA = { ...E, SAUDE: dbAp };
  const aparelho = (t, corpoAp) => new Request("https://health.x.tech/api/app/v1/aparelho", { method: "POST", headers: { Authorization: "Bearer " + t, "Content-Type": "application/json" }, body: JSON.stringify(corpoAp) });
  const tokenPush = "c".repeat(64);
  macLanca = false; W.reiniciarMemoria();
  r = await W.default.fetch(aparelho(tk, { token: tokenPush }), EA, ctx);
  confere("aparelho: Mac no ar responde por si e a nuvem guarda o token", (await r.text()) === "do mac" && gravadosAp.some((g) => g[0].startsWith("INSERT INTO aparelhos") && g[1] === "ana" && g[2] === tokenPush));
  gravadosAp.length = 0; macLanca = true; W.reiniciarMemoria();
  r = await W.default.fetch(aparelho(tk, { token: tokenPush }), EA, ctx); j = await r.json();
  confere("aparelho: Mac fora, a nuvem responde ok e guarda o token", r.status === 200 && j.ok && j.nuvem === true && gravadosAp.some((g) => g[0].startsWith("INSERT INTO aparelhos")));
  gravadosAp.length = 0;
  await W.default.fetch(aparelho(tkC, { token: tokenPush }), EA, ctx);
  await W.default.fetch(aparelho("sa_" + "z".repeat(40), { token: tokenPush }), EA, ctx);
  confere("aparelho: token de Controls ou desconhecido não registra", !gravadosAp.length);
  confere("avisos pela nuvem: AVISOS_SAUDE=0 e SAUDE_D1=0 não rodam", (await W.avisosSaudeDaNuvem({ ...EA, AVISOS_SAUDE: "0" })) === null && (await W.avisosSaudeDaNuvem({ ...EA, SAUDE_D1: "0" })) === null);
  macLanca = false; W.reiniciarMemoria();
  confere("avisos pela nuvem: com o Mac no ar (modo fora) não rodam", (await W.avisosSaudeDaNuvem(EA)) === null);
  macLanca = true; W.reiniciarMemoria();
  confere("avisos pela nuvem: com o Mac fora rodam", (await W.avisosSaudeDaNuvem(EA, new Date("2026-12-14T15:00:00Z"))) !== null);
  // Migração do histórico: protegida por senha, grava em lotes e valida a pessoa.
  const horasD1 = new Map(), diaria2 = new Map();
  const db2 = { prepare(sql) { return { sql, a: [], bind(...x) { this.a = x; return this; } }; },
    async batch(cs) { for (const c of cs) { if (c.sql.startsWith("INSERT INTO saude_diaria")) diaria2.set(c.a.slice(0, 3).join("|"), c.a[3]); if (c.sql.startsWith("INSERT INTO saude_horas")) horasD1.set(c.a[0] + "|" + c.a[1], c.a[2]); } return []; } };
  const E2 = { ...E, SAUDE: db2 };
  const mig = (corpo2, senha = "segredo-da-continuidade") => new Request("https://controls.x.tech/api/app/v1/nuvem/saude", { method: "POST", headers: { "X-Studio-Senha": senha }, body: JSON.stringify(corpo2) });
  r = await W.default.fetch(mig({ pessoa: "ana", diaria: [{ dia: "2026-12-01", metrica: "passos", valor: 1000, unidade: "count" }, { dia: "ruim", metrica: "x", valor: 1 }], horas: { "2026-12-01|passos": { h: { 8: 500 }, dia: 500 } } }), E2, ctx); j = await r.json();
  confere("migração grava métricas válidas e horas", r.status === 200 && j.ok && j.diaria === 1 && j.horas === 1 && diaria2.get("ana|2026-12-01|passos") === 1000 && horasD1.get("ana|2026-12-01|passos") === '{"8":500}', JSON.stringify(j));
  r = await W.default.fetch(mig({ pessoa: "ana", diaria: [] }, "errada"), E2, ctx);
  confere("migração recusa senha errada", r.status === 403);
  r = await W.default.fetch(mig({ pessoa: "../x" }), E2, ctx);
  confere("migração recusa pessoa inválida", r.status === 400);
  r = await W.default.fetch(mig({ pessoa: "ana" }), { ...E2, SAUDE: undefined }, ctx);
  confere("migração sem banco responde 503", r.status === 503);
}
console.log(falhas ? `${falhas} falha(s)` : "Tudo certo.");
process.exit(falhas ? 1 : 0);

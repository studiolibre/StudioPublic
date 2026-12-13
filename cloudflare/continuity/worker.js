// StudioLibre Continuidade: Worker de entrada que mantém os sites no ar quando o Mac está fora (queda de energia, rede).
// Em condições normais só repassa a requisição ao Mac pelo túnel. Se o Mac não responde, liga o contêiner (Cloudflare Containers),
// que restaura a última cópia cifrada dos bancos e atende em modo SOMENTE LEITURA, com um aviso no topo de cada página.
// O contêiner dorme sozinho depois de um tempo sem uso, então só custa enquanto o Mac está fora.
//
// Ligações (bindings) e variáveis na Cloudflare (ver wrangler.jsonc):
//   CONTINUIDADE   variável: "1" liga o failover; "0" desliga (o Worker só repassa ao Mac): é o interruptor da fase.
//   ROTAS          variável JSON: nome do site -> porta dentro do contêiner.
//   CONTAINER      Durable Object com o contêiner (classe Continuidade).
//   Segredos repassados ao contêiner (wrangler secret put, lidos do .env por scripts/continuidade_nuvem.sh): ver SEGREDOS.
import { DurableObject } from "cloudflare:workers";
import { ingerir as ingerirSaude, migrar as migrarSaude } from "./saude_diaria.js";
import { ingerir as ingerirHae, migrar as migrarHae } from "./saude_hae.js";
import { contaDoToken, listarAvisosApp, enviarMensagem, ErroSuporte } from "./saude_conta.js";
import { CHAVES_NUVEM, responder as responderSaude } from "./saude_relatorios.js";
import { registrarAparelho } from "./gateway_push.js";
import { rodarAvisosSaude, nuvemAssume } from "./saude_avisos.js";

const FALHAS_DO_MAC = new Set([502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 530]);   // o que a Cloudflare devolve com o túnel fora
const ESPERA_MAC_MS = 4000;          // quanto esperar o Mac antes de considerar que caiu
const PAUSA_SONDA_MS = 30000;        // depois de uma queda, vai direto ao contêiner por 30 s antes de sondar o Mac de novo
const SEM_PROPAGAR = new Set(["/entrar", "/sair"]);   // únicos envios aceitos em modo somente leitura (login e logout; a sessão não grava no banco)
// Nomes (sem o prefixo STUDIO_) dos segredos do Worker, repassados ao contêiner.
const SEGREDOS = ["CONTINUIDADE_SENHA", "R2_ENDPOINT", "R2_BUCKET", "R2_KEY_ID", "R2_SECRET", "ACESSO_SENHA_HASH", "ACESSO_TOTP_SEGREDO", "ACESSO_SESSAO_HORAS",
  "CFACCESS_AUD", "CFACCESS_EMAILS", "CFACCESS_EQUIPE", "CFACCESS_CONVIDADOS"];
function seg(env, nome) { return env["STUDIO_" + nome] || ""; }
const PORTA_SAUDE = 8080;
// Fila da coleta do app Health: com o Mac fora, o envio fica guardado no Durable Object e é reenviado quando o Mac volta.
const ROTA_COLETA = "/api/app/v1/coletar";
const FILA = { itens: 50, bytes: 24 * 1024 * 1024, corpo: 8 * 1024 * 1024, ttlMs: 7 * 24 * 3600 * 1000, pedaco: 400000, espera: 20000 };
export const tokenDeApp = (request) => /^Bearer\s+sa_[A-Za-z0-9_-]{20,}$/.test(request.headers.get("Authorization") || "");

let foraAte = 0;   // por isolate: até quando pular a sonda ao Mac
let contatoGravadoEm = 0;   // por isolate: última vez que o contato com o Mac foi gravado (limita as gravações)
let pausaCache = { quando: 0, valor: false };   // por isolate: a pausa é lida do Durable Object no máximo a cada 30 s
export function reiniciarMemoria() { foraAte = 0; contatoGravadoEm = 0; pausaCache = { quando: 0, valor: false }; CERTS.quando = 0; CERTS.chaves = null; CONSUMO.quando = 0; CONSUMO.dados = null; AVISOS.quando = 0; AVISOS.dados = null; }   // para os testes
const GRAVAR_CONTATO_A_CADA_MS = 300000;
const CERTS = { quando: 0, chaves: null };
const CONSUMO = { quando: 0, dados: null };   // por isolate: o consumo do mês é consultado no máximo a cada 5 min
const AVISOS = { quando: 0, dados: null };
const TETO_MENSAL = 15;   // US$ por mês (regra do projeto)

const html = (corpo, status = 200) => new Response(corpo, { status, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

export function paginaIndisponivel(motivo) {
  return html(`<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>StudioLibre indisponível</title></head>`
    + `<body><main><h1>StudioLibre indisponível no momento</h1><p role="status">O servidor principal está fora do ar e o modo de continuidade ainda não ficou pronto. ${esc(motivo)}</p>`
    + `<p>Tente novamente em alguns minutos.</p></main></body></html>`, 503);
}

export function paginaSomenteLeitura() {
  return html(`<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Somente leitura - StudioLibre</title></head>`
    + `<body><main><h1>Alteração indisponível</h1><p role="alert">O StudioLibre está em modo de continuidade, somente para leitura. Esta ação ficará disponível quando o servidor principal voltar.</p>`
    + `<p><a href="/">Voltar ao início</a></p></main></body></html>`, 503);
}

export function aviso(copia) {
  let quando = "data indisponível";
  const d = new Date(copia);
  if (copia && !isNaN(d)) quando = d.toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short" });
  return `<div class="aviso" role="status">Modo de continuidade: o StudioLibre está atendendo pela nuvem enquanto o servidor principal está indisponível. `
    + `As páginas são somente para leitura e mostram os dados de ${esc(quando)}.</div>`;
}

const CSS = "body{font-family:-apple-system,system-ui,sans-serif;margin:0;background:#fff;color:#1a1a1a;line-height:1.5}main{max-width:44rem;margin:0 auto;padding:1.5rem}"
  + "a,button{color:#0b57d0;font:inherit}button{padding:.5rem 1rem;border:2px solid #0b57d0;background:#fff;border-radius:.4rem;cursor:pointer}"
  + "table{border-collapse:collapse}th,td{border:1px solid #888;padding:.3rem .6rem;text-align:left}caption{text-align:left;font-weight:bold}"
  + "a:focus-visible,button:focus-visible{outline:3px solid #b45309;outline-offset:2px}"
  + "@media(prefers-color-scheme:dark){body{background:#121212;color:#eee}a,button{color:#8ab4f8}button{background:#121212;border-color:#8ab4f8}}";

function pagina(titulo, corpo, status = 200) {
  return html(`<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">`
    + `<title>${esc(titulo)}</title><style>${CSS}</style></head><body><main><h1>${esc(titulo)}</h1>${corpo}</main></body></html>`, status);
}

const quandoTexto = (iso) => {
  const d = new Date(iso);
  return iso && !isNaN(d) ? d.toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short" }) : "";
};

// Página dos serviços que dependem do Mac (chat, lab, fluxos): informa a queda, o último contato e o que segue disponível em leitura.
export function paginaForaDoAr(nome, contato, leitura) {
  const q = quandoTexto(contato);
  const links = (leitura || []).map((h) => `<li><a href="https://${esc(h)}/">${esc(h)}</a></li>`).join("");
  return pagina(`${nome} indisponível no momento`,
    `<p role="status">O ${esc(nome)} depende do servidor principal, que está fora do ar${q ? `. Último contato: ${esc(q)}` : ""}. `
    + `Ele volta sozinho quando o servidor principal voltar.</p>`
    + (links ? `<h2>Disponível em modo somente leitura</h2><ul>${links}</ul>` : ""), 503);
}

function b64u(s) { s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) s += "="; return Uint8Array.from(atob(s), (c) => c.charCodeAt(0)); }

// Confere o token de identidade do Cloudflare Access (cabeçalho Cf-Access-Jwt-Assertion): assinatura RS256, validade e AUD. Sem configuração, recusa.
// Corpo (claims) do token do Access se a assinatura, a validade e o AUD conferem; senão null.
export async function payloadAccess(request, env, buscar = fetch) {
  const jwt = request.headers.get("Cf-Access-Jwt-Assertion") || "";
  const auds = String(seg(env, "CFACCESS_AUD")).split(",").map((a) => a.trim()).filter(Boolean);
  let equipe = String(seg(env, "CFACCESS_EQUIPE")).trim().toLowerCase();   // o mesmo nome do resto do Heimdall: a parte antes de .cloudflareaccess.com
  if (!jwt || !auds.length || !/^[a-z0-9][a-z0-9-]{0,62}(\.cloudflareaccess\.com)?$/.test(equipe)) return null;
  if (!equipe.includes(".")) equipe += ".cloudflareaccess.com";
  const partes = jwt.split(".");
  if (partes.length !== 3) return null;
  try {
    const cab = JSON.parse(new TextDecoder().decode(b64u(partes[0])));
    const corpo = JSON.parse(new TextDecoder().decode(b64u(partes[1])));
    if (cab.alg !== "RS256") return null;
    if (Date.now() - CERTS.quando > 3600000 || !CERTS.chaves) {
      const r = await buscar(`https://${equipe}/cdn-cgi/access/certs`);
      CERTS.chaves = (await r.json()).keys || [];
      CERTS.quando = Date.now();
    }
    const jwk = CERTS.chaves.find((k) => k.kid === cab.kid);
    if (!jwk) return null;
    const chave = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", chave, b64u(partes[2]), new TextEncoder().encode(partes[0] + "." + partes[1]));
    if (!ok) return null;
    const aud = Array.isArray(corpo.aud) ? corpo.aud : [corpo.aud];
    return aud.some((a) => auds.includes(a)) && typeof corpo.exp === "number" && corpo.exp * 1000 > Date.now() ? corpo : null;
  } catch (e) { return null; }
}

export async function verificarAccess(request, env, buscar = fetch) { return !!(await payloadAccess(request, env, buscar)); }

// Consumo do mês corrente (API de uso faturável da Cloudflare, beta). Usa um token SÓ de leitura (Faturamento: leitura), guardado como segredo do Worker
// e nunca repassado ao contêiner. Se a API não estiver liberada para a conta ou o token faltar, devolve o motivo em vez de inventar valor.
export async function consumoMes(env, buscar = fetch) {
  const token = seg(env, "CF_LEITURA_TOKEN"), conta = env.CLOUDFLARE_ACCOUNT_ID;
  if (!token || !conta) return { ok: false, erro: "Token de leitura de faturamento não configurado na nuvem." };
  if (CONSUMO.dados && Date.now() - CONSUMO.quando < 300000) return CONSUMO.dados;
  let dados;
  try {
    const r = await buscar(`https://api.cloudflare.com/client/v4/accounts/${conta}/billing/usage/paygo`, { headers: { Authorization: "Bearer " + token }, signal: AbortSignal.timeout(8000) });
    if (r.status === 403) dados = { ok: false, erro: "O token de leitura não tem a permissão Faturamento (leitura)." };
    else if (!r.ok) dados = { ok: false, erro: `A Cloudflare respondeu HTTP ${r.status} à consulta de consumo (a API ainda é beta e pode não estar liberada para a conta).` };
    else {
      const linhas = (await r.json()).result || [];
      const por = {};
      let total = 0;
      for (const l of linhas) { const c = Number(l.BilledCost) || 0; por[l.ServiceName || "Outros"] = (por[l.ServiceName || "Outros"] || 0) + c; total += c; }
      dados = { ok: true, total, itens: Object.entries(por).map(([servico, custo]) => ({ servico, custo })).sort((a, b) => b.custo - a.custo), teto: TETO_MENSAL };
    }
  } catch (e) { dados = { ok: false, erro: "Não consegui consultar o consumo agora." }; }
  CONSUMO.dados = dados; CONSUMO.quando = Date.now();
  return dados;
}

// Últimos avisos enviados pela Cloudflare à conta (histórico de notificações). Mesmo token de leitura (Conta, Notificações, Leitura).
export async function avisosCloudflare(env, buscar = fetch) {
  const token = seg(env, "CF_LEITURA_TOKEN"), conta = env.CLOUDFLARE_ACCOUNT_ID;
  if (!token || !conta) return { ok: false, erro: "Token de leitura não configurado na nuvem." };
  if (AVISOS.dados && Date.now() - AVISOS.quando < 300000) return AVISOS.dados;
  let dados;
  try {
    const r = await buscar(`https://api.cloudflare.com/client/v4/accounts/${conta}/alerting/v3/history?per_page=15`, { headers: { Authorization: "Bearer " + token }, signal: AbortSignal.timeout(8000) });
    if (r.status === 403) dados = { ok: false, erro: "O token de leitura não tem a permissão Notificações (leitura)." };
    else if (!r.ok) dados = { ok: false, erro: `A Cloudflare respondeu HTTP ${r.status} à consulta de avisos.` };
    else {
      const itens = ((await r.json()).result || []).map((l) => ({ quando: l.sent || "", nome: l.name || l.alert_type || "Aviso", texto: String(l.alert_body || l.description || "").slice(0, 300) }))
        .sort((a, b) => (a.quando < b.quando ? 1 : -1)).slice(0, 15);
      dados = { ok: true, itens };
    }
  } catch (e) { dados = { ok: false, erro: "Não consegui consultar os avisos agora." }; }
  AVISOS.dados = dados; AVISOS.quando = Date.now();
  return dados;
}

export function blocoAvisos(a) {
  if (!a || !a.ok) return `<h2>Avisos da Cloudflare</h2><p role="status">${esc((a && a.erro) || "Avisos indisponíveis.")}</p>`;
  if (!a.itens.length) return `<h2>Avisos da Cloudflare</h2><p role="status">Nenhum aviso nos últimos dias.</p>`;
  const linhas = a.itens.map((i) => `<tr><th scope="row">${esc(quandoTexto(i.quando) || i.quando)}</th><td>${esc(i.nome)}</td><td>${esc(i.texto)}</td></tr>`).join("");
  return `<h2>Avisos da Cloudflare</h2><table><caption>Últimos avisos enviados pela Cloudflare à conta</caption><thead><tr><th scope="col">Data</th><th scope="col">Aviso</th><th scope="col">Mensagem</th></tr></thead><tbody>${linhas}</tbody></table>`;
}

const usd = (n) => "US$ " + Number(n).toFixed(2).replace(".", ",");

export function blocoConsumo(c) {
  if (!c || !c.ok) return `<h2>Consumo do mês</h2><p role="status">${esc((c && c.erro) || "Consumo indisponível.")}</p>`;
  const linhas = c.itens.map((i) => `<tr><th scope="row">${esc(i.servico)}</th><td>${usd(i.custo)}</td></tr>`).join("");
  return `<h2>Consumo do mês</h2><p role="status">Total no mês: <strong>${usd(c.total)}</strong> de um teto de ${usd(c.teto)}${c.total >= c.teto * 0.8 ? ". Atenção: perto do teto" : ""}.</p>`
    + (linhas ? `<table><caption>Consumo faturável do mês por serviço</caption><thead><tr><th scope="col">Serviço</th><th scope="col">Valor</th></tr></thead><tbody>${linhas}</tbody></table>` : "<p>Nenhum consumo faturável até agora.</p>");
}

export function paginaPainel(estado, macNoAr, consumo, avisos) {
  const pausada = !!estado.pausa;
  return pagina("Nuvem do StudioLibre",
    `<p role="status">Servidor principal (Mac): <strong>${macNoAr ? "no ar" : "fora do ar"}</strong>. `
    + (estado.contato ? `Último contato: ${esc(quandoTexto(estado.contato))}. ` : "Nenhum contato registrado ainda. ")
    + (estado.copia ? `Última cópia de dados lida pela nuvem: ${esc(quandoTexto(estado.copia))}.` : "A nuvem ainda não leu nenhuma cópia nesta sessão.") + `</p>`
    + `<p role="status">Envios do app aguardando o servidor principal: <strong>${Number(estado.fila) || 0}</strong>.</p>`
    + `<h2>Continuidade</h2><p>Situação: <strong>${pausada ? "pausada" : "ativa"}</strong>. `
    + (pausada ? "Com a continuidade pausada, os sites só são repassados ao Mac e a nuvem não assume." : "Se o Mac cair, os sites de dados passam a ser atendidos pela nuvem, somente para leitura.") + `</p>`
    + `<form method="post" action="/continuidade/pausa"><input type="hidden" name="pausar" value="${pausada ? "0" : "1"}">`
    + `<button type="submit">${pausada ? "Retomar a continuidade" : "Pausar a continuidade"}</button></form>`
    + blocoConsumo(consumo) + blocoAvisos(avisos));
}

const sha256hex = async (t) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, "0")).join("");
function iguais(a, b) {   // comparação sem atalho pelo primeiro byte diferente
  a = String(a); b = String(b);
  let d = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) d |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return d === 0;
}
const json = (corpo, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Studio-Modo": "continuidade" } });

// Entrada do app Controls feita pela nuvem (TOKENS_NUVEM=1): o Access aprova, a nuvem gera o código e depois o token; o Mac consulta os hashes daqui.
const donosDoAccess = (env) => String(seg(env, "CFACCESS_EMAILS")).split(",").map((e) => e.trim().toLowerCase()).filter(Boolean);

export async function entradaApp(request, env) {
  const p = await payloadAccess(request, env, env.BUSCAR || fetch);
  const email = p && String(p.email || "").trim().toLowerCase();
  if (!email || !donosDoAccess(env).includes(email)) return new Response("Este acesso não está liberado para o Controls.", { status: 403, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  const codigo = await dono(env).criarCodigo(email);
  return new Response(null, { status: 302, headers: { Location: "studiolibre://entrada?codigo=" + codigo, "Cache-Control": "no-store" } });
}

// Entrada do app Studio Health pela nuvem (TOKENS_SAUDE_NUVEM=1): o Access aprova (dono ou convidado com o Health liberado), a nuvem gera o código e depois o token.
const convidadosDoAccess = (env) => {
  const r = {};
  for (const item of String(seg(env, "CFACCESS_CONVIDADOS")).split(";")) {
    const [e, sv] = item.split("=");
    if (e && sv) r[e.trim().toLowerCase()] = sv.split("+").map((x) => x.trim().toLowerCase());
  }
  return r;
};
export const idDaPessoa = async (email) => "p" + (await sha256hex("heimdall-pessoa-v1\0" + String(email).trim().toLowerCase())).slice(0, 12);

export async function entradaSaude(request, env) {
  const p = await payloadAccess(request, env, env.BUSCAR || fetch);
  const email = p && String(p.email || "").trim().toLowerCase();
  const negar = () => new Response("Este acesso não está liberado para o Studio Health.", { status: 403, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  if (!email) return negar();
  const ehDono = donosDoAccess(env).includes(email);
  if (!ehDono && !(convidadosDoAccess(env)[email] || []).includes("saude")) return negar();
  const codigo = await dono(env).criarCodigo(email, { servico: "health", pessoa: ehDono ? "dono" : await idDaPessoa(email), papel: ehDono ? "dono" : "convidado", quem: String(p.name || p.common_name || "").slice(0, 80) });
  return new Response(null, { status: 302, headers: { Location: "studiolibre://entrada?codigo=" + codigo, "Cache-Control": "no-store" } });
}

export async function trocarApp(request, env) {
  let c = {}; try { c = await request.json(); } catch (e) { /* corpo inválido */ }
  const aparelho = String(c.aparelho || "iPhone").replace(/[^\w .-]/g, "").slice(0, 40) || "iPhone";
  const token = await dono(env).trocarCodigo(String(c.codigo || "").slice(0, 100), aparelho);
  if (!token) return json({ ok: false, motivo: "código inválido ou vencido" }, 401);
  return json({ ok: true, token });
}

export async function sairApp(request, env) {
  const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
  if (m) await dono(env).revogarToken(await sha256hex(m[1]));
  return json({ ok: true });
}

// App Controls com o Mac fora do ar: a nuvem responde o que sabe (situação, continuidade, consumo, avisos). Nunca devolve 401: o app apaga o login nesse caso,
// e um aparelho novo pode ainda não ter chegado à nuvem. O resto depende do Mac e responde 503 com o motivo.
export async function controlsSemMac(request, env, estado, consumo, avisos) {
  const sub = new URL(request.url).pathname.slice("/api/app/v1".length).replace(/^\/+|\/+$/g, "");
  const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
  const reg = m ? await dono(env).tokenControls(await sha256hex(m[1])) : null;
  const SEM = "O servidor principal está fora do ar. Esta função volta quando ele voltar.";
  if (!reg) return json({ ok: false, motivo: SEM }, 503);
  if (request.method !== "GET") return json({ ok: false, motivo: SEM }, 503);
  const papel = reg.papel || (reg.pessoa === "dono" ? "dono" : "");
  const dono_ = papel === "dono";
  if (sub === "conta") {
    return json({ ok: true, nome: reg.quem || "Dono", email: reg.email || "", papel, papel_nome: dono_ ? "Dono" : papel,
      telas: [{ chave: "resumo", titulo: "Resumo" }, { chave: "servicos", titulo: "Serviços" }], acoes: dono_ ? ["nuvem.alterar"] : [] });
  }
  if (sub === "resumo") {
    return json({ ok: true, total: 1, no_ar: 0, fora_do_ar: ["Servidor principal"], desligados: [],
      texto: "Servidor principal fora do ar. A nuvem atende os produtos em modo somente leitura." + (estado.fila ? ` ${estado.fila} envio(s) do app aguardam o servidor.` : "") });
  }
  if (sub === "servicos") {
    return json({ ok: true, servicos: [
      { id: "mac", nome: "Servidor principal", no_ar: false, desligado: false, situacao: "Fora do ar", monitor: "", grupo: "Serviços", avisar: true },
      { id: "nuvem", nome: "Nuvem (modo de continuidade)", no_ar: true, desligado: false, situacao: "No ar, somente leitura", monitor: "", grupo: "Serviços", avisar: false }] });
  }
  if (sub === "nuvem" && dono_) {
    const c = consumo && consumo.ok ? consumo : null, a = avisos && avisos.ok ? avisos : null;
    return json({ ok: true, ligado: !estado.pausa,
      copia: estado.copia ? `Última cópia lida pela nuvem: ${quandoTexto(estado.copia)}. Envios do app aguardando: ${Number(estado.fila) || 0}.` : `A nuvem ainda não leu nenhuma cópia nesta sessão. Envios do app aguardando: ${Number(estado.fila) || 0}.`,
      teto: TETO_MENSAL, limites: [], limites_erro: "Os limites de gasto aparecem quando o servidor principal voltar.",
      consumo_total: c ? c.total : null, consumo: c ? c.itens.map((i) => ({ servico: i.servico, custo: i.custo })) : [], consumo_erro: c ? "" : String((consumo && consumo.erro) || "Sem dados."),
      avisos: a ? a.itens.map((i) => ({ quando: i.quando, nome: i.nome, texto: i.texto })) : [], avisos_erro: a ? "" : String((avisos && avisos.erro) || "Sem dados.") });
  }
  return json({ ok: false, motivo: SEM }, 503);
}

const dono = (env) => env.CONTAINER.get(env.CONTAINER.idFromName("principal"));
async function estadoNuvem(env) {
  try { return await dono(env).estadoNuvem(); } catch (e) { return {}; }
}

async function pausada(env) {
  if (Date.now() - pausaCache.quando < 30000) return pausaCache.valor;
  const e = await estadoNuvem(env);
  pausaCache = { quando: Date.now(), valor: !!e.pausa };
  return pausaCache.valor;
}

async function painel(request, env, macNoAr) {
  if (!(await verificarAccess(request, env, env.BUSCAR || fetch))) return pagina("Acesso negado", `<p role="alert">Esta página exige login pelo Cloudflare Access.</p>`, 403);
  const url = new URL(request.url);
  if (request.method === "POST" && url.pathname === "/continuidade/pausa") {
    const origem = request.headers.get("Origin");
    if (request.headers.get("Sec-Fetch-Site") === "cross-site" || (origem && new URL(origem).hostname !== url.hostname))
      return pagina("Pedido recusado", `<p role="alert">Origem não aceita.</p>`, 403);
    const valor = (await request.formData()).get("pausar") === "1";
    await dono(env).definirPausa(valor);
    pausaCache = { quando: Date.now(), valor };
    return Response.redirect(url.origin + "/continuidade", 303);
  }
  const buscar = env.BUSCAR || fetch;
  return paginaPainel(await estadoNuvem(env), macNoAr, await consumoMes(env, buscar), await avisosCloudflare(env, buscar));
}

// Grava a coleta do app no D1 (SAUDE_D1=1 e binding SAUDE) quando o token é de um aparelho do Health conhecido na nuvem. Devolve quantos registros ou null.
export async function gravarSaudeNaNuvem(request, env, corpo) {
  if (env.SAUDE_D1 !== "1" || !env.SAUDE) return null;
  try {
    const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
    const reg = m ? await dono(env).tokenSaude(await sha256hex(m[1])) : null;
    if (!reg) return null;
    const dado = JSON.parse(corpo);
    if (!dado || typeof dado !== "object" || Array.isArray(dado)) return null;
    const pessoa = String(reg.pessoa || "dono");
    const n = await ingerirSaude(env.SAUDE, pessoa, dado);
    try { await ingerirHae(env.SAUDE, pessoa, dado); } catch (e) { console.log("saúde na nuvem (treinos, ECG e eventos): " + String(e.message || e).slice(0, 160)); }
    return n;
  } catch (e) { console.log("saúde na nuvem: " + String(e.message || e).slice(0, 160)); return null; }
}

// Leitura do Health pela nuvem: hoje, tendências, sono, atividade, recuperação, coração, treinos e widget, calculados do D1 com as mesmas regras do Mac.
// SAUDE_LEITURA=1: a nuvem responde primeiro; senão só responde quando o Mac não responde. Chave de outro assunto ou token desconhecido: null (segue o fluxo normal).
export async function lerSaudeNuvem(request, env, url) {
  if (env.SAUDE_D1 !== "1" || !env.SAUDE || request.method !== "GET") return null;
  const chave = url.pathname.replace(/^\/api\/app\/v1\//, "");
  if (chave === url.pathname || !CHAVES_NUVEM.has(chave)) return null;
  try {
    const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
    const reg = m ? await dono(env).tokenSaude(await sha256hex(m[1])) : null;
    if (!reg) return null;
    const d = parseInt(url.searchParams.get("dias") || "30", 10);
    const r = await responderSaude(env.SAUDE, String(reg.pessoa || "dono"), chave, Number.isFinite(d) ? d : 30);
    return r ? new Response(JSON.stringify(r), { status: 200, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Studio-Fonte": "nuvem" } }) : null;
  } catch (e) { console.log("leitura de saúde na nuvem: " + String(e.message || e).slice(0, 160)); return null; }
}

// Modelo leve da nuvem para o app (Perguntar sem o Mac): o aparelho monta o contexto com os relatórios que tem e a nuvem só redige a resposta.
// O texto de sistema é fixo aqui (o app não escolhe), o tamanho é limitado e cada pessoa tem uma cota diária, dentro do teto de gasto do AI Gateway.
// Conta do app Health sem o Mac: quem é a pessoa, avisos já enviados e mensagem ao suporte (protocolo gravado no D1).
const ROTAS_CONTA = { "/api/app/v1/conta": "GET", "/api/app/v1/conta/avisos": "GET", "/api/app/v1/conta/ajuda": "POST" };
export async function contaDaNuvem(request, env) {
  const url = new URL(request.url);
  const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
  const reg = m && env.SAUDE ? await dono(env).tokenSaude(await sha256hex(m[1])) : null;
  if (!reg) return json({ ok: false, motivo: "Aparelho não reconhecido." }, 503);   // nunca 401: o app apagaria o login
  try {
    if (url.pathname === "/api/app/v1/conta") return json(contaDoToken(reg));
    const pessoa = String(reg.pessoa || "dono");
    if (url.pathname === "/api/app/v1/conta/avisos") return json(await listarAvisosApp(env.SAUDE, pessoa));
    let corpo; try { corpo = JSON.parse((await request.text()) || "{}"); } catch (e) { return json({ ok: false, motivo: "Pedido inválido." }, 400); }
    return json(await enviarMensagem(env.SAUDE, env, reg, corpo));
  } catch (e) {
    if (e instanceof ErroSuporte) return json({ ok: false, motivo: e.message }, 400);
    console.log("conta na nuvem: " + String(e.message || e).slice(0, 160));
    return json({ ok: false, motivo: "Não foi possível agora. Tente de novo em instantes." }, 503);
  }
}
const ROTA_MODELO = "/api/app/v1/modelo";
// Modelo único do Perguntar na nuvem (decisão do usuário em 11/12/2026): gpt-oss-120b, mais barato na saída e maior que o Llama 70B anterior.
const MODELO_LEVE = "@cf/openai/gpt-oss-120b";
export function textoDoModelo(r) {
  if (!r) return "";
  if (typeof r.response === "string" && r.response) return r.response.trim();
  const c = r.choices && r.choices[0] && r.choices[0].message && r.choices[0].message.content;
  if (typeof c === "string" && c) return c.trim();
  if (Array.isArray(r.output)) {   // formato de respostas: ignora o raciocínio, junta só as mensagens
    const t = r.output.filter((o) => o && o.type === "message").map((o) => (Array.isArray(o.content) ? o.content.map((x) => (x && x.text) || "").join("") : String(o.content || ""))).join("\n").trim();
    if (t) return t;
  }
  return "";
}
const SISTEMA_MODELO = "Você responde perguntas de uma pessoa sobre a própria saúde, em português do Brasil, de forma clara e curta, em linguagem simples. Para perguntas sobre os dados dela, use somente o CONTEXTO: nunca invente números, datas ou fatos que não estejam nele; se o contexto não tiver a resposta, diga que não encontrou nos dados. Para perguntas que pedem a explicação de um conceito ou de uma medida de saúde (por exemplo, o que é a variabilidade da frequência cardíaca e por que ela importa), explique com conhecimento geral confiável, sem citar números, faixas ou valores que não estejam no CONTEXTO, e depois, se o CONTEXTO trouxer o valor dela, diga como ele aparece nos dados. Não faça diagnóstico, não indique dose nem mude medicamento: quando for o caso, oriente conversar com o médico.";
// Interpretação de laudos e exames (decisão do usuário em 11/12/2026): só na nuvem, com o modelo grande, em linguagem simples, sempre com o aviso de que
// não é oficial nem diagnóstico. A explicação pode dizer o que os termos e os achados costumam significar e que perguntas levar ao médico.
const SISTEMA_INTERPRETAR = "Você ajuda uma pessoa a entender os próprios documentos de saúde (laudos, exames, relatórios), em português do Brasil, em linguagem simples e acolhedora. Use o CONTEXTO como fonte dos fatos do documento: nunca invente números, datas, nomes ou achados que não estejam nele. Explique o que cada termo, achado ou valor costuma significar, o que o conjunto do documento sugere em termos gerais, o que merece atenção e quais perguntas vale levar ao médico. Pode relacionar o documento com outros dados do CONTEXTO. Deixe claro o que o documento afirma e o que é explicação geral sua. Não dê diagnóstico, não afirme que a pessoa tem uma doença que o documento não afirma, não indique dose nem mude medicamento, e oriente conversar com o médico quando houver algo que mereça avaliação. Se o documento não estiver no CONTEXTO, diga isso. Quando a pergunta for sobre interação entre remédios, compare só os remédios das RECEITAS do CONTEXTO, diga em palavras simples por que cada combinação pode ser um problema, cite quem prescreveu cada remédio e oriente a perguntar a esses médicos ou a um farmacêutico; nunca mande parar, trocar ou ajustar a dose de nenhum remédio. Se não souber de interação conhecida, diga que isso não garante que ela não exista.";
const AVISO_INTERPRETAR = "\n\nAviso: esta explicação foi feita por inteligência artificial na nuvem. Ela não é oficial e não é um diagnóstico. Só o seu médico pode interpretar o documento no seu caso.";
export async function modeloDaNuvem(request, env) {
  const json_ = (o, st = 200) => new Response(JSON.stringify(o), { status: st, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  if (!env.AI) return json_({ ok: false, motivo: "O modelo da nuvem não está disponível agora." }, 503);
  const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
  const reg = m ? await dono(env).tokenSaude(await sha256hex(m[1])) : null;
  if (!reg) return json_({ ok: false, motivo: "Aparelho não reconhecido." }, 503);   // nunca 401: o app apagaria o login
  let corpo;
  try { corpo = JSON.parse(await request.text()); } catch (e) { return json_({ ok: false, motivo: "Pedido inválido." }, 400); }
  const pergunta = String((corpo && corpo.pergunta) || "").trim(), contexto = String((corpo && corpo.contexto) || "").trim();
  if (!pergunta || pergunta.length > 600 || !contexto || contexto.length > 24000) return json_({ ok: false, motivo: "A pergunta ou os dados enviados estão vazios ou grandes demais." }, 400);
  const limite = parseInt(env.MODELO_COTA_DIA || "40", 10);
  const dia = new Date(Date.now() - 3 * 3600_000).toISOString().slice(0, 10);
  if (!(await dono(env).usarCota(String(reg.pessoa || "dono"), dia, limite))) return json_({ ok: false, motivo: "O limite diário de perguntas pela nuvem foi atingido. Tente de novo amanhã." }, 429);
  try {
    const interpretar = corpo.modo === "interpretar";
    const r = await env.AI.run(interpretar ? (env.MODELO_INTERPRETAR || MODELO_LEVE) : MODELO_LEVE, { max_tokens: interpretar ? 3500 : 2200, temperature: 0.2, messages: [
      { role: "system", content: interpretar ? SISTEMA_INTERPRETAR : SISTEMA_MODELO }, { role: "user", content: `CONTEXTO:\n${contexto}\n\nPERGUNTA: ${pergunta}` }] }, { gateway: { id: "studiolibre" } });
    const texto = textoDoModelo(r);
    if (!texto) return json_({ ok: false, motivo: "O modelo não devolveu resposta. Tente de novo." }, 502);
    return json_({ ok: true, texto: interpretar ? texto + AVISO_INTERPRETAR : texto, fonte: "nuvem", modo: interpretar ? "interpretar" : "perguntar" });
  } catch (e) { console.log("modelo da nuvem: " + String(e.message || e).slice(0, 160)); return json_({ ok: false, motivo: "O modelo da nuvem não respondeu. Tente de novo em instantes." }, 502); }
}

// Registro do aparelho para notificações: a nuvem guarda o token (para os avisos com o Mac fora) e repassa ao Mac; sem resposta do Mac, a nuvem responde por ele.
const ROTA_APARELHO = "/api/app/v1/aparelho";
export async function aparelhoComNuvem(request, env) {
  const corpo = await request.clone().text();
  try {
    const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
    const reg = m && env.SAUDE ? await dono(env).tokenSaude(await sha256hex(m[1])) : null;
    if (reg && corpo.length <= 4096) await registrarAparelho(env.SAUDE, String(reg.pessoa || "dono"), JSON.parse(corpo));
  } catch (e) { console.log("aparelho na nuvem: " + String(e.message || e).slice(0, 160)); }
  if (Date.now() >= foraAte) {
    try {
      const r = await fetch(new Request(request.url, { method: "POST", headers: { "content-type": request.headers.get("content-type") || "application/json", authorization: request.headers.get("authorization") || "" }, body: corpo }), { signal: AbortSignal.timeout(ESPERA_MAC_MS) });
      if (!FALHAS_DO_MAC.has(r.status)) return r;
    } catch (e) { /* sem resposta: o Mac está fora */ }
    foraAte = Date.now() + PAUSA_SONDA_MS;
  }
  return new Response(JSON.stringify({ ok: true, nuvem: true }), { status: 200, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
}

// Coleta do app: repassa ao Mac; se ele não responde, guarda o envio e responde 202 (o app o considera entregue, o Mac valida o token ao receber).
export async function coletaComFila(request, env, ctx, marcarFora) {
  const corpo = await request.clone().text();
  if (!corpo || corpo.length > FILA.corpo) return fetch(request);
  const gravados = await gravarSaudeNaNuvem(request, env, corpo);   // dados na nuvem (D1) antes de qualquer repasse ao Mac
  const h = {};
  for (const n of ["content-type", "authorization"]) if (request.headers.get(n)) h[n] = request.headers.get(n);
  if (Date.now() >= foraAte) {
    try {
      const r = await fetch(new Request(request.url, { method: "POST", headers: h, body: corpo }), { signal: AbortSignal.timeout(FILA.espera) });
      if (!FALHAS_DO_MAC.has(r.status)) return r;
    } catch (e) { /* sem resposta: o Mac está fora */ }
    marcarFora();
  }
  let guardado = false, motivo = "A fila de envio está cheia.";
  try { guardado = await dono(env).enfileirar(h, corpo); } catch (e) { motivo = "A fila de envio não respondeu: " + String(e.message || e).slice(0, 160); }
  if (!guardado) return paginaIndisponivel(motivo);
  return new Response(JSON.stringify({ ok: true, enfileirado: true, ...(gravados !== null ? { nuvem: gravados } : {}) }), { status: 202, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
}

// Cron: com o Mac fora (sonda falhou e sem contato recente), a nuvem envia o resumo do dia e o alerta de saúde pelo app.
export async function avisosSaudeDaNuvem(env, agora = new Date()) {
  if (env.SAUDE_D1 !== "1" || !env.SAUDE || String(env.AVISOS_SAUDE || "fora") === "0") return null;
  try {
    let falhou = false;
    if (String(env.AVISOS_SAUDE || "fora") === "fora") {
      try { falhou = FALHAS_DO_MAC.has((await fetch(new Request(`https://${env.COLETA_HOST}/`, { method: "HEAD" }), { signal: AbortSignal.timeout(ESPERA_MAC_MS) })).status); } catch (e) { falhou = true; }
    }
    if (!nuvemAssume(env, falhou, (await estadoNuvem(env)).contato, agora)) return null;
    return await rodarAvisosSaude(env, agora, env.BUSCAR || fetch);
  } catch (e) { console.log("avisos de saúde da nuvem: " + String(e.message || e).slice(0, 160)); return null; }
}

export async function viaContainer(original, env, ctx) {
  const url = new URL(original.url);
  const leitura = original.method === "GET" || original.method === "HEAD";
  if (!leitura && !SEM_PROPAGAR.has(url.pathname)) return paginaSomenteLeitura();
  const id = env.CONTAINER.idFromName("principal");
  let resp;
  try {
    resp = await env.CONTAINER.get(id).fetch(original);
  } catch (e) {
    return paginaIndisponivel(String(e.message || e).slice(0, 120));
  }
  const copia = (resp.headers.get("X-Studio-Copia") || "");
  const tipo = resp.headers.get("Content-Type") || "";
  const saida = new Response(resp.body, resp);
  saida.headers.set("X-Studio-Modo", "continuidade");
  saida.headers.delete("X-Studio-Copia");
  if (!tipo.includes("text/html")) return saida;
  return new HTMLRewriter().on("body", { element(el) { el.prepend(aviso(copia), { html: true }); } }).transform(saida);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const host = url.hostname;
    const rotas = JSON.parse(env.ROTAS || "{}");
    const fora = JSON.parse(env.FORA || "{}");   // sites que dependem do Mac: nome do site -> nome para exibir
    const eDados = !!rotas[host], eFora = !!fora[host], ePainel = !!env.PAINEL && host === env.PAINEL;
    if (env.CONTINUIDADE !== "1" || !(eDados || eFora || ePainel)) return fetch(request);   // desligado ou site que não é do Heimdall: só repassa
    if (!ePainel && (await pausada(env))) return fetch(request);   // continuidade pausada pela página de controle
    const original = request.clone();   // o corpo só pode ser lido uma vez: guarda uma cópia para o contêiner
    if (ePainel && url.pathname.startsWith("/continuidade")) {   // caminho da nuvem: sempre atendido por aqui, com o Mac no ar ou não
      let noAr = false;
      try { noAr = !FALHAS_DO_MAC.has((await fetch(new Request(url.origin + "/", { method: "HEAD" }), { signal: AbortSignal.timeout(ESPERA_MAC_MS) })).status); } catch (e) { /* fora */ }
      return painel(original, env, noAr);
    }
    if (ePainel && request.method === "POST" && url.pathname === "/api/app/v1/nuvem/tokens") {   // o Mac publica os hashes dos aparelhos do Controls (senha da continuidade)
      if (!seg(env, "CONTINUIDADE_SENHA") || !iguais(request.headers.get("X-Studio-Senha") || "", seg(env, "CONTINUIDADE_SENHA"))) return json({ ok: false, motivo: "recusado" }, 403);
      let c; try { c = await request.json(); } catch (e) { return json({ ok: false, motivo: "corpo inválido" }, 400); }
      await dono(env).guardarTokens(c.tokens, env.TOKENS_NUVEM !== "1", c.revogar);
      return json({ ok: true, tokens: Object.keys(c.tokens || {}).length });
    }
    if (ePainel && request.method === "POST" && url.pathname === "/api/app/v1/nuvem/saude") {   // o Mac leva o histórico de saúde para o D1 (senha da continuidade)
      if (!seg(env, "CONTINUIDADE_SENHA") || !iguais(request.headers.get("X-Studio-Senha") || "", seg(env, "CONTINUIDADE_SENHA"))) return json({ ok: false, motivo: "recusado" }, 403);
      if (!env.SAUDE) return json({ ok: false, motivo: "sem banco de saúde" }, 503);
      let c = {}; try { c = await request.json(); } catch (e) { return json({ ok: false, motivo: "pedido inválido" }, 400); }
      const pessoa = String(c.pessoa || "").trim();
      if (!/^[A-Za-z0-9_-]{1,40}$/.test(pessoa)) return json({ ok: false, motivo: "pessoa inválida" }, 400);
      try { return json({ ok: true, ...(await migrarSaude(env.SAUDE, pessoa, c)), ...(await migrarHae(env.SAUDE, pessoa, c)) }); } catch (e) { return json({ ok: false, motivo: String(e.message || e).slice(0, 160) }, 500); }
    }
    if (ePainel && request.method === "GET" && url.pathname === "/api/app/v1/nuvem/tokens") {   // o Mac baixa os hashes criados pela nuvem
      if (!seg(env, "CONTINUIDADE_SENHA") || !iguais(request.headers.get("X-Studio-Senha") || "", seg(env, "CONTINUIDADE_SENHA"))) return json({ ok: false, motivo: "recusado" }, 403);
      return json({ ok: true, ...(await dono(env).exportarTokens()) });
    }
    if (ePainel && env.TOKENS_NUVEM === "1") {   // entrada, troca e saída de aparelhos do Controls pela nuvem
      if (request.method === "GET" && url.pathname === "/app/entrar") return entradaApp(request, env);
      if (request.method === "POST" && url.pathname === "/api/app/v1/trocar") return trocarApp(request, env);
      if (request.method === "POST" && url.pathname === "/api/app/v1/sair") return sairApp(request, env);
    }
    if (eDados && env.TOKENS_SAUDE_NUVEM === "1") {   // entrada, troca e saída de aparelhos do Health pela nuvem
      if (request.method === "GET" && url.pathname === "/app/entrar") return entradaSaude(request, env);
      if (request.method === "POST" && url.pathname === "/api/app/v1/trocar") return trocarApp(request, env);
      if (request.method === "POST" && url.pathname === "/api/app/v1/sair") return sairApp(request, env);
    }
    if (ePainel && request.method === "POST") return fetch(request);   // o resto é do Controls do Mac
    if (eDados && request.method === "POST" && url.pathname === ROTA_COLETA && tokenDeApp(request) && !request.headers.get("X-Studio-Reenvio")) return coletaComFila(request, env, ctx, () => { foraAte = Date.now() + PAUSA_SONDA_MS; });
    if (eDados && ROTAS_CONTA[url.pathname] === request.method && tokenDeApp(request) && env.SAUDE_D1 === "1") return contaDaNuvem(request, env);
    if (eDados && request.method === "POST" && url.pathname === ROTA_MODELO && tokenDeApp(request)) return modeloDaNuvem(request, env);
    if (eDados && request.method === "POST" && url.pathname === ROTA_APARELHO && tokenDeApp(request)) return aparelhoComNuvem(request, env);
    if (eDados && env.SAUDE_LEITURA === "1") { const r = await lerSaudeNuvem(request, env, url); if (r) return r; }   // a nuvem responde primeiro
    if (!ePainel || request.method === "GET" || request.method === "HEAD") {
      if (Date.now() >= foraAte) {
        try {
          const r = await fetch(request, { signal: AbortSignal.timeout(ESPERA_MAC_MS) });
          if (r.status === 401 && ePainel && env.TOKENS_NUVEM === "1" && url.pathname.startsWith("/api/app/v1/")) {
            // aparelho criado pela nuvem que o Mac ainda não conhece (a sincronização leva alguns minutos): nunca devolver 401, o app apagaria o login
            const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
            if (m && (await dono(env).tokenControls(await sha256hex(m[1])))) return json({ ok: false, motivo: "Aparelho novo ainda sincronizando com o servidor. Tente de novo em alguns minutos." }, 503);
          }
          if (r.status === 401 && eDados && env.TOKENS_SAUDE_NUVEM === "1" && url.pathname.startsWith("/api/app/v1/")) {
            // aparelho do Health criado pela nuvem que o Mac ainda não conhece: nunca devolver 401, o app apagaria o login
            const m = (request.headers.get("Authorization") || "").match(/^Bearer\s+(sa_[A-Za-z0-9_-]{20,})$/);
            if (m && (await dono(env).tokenSaude(await sha256hex(m[1])))) return json({ ok: false, motivo: "Aparelho novo ainda sincronizando com o servidor. Tente de novo em alguns minutos." }, 503);
          }
          if (!FALHAS_DO_MAC.has(r.status)) {
            if (Date.now() - contatoGravadoEm > GRAVAR_CONTATO_A_CADA_MS) {   // registra o último contato com o Mac, sem esperar
              contatoGravadoEm = Date.now();
              ctx.waitUntil((async () => { try { await env.CONTAINER.get(env.CONTAINER.idFromName("principal")).registrarContato(new Date().toISOString()); } catch (e) { /* sem registro */ } })());
            }
            return r;
          }
        } catch (e) { /* sem resposta: o Mac está fora */ }
        foraAte = Date.now() + PAUSA_SONDA_MS;
      }
    }
    if (ePainel && url.pathname.startsWith("/api/app/v1/")) {   // app Controls com o Mac fora
      const buscar = env.BUSCAR || fetch;
      return controlsSemMac(original, env, await estadoNuvem(env), await consumoMes(env, buscar), await avisosCloudflare(env, buscar));
    }
    if (eDados) { const r = await lerSaudeNuvem(request, env, url); if (r) return r; }   // Mac fora: a leitura do Health vem do D1
    if (ePainel) return painel(original, env, false);
    if (eFora) return paginaForaDoAr(fora[host], (await estadoNuvem(env)).contato, Object.keys(rotas));
    return viaContainer(original, env, ctx);
  },
  // Cron (5 em 5 minutos): reenvia ao Mac o que ficou na fila da coleta.
  async scheduled(event, env, ctx) {
    if (env.CONTINUIDADE !== "1") return;
    ctx.waitUntil(avisosSaudeDaNuvem(env));
    ctx.waitUntil(dono(env).esvaziar().then((n) => { if (n) console.log(`fila da coleta: ${n} envio(s) entregue(s) ao Mac`); }).catch((e) => console.log("fila da coleta: falha ao esvaziar: " + String(e.message || e))));
  },
};

export class Continuidade extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.env = env;
    this.pronto = null;
    this.copia = "";
  }

  // Estado guardado no Durable Object (leve: não liga o contêiner): último contato com o Mac, pausa da continuidade e data da última cópia lida.
  async registrarContato(iso) { await this.ctx.storage.put("contato", iso); }
  // Tokens do Controls. substituir=true (TOKENS_NUVEM=0): o Mac é a fonte e a cópia dele vale por inteiro. Senão a nuvem é a fonte: o que o Mac envia só entra se for novo e não revogado.
  async guardarTokens(tokens, substituir = true, revogar = []) {
    const novo = tokens && typeof tokens === "object" ? tokens : {};
    if (substituir) { await this.ctx.storage.put("tokens_controls", novo); return; }
    const atual = (await this.ctx.storage.get("tokens_controls")) || {};
    const rev = new Set((await this.ctx.storage.get("tokens_revogados")) || []);
    for (const h of Array.isArray(revogar) ? revogar : []) { delete atual[h]; rev.add(h); }
    for (const h of Object.keys(atual)) if (!atual[h].nuvem && !(h in novo)) delete atual[h];   // o Mac revogou um aparelho que ele mesmo criou
    for (const [h, r] of Object.entries(novo)) if (!(h in atual) && !rev.has(h)) atual[h] = r;
    await this.ctx.storage.put({ tokens_controls: atual, tokens_revogados: [...rev].slice(-200) });
  }
  // Cota diária de perguntas ao modelo da nuvem, por pessoa: devolve false quando acabou.
  async usarCota(pessoa, dia, limite) {
    const k = "cota_" + pessoa, c = (await this.ctx.storage.get(k)) || { dia: "", n: 0 };
    if (c.dia !== dia) { c.dia = dia; c.n = 0; }
    if (c.n >= limite) return false;
    c.n++; await this.ctx.storage.put(k, c); return true;
  }
  async exportarTokens() { return { tokens: (await this.ctx.storage.get("tokens_controls")) || {}, revogados: (await this.ctx.storage.get("tokens_revogados")) || [] }; }
  async criarCodigo(email, extra = {}) {
    const b = crypto.getRandomValues(new Uint8Array(24));
    const codigo = btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    await this.ctx.storage.put("codigo:" + codigo, { email, exp: Date.now() + 120000, ...extra });
    const velhos = await this.ctx.storage.list({ prefix: "codigo:" });
    for (const [k, v] of velhos) if (v.exp < Date.now()) await this.ctx.storage.delete(k);
    return codigo;
  }
  async trocarCodigo(codigo, aparelho) {
    const k = "codigo:" + codigo, reg = codigo ? await this.ctx.storage.get(k) : null;
    if (!reg) return null;
    await this.ctx.storage.delete(k);   // uso único
    if (reg.exp < Date.now()) return null;
    const b = crypto.getRandomValues(new Uint8Array(32));
    const token = "sa_" + btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    const hash = await sha256hex(token);
    const tokens = (await this.ctx.storage.get("tokens_controls")) || {};
    tokens[hash] = { pessoa: reg.pessoa || "dono", servico: reg.servico || "controls", papel: reg.papel || "dono", nome: aparelho, quem: reg.quem || "", email: reg.email, criado: Math.floor(Date.now() / 1000), nuvem: true };
    await this.ctx.storage.put("tokens_controls", tokens);
    return token;
  }
  async revogarToken(hash) {
    const tokens = (await this.ctx.storage.get("tokens_controls")) || {};
    delete tokens[hash];
    const rev = new Set((await this.ctx.storage.get("tokens_revogados")) || []);
    rev.add(hash);
    await this.ctx.storage.put({ tokens_controls: tokens, tokens_revogados: [...rev].slice(-200) });
  }
  async tokenControls(hash) { const t = (await this.ctx.storage.get("tokens_controls")) || {}; return t[hash] && t[hash].servico === "controls" ? t[hash] : null; }
  async tokenSaude(hash) { const t = (await this.ctx.storage.get("tokens_controls")) || {}; return t[hash] && t[hash].servico === "health" ? t[hash] : null; }
  async definirPausa(valor) { await this.ctx.storage.put("pausa", !!valor); }
  async estadoNuvem() {
    const m = await this.ctx.storage.get(["contato", "pausa", "copia"]);
    return { contato: m.get("contato") || "", pausa: !!m.get("pausa"), copia: m.get("copia") || "", fila: await this.tamanhoFila() };
  }

  // Fila da coleta: cada item = meta (cabeçalhos, tamanho, data) + pedaços do corpo, para respeitar o limite de valor do armazenamento.
  async enfileirar(headers, corpo) {
    const st = this.ctx.storage;
    const metas = await st.list({ prefix: "fila:m:" });
    let total = 0;
    for (const m of metas.values()) total += m.bytes || 0;
    if (metas.size >= FILA.itens || total + corpo.length > FILA.bytes) return false;
    const id = `${Date.now().toString().padStart(14, "0")}-${crypto.randomUUID().slice(0, 8)}`;
    const n = Math.ceil(corpo.length / FILA.pedaco);
    const grava = { ["fila:m:" + id]: { h: headers, n, bytes: corpo.length, em: Date.now() } };
    for (let i = 0; i < n; i++) grava[`fila:c:${id}:${i}`] = corpo.slice(i * FILA.pedaco, (i + 1) * FILA.pedaco);
    await st.put(grava);
    return true;
  }
  async tamanhoFila() { return (await this.ctx.storage.list({ prefix: "fila:m:" })).size; }
  async esvaziar() {
    const st = this.ctx.storage;
    const metas = await st.list({ prefix: "fila:m:" });
    const destino = "https://" + (this.env.COLETA_HOST || "health.studiolibre.io") + ROTA_COLETA;
    let enviados = 0;
    for (const [chave, meta] of metas) {
      const id = chave.slice("fila:m:".length);
      const apagar = async () => { const ks = [chave]; for (let i = 0; i < meta.n; i++) ks.push(`fila:c:${id}:${i}`); await st.delete(ks); };
      if (Date.now() - meta.em > FILA.ttlMs) { await apagar(); continue; }
      let corpo = "";
      for (let i = 0; i < meta.n; i++) corpo += (await st.get(`fila:c:${id}:${i}`)) || "";
      try {
        const h = new Headers(meta.h); h.set("X-Studio-Reenvio", "1");
        const r = await fetch(destino, { method: "POST", headers: h, body: corpo, signal: AbortSignal.timeout(FILA.espera) });
        if (FALHAS_DO_MAC.has(r.status)) break;   // o Mac continua fora: tenta de novo na próxima rodada
        await apagar();   // aceito, ou recusado de vez (token revogado, formato inválido): não adianta repetir
        enviados++;
      } catch (e) { break; }
    }
    return enviados;
  }

  segredos() {
    const e = {};
    for (const nome of SEGREDOS) { const v = seg(this.env, nome); if (v) e["STUDIO_" + nome] = v; }
    e.STUDIO_CONTINUIDADE_MODO = "1";
    e.STUDIO_APP_API = "1";   // os apps continuam lendo pela API de leitura com o Mac fora (as escritas seguem recusadas)
    return e;
  }

  iniciar() {
    const c = this.ctx.container;
    if (this.pronto && !c.running) this.pronto = null;   // o contêiner caiu depois de pronto: sobe de novo em vez de reaproveitar a promessa antiga
    if (this.pronto) return this.pronto;   // requisições simultâneas compartilham a mesma subida
    this.pronto = (async () => {
      const assinatura = JSON.stringify(this.segredos());
      if (c.running && (await this.ctx.storage.get("assinatura")) !== assinatura) {   // segredos ou configuração mudaram numa implantação nova: recria o contêiner para valerem
        try { await c.destroy(); } catch (e) { /* já parou */ }
      }
      if (!c.running) {
        await this.ctx.storage.put("assinatura", assinatura);
        c.start({ enableInternet: true, env: this.segredos() });   // imagem, tipo de instância e máximo vêm do wrangler.jsonc (política default)
        this.ctx.waitUntil(c.monitor().catch(() => {}).finally(() => { this.pronto = null; }));
      }
      c.setInactivityTimeout(Number(this.env.DORMIR_APOS_MS || 600000));   // dorme depois de 10 min sem uso
      let ultimo = "";
      for (let i = 0; i < 200; i++) {   // até cerca de 60 s
        try {
          const r = await c.getTcpPort(PORTA_SAUDE).fetch("http://container/health", { signal: AbortSignal.timeout(1000) });
          if (!r.ok) ultimo = (await r.text()).slice(0, 200);
          if (r.ok) {
            this.copia = (r.headers.get("X-Studio-Copia") || "");
            if (this.copia) await this.ctx.storage.put("copia", this.copia);
            return;
          }
        } catch (e) { /* ainda subindo */ }
        await new Promise((ok) => setTimeout(ok, 300));
      }
      throw new Error("O contêiner não respondeu a tempo." + (ultimo ? " Último estado: " + ultimo : ""));
    })();
    this.pronto.catch(() => { this.pronto = null; });
    return this.pronto;
  }

  async fetch(request) {
    const url = new URL(request.url);
    const porta = JSON.parse(this.env.ROTAS || "{}")[url.hostname];
    if (!porta) return new Response("Site desconhecido", { status: 404 });
    await this.iniciar();
    if (!this.ctx.container.running) { this.pronto = null; await this.iniciar(); }
    // O contêiner só aceita HTTP (sem TLS): refaz o pedido com o esquema http e o mesmo host, para o site ver o endereço que a pessoa usou.
    const interno = new Request(`http://${url.host}${url.pathname}${url.search}`, request);
    interno.headers.set("X-Forwarded-Proto", "https");
    const resp = await this.ctx.container.getTcpPort(porta).fetch(interno);
    const saida = new Response(resp.body, resp);
    saida.headers.set("X-Studio-Copia", this.copia);
    return saida;
  }
}

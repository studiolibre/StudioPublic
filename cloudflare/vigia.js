// StudioLibre Status: Worker da Cloudflare que roda de 2 em 2 minutos (cron) e confere, de fora de casa,
// se os endereços públicos do StudioLibre respondem. Avisa só quando algo cai ou volta, por e-mail e pelo app Controls (notificação da Apple).
// Quando o Mac dorme ou perde a rede, o túnel cai e a Cloudflare responde 5xx (530/502): é isso que ele detecta.
//
// Só vale sondar caminho que chega ao Mac sem o login do Access (política bypass): atrás do login a Cloudflare responde 302 sem consultar o Mac,
// e a conferência marcaria tudo como "ok" mesmo com o Mac desligado. Resposta do Access (302 para cloudflareaccess.com ou 401/403 do Access) conta como falha de configuração.
//
// Ligações (bindings) na Cloudflare:
//   ESTADO         KV   último estado de cada endereço (para avisar só nas mudanças) e a lista de aparelhos do app Controls
//   EMAIL          send_email   envia o aviso por e-mail (Email Routing ligado e destino verificado)
//   ALERTA_PARA    segredo: o e-mail que recebe o aviso (não fica no GitHub)
//   ALERTA_DE      texto: remetente no seu domínio, por exemplo vigia@studiolibre.io
//   APNS_KEY       segredo: chave .p8 do serviço de notificações da Apple (a mesma do servidor)
//   APNS_KEY_ID, APNS_TEAM_ID   texto: identificadores da chave e da equipe
//   SYNC_SEGREDO   segredo: senha da rota PUT /aparelhos (o servidor copia o token do aparelho) e da rota POST /teste
//   AVISO_APP      texto: "0" desliga o aviso pelo app (interruptor; só o e-mail continua)
import { EmailMessage } from "cloudflare:email";

const ALVOS = [
  ["Account", "https://account.studiolibre.io/api/app/v1/conta"],
  ["Controls", "https://controls.studiolibre.io/api/app/v1/conta"],
  ["Saúde", "https://health.studiolibre.io/api/app/v1/conta"],
  ["News", "https://news.studiolibre.io/rss"],
  ["Automações", "https://flows.studiolibre.io/webhook/studio-saude"],
];
const TOPICO = "io.studiolibre.controls";
const BATIMENTO_MS = 60 * 60 * 1000; // a hora da última conferência é regravada no máximo a cada 1 hora
const FALHAS_PARA_AVISAR = 2; // duas conferências seguidas (cerca de 4 minutos) para não avisar por um soluço
const MOTIVOS_TOKEN_INVALIDO = ["BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"];
const te = new TextEncoder();

async function conferir(url) {
  try {
    const r = await fetch(url, { redirect: "manual", signal: AbortSignal.timeout(10000), headers: { "User-Agent": "studiolibre-status" } });
    const local = r.headers.get("location") || "";
    if ((r.status >= 300 && r.status < 400 && /cloudflareaccess\.com/.test(local)) || (r.status === 403 && r.headers.get("cf-access-domain"))) {
      return { ok: false, detalhe: "caminho protegido pelo Access (sem bypass)" };
    }
    return r.status < 500 ? { ok: true, detalhe: String(r.status) } : { ok: false, detalhe: "HTTP " + r.status };
  } catch (e) {
    return { ok: false, detalhe: "sem resposta" };
  }
}

function mime(de, para, assunto, texto) {
  const id = crypto.randomUUID() + "@studiolibre.io";
  const b64 = btoa(unescape(encodeURIComponent(assunto)));
  return `From: StudioLibre Status <${de}>\r\nTo: ${para}\r\nSubject: =?UTF-8?B?${b64}?=\r\nMessage-ID: <${id}>\r\nDate: ${new Date().toUTCString()}\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n${btoa(unescape(encodeURIComponent(texto))).replace(/.{1,76}/g, "$&\r\n")}`;
}

async function avisarEmail(env, assunto, texto) {
  const de = env.ALERTA_DE, para = env.ALERTA_PARA;
  if (!de || !para || !env.EMAIL) return "sem e-mail configurado";
  await env.EMAIL.send(new EmailMessage(de, para, mime(de, para, assunto, texto)));
  return "ok";
}

function b64url(bytes) {
  let s = "";
  for (const b of new Uint8Array(bytes)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

// Token de autenticação do APNs (ES256). O WebCrypto já devolve a assinatura no formato r||s que o JWT pede.
async function jwtApns(env) {
  const pem = String(env.APNS_KEY).replace(/\\n/g, "\n").replace(/-----[^-]+-----/g, "").replace(/\s+/g, "");
  const der = Uint8Array.from(atob(pem), (c) => c.charCodeAt(0));
  const chave = await crypto.subtle.importKey("pkcs8", der, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const cab = b64url(te.encode(JSON.stringify({ alg: "ES256", kid: env.APNS_KEY_ID })));
  const corpo = b64url(te.encode(JSON.stringify({ iss: env.APNS_TEAM_ID, iat: Math.floor(Date.now() / 1000) })));
  const assinatura = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, chave, te.encode(`${cab}.${corpo}`));
  return `${cab}.${corpo}.${b64url(assinatura)}`;
}

async function aparelhosDoApp(env) {
  try { return JSON.parse((await env.ESTADO.get("aparelhos")) || "[]"); } catch (e) { return []; }
}

// Mesmo formato da notificação que o servidor envia: título, início do aviso, tela que o toque abre (destino) e nível de interrupção.
async function avisarApp(env, titulo, texto, nivel = "time-sensitive") {
  if (env.AVISO_APP === "0") return { desligado: true, codigos: [] };
  if (!env.APNS_KEY || !env.APNS_KEY_ID || !env.APNS_TEAM_ID) return { desligado: true, codigos: [] };
  const aparelhos = await aparelhosDoApp(env);
  if (!aparelhos.length) return { desligado: false, codigos: [] };
  const jwt = await jwtApns(env);
  const corpo = JSON.stringify({ aps: { alert: { title: titulo.slice(0, 120), body: texto.slice(0, 240) }, sound: "default", "interruption-level": nivel, "thread-id": "servicos" }, destino: "servicos" });
  const codigos = [], mantidos = [];
  for (const ap of aparelhos) {
    const host = ap.ambiente === "teste" ? "api.sandbox.push.apple.com" : "api.push.apple.com";
    let codigo = 0, motivo = "";
    try {
      const r = await fetch(`https://${host}/3/device/${ap.token}`, {
        method: "POST", signal: AbortSignal.timeout(10000), body: corpo,
        headers: { authorization: "bearer " + jwt, "apns-topic": TOPICO, "apns-push-type": "alert", "apns-priority": "10", "content-type": "application/json" },
      });
      codigo = r.status;
      if (codigo !== 200) { try { motivo = (await r.json()).reason || ""; } catch (e) { /* sem corpo */ } }
    } catch (e) { /* sem resposta da Apple: o aparelho fica na lista */ }
    codigos.push(codigo);
    const invalido = codigo === 410 || (codigo === 400 && MOTIVOS_TOKEN_INVALIDO.includes(motivo));
    if (!invalido) mantidos.push(ap);
  }
  if (mantidos.length !== aparelhos.length) await env.ESTADO.put("aparelhos", JSON.stringify(mantidos));
  return { desligado: false, codigos };
}

async function avisar(env, titulo, texto, nivel = "time-sensitive") {
  const [email, app] = await Promise.allSettled([avisarEmail(env, titulo, texto), avisarApp(env, titulo, texto, nivel)]);
  const resumo = { em: new Date(Date.now()).toISOString(), titulo, email: email.status === "fulfilled" ? email.value : "erro", app: app.status === "fulfilled" ? app.value.codigos : "erro" };
  await env.ESTADO.put("ultimo_aviso", JSON.stringify(resumo));
  return resumo;
}

async function rodar(env) {
  const antes = JSON.parse((await env.ESTADO.get("estado")) || "{}");
  const agora = {};
  const caiu = [], voltou = [];
  const resultados = await Promise.all(ALVOS.map(async ([nome, url]) => [nome, await conferir(url)]));
  for (const [nome, r] of resultados) {
    const a = antes[nome] || { falhas: 0, fora: false };
    if (r.ok) {
      if (a.fora) voltou.push(nome);
      agora[nome] = { falhas: 0, fora: false, detalhe: r.detalhe };
    } else {
      const falhas = a.falhas + 1;
      const fora = a.fora || falhas >= FALHAS_PARA_AVISAR;
      if (fora && !a.fora) caiu.push(`${nome} (${r.detalhe})`);
      agora[nome] = { falhas, fora, detalhe: r.detalhe };
    }
  }
  // O plano gratuito do KV permite 1.000 gravações por dia: só grava o estado quando muda e a hora da última conferência no máximo uma vez por hora.
  const novo = JSON.stringify(agora);
  if (novo !== JSON.stringify(antes)) await env.ESTADO.put("estado", novo);
  const ultima = await env.ESTADO.get("ultima");
  if (!ultima || Date.now() - Date.parse(ultima) >= BATIMENTO_MS) await env.ESTADO.put("ultima", new Date(Date.now()).toISOString());
  if (caiu.length) {
    const todos = Object.values(agora).every((e) => e.fora);
    const texto = todos
      ? "Nenhum serviço responde. O Mac pode estar desligado, sem rede ou com o túnel parado.\nNão responderam: " + caiu.join(", ") + "."
      : (caiu.length === 1 ? "Deixou de responder: " : "Deixaram de responder: ") + caiu.join(", ") + ".";
    await avisar(env, "Serviço fora do ar", texto, "time-sensitive");
  }
  if (voltou.length) await avisar(env, "Serviço voltou", "Voltaram a responder: " + voltou.join(", ") + ".", "active");
  return agora;
}

async function iguais(a, b) {
  const [x, y] = await Promise.all([crypto.subtle.digest("SHA-256", te.encode(String(a))), crypto.subtle.digest("SHA-256", te.encode(String(b)))]);
  const u = new Uint8Array(x), v = new Uint8Array(y);
  let d = 0;
  for (let i = 0; i < u.length; i++) d |= u[i] ^ v[i];
  return d === 0;
}

async function autorizado(req, env) {
  const cab = req.headers.get("authorization") || "";
  return !!env.SYNC_SEGREDO && cab.startsWith("Bearer ") && (await iguais(cab.slice(7), env.SYNC_SEGREDO));
}

function aparelhosValidos(lista) {
  if (!Array.isArray(lista) || lista.length > 5) return null;
  const saida = [];
  for (const x of lista) {
    const token = String((x && x.token) || "").trim().toLowerCase();
    if (!/^[0-9a-f]{32,200}$/.test(token)) return null;
    saida.push({ token, ambiente: x.ambiente === "teste" ? "teste" : "producao" });
  }
  return saida;
}

export default {
  async scheduled(evento, env, ctx) { ctx.waitUntil(rodar(env)); },
  async fetch(req, env) {
    const url = new URL(req.url);
    // O servidor copia para cá o token do aparelho do app Controls (para o aviso sair mesmo com o Mac fora do ar).
    if (url.pathname === "/aparelhos" && req.method === "PUT") {
      if (!(await autorizado(req, env))) return new Response("não autorizado", { status: 401 });
      let lista;
      try { lista = aparelhosValidos(await req.json()); } catch (e) { lista = null; }
      if (!lista) return new Response("lista inválida", { status: 400 });
      const novo = JSON.stringify(lista);
      if (novo !== ((await env.ESTADO.get("aparelhos")) || "[]")) await env.ESTADO.put("aparelhos", novo);
      return new Response(JSON.stringify({ aparelhos: lista.length }), { headers: { "Content-Type": "application/json" } });
    }
    // Aviso de prova: confere de ponta a ponta (chave, token e Apple) sem derrubar nenhum serviço.
    if (url.pathname === "/teste" && req.method === "POST") {
      if (!(await autorizado(req, env))) return new Response("não autorizado", { status: 401 });
      const resumo = await avisar(env, "Teste do vigia", "Aviso de prova do vigia da Cloudflare. Se você recebeu, a queda de um serviço também chega.", "active");
      return new Response(JSON.stringify(resumo), { headers: { "Content-Type": "application/json" } });
    }
    // Abrir o endereço do Worker mostra só o último estado (sem dados sensíveis).
    const estado = JSON.parse((await env.ESTADO.get("estado")) || "{}");
    const linhas = Object.entries(estado).map(([n, e]) => `${n}: ${e.fora ? "FORA" : "ok"} (${e.detalhe})`);
    return new Response(`StudioLibre Status\nÚltima conferência registrada (atualiza a cada hora, ou na hora se algo mudar): ${(await env.ESTADO.get("ultima")) || "nunca"}\n${linhas.join("\n")}\n`, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
  },
};

// Avisos do Health pela nuvem, para quando o Mac está fora do ar: resumo do dia e alerta de sinais fortes, por notificação do app (APNs).
// Usa a porta em JS das anomalias (saude_anomalias.js) sobre o D1. Interruptor AVISOS_SAUDE: "fora" (só quando a sonda ao Mac falha e o último contato tem mais de AVISOS_FORA_MIN minutos),
// "1" (sempre) ou "0" (desligado). O servidor do Mac continua sendo a fonte quando está no ar, para o mesmo aviso não vir duas vezes.
import { Leitor, diaLocal } from "./saude_relatorios.js";
import { registrarAvisoApp } from "./saude_conta.js";
import { analisar, montarResumo, inicio, motivoAlerta } from "./saude_anomalias.js";

const TOPICO = "io.studiolibre.studio";
const HORA_RESUMO = 7, HORA_FIM = 21;   // horário local (-03:00): aviso só de dia
const te = new TextEncoder();
const MOTIVOS_TOKEN_INVALIDO = ["BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"];
const b64url = (buf) => { let s = ""; for (const b of new Uint8Array(buf)) s += String.fromCharCode(b); return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); };

// Registra o token de notificação do aparelho da pessoa (mesmo corpo da rota do Mac: {token, ambiente?, acao?}). Devolve true se guardou ou removeu.
export async function registrarAparelho(db, pessoa, corpo, agora = new Date()) {
  const token = String((corpo && corpo.token) || "").trim().toLowerCase();
  if (!/^[0-9a-f]{32,200}$/.test(token) || !/^[A-Za-z0-9_-]{1,40}$/.test(pessoa)) return false;
  if (corpo.acao === "remover") { await db.prepare("DELETE FROM aparelhos WHERE token = ? AND pessoa = ?").bind(token, pessoa).run(); return true; }
  await db.prepare("DELETE FROM aparelhos WHERE token = ?").bind(token).run();   // um aparelho pertence a uma pessoa só
  await db.prepare("INSERT INTO aparelhos (pessoa, token, ambiente, em) VALUES (?, ?, ?, ?)").bind(pessoa, token, corpo.ambiente === "teste" ? "teste" : "producao", agora.toISOString()).run();
  await db.prepare("DELETE FROM aparelhos WHERE pessoa = ? AND token NOT IN (SELECT token FROM aparelhos WHERE pessoa = ? ORDER BY em DESC LIMIT 5)").bind(pessoa, pessoa).run();
  return true;
}

async function jwtApns(env) {
  const pem = String(env.APNS_KEY).replace(/\\n/g, "\n").replace(/-----[^-]+-----/g, "").replace(/\s+/g, "");
  const der = Uint8Array.from(atob(pem), (c) => c.charCodeAt(0));
  const chave = await crypto.subtle.importKey("pkcs8", der, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const cab = b64url(te.encode(JSON.stringify({ alg: "ES256", kid: env.APNS_KEY_ID })));
  const corpo = b64url(te.encode(JSON.stringify({ iss: env.APNS_TEAM_ID, iat: Math.floor(Date.now() / 1000) })));
  return `${cab}.${corpo}.${b64url(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, chave, te.encode(`${cab}.${corpo}`)))}`;
}

export { inicio };

// Envia a notificação a todos os aparelhos da pessoa. Devolve quantos aceitaram; tokens recusados pela Apple saem da lista.
export async function enviarPush(env, pessoa, { titulo, corpo, destino, nivel = "active", registrar = true }, buscar = fetch) {
  // O aviso fica sempre registrado na lista da pessoa: o Android, sem serviço de notificação da Apple, busca essa lista e avisa no aparelho.
  let registrado = false;
  if (registrar) { try { await registrarAvisoApp(env.SAUDE, pessoa, { titulo, corpo, destino }); registrado = true; } catch (e) { /* o registro é um extra do envio */ } }
  if (!env.APNS_KEY || !env.APNS_KEY_ID || !env.APNS_TEAM_ID) return { aceitos: 0, registrado, motivo: "sem chave do APNs" };
  const { results } = await env.SAUDE.prepare("SELECT token, ambiente FROM aparelhos WHERE pessoa = ?").bind(pessoa).all();
  if (!results || !results.length) return { aceitos: 0, registrado, motivo: "sem aparelho" };
  const jwt = await jwtApns(env);
  const payload = JSON.stringify({ aps: { alert: { title: titulo.slice(0, 120), body: corpo.slice(0, 240) }, sound: "default", "interruption-level": nivel, "thread-id": "saude" }, destino });
  let aceitos = 0;
  for (const ap of results) {
    const host = ap.ambiente === "teste" ? "api.sandbox.push.apple.com" : "api.push.apple.com";
    let codigo = 0, motivo = "";
    try {
      const r = await buscar(`https://${host}/3/device/${ap.token}`, { method: "POST", signal: AbortSignal.timeout(10000), body: payload,
        headers: { authorization: "bearer " + jwt, "apns-topic": TOPICO, "apns-push-type": "alert", "apns-priority": "10", "content-type": "application/json" } });
      codigo = r.status;
      if (codigo !== 200) { try { motivo = (await r.json()).reason || ""; } catch (e) { /* sem corpo */ } }
    } catch (e) { /* sem resposta da Apple: o aparelho fica na lista */ }
    if (codigo === 200) aceitos++;
    else if (codigo === 410 || (codigo === 400 && MOTIVOS_TOKEN_INVALIDO.includes(motivo))) await env.SAUDE.prepare("DELETE FROM aparelhos WHERE token = ?").bind(ap.token).run();
  }
  return { aceitos, registrado };
}

const horaLocal = (agora) => new Date(agora.getTime() - 180 * 60000).getUTCHours();
async function jaEnviado(db, pessoa, tipo, dia) { return !!(await db.prepare("SELECT 1 AS x FROM avisos_saude WHERE pessoa = ? AND tipo = ? AND dia = ?").bind(pessoa, tipo, dia).all()).results.length; }
async function marcar(db, pessoa, tipo, dia, agora) { await db.prepare("INSERT OR REPLACE INTO avisos_saude (pessoa, tipo, dia, em) VALUES (?, ?, ?, ?)").bind(pessoa, tipo, dia, agora.toISOString()).run(); }

// Guarda o aviso na lista da pessoa uma só vez por tipo e dia, mesmo que o envio ao aparelho precise ser repetido.
async function registrarUmaVez(db, pessoa, tipo, dia, agora, aviso) {
  if (await jaEnviado(db, pessoa, "lista_" + tipo, dia)) return;
  try { await registrarAvisoApp(db, pessoa, aviso, agora); await marcar(db, pessoa, "lista_" + tipo, dia, agora); } catch (e) { /* a lista é um extra do envio */ }
}

// Roda para cada pessoa com aparelho: resumo do dia (uma vez, a partir das 7h) e alerta (uma vez por dia) quando há sinal forte de sistema do corpo.
export async function rodarAvisosSaude(env, agora = new Date(), buscar = fetch) {
  const saida = {};
  const h = horaLocal(agora);
  if (h < HORA_RESUMO || h > HORA_FIM) return saida;
  const hoje = diaLocal(agora);
  // Quem tem aparelho da Apple registrado e quem tem dados recentes (Android): os dois recebem o aviso, cada um pelo seu caminho.
  const { results } = await env.SAUDE.prepare("SELECT pessoa FROM aparelhos UNION SELECT pessoa FROM saude_diaria WHERE dia >= ?").bind(new Date(agora.getTime() - 3 * 86400000).toISOString().slice(0, 10)).all();
  for (const { pessoa } of results || []) {
    try {
      const r = (saida[pessoa] = {});
      const L = new Leitor(env.SAUDE, pessoa, agora);
      if (!(await L.ler("SELECT 1 AS x FROM saude_diaria WHERE pessoa = ? AND dia >= ? LIMIT 1", L.atras(2))).length) { r.motivo = "sem dados recentes"; continue; }
      if (!(await jaEnviado(env.SAUDE, pessoa, "resumo", hoje))) {
        const texto = await montarResumo(L, hoje);
        const aviso = { titulo: "Saúde: resumo do dia", corpo: inicio(texto), destino: "resumo", nivel: "active" };
        await registrarUmaVez(env.SAUDE, pessoa, "resumo", hoje, agora, aviso);
        const e = await enviarPush(env, pessoa, { ...aviso, registrar: false }, buscar);
        r.resumo = e.aceitos;
        if (e.aceitos > 0 || e.motivo) await marcar(env.SAUDE, pessoa, "resumo", hoje, agora);   // sem aparelho da Apple não há o que repetir; com aparelho e falha temporária, tenta de novo
      }
      if (!(await jaEnviado(env.SAUDE, pessoa, "alerta", hoje))) {
        const a = await analisar(L, hoje);
        const motivo = motivoAlerta(a);
        if (motivo) {
          const aviso = { titulo: "Saúde: sinal fora do seu normal", corpo: inicio(motivo), destino: "alertas", nivel: "time-sensitive" };
          await registrarUmaVez(env.SAUDE, pessoa, "alerta", hoje, agora, aviso);
          const e = await enviarPush(env, pessoa, { ...aviso, registrar: false }, buscar);
          r.alerta = e.aceitos;
          if (e.aceitos > 0 || e.motivo) await marcar(env.SAUDE, pessoa, "alerta", hoje, agora);
        }
      }
    } catch (e) { console.log("avisos de saúde (" + pessoa + "): " + String(e.message || e).slice(0, 160)); }
  }
  return saida;
}

// Decide se a nuvem assume os avisos agora: "1" sempre, "0" nunca, "fora" quando a sonda ao Mac falhou agora e o último contato com ele é antigo (ou nunca houve).
export function nuvemAssume(env, sondaFalhou, contatoIso, agora = new Date()) {
  const modo = String(env.AVISOS_SAUDE || "fora");
  if (modo === "1") return true;
  if (modo !== "fora" || !sondaFalhou) return false;
  const t = Date.parse(contatoIso || "");
  return !Number.isFinite(t) || agora.getTime() - t > Number(env.AVISOS_FORA_MIN || 30) * 60000;
}

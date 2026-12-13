// Gateway de notificações (APNs) e lista de avisos do app: peça comum a todos os apps, que será do Core. Não conhece nenhum app além do tópico do aparelho.
import { registrarAvisoApp } from "./saude_conta.js";

const TOPICO = "io.studiolibre.studio";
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

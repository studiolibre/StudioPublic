// Conta do Studio Health pela nuvem (sem o Mac): quem é a pessoa, avisos já enviados e mensagem ao suporte com protocolo.
// Mesmas regras de studio_app_conta.py e studio_ajuda.py (assuntos, limites, protocolo e texto de confirmação).
export const ASSUNTOS = { duvida: "Dúvida de uso", problema: "Problema ou erro", sugestao: "Sugestão", dados: "Pedido sobre os meus dados (acesso, correção ou exclusão)", outro: "Outro assunto" };
export const MIN_MENSAGEM = 10, MAX_MENSAGEM = 4000, LIMITE_POR_HORA = 5, LIMITE_AVISOS = 100;
const EMAIL_AJUDA = "ajuda@studiolibre.io";

export function contaDoToken(reg) {
  const dono = (reg && reg.pessoa) === "dono";
  const daConta = (reg && reg.quem) || (dono ? "Dono" : "");
  return { ok: true, nome: daConta, nome_conta: daConta, email: (reg && reg.email) || "", papel: dono ? "dono" : "convidado", servicos: [] };
}

export async function registrarAvisoApp(db, pessoa, { titulo, corpo, destino }, agora = new Date()) {
  await db.prepare("INSERT INTO avisos_app (pessoa, quando, titulo, texto, destino) VALUES (?,?,?,?,?)").bind(pessoa, agora.toISOString(), String(titulo || "StudioLibre").slice(0, 120), String(corpo || "").slice(0, 240), String(destino || "").slice(0, 20)).run();
  await db.prepare("DELETE FROM avisos_app WHERE pessoa = ? AND id NOT IN (SELECT id FROM avisos_app WHERE pessoa = ? ORDER BY id DESC LIMIT ?)").bind(pessoa, pessoa, LIMITE_AVISOS).run();
}
export async function listarAvisosApp(db, pessoa) {
  const { results } = await db.prepare("SELECT id, quando, titulo, texto, destino FROM avisos_app WHERE pessoa = ? ORDER BY id DESC").bind(pessoa).all();
  return { ok: true, avisos: (results || []).map((r) => ({ id: r.id, quando: r.quando, titulo: r.titulo, texto: r.texto, destino: r.destino, url: "" })) };
}

const limpar = (t) => String(t || "").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").trim();
const hex6 = () => [...crypto.getRandomValues(new Uint8Array(3))].map((b) => b.toString(16).padStart(2, "0")).join("").toUpperCase();
export class ErroSuporte extends Error {}
export const mensagemDeConfirmacao = (protocolo, email, enviado) => `Mensagem recebida. Seu protocolo é ${protocolo}.` + (enviado ? ` Ela foi enviada ao suporte, que responde para ${email}.`
  : ` Ela foi registrada, mas o envio por e-mail não está ativo agora. Se for urgente, escreva para ${EMAIL_AJUDA} informando o protocolo.`);

// Grava a mensagem e tenta o e-mail (Cloudflare Email Sending) só se os segredos do suporte estiverem na nuvem. Sem eles a mensagem fica gravada, com protocolo.
export async function enviarMensagem(db, env, reg, corpo, agora = new Date(), buscar = fetch) {
  const assunto = String((corpo && corpo.assunto) || ""), m = limpar(corpo && corpo.mensagem);
  if (!(assunto in ASSUNTOS)) throw new ErroSuporte("Escolha um assunto da lista.");
  if (m.length < MIN_MENSAGEM) throw new ErroSuporte(`A mensagem precisa ter pelo menos ${MIN_MENSAGEM} caracteres.`);
  if (m.length > MAX_MENSAGEM) throw new ErroSuporte(`A mensagem pode ter no máximo ${MAX_MENSAGEM} caracteres.`);
  const pessoa = String((reg && reg.pessoa) || "dono"), email = (reg && reg.email) || "local", nome = (reg && reg.quem) || "";
  const desde = new Date(agora.getTime() - 3600_000).toISOString();
  const { results } = await db.prepare("SELECT COUNT(*) AS n FROM suporte_mensagens WHERE pessoa = ? AND em >= ?").bind(pessoa, desde).all();
  if (((results && results[0]) || {}).n >= LIMITE_POR_HORA) throw new ErroSuporte(`Você já enviou ${LIMITE_POR_HORA} mensagens na última hora. Aguarde um pouco para enviar outra.`);
  const protocolo = "HMD-" + agora.toISOString().slice(0, 10).replace(/-/g, "") + "-" + hex6();
  await db.prepare("INSERT INTO suporte_mensagens (protocolo, pessoa, em, email, nome, assunto, servico, mensagem) VALUES (?,?,?,?,?,?,?,?)").bind(protocolo, pessoa, agora.toISOString(), email, nome, assunto, "saude", m).run();
  let enviado = false, motivo = "";
  if (env.SUPORTE_TOKEN && env.SUPORTE_CONTA && env.SUPORTE_DE) {
    try {
      const dados = { to: env.SUPORTE_PARA || EMAIL_AJUDA, from: { address: env.SUPORTE_DE, name: "Equipe StudioLibre" }, subject: `[${protocolo}] ${ASSUNTOS[assunto]} - Saúde`,
        text: `Protocolo: ${protocolo}\nData: ${agora.toISOString()}\nDe: ${nome || "-"} <${email}>\nServiço: Saúde\nAssunto: ${ASSUNTOS[assunto]}\n\n${m}\n` };
      if (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) dados.reply_to = email;
      const r = await buscar(`https://api.cloudflare.com/client/v4/accounts/${env.SUPORTE_CONTA}/email/sending/send`, { method: "POST", signal: AbortSignal.timeout(15000),
        headers: { authorization: "Bearer " + env.SUPORTE_TOKEN, "content-type": "application/json" }, body: JSON.stringify(dados) });
      enviado = r.ok && !!((await r.json()).success);
      if (!enviado) motivo = "A Cloudflare não confirmou o envio (HTTP " + r.status + ").";
    } catch (e) { motivo = "Falha no envio: " + String(e.message || e).slice(0, 120); }
  } else motivo = "Envio desligado ou incompleto na nuvem.";
  await db.prepare("UPDATE suporte_mensagens SET estado = ?, motivo = ? WHERE protocolo = ?").bind(enviado ? "enviada" : "gravada_sem_envio", motivo, protocolo).run();
  return { ok: true, protocolo, enviado, texto: mensagemDeConfirmacao(protocolo, email, enviado) };
}

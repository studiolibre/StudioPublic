// Saúde pela nuvem (será do Health): gravação e leitura do D1, modelo da nuvem, entrada do app Health e avisos com o Mac fora.
import { ingerir as ingerirSaude } from "./saude_diaria.js";
import { ingerir as ingerirHae } from "./saude_hae.js";
import { CHAVES_NUVEM, responder as responderSaude } from "./saude_relatorios.js";
import { rodarAvisosSaude, nuvemAssume } from "./saude_avisos.js";
import { seg, sha256hex, donosDoAccess, dono, estadoNuvem, FALHAS_DO_MAC, ESPERA_MAC_MS } from "./gateway_util.js";
import { payloadAccess } from "./gateway_access.js";

// Entrada do app Studio Health pela nuvem (TOKENS_SAUDE_NUVEM=1): o Access aprova (dono ou convidado com o Health liberado), a nuvem gera o código e depois o token.
export const convidadosDoAccess = (env) => {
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
export const ROTA_MODELO = "/api/app/v1/modelo";
// Modelo único do Perguntar na nuvem (decisão do usuário em 11/12/2026): gpt-oss-120b, mais barato na saída e maior que o Llama 70B anterior.
export const MODELO_LEVE = "@cf/openai/gpt-oss-120b";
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
export const SISTEMA_MODELO = "Você responde perguntas de uma pessoa sobre a própria saúde, em português do Brasil, de forma clara e curta, em linguagem simples. Para perguntas sobre os dados dela, use somente o CONTEXTO: nunca invente números, datas ou fatos que não estejam nele; se o contexto não tiver a resposta, diga que não encontrou nos dados. Para perguntas que pedem a explicação de um conceito ou de uma medida de saúde (por exemplo, o que é a variabilidade da frequência cardíaca e por que ela importa), explique com conhecimento geral confiável, sem citar números, faixas ou valores que não estejam no CONTEXTO, e depois, se o CONTEXTO trouxer o valor dela, diga como ele aparece nos dados. Não faça diagnóstico, não indique dose nem mude medicamento: quando for o caso, oriente conversar com o médico.";
// Interpretação de laudos e exames (decisão do usuário em 11/12/2026): só na nuvem, com o modelo grande, em linguagem simples, sempre com o aviso de que
// não é oficial nem diagnóstico. A explicação pode dizer o que os termos e os achados costumam significar e que perguntas levar ao médico.
export const SISTEMA_INTERPRETAR = "Você ajuda uma pessoa a entender os próprios documentos de saúde (laudos, exames, relatórios), em português do Brasil, em linguagem simples e acolhedora. Use o CONTEXTO como fonte dos fatos do documento: nunca invente números, datas, nomes ou achados que não estejam nele. Explique o que cada termo, achado ou valor costuma significar, o que o conjunto do documento sugere em termos gerais, o que merece atenção e quais perguntas vale levar ao médico. Pode relacionar o documento com outros dados do CONTEXTO. Deixe claro o que o documento afirma e o que é explicação geral sua. Não dê diagnóstico, não afirme que a pessoa tem uma doença que o documento não afirma, não indique dose nem mude medicamento, e oriente conversar com o médico quando houver algo que mereça avaliação. Se o documento não estiver no CONTEXTO, diga isso. Quando a pergunta for sobre interação entre remédios, compare só os remédios das RECEITAS do CONTEXTO, diga em palavras simples por que cada combinação pode ser um problema, cite quem prescreveu cada remédio e oriente a perguntar a esses médicos ou a um farmacêutico; nunca mande parar, trocar ou ajustar a dose de nenhum remédio. Se não souber de interação conhecida, diga que isso não garante que ela não exista.";
export const AVISO_INTERPRETAR = "\n\nAviso: esta explicação foi feita por inteligência artificial na nuvem. Ela não é oficial e não é um diagnóstico. Só o seu médico pode interpretar o documento no seu caso.";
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

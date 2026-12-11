// Conferência dos documentos e prontuário de exames no Studio Health: porta de studio_exames.py (ler, resumir, confirmar, descartar, reabrir, editar e
// agrupar por categoria). Mesmas regras e mesmas respostas da API do app; roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.
import { Relogio, ErroRegistro, erro, ler, exec, arred, f1 } from "./saude_registros.js";
import { CATALOGO } from "./saude_catalogo.js";

export const txt = (v) => (v === undefined || v === null ? "" : String(v));
export class ErroExames extends ErroRegistro {}
const falha = (m) => { throw new ErroExames(m); };

// ------------------------------------------------------------------------------------------------ texto, números e datas
export const norm = (s) => txt(s).toLowerCase().normalize("NFKD").replace(/[^\x00-\x7f]/g, "").replace(/[^a-z0-9%/\s]/g, " ").replace(/\s+/g, " ").trim();
export const limpo = (s, tam = 70) => txt(s).replace(/[^\p{L}\p{N}_\s().,%/+\-ºª°µμ³²^<>≤≥:;=]/gu, " ").replace(/\s+/g, " ").trim().slice(0, tam);
export function num(t) {
  t = txt(t).trim();
  if (/^[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?$/.test(t)) return parseFloat(t.replace(/\./g, "").replace(",", "."));
  if (/^\d+(?:,\d+)?$/.test(t)) return parseFloat(t.replace(",", "."));
  if (/^\d+(?:\.\d+)?$/.test(t)) return parseFloat(t);
  throw new Error(t);
}
export const br = (dia) => (/^\d{4}-\d{2}-\d{2}$/.test(dia || "") ? `${dia.slice(8, 10)}/${dia.slice(5, 7)}/${dia.slice(0, 4)}` : (dia || "sem data"));
const dataValida = (v) => { const d = new Date(v + "T00:00:00Z"); return !isNaN(d) && d.toISOString().slice(0, 10) === v; };
export const g = (x) => parseFloat(Number(x).toPrecision(6)).toString();      // formato %g do Python

// ------------------------------------------------------------------------------------------------ catálogo
export const ANALITOS = CATALOGO.ANALITOS, POR_CHAVE = Object.fromEntries(ANALITOS.map((a) => [a[0], a]));
const SINONIMOS = ANALITOS.flatMap((a) => a[4].map((s) => [s, a[0]])).sort((x, y) => y[0].length - x[0].length);
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const SIN_RE = SINONIMOS.map(([s, k]) => [new RegExp("(?<![a-z0-9])" + esc(s) + "(?![a-z0-9])"), k]);
export function acharAnalito(nome) {
  const n = norm(nome);
  if (!n) return null;
  for (const [re, k] of SIN_RE) if (re.test(n)) return k;
  return null;
}
const LEUCO_BASE = ["neutrofilos", "eosinofilos", "basofilos", "linfocitos", "monocitos"];
const ajustarChave = (chave, valor, unidade) => (LEUCO_BASE.includes(chave) && ((unidade || "").includes("/") || (!unidade && valor > 100)) ? chave + "_abs" : chave);

// ------------------------------------------------------------------------------------------------ referências
const NUM = String.raw`\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?`;
export function parseRef(txt_) {
  const t = txt(txt_).toLowerCase().replace(/\s+/g, " ");
  const ranges = [...t.matchAll(new RegExp(`(${NUM})\\s*(?:a|à|até|ate|-|–|—)\\s*(${NUM})`, "g"))];
  let resto = t;
  for (const m of [...ranges].reverse()) resto = resto.slice(0, m.index) + " " + resto.slice(m.index + m[0].length);
  const baixos = [...resto.matchAll(new RegExp(`(?:>=?|≥|maior(?: ou igual)? (?:que|a)|superior(?: ou igual)? a|acima de|mais de)\\s*(${NUM})`, "g"))];
  const altos = [...resto.matchAll(new RegExp(`(?:<=?|≤|menor(?: ou igual)? (?:que|a)|inferior(?: ou igual)? a|abaixo de|até|ate)\\s*(${NUM})`, "g"))];
  if (ranges.length + baixos.length + altos.length !== 1) return [null, null];
  try {
    if (ranges.length) { const a = num(ranges[0][1]), b = num(ranges[0][2]); return a <= b ? [a, b] : [null, null]; }
    if (baixos.length) return [num(baixos[0][1]), null];
    return [null, num(altos[0][1])];
  } catch { return [null, null]; }
}
export function calcularSinal(valor, cmp, rmin, rmax) {
  if (rmin === null && rmax === null) return "";
  if (cmp === "<") { if (rmin !== null && valor <= rmin) return "abaixo"; return rmax !== null && valor <= rmax ? "dentro" : ""; }
  if (cmp === ">") { if (rmax !== null && valor >= rmax) return "acima"; return rmin !== null && rmax === null && valor >= rmin ? "dentro" : ""; }
  if (rmin !== null && valor < rmin) return "abaixo";
  if (rmax !== null && valor > rmax) return "acima";
  return "dentro";
}
function sinalVarios(valor, cmp, refs) {
  const sinais = new Set();
  for (const r of refs) { const [a, b] = parseRef(r); sinais.add(a !== null || b !== null ? calcularSinal(valor, cmp, a, b) : ""); }
  return sinais.size === 1 ? [...sinais][0] : "";
}
export const INICIO_REF = /^\s*(?:valor(?:es)?\s+de\s+refer[eê]ncia|refer[eê]ncia|ref\.?|desej[aá]vel|normal|valor\s+esperado)\s*[:\-]?\s*/i;

// Monta o resultado: [linha, null] ou [null, motivo] quando o valor é impossível ou ilegível.
export function montar(nomeOriginal, valorTexto, cmp, unidade, refTexto, fonte, alternativas = null, semSinal = false, refCalculo = null) {
  nomeOriginal = limpo(nomeOriginal, 70);
  let valor;
  try { valor = num(valorTexto); } catch { return [null, `valor ilegível: ${limpo(valorTexto, 20)}`]; }
  let chave = acharAnalito(nomeOriginal);
  chave = chave ? ajustarChave(chave, valor, unidade) : null;
  const cat = chave ? POR_CHAVE[chave] : null;
  if (cat && !(cat[5][0] <= valor && valor <= cat[5][1])) return [null, `${cat[1]}: ${limpo(valorTexto, 20)} é um valor impossível para este exame (erro de leitura?)`];
  if (!cat && unidade.trim() === "%" && valor > 100) return [null, `${limpo(nomeOriginal, 40)}: ${limpo(valorTexto, 20)} % é impossível (passa de 100 %; erro de leitura?)`];
  refTexto = limpo(txt(refTexto).replace(INICIO_REF, ""), 140);
  let [rmin, rmax] = parseRef(refCalculo !== null ? refCalculo.replace(INICIO_REF, "") : refTexto);
  cmp = ["<", "<=", "≤"].includes(cmp) ? "<" : [">", ">=", "≥"].includes(cmp) ? ">" : "";
  let sinal;
  if (semSinal) sinal = "";
  else if (alternativas && alternativas.length) { rmin = null; rmax = null; sinal = sinalVarios(valor, cmp, alternativas); }
  else sinal = calcularSinal(valor, cmp, rmin, rmax);
  return [{
    chave: chave || norm(nomeOriginal).replace(/ /g, "_").slice(0, 50), nome: cat ? cat[1] : nomeOriginal, nome_original: nomeOriginal,
    grupo: cat ? cat[2] : "Outros", valor, valor_texto: limpo(valorTexto, 20), comparador: cmp, unidade: limpo(unidade, 20), ref_texto: refTexto,
    ref_min: rmin, ref_max: rmax, sinal, catalogado: cat ? 1 : 0, fonte,
  }, null];
}

// ------------------------------------------------------------------------------------------------ resumos
export const TIPO_PT = { consulta: "consulta marcada", exame: "exame de laboratório", receita: "receita", encaminhamento: "encaminhamento", atestado: "atestado médico",
  laudo: "laudo de imagem ou procedimento", pedido: "pedido de exame", outro: "documento sem tipo identificado" };
const sinalPt = (s) => ({ abaixo: "abaixo da referência", acima: "acima da referência", dentro: "dentro da referência" }[s] || "sem faixa clara para comparar");
function linhaResultado(r) {
  const v = `${r.comparador || ""}${r.valor_texto}`.trim();
  const partes = [`${r.nome}: ${v}` + (r.unidade ? ` ${r.unidade}` : "")];
  partes.push(sinalPt(r.sinal));
  if (r.ref_texto) partes.push(`referência do laboratório: ${r.ref_texto}`);
  if (r.historico && r.historico.length) partes.push("valores anteriores no laudo: " + r.historico.map((h) => `${br(h.dia)} ${h.valor_texto}`).join(", "));
  return partes.join("; ");
}
function linhaAtestado(a) {
  const partes = ["Afastamento" + (a.dias ? ` de ${a.dias} dia(s)` : "")];
  if (a.inicio) partes.push(`a partir de ${br(a.inicio)}` + (a.fim ? ` até ${br(a.fim)}` : ""));
  partes.push(a.cid ? `CID ${a.cid}` + (a.cid_texto ? ` (${a.cid_texto})` : "") : "sem CID no documento");
  if (a.medico) partes.push(a.medico);
  return partes.join(", ") + ".";
}
function linhaLaudo(l) {
  let t = `${l.titulo || l.modalidade || "Laudo"}`;
  if (l.medico) t += `, ${l.medico}`;
  if (l.conclusao) t += ". Conclusão: " + l.conclusao;
  else if (l.achados) t += ". Sem conclusão escrita; análise: " + (l.achados.length <= 500 ? l.achados : l.achados.slice(0, 500).replace(/\s+\S*$/, "") + " (continua no documento)");
  else t += ". Conclusão: não encontrada no laudo";
  return t.replace(/\.+$/, "") + ".";
}
const jsonOu = (s, padrao) => { try { const v = JSON.parse(s || ""); return v === null || v === undefined ? padrao : v; } catch { return padrao; } };
async function docDe(db, p, id) {
  const r = await ler(db, "SELECT * FROM documentos_saude WHERE pessoa = ? AND id = ?", p, Number(id));
  if (!r.length) falha(`Não existe o documento ${id}.`);
  return r[0];
}
const LISTA_DO_TIPO = { exame: "resultados", receita: "receitas", encaminhamento: "encaminhamentos", consulta: "consultas", atestado: "atestados", laudo: "laudos", pedido: "pedidos" };
const LINHA_ITEM = {
  receita: (r) => `${r.medicamento}` + (r.dose ? `, ${r.dose}` : "") + (r.posologia ? `. ${r.posologia.replace(/\.+$/, "")}` : "") + (r.quantidade ? `. Quantidade: ${r.quantidade}` : ""),
  consulta: (c) => `Consulta em ${br(c.dia)}` + (c.hora ? ` às ${c.hora}` : "") + (c.especialidade ? `, ${c.especialidade}` : "") + (c.medico ? `, ${c.medico}` : ""),
  encaminhamento: (e) => `${e.especialidade}` + (e.motivo ? `. Motivo: ${e.motivo}` : "") + (e.cid ? `. CID ${e.cid}` : ""),
  atestado: linhaAtestado, laudo: linhaLaudo, pedido: (p_) => p_.exame + (p_.tuss ? ` (TUSS ${p_.tuss})` : ""),
};

export async function resumoDocumento(db, p, id) {      // versão do app (sem o comando do terminal)
  const d = await docDe(db, p, id);
  const ext = d.estado === "pendente" ? jsonOu(d.extraido, {}) : {};
  let cab = `Documento ${d.id}: ${TIPO_PT[d.tipo] || d.tipo}`;
  if (d.dia) cab += `, de ${br(d.dia)}`;
  if (d.emissor) cab += `, ${d.emissor}`;
  cab += `. Situação: ${d.estado}.`;
  const linhas = [cab];
  if (d.estado !== "pendente") {
    const n = (await ler(db, "SELECT COUNT(*) n FROM exames_resultados WHERE pessoa = ? AND documento_id = ?", p, d.id))[0].n;
    linhas.push(d.tipo === "exame" ? `${n} resultado(s) guardado(s).` : "Dados guardados nas tabelas.");
    return linhas.join("\n");
  }
  if (d.tipo === "exame") {
    const res = ext.resultados || [];
    const indexado = res.map((r, i) => [i + 1, r]);
    const fora = indexado.filter(([, r]) => ["abaixo", "acima"].includes(r.sinal)), dentro = indexado.filter(([, r]) => r.sinal === "dentro"), sem = indexado.filter(([, r]) => !r.sinal);
    linhas.push(`Li ${res.length} resultado(s).`);
    for (const [titulo, grupo] of [["Fora da referência", fora], ["Dentro da referência", dentro], ["Sem faixa clara para comparar", sem]])
      if (grupo.length) { linhas.push(`${titulo}:`); for (const [i, r] of grupo) linhas.push(`Item ${i}. ${linhaResultado(r)}.`); }
  } else if (d.tipo === "receita") {
    (ext.receitas || []).forEach((r, i) => linhas.push(`Item ${i + 1}. ${r.medicamento}` + (r.dose ? `, ${r.dose}` : "") + (r.posologia ? `. ${r.posologia.replace(/\.+$/, "")}` : "")
      + (r.quantidade ? `. Quantidade: ${r.quantidade}` : "") + (r.validade ? `. Validade ${br(r.validade)}` : "") + "."));
  } else if (d.tipo === "consulta") {
    (ext.consultas || []).forEach((c, i) => linhas.push(`Item ${i + 1}. Consulta em ${br(c.dia)}` + (c.hora ? ` às ${c.hora}` : "") + (c.especialidade ? `, ${c.especialidade}` : "")
      + (c.medico ? `, ${c.medico}` : "") + (c.local ? `, em ${c.local}` : "") + "."));
    linhas.push("Ao confirmar, a consulta vai para o Calendário como evento.");
  } else if (d.tipo === "encaminhamento") {
    (ext.encaminhamentos || []).forEach((e, i) => linhas.push(`Item ${i + 1}. ${e.especialidade}` + (e.motivo ? `. Motivo: ${e.motivo}` : "") + (e.cid ? `. CID ${e.cid}` : "") + "."));
  } else if (d.tipo === "atestado") (ext.atestados || []).forEach((a, i) => linhas.push(`Item ${i + 1}. ${linhaAtestado(a)}`));
  else if (d.tipo === "laudo") (ext.laudos || []).forEach((l, i) => linhas.push(`Item ${i + 1}. ${linhaLaudo(l)}`));
  else if (d.tipo === "pedido") (ext.pedidos || []).forEach((p_, i) => linhas.push(`Item ${i + 1}. ${p_.exame}` + (p_.tuss ? ` (TUSS ${p_.tuss})` : "") + "."));
  if ((ext.descartados || []).length) { linhas.push("Não incluí por não conseguir confirmar no texto:"); for (const x of ext.descartados.slice(0, 15)) linhas.push(`${x.texto}: ${x.motivo}.`); }
  for (const a of jsonOu(d.avisos, [])) linhas.push("Atenção: " + a);
  return linhas.join("\n");
}

function resumirNomes(nomes, limite = 2) {
  const vistos = [];
  for (let n of nomes) { n = txt(n).split(/\s+/).filter(Boolean).join(" "); if (n && !vistos.some((v) => v.toLowerCase() === n.toLowerCase())) vistos.push(n); }
  if (!vistos.length) return "";
  return vistos.slice(0, limite).join(", ") + (vistos.length > limite ? ` e mais ${vistos.length - limite}` : "");
}
export async function detalheDocumento(db, p, id) {
  const d = await docDe(db, p, id);
  const ext = d.estado !== "confirmado" ? jsonOu(d.extraido, {}) : {};
  const tipo = d.tipo, i = d.id;
  const pessoa = txt(d.emissor).replace(/\s*\((?:CRM|CRO|COREN|CREFITO|CRP)[^)]*\)/g, "").trim();
  const tab = async (sql, col) => (await ler(db, sql, p, i)).map((r) => r[col]);
  let base = "";
  if (tipo === "receita") {
    let nomes = (ext.receitas || []).map((r) => r.medicamento || ""); if (!nomes.length) nomes = await tab("SELECT medicamento FROM receitas WHERE pessoa = ? AND documento_id = ? ORDER BY id", "medicamento");
    base = resumirNomes(nomes.map((n) => n.replace(/\s*\(.*?\)\s*/g, " ").trim()));
  } else if (tipo === "encaminhamento") {
    let n = (ext.encaminhamentos || []).map((r) => r.especialidade || ""); if (!n.length) n = await tab("SELECT especialidade FROM encaminhamentos WHERE pessoa = ? AND documento_id = ? ORDER BY id", "especialidade");
    base = resumirNomes(n);
  } else if (tipo === "atestado") {
    let itens = ext.atestados || []; if (!itens.length) itens = await ler(db, "SELECT dias, inicio, fim FROM atestados WHERE pessoa = ? AND documento_id = ? ORDER BY id", p, i);
    const a = itens[0] || {};
    base = ((a.dias ? `${a.dias} dia(s)` : "") + (a.inicio && a.fim ? ` de ${br(a.inicio).slice(0, 5)} a ${br(a.fim).slice(0, 5)}` : "")).trim();
  } else if (tipo === "laudo") {
    let n = (ext.laudos || []).map((r) => r.titulo || r.modalidade || ""); if (!n.length) n = (await ler(db, "SELECT titulo, modalidade FROM laudos WHERE pessoa = ? AND documento_id = ? ORDER BY id", p, i)).map((r) => r.titulo || r.modalidade);
    base = resumirNomes(n, 1);
  } else if (tipo === "pedido") {
    let n = (ext.pedidos || []).map((r) => r.exame || ""); if (!n.length) n = await tab("SELECT exame FROM pedidos_exame WHERE pessoa = ? AND documento_id = ? ORDER BY id", "exame");
    base = resumirNomes(n);
  } else if (tipo === "consulta") {
    let itens = ext.consultas || []; if (!itens.length) itens = await ler(db, "SELECT dia, hora, medico, especialidade FROM consultas WHERE pessoa = ? AND documento_id = ? ORDER BY id", p, i);
    base = resumirNomes(itens.map((c) => c.especialidade || c.medico || ""), 1);
  } else if (tipo === "exame") {
    let grupos = (ext.resultados || []).map((r) => r.grupo || ""); if (!grupos.length) grupos = await tab("SELECT grupo FROM exames_resultados WHERE pessoa = ? AND documento_id = ? ORDER BY ordem, id", "grupo");
    const n = (ext.resultados || []).length || grupos.length;
    base = resumirNomes(grupos) || (n ? `${n} resultado(s)` : "");
    if (pessoa && base) return `${base}, ${pessoa}`.slice(0, 90);
  }
  if (["receita", "encaminhamento", "pedido"].includes(tipo) && pessoa && base) base += `, ${pessoa}`;
  return (base || pessoa).slice(0, 90);
}

const CAMPOS_EDITAVEIS = {
  exame: [["nome", "Nome do exame", "t"], ["valor_texto", "Valor", "t"], ["unidade", "Unidade", "t"], ["ref_texto", "Referência do laboratório", "t"]],
  receita: [["medicamento", "Medicamento", "t"], ["dose", "Dose", "t"], ["posologia", "Como tomar", "t"], ["quantidade", "Quantidade", "t"], ["validade", "Validade (AAAA-MM-DD)", "d"]],
  encaminhamento: [["especialidade", "Especialidade", "t"], ["motivo", "Motivo", "t"], ["cid", "CID", "t"], ["validade", "Validade (AAAA-MM-DD)", "d"]],
  consulta: [["dia", "Data (AAAA-MM-DD)", "d"], ["hora", "Hora (HH:MM)", "h"], ["especialidade", "Especialidade", "t"], ["medico", "Médico", "t"], ["local", "Local", "t"]],
  atestado: [["inicio", "Início (AAAA-MM-DD)", "d"], ["fim", "Fim (AAAA-MM-DD)", "d"], ["dias", "Dias de afastamento", "n"], ["cid", "CID", "t"], ["cid_texto", "Descrição do CID", "t"], ["medico", "Médico", "t"]],
  laudo: [["titulo", "Título", "t"], ["conclusao", "Conclusão", "t"], ["medico", "Médico", "t"]],
  pedido: [["exame", "Exame", "t"], ["tuss", "Código TUSS", "t"], ["medico", "Médico", "t"]],
};
const OBRIGATORIO = { exame: ["nome", "valor_texto"], receita: ["medicamento"], encaminhamento: ["especialidade"], consulta: ["dia"], atestado: [], laudo: [], pedido: ["exame"] };

export async function itensDoDocumento(db, p, id) {
  const d = await docDe(db, p, id);
  if (d.estado !== "pendente") return [];
  const ext = jsonOu(d.extraido, {});
  const lista = ext[LISTA_DO_TIPO[d.tipo] || ""] || [];
  const porImagem = !!ext.ocr;
  const saida = [];
  lista.forEach((it, k) => {
    let texto, grupo = "", aviso = "";
    if (d.tipo === "exame") {
      texto = linhaResultado(it); grupo = { abaixo: "Fora da referência", acima: "Fora da referência", dentro: "Dentro da referência" }[it.sinal] || "Sem faixa clara para comparar";
      aviso = !it.sinal ? "Sem faixa de referência clara; confira com o documento." : "";
    } else texto = LINHA_ITEM[d.tipo](it);
    if (!aviso && porImagem) aviso = "Lido de uma imagem; confira com o documento.";
    const campos = (CAMPOS_EDITAVEIS[d.tipo] || []).map(([c, r]) => ({ chave: c, rotulo: r, valor: it[c] === undefined || it[c] === null ? "" : String(it[c]) }));
    saida.push({ numero: k + 1, texto: texto.trim().replace(/\.+$/, "") + ".", grupo, aviso, campos });
  });
  if (d.tipo === "exame") { const o = { "Fora da referência": 0, "Sem faixa clara para comparar": 1, "Dentro da referência": 2 }; saida.sort((a, b) => (o[a.grupo] - o[b.grupo]) || (a.numero - b.numero)); }
  return saida;
}

// Resposta de GET conferir: o que aguarda conferência, o que foi descartado e o que já foi guardado. "aguardando" é a fila de leitura (arquivos recebidos e ainda não lidos).
export async function conferir(db, p, aguardando = []) {
  const pend = await ler(db, "SELECT id, tipo, arquivo, dia FROM documentos_saude WHERE pessoa = ? AND estado = 'pendente' ORDER BY id", p);
  const desc = await ler(db, "SELECT id, tipo, arquivo, dia FROM documentos_saude WHERE pessoa = ? AND estado = 'descartado' ORDER BY id DESC LIMIT 30", p);
  const conf = await ler(db, "SELECT id, tipo, arquivo, dia FROM documentos_saude WHERE pessoa = ? AND estado = 'confirmado' ORDER BY COALESCE(dia, '') DESC, id DESC LIMIT 500", p);
  const base = async (d) => ({ id: d.id, tipo: TIPO_PT[d.tipo] || d.tipo, dia: d.dia || "", arquivo: d.arquivo || "", detalhe: await detalheDocumento(db, p, d.id) });
  const documentos = [];
  for (const d of pend) documentos.push({ ...await base(d), resumo: await resumoDocumento(db, p, d.id), itens: await itensDoDocumento(db, p, d.id) });
  return { ok: true, aguardando, documentos, descartados: await Promise.all(desc.map(base)), confirmados: await Promise.all(conf.map(base)) };
}

// ------------------------------------------------------------------------------------------------ ações
export async function descartar(db, p, R, id) {
  const d = await docDe(db, p, id);
  if (d.estado === "confirmado") falha(`O documento ${id} já foi confirmado; para apagar os dados dele use o banco diretamente.`);
  await exec(db, "UPDATE documentos_saude SET estado='descartado', atualizado=? WHERE pessoa = ? AND id=?", R.stamp, p, d.id);
  return { id: d.id, estado: "descartado" };
}
// Reabrir um descartado que ainda tem a leitura guardada; sem ela o aparelho lê o arquivo de novo (quem chama passa `reler`).
export async function reabrir(db, p, R, id, reler = null) {
  const d = await docDe(db, p, id);
  if (d.estado !== "descartado") falha(`O documento ${id} não está descartado (situação: ${d.estado}).`);
  let ext = jsonOu(d.extraido, {});
  if (!ext.tipo) {
    if (!reler) falha(`O arquivo do documento ${id} não está mais guardado; envie o documento de novo.`);
    ext = await reler(d);
    await exec(db, "UPDATE documentos_saude SET tipo=?, dia=?, extraido=?, avisos=? WHERE pessoa = ? AND id=?", ext.tipo, ext.dia, JSON.stringify(ext), JSON.stringify(ext.avisos || []), p, d.id);
  }
  await exec(db, "UPDATE documentos_saude SET estado='pendente', atualizado=? WHERE pessoa = ? AND id=?", R.stamp, p, d.id);
  return { id: d.id, estado: "pendente" };
}

export async function confirmar(db, p, R, id, dia = "", sem = []) {
  const d = await docDe(db, p, id);
  if (d.estado !== "pendente") falha(`O documento ${id} já está ${d.estado}.`);
  const ext = jsonOu(d.extraido, {});
  dia = dia || d.dia;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dia || "")) falha("Falta a data do documento. Use: studio health --labs confirm ID --date AAAA-MM-DD");
  const fora = new Set(sem.map(Number));
  const chaveLista = LISTA_DO_TIPO[d.tipo];
  const todos = chaveLista ? (ext[chaveLista] || []) : [];
  const itens = todos.filter((_, k) => !fora.has(k + 1));
  const i = d.id, t = d.tipo;
  if (t === "exame") {
    const ordem = {};
    for (const r of itens) {
      ordem[r.chave] = (ordem[r.chave] || 0) + 1;
      await exec(db, "DELETE FROM exames_resultados WHERE pessoa = ? AND chave = ? AND dia = ? AND fonte = 'historico'", p, r.chave, dia);
      const ins = "INSERT INTO exames_resultados (pessoa, documento_id, dia, chave, nome, nome_original, grupo, valor, valor_texto, comparador, unidade, ref_texto, ref_min, ref_max, sinal, catalogado, fonte, ordem) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)";
      await exec(db, ins, p, i, dia, r.chave, r.nome, r.nome_original, r.grupo, r.valor, r.valor_texto, r.comparador, r.unidade, r.ref_texto, r.ref_min, r.ref_max, r.sinal, r.catalogado, r.fonte, ordem[r.chave]);
      for (const h of r.historico || []) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(h.dia || "") || h.dia === dia) continue;
        if ((await ler(db, "SELECT 1 FROM exames_resultados WHERE pessoa = ? AND chave = ? AND dia = ? LIMIT 1", p, r.chave, h.dia)).length) continue;
        ordem[r.chave] += 1;
        await exec(db, ins, p, i, h.dia, r.chave, r.nome, r.nome_original, r.grupo, h.valor, h.valor_texto, "", r.unidade, "", null, null, "", r.catalogado, "historico", ordem[r.chave]);
      }
    }
  } else if (t === "receita") {
    for (const r of itens) await exec(db, "INSERT OR IGNORE INTO receitas (pessoa, documento_id, dia, medicamento, dose, posologia, duracao, prescritor, validade, quantidade) VALUES (?,?,?,?,?,?,?,?,?,?)", p, i, dia, r.medicamento, r.dose, r.posologia, r.duracao || "", r.prescritor || "", r.validade || "", r.quantidade || "");
  } else if (t === "encaminhamento") {
    for (const r of itens) await exec(db, "INSERT OR IGNORE INTO encaminhamentos (pessoa, documento_id, dia, especialidade, motivo, prescritor, validade, cid) VALUES (?,?,?,?,?,?,?,?)", p, i, dia, r.especialidade, r.motivo, r.prescritor || "", r.validade || "", r.cid || "");
  } else if (t === "atestado") {
    for (const r of itens) await exec(db, "INSERT OR IGNORE INTO atestados (pessoa, documento_id, dia, inicio, fim, dias, cid, cid_texto, medico, observacao) VALUES (?,?,?,?,?,?,?,?,?,?)", p, i, dia, r.inicio || "", r.fim || "", r.dias ?? null, r.cid || "", r.cid_texto || "", r.medico || "", r.observacao || "");
  } else if (t === "laudo") {
    for (const r of itens) await exec(db, "INSERT OR IGNORE INTO laudos (pessoa, documento_id, dia, modalidade, titulo, conclusao, achados, medico) VALUES (?,?,?,?,?,?,?,?)", p, i, dia, r.modalidade || "", r.titulo || "", r.conclusao || "", r.achados || "", r.medico || "");
  } else if (t === "pedido") {
    for (const r of itens) await exec(db, "INSERT OR IGNORE INTO pedidos_exame (pessoa, documento_id, dia, exame, tuss, medico) VALUES (?,?,?,?,?,?)", p, i, dia, r.exame, r.tuss || "", r.medico || "");
  } else if (t === "consulta") {
    for (const r of itens) await exec(db, "INSERT OR IGNORE INTO consultas (pessoa, documento_id, dia, hora, medico, especialidade, local) VALUES (?,?,?,?,?,?,?)", p, i, r.dia, r.hora, r.medico, r.especialidade, r.local);
  }
  await exec(db, "UPDATE documentos_saude SET estado='confirmado', dia=?, extraido='{}', atualizado=?, confirmado_em=? WHERE pessoa = ? AND id=?", dia, R.stamp, R.stamp, p, i);
  return { id: i, tipo: t, sugestoes: 0, guardados: itens.length, deixados_de_fora: todos.length - itens.length, dia };
}

export async function editarItem(db, p, R, id, numero, campos) {
  const d = await docDe(db, p, id);
  if (d.estado !== "pendente") falha(`O documento ${id} já está ${d.estado}.`);
  const chaveLista = LISTA_DO_TIPO[d.tipo];
  const ext = jsonOu(d.extraido, {});
  const lista = chaveLista ? (ext[chaveLista] || []) : [];
  numero = Math.trunc(Number(numero));
  if (!(numero >= 1 && numero <= lista.length)) falha("Item inexistente.");
  let item = { ...lista[numero - 1] };
  const permitidos = Object.fromEntries((CAMPOS_EDITAVEIS[d.tipo] || []).map(([k, r, f]) => [k, [r, f]]));
  const novo = {};
  for (const [k, v0] of Object.entries(campos || {})) {
    if (!(k in permitidos)) continue;
    const [rotulo, fmt] = permitidos[k];
    let v = txt(v0).replace(/\s+/g, " ").trim().slice(0, 300);
    if (fmt === "d" && v && !(/^\d{4}-\d{2}-\d{2}$/.test(v) && dataValida(v))) falha(`${rotulo.split(" (")[0]}: use o formato AAAA-MM-DD, por exemplo 2026-12-31.`);
    if (fmt === "h" && v && !/^([01]\d|2[0-3]):[0-5]\d$/.test(v)) falha("Hora: use o formato HH:MM, por exemplo 14:30.");
    if (fmt === "n") { if (v && !(/^\d+$/.test(v) && Number(v) >= 1 && Number(v) <= 730)) falha(`${rotulo}: informe um número de dias entre 1 e 730.`); v = v ? Number(v) : null; }
    novo[k] = v;
  }
  for (const k of OBRIGATORIO[d.tipo] || []) if (k in novo && !novo[k]) falha(`Falta preencher: ${permitidos[k][0].toLowerCase()}.`);
  if (d.tipo === "exame") {
    const [r, motivo] = montar(novo.nome ?? item.nome_original, novo.valor_texto ?? item.valor_texto, item.comparador || "", novo.unidade ?? item.unidade, novo.ref_texto ?? item.ref_texto, item.fonte || "laudo");
    if (motivo) falha(motivo.slice(0, 200));
    r.historico = item.historico || []; item = r;
  } else {
    Object.assign(item, novo);
    if (d.tipo === "atestado" && item.inicio && item.fim && !novo.dias) {
      const dias = Math.round((Date.parse(item.fim + "T00:00:00Z") - Date.parse(item.inicio + "T00:00:00Z")) / 86400000) + 1;
      item.dias = dias;
    }
  }
  lista[numero - 1] = item; ext[chaveLista] = lista;
  await exec(db, "UPDATE documentos_saude SET extraido=?, atualizado=? WHERE pessoa = ? AND id=?", JSON.stringify(ext), R.stamp, p, d.id);
  return { id: d.id, numero };
}

// ------------------------------------------------------------------------------------------------ categorias (prontuário de exames)
const SUBGRUPOS = CATALOGO.SUBGRUPOS;
const GRUPO_POR_NOME = CATALOGO.GRUPO_POR_NOME.map(([gr, pt]) => [gr, new RegExp(pt.replace(/\\b/g, "\\b"))]);
const grupoDoItem = (chave, nome, grupo) => { if (grupo && grupo !== "Outros") return grupo; const n = norm(nome); for (const [gr, re] of GRUPO_POR_NOME) if (re.test(n)) return gr; return "Outros"; };
const subgrupoDoItem = (grupo, chave) => { for (const [nome, chaves] of SUBGRUPOS[grupo] || []) if (chaves.includes(chave)) return nome; return ""; };
function resumoEvolucao(i) {
  const pt = i.pontos, un = i.unidade ? ` ${i.unidade}` : "";
  let t = `${i.nome}: ${pt.length} ${pt.length === 1 ? "resultado" : "resultados"}`;
  if (pt.length > 1) t += `, de ${br(pt[0][0])} a ${br(pt[pt.length - 1][0])}`;
  t += `. Último: ${i.valor}${un} em ${br(i.dia)}, ${i.situacao}.`;
  if (i.referencia) t += ` Referência do laboratório: ${i.referencia}.`;
  if (pt.length > 1) {
    const a = pt[pt.length - 1][1], b = pt[pt.length - 2][1], v = a - b;
    t += ` Em relação ao resultado anterior (${g(b)} em ${br(pt[pt.length - 2][0])}), ${v > 0 ? "subiu" : v < 0 ? "caiu" : "ficou igual"}` + (v ? ` ${g(Math.abs(v))}${un}.` : ".");
  }
  return t;
}
function notasDaCategoria(grupo, itens) {
  const notas = [];
  const fora = itens.filter((i) => ["abaixo", "acima"].includes(i.sinal));
  if (fora.length) notas.push("Fora da referência do laboratório: " + fora.map((i) => `${i.nome} ${i.valor} ${i.unidade} (${i.situacao})`.replace(/  /g, " ")).join("; ") + ".");
  if (grupo === "Lipídios") {
    const por = Object.fromEntries(itens.map((i) => [i.chave, i]));
    const v = (k) => { const i = por[k]; return i && i.pontos.length ? [i.pontos[i.pontos.length - 1][1], i.dia] : [null, null]; };
    const [ct, d1] = v("colesterol_total"), [hdl, d2] = v("hdl"), [nhdl, d3] = v("nao_hdl"), [ldl, d4] = v("ldl"), [tg, d5] = v("triglicerideos");
    if (ct !== null && hdl !== null && d1 === d2) {
      notas.push(`Relação colesterol total / HDL: ${f1(ct / hdl).replace(".", ",")} (o laudo não traz faixa para essa relação).`);
      if (nhdl !== null && d3 === d1) { const esp = ct - hdl; notas.push("Conferência: colesterol não HDL " + (Math.abs(nhdl - esp) <= 2 ? "bate" : "não bate") + ` com total menos HDL (${arred(esp)} mg/dL).`); }
      if (ldl !== null && tg !== null && d4 === d1 && d5 === d1 && tg < 400) {
        const calc = ct - hdl - tg / 5;
        notas.push("Conferência: LDL " + (Math.abs(ldl - calc) <= Math.max(5, 0.1 * ldl) ? "próximo" : "diferente") + ` do calculado por total menos HDL menos triglicerídeos dividido por 5 (${arred(calc)} mg/dL); diferenças podem vir do método do laboratório.`);
      }
    }
  }
  return notas;
}
export async function categorias(db, p) {
  const rows = await ler(db, "SELECT * FROM exames_resultados WHERE pessoa = ? ORDER BY dia DESC, id DESC", p);
  const porChave = new Map();
  for (const r of rows) { if (!porChave.has(r.chave)) porChave.set(r.chave, []); porChave.get(r.chave).push(r); }
  const grupos = new Map();
  for (const [chave, lista] of porChave) {
    const ult = lista[0], ant = lista.slice(1).find((x) => x.dia !== ult.dia);
    const pontos = [...lista].reverse().filter((x) => x.valor !== null && x.valor !== undefined).map((x) => [x.dia, x.valor]).slice(-24);
    const item = { chave, nome: ult.nome, valor: `${ult.comparador || ""}${ult.valor_texto}`.trim(), unidade: ult.unidade, sinal: ult.sinal, situacao: sinalPt(ult.sinal), dia: ult.dia, referencia: ult.ref_texto,
      anterior: ant && ant.unidade === ult.unidade ? `${ant.valor_texto} em ${br(ant.dia)}` : "", pontos, ref_min: ult.ref_min, ref_max: ult.ref_max };
    item.resumo = resumoEvolucao(item);
    const gr = grupoDoItem(chave, ult.nome, ult.grupo);
    item.subgrupo = subgrupoDoItem(gr, chave);
    if (!grupos.has(gr)) grupos.set(gr, []);
    grupos.get(gr).push(item);
  }
  const saida = [];
  const pesoSinal = { abaixo: 0, acima: 0, "": 1, dentro: 2 };
  for (const [nome, itens] of grupos) {
    const ordemSub = (SUBGRUPOS[nome] || []).map((x) => x[0]);
    const idx = (s) => (ordemSub.includes(s) ? ordemSub.indexOf(s) : 99);
    itens.sort((a, b) => (idx(a.subgrupo) - idx(b.subgrupo)) || ((pesoSinal[a.sinal] ?? 1) - (pesoSinal[b.sinal] ?? 1)) || (a.nome < b.nome ? -1 : a.nome > b.nome ? 1 : 0));
    saida.push({ grupo: nome, total: itens.length, fora: itens.filter((i) => ["abaixo", "acima"].includes(i.sinal)).length, itens, notas: notasDaCategoria(nome, itens) });
  }
  saida.sort((a, b) => ((a.grupo === "Outros") - (b.grupo === "Outros")) || (b.fora - a.fora) || (a.grupo < b.grupo ? -1 : a.grupo > b.grupo ? 1 : 0));
  return saida;
}

// ------------------------------------------------------------------------------------------------ entrada das rotas
export const ROTAS_DOCUMENTOS = ["conferir", "categorias"];
export async function rotaDocumentos(db, p, caminho, corpo, agora = new Date(), offMin = -180, extras = {}) {
  const R = new Relogio(agora, offMin);
  if (caminho === "categorias") return { ok: true, categorias: await categorias(db, p) };
  if (!corpo) return conferir(db, p, extras.aguardando || []);
  const c = corpo, id = Number(c.id), acao = txt(c.acao);
  if (!Number.isInteger(id)) erro("pedido inválido");
  const sem = (Array.isArray(c.sem) ? c.sem : []).map(Number).filter(Number.isInteger).slice(0, 200);
  const dia = txt(c.dia).slice(0, 10);
  try {
    if (acao === "editar") { await editarItem(db, p, R, id, Number(c.item || 0), c.campos && typeof c.campos === "object" ? c.campos : {}); return { ok: true }; }
    if (acao === "confirmar") {
      if ((await docDe(db, p, id)).estado === "confirmado") return { ok: true, guardados: 0, sugestoes: 0, repetido: true };
      const r = await confirmar(db, p, R, id, dia, sem); return { ok: true, guardados: r.guardados, sugestoes: extras.sugestoes ? await extras.sugestoes(R) : r.sugestoes };
    }
    if (acao === "descartar") { if ((await docDe(db, p, id)).estado !== "descartado") await descartar(db, p, R, id); return { ok: true }; }
    if (acao === "reabrir") { await reabrir(db, p, R, id, extras.reler || null); return { ok: true }; }
  } catch (e) {
    if (e instanceof ErroExames) erro(/Falta a data/.test(e.message) ? "Falta a data do documento. Informe a data e tente de novo." : e.message.slice(0, 200));
    throw e;
  }
  return erro("ação desconhecida");
}

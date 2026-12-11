// Leitor de documentos de saúde por regras (exames, receitas, encaminhamentos, consultas, atestados, laudos e pedidos): porta de studio_exames.py.
// Recebe o texto do documento (PDF com texto ou OCR do aparelho) e devolve o mesmo que o Python devolve; conferido por teste contra o Python.
// A leitura com modelo (nuvem) é opcional e fica fora deste módulo: o que as regras leem aqui é o que vale quando não há modelo.
import { Relogio } from "./saude_registros.js";
import { ler as lerBanco, exec as execBanco } from "./saude_registros.js";
import { txt, norm, limpo, num, acharAnalito, parseRef, calcularSinal, montar, INICIO_REF, br, TIPO_PT } from "./saude_documentos.js";

const W = "\\wªµºμÀ-ÿ";                                  // \w do Python (Unicode) para o português
const NUM = String.raw`\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?`;
const ci = (s) => s.replace(/[A-Za-zÀ-ÿ]/g, (c) => { const u = c.toUpperCase(), l = c.toLowerCase(); return u === l ? c : `[${l}${u}]`; });   // trecho sem diferenciar maiúsculas, fora do alcance de um flag global
const iter = (re, s) => s.matchAll(new RegExp(re.source, re.flags.includes("g") ? re.flags : re.flags + "g"));
const splitlines = (t) => { const p = t.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/); if (p.length && p[p.length - 1] === "") p.pop(); return p; };
const pystr = (x) => (Number.isInteger(x) ? x.toFixed(1) : String(x));
const arred = (x) => { const f = Math.floor(x), d = x - f; return d < 0.5 ? f : d > 0.5 ? f + 1 : (f % 2 === 0 ? f : f + 1); };
const round1 = (x) => { const t = x * 10, fl = Math.floor(t), d = t - fl; const r = Math.abs(d - 0.5) < 1e-9 && Number.isInteger(Math.round(x * 1000)) ? arred(t) : Math.round(t); return (d === 0.5 ? arred(t) : r) / 10; };

// O "hoje" do leitor (datas no futuro são recusadas em exames): fixado nos testes.
let HOJE_FIXO = null;
export const fixarHoje = (iso) => { HOJE_FIXO = iso; };
const hoje = () => HOJE_FIXO || new Date().toISOString().slice(0, 10);
const somaDias = (dia, n) => new Date(Date.parse(dia + "T00:00:00Z") + n * 86400000).toISOString().slice(0, 10);
const isoOk = (a, m, d) => { const t = new Date(Date.UTC(a, m - 1, d)); return t.getUTCFullYear() === a && t.getUTCMonth() === m - 1 && t.getUTCDate() === d ? t.toISOString().slice(0, 10) : ""; };

const DATA = /(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)/;
const HORA = new RegExp(String.raw`(?<![\d:/.])([01]?\d|2[0-3])\s*(?::|h)\s*([0-5]\d)?(?![\d])`, "i");   // a segunda definição do Python é a que vale
function dataIso(d, m, a, futuro = false) {
  a = Number(a); a = a < 100 ? a + 2000 : a;
  const v = isoOk(a, Number(m), Number(d));
  if (!v) return "";
  if (Number(v.slice(0, 4)) < 1990 || (!futuro && v > somaDias(hoje(), 1)) || Number(v.slice(0, 4)) > 2100) return "";
  return v;
}

// ------------------------------------------------------------------------------------------------ texto
const LIGADURAS = { "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl" };
export function lig(texto) {
  let t = texto.replace(/[\ufb00-\ufb04]/g, (c) => LIGADURAS[c]);
  t = t.replace(/([µμ])\s+L\b/g, "$1L");
  return t.replace(/\b([12])\s*[ªº](?=\s|$)/g, (_, n) => ({ 1: "primeira", 2: "segunda" }[n]));
}
export function limpaOcr(texto) {
  let t = texto.replace(/\s*\|\]|\s\|\s/g, " ");
  t = t.replace(/(?<=\s)(?:OQ|O|Q|©|●|○)(?=\s+\d)/g, "");
  t = t.replace(/(\d,\d{2})10[A^]?6\s*\/\s*[uµμy]\s*L/g, "$1 10^6/µL");
  t = t.replace(/10[4A^]?6\s*\/\s*[uµμy]\s*L/g, "10^6/µL");
  t = t.replace(/\/\s*[uyμµ]\s*L\b/g, "/µL");
  return t.replace(/(\d)(g\/dL|mg\/dL|ng\/mL|ng\/dL|pg\/mL|U\/L|mU\/L|UI\/L|fL|pg|%)(?![A-Za-z])/gi, "$1 $2");
}
const REF_LIMPA = new RegExp(String.raw`^\s*(?:(?:de\s+)?(?:${NUM})\s*(?:a|à|-|–|—)\s*(?:${NUM})|(?:(?:inferior|superior|menor|maior)(?:\s+ou\s+igual)?\s+(?:a|que)|at[eé]|[<>≤≥]=?)\s*(?:${NUM}))\s*[A-Za-zµμ%/0-9^³.]{0,16}\s*(?:[(;].*)?$`, "i");
export function posOcr(resultados) {
  const avisos = [];
  for (const r of resultados) {
    if (!["regra", "ambos"].includes(r.fonte) || !r.sinal) continue;
    const ref = (r.ref_texto || "").trim();
    const semVirgula = /^\d{2,4}$/.test((r.valor_texto || "").replace(/[.\s]/g, "")) && !(r.valor_texto || "").includes(",");
    const lo = r.ref_min, hi = r.ref_max, v = r.valor;
    if (semVirgula && v !== null && hi !== null && lo !== null && v > hi && lo <= v / 10 && v / 10 <= hi && !r.valor_texto.includes(".")) {
      avisos.push(`${r.nome}: o valor ${r.valor_texto} pode ser ${pystr(v / 10).replace(".", ",")} (a vírgula pode ter se perdido no reconhecimento de imagem); conferi sem o sinal.`);
      r.sinal = "";
    } else if (!REF_LIMPA.test(ref)) {
      avisos.push(`${r.nome}: a faixa de referência não ficou legível no reconhecimento de imagem; deixei sem sinal.`);
      r.sinal = "";
    }
  }
  const porChave = Object.fromEntries(resultados.map((r) => [r.chave, r]));
  for (const r of resultados) {
    if (!r.chave.endsWith("_absolutos")) continue;
    const base = porChave[r.chave.slice(0, -"_absolutos".length)];
    const total = porChave[(r.unidade || "").startsWith("/") ? "leucocitos" : "proteinas_totais"];
    if (!base || !total || !total.valor || r.valor === null || r.valor === undefined || base.valor === null || base.valor === undefined || base.unidade !== "%") continue;
    const esperado = r.valor / total.valor * 100;
    if (esperado > 0 && Math.abs(base.valor - esperado) / esperado > 0.2) {
      avisos.push(`${base.nome}: o percentual ${base.valor_texto} não bate com o valor absoluto ${r.valor_texto}; deve ser cerca de ${pystr(round1(esperado)).replace(".", ",")} %. Confira com o documento.`);
      base.sinal = "";
    }
  }
  return avisos;
}

// ------------------------------------------------------------------------------------------------ cabeçalho
export function acharData(texto) {
  const pd = String.raw`(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})`;
  const prefixos = [String.raw`data\s+(?:da\s+|de\s+)?coleta`, String.raw`coletad[oa]\s+em`, String.raw`data\s+(?:da\s+|de\s+)?colheita`, "colheita", String.raw`data\s+do\s+exame`,
    String.raw`data\s+(?:da\s+|de\s+)?emiss[aã]o`, String.raw`emitid[oa]\s+em`, String.raw`data\s+(?:da\s+)?(?:receita|prescri[cç][aã]o)`, String.raw`data\s+do\s+atendimento`,
    String.raw`data\s*[:\-]`, String.raw`liberad[oa]\s+em`, "cadastro"];
  for (const p of prefixos) {
    for (const m of texto.matchAll(new RegExp(p + String.raw`[^\n\d]{0,25}` + pd, "gi"))) {
      const g = DATA.exec(m[1]);
      if (g) { const v = dataIso(g[1], g[2], g[3]); if (v) return v; }
    }
  }
  for (const linha of splitlines(texto).slice(0, 80)) {
    if (/nasc|\bidade\b|validade|vencimento/i.test(linha)) continue;
    for (const g of iter(DATA, linha)) { const v = dataIso(g[1], g[2], g[3]); if (v) return v; }
  }
  return "";
}
export function acharEmissor(texto) {
  const cab = splitlines(texto).slice(0, 45).join("\n");
  const m = new RegExp(String.raw`(laborat[oó]rio[^\n]{0,50}|fleury|dasa\b|delboni[^\n]{0,20}|lavoisier|hermes pardini|sabin\b|a\+\s*medicina|alta diagn[oó]sticos|cerpe|synlab|bioclin[^\n]{0,20}|cl[ií]nica[^\n]{0,50}|hospital[^\n]{0,50}|instituto[^\n]{0,40})`, "i").exec(cab);
  return m ? limpo(m[1], 70) : "";
}
const NOME_MED = String.raw`[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*(?:[ \t]+[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*){0,4}`;
const NOME_MED_CS = String.raw`[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*(?:[ \t]+[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*){0,4}`;
export function acharPrescritor(texto) {
  let m = new RegExp(String.raw`^[ \t]*(?:dr|dra|doutor|doutora)(?![A-Za-zÀ-ú])\.?[ \t]*:?[ \t]*(` + NOME_MED + String.raw`)[ \t]*$`, "im").exec(texto);
  if (!m) m = new RegExp(ci("assinado") + String.raw`\s+` + ci("digitalmente") + String.raw`\s+` + ci("por") + String.raw`\s+(` + NOME_MED_CS + String.raw`)\s*[-–]`).exec(texto);
  if (!m) m = new RegExp(String.raw`\b(?:` + ci("dr") + "|" + ci("dra") + "|" + ci("doutor") + "|" + ci("doutora") + String.raw`)(?![A-Za-zÀ-ú])\.?[ \t]*:?[ \t]*(` + NOME_MED_CS + ")").exec(texto);
  const nome = m ? limpo(m[1], 60) : "";
  const c = new RegExp(String.raw`\b[Cc][Rr][Mm][\s\-/:]*(?:([A-Z]{2})\b)?[\s\-/:]*(\d{3,7})(?:[ \t]+([A-Z]{2})\b)?`).exec(texto);
  const uf = c ? (c[1] || c[3] || "") : "";
  const crm = c ? "CRM" + (uf ? `-${uf.toUpperCase()}` : "") + ` ${c[2]}` : "";
  return [nome, crm ? `(${crm})` : ""].filter(Boolean).join(" ");
}
export function acharSolicitante(texto) {
  const m = /(?:m[eé]dico\s+solicitante|solicitante|requisitante|m[eé]dico)\s*[:\-]\s*([^\n]{3,60})/i.exec(texto);
  return m ? limpo(m[1], 60) : "";
}

// ------------------------------------------------------------------------------------------------ classificação
const CID_CODIGO = String.raw`[A-TV-Z]\d{2}(?:\.\d{1,2})?`;
const CID_LISTA = new RegExp(String.raw`\bCID(?:\s*-?\s*10)?\s*[:\-–]?\s*(?<l>${CID_CODIGO}(?:\s*(?:,|;|/|\be\b|\bou\b)\s*${CID_CODIGO})*)`, "i");
const CID_SOZINHO = new RegExp(String.raw`^[ \t]*(?:CID[ \t]*[:\-]?[ \t]*)?(${CID_CODIGO})[ \t]*\.?[ \t]*$`, "m");
export const MODALIDADES = [
  ["ultrassonografia", String.raw`ultrassonografia|ultrassom|ultra-som|ecografia|\busg\b`], ["ressonância magnética", String.raw`resson[aâ]ncia|\brnm\b`], ["tomografia", "tomografia|angiotomografia"],
  ["radiografia", String.raw`radiografia|raios?\s*-?x\b|\brx\b`], ["ecocardiograma", "ecocardiograma|ecodopplercardiograma"],
  ["eletrocardiograma", String.raw`eletrocardiograma|\becg\b|\bholter\b|teste\s+ergom[eé]trico|ergometria`], ["mamografia", "mamografia"], ["densitometria óssea", "densitometria"],
  ["endoscopia", "endoscopia|colonoscopia|colonosc[oó]pia"], ["cintilografia", String.raw`cintilografia|\bpet\b`], ["espirometria", "espirometria"], ["polissonografia", "polissonografia"],
  ["audiometria", "audiometria"], ["doppler", String.raw`\bdoppler\b`]];
const ESTRUTURA_LAUDO = ["conclusao", "impressao diagnostica", "achados", "tecnica", "indicacao clinica", "analise", "descricao", "comparacao"];
const conta = (n, ps) => ps.reduce((a, p) => a + (n.includes(p) ? 1 : 0), 0);
export function classificar(texto, nResultados = 0) {
  const n = norm(texto);
  let exame = conta(n, ["resultado", "valor de referencia", "valores de referencia", "metodo", "material", "amostra", "coleta", "laboratorio", "hemograma", "liberado"]);
  exame += nResultados >= 3 ? 3 : 0;
  const receita = conta(n, ["receita", "uso oral", "uso topico", "via oral", "comprimido", "capsula", "posologia", "tomar", "prescricao", "gotas", "caixa", "uso continuo"]);
  let enc = conta(n, ["encaminho", "encaminhamento", "solicito avaliacao", "para avaliacao", "referencia e contrarreferencia", "avaliacao com", "especialista", "parecer"]);
  const cons = conta(n, ["consulta", "agendad", "marcad", "horario", "comparec", "confirmacao", "retorno", "antecedencia"]);
  let atest = conta(n, ["atestado", "afastamento", "afastar", "licenca medica", "repouso", "incapacidade", "esteve sob", "dias de repouso"]);
  atest += /\bcid\b/.test(n) ? 2 : 0;
  atest += /\bcid\s*10\b/.test(n) || CID_LISTA.test(texto) ? 1 : 0;
  enc += /^\s*encaminhamento\s*$/im.test(texto) ? 3 : 0;
  atest += /^\s*atestado(?:\s+m[eé]dico)?\s*$/im.test(texto) ? 3 : 0;
  atest += n.includes("afastado") ? 1 : 0;
  atest += CID_SOZINHO.test(texto) && atest ? 1 : 0;
  const pedido = (/^\s*pedidos?\s+de\s+exames?\s*$/im.test(texto) ? 3 : 0) + ((n.match(/\btuss\b/g) || []).length >= 2 ? 2 : 0);
  const modal = MODALIDADES.filter(([, p]) => new RegExp(p).test(n)).length;
  const laudo = modal && nResultados < 8 ? 2 * modal + conta(n, ESTRUTURA_LAUDO) : 0;
  if (laudo >= 3 && laudo >= exame - 1) exame = 0;
  if (pedido >= 3) exame = 0;
  let melhor = ["exame", exame];
  for (const c of [["receita", receita], ["encaminhamento", enc], ["pedido", pedido >= 3 ? pedido : 0], ["consulta", cons], ["atestado", atest >= 3 ? atest : 0], ["laudo", laudo >= 3 ? laudo : 0]]) if (c[1] > melhor[1]) melhor = c;
  return melhor[1] >= 2 ? melhor[0] : "outro";
}

// ------------------------------------------------------------------------------------------------ exames
const VAL = new RegExp(String.raw`(?<![${W}/.,])(?<cmp>[<>]=?|[≤≥])?\s*(?<v>${NUM})(?![\d])`);
const PROIBIDAS = ["pagina", "crm", "cpf", "telefone", "protocolo", "nascimento", "idade", "cep", "cnpj", "fone", "fax", "convenio", "carteira", "pedido", "requisicao", "paciente", "coletado", "liberado", "emissao",
  "endereco", "rua", "avenida", "senha", "valido ate", "nota fiscal", "genero", "solicitante", "cnes", "fap", "rg", "dn", "token", "hash", "atendimento", "laudo"];
const PROIBIDAS_RE = new RegExp("(?<![a-z0-9])(?:" + PROIBIDAS.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")(?![a-z])");
const FIM_DE_FRASE = /(?:\b(?:de|da|do|em|ou|que|com|para|por|na|no|ate|até)|\b(?:inferior|superior|superiores|inferiores|menor|maior|acima|abaixo)(?:\s+ou\s+igual)?(?:\s+(?:a|de|que))?)\s*$|=\s*$/i;
const META = /^\s*\(?\s*(?:material|m[eé]todo)\s*:/i;
const TITULO_NOTA = /^\s*(?:(?:notas?|observa[cç][aã]o|observa[cç][oõ]es|coment[aá]rios?)\s*:|(?:refer[eê]ncias?(?:\s+bibliogr[aá]ficas?)?|fontes?|bibliografia|coment[aá]rios?|notas?)\s*:?\s*$|bibliografia\s*:|refer[eê]ncias?\s+bibliogr[aá]ficas?\s*:|local\s+de\s+execu[cç][aã]o)/i;
const TITULO_TABELA = /^\s*tabela\s+de\s+refer[eê]ncia\b/i;
const HISTORICO = /^\s*hist[oó]rico\s+(?<nome>\S.*)$/i;
const FORTE = /^\s*\S.{1,70}?\s{3,}(?:[<>≤≥]=?\s*)?\d/;
const REMETE_TABELA = /\b(?:vide|tabela|confira|abaixo|notas?)\b/i;
const REF_SOLTA = new RegExp(String.raw`^\s*(?:(?:(?:inferior|superior|menor|maior)(?:\s+ou\s+igual)?\s+(?:a|que)|at[eé]|acima\s+de|abaixo\s+de|de|[<>≤≥]=?)\s*(?:${NUM})\b.*|(?:${NUM})\s*(?:a|à|até|-|–)\s*(?:${NUM})\b.*)$`, "i");
const LEUCO_BASE = ["neutrofilos", "eosinofilos", "basofilos", "linfocitos", "monocitos"];
const LEUCOGRAMA = new RegExp(String.raw`^\s*(?<nome>[A-Za-zÀ-ú][A-Za-zÀ-ú0-9 ]{2,28}?)[\s.:]+(?<p>${NUM})\s*%\s+(?<a>${NUM})\s*(?:/\s*(?<u>[µμu]L|mm3|mm³)|(?<g>g/dL))\s+(?<rp>[^%]*?%)\s+(?<ra>\S.*)$`);
const FIM_DE_RISCO = /\b(?:baixo|intermedi[aá]rio|alto|muito\s+alto)\s*$/i;
const cabecalhoDeResultados = (s) => { const c = norm(s).replace(/\s/g, ""); return c.includes("resultado") && c.includes("intervalodereferencia"); };
function nomeValido(nome) {
  if (FIM_DE_RISCO.test(nome.trim())) return false;
  const letras = (nome.match(/[A-Za-zÀ-ú]/g) || []).length;
  const n = norm(nome);
  return 3 <= letras && nome.length <= 70 && !PROIBIDAS_RE.test(n) && !/^[\d\W]+$/.test(nome) && (count(nome, "(") > count(nome, ")") || !FIM_DE_FRASE.test(nome.trim()));
}
const count = (s, c) => s.split(c).length - 1;
function perfilDoDocumento(texto) {
  let sexo = "";
  let m = /(?:g[eê]nero|sexo)\s*:\s*(masculino|feminino|m|f)\b/i.exec(texto);
  if (m) sexo = m[1].toLowerCase().startsWith("m") ? "m" : "f";
  let idade = null;
  const d0 = acharData(texto) || hoje();
  const ref = { a: Number(d0.slice(0, 4)), m: Number(d0.slice(5, 7)), d: Number(d0.slice(8, 10)) };
  m = /(?:\bDN|data\s+de\s+nascimento|nascimento)\s*:?\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})/i.exec(texto);
  if (m && isoOk(Number(m[3]), Number(m[2]), Number(m[1]))) {
    const na = Number(m[3]), nm = Number(m[2]), nd = Number(m[1]);
    idade = ref.a - na - ((ref.m < nm || (ref.m === nm && ref.d < nd)) ? 1 : 0);
  }
  if (idade === null) { m = /\b(\d{1,3})\s*anos\b/i.exec(texto.slice(0, 1500)); if (m) idade = Number(m[1]); }
  if (idade !== null && !(idade >= 0 && idade <= 120)) idade = null;
  return [sexo, idade];
}
const LEUCO_BASE_SET = new Set(LEUCO_BASE);
const UNIDADE_POTENCIA = /^\s{0,3}(?<u>(?:x\s*)?10\s*\^\s*\d+\s*\/\s*[A-Za-zµμ]{1,3}\d?)/;
const UN_NUM = new Set(["g", "mg", "ug", "ng", "pg", "kg", "ui", "iu", "u", "mui", "miu", "mu", "uui", "uiu", "mmol", "umol", "nmol", "pmol", "meq", "mosm", "fl", "ml", "dl", "l", "ul", "mm", "cel", "mil", "milhoes", "mcg", "mcui", "mcu"]);
const UN_DEN = new Set(["dl", "l", "ml", "ul", "mm3", "mm", "min", "h", "hora", "g", "kg", "100ml", "campo", "min/1.73m2", "1.73m2", "1,73m2", "mm2"]);
const UN_SOLTA = new Set(["%", "fl", "pg", "seg", "segundos", "s", "mm"]);
const stripUn = (s) => s.trim().replace(/^[.,;:()[\]*|]+|[.,;:()[\]*|]+$/g, "");
function unidade(tok) {
  const t = stripUn(tok).replace(/µ/g, "u").replace(/μ/g, "u").replace(/³/g, "3").replace(/²/g, "2");
  const tl = t.toLowerCase();
  if (!tl || tl.length > 20) return "";
  if (UN_SOLTA.has(tl)) return stripUn(tok);
  if (tl.includes("/")) {
    const k = tl.indexOf("/"), a = tl.slice(0, k), b = tl.slice(k + 1);
    const aOk = a === "" || UN_NUM.has(a) || a.startsWith("10") || a.startsWith("x10") || a.startsWith("milhoes") || a.startsWith("mil");
    const bOk = UN_DEN.has(b) || /^(?:ml|dl|l|ul|mm3|min|h)(?:\/.*)?$/.test(b);
    if (aOk && bOk) return stripUn(tok);
  }
  return "";
}
function unidadeDaCauda(cauda) {
  const mp = UNIDADE_POTENCIA.exec(cauda);
  if (mp) { const un = unidade(mp.groups.u.replace(/\s+/g, "")); if (un) return [un, cauda.slice(mp[0].length)]; }
  const mu = /^\s{0,3}(?<u>[A-Za-zµμ%/][A-Za-zµμ%/0-9^³²*.\-,]{0,19})/.exec(cauda);
  let un = "", resto = cauda;
  if (mu) {
    un = unidade(mu.groups.u.replace(/\s*\/\s*/g, "/"));
    if (un) {
      resto = cauda.slice(mu[0].length);
      const m2 = /^\s*\/\s*([A-Za-zµμ0-9³²]{1,8})/.exec(resto);
      if (m2 && !un.includes("/") && unidade(un + "/" + m2[1])) { un = un + "/" + m2[1]; resto = resto.slice(m2[0].length); }
    }
  }
  return [un, resto];
}
const rstripNome = (s) => s.replace(/[\s.:\-–_|*]+$/, "").trim();
function linhaDeResultado(linha, anterior = "") {
  let l = linha.replace(/\s+$/, "").replace(/\.{3,}/g, "  ").replace(/\t/g, "  ");
  if (l.trim().length < 5) return null;
  const marcas = [...iter(DATA, l), ...iter(HORA, l)].map((m) => [m.index, m.index + m[0].length]);
  let semUnidade = null;
  for (const m of iter(VAL, l)) {
    const ini = m.index, fim = m.index + m[0].length;
    if (marcas.some(([a, b]) => (a <= ini && ini < b) || (a < fim && fim <= b))) continue;
    let nome = rstripNome(l.slice(0, ini));
    nome = nome.replace(/^\s*\d{1,2}\s*(?:[).]\s*|-\s+)/, "");
    if (["resultado", "resultados", "valor", "valores", ""].includes(norm(nome)) && anterior) nome = rstripNome(anterior);
    if (!nomeValido(nome)) continue;
    const cauda = l.slice(fim);
    const [un, resto] = unidadeDaCauda(cauda);
    const achado = [nome, m.groups.v, m.groups.cmp || "", un, resto.trim()];
    if (un) return achado;
    if (semUnidade === null && acharAnalito(nome) !== null && !/^\s*[A-Za-zÀ-ú]{3,}/.test(cauda)) semUnidade = achado;
  }
  return semUnidade;
}
function valorSemNome(linha) {
  const m = new RegExp(String.raw`^\s*(?<cmp>[<>]=?|[≤≥])?\s*(?<v>${NUM})(?![\d])`).exec(linha);
  if (!m) return null;
  const [un, resto] = unidadeDaCauda(linha.slice(m[0].length));
  if (!un) return null;
  return [m.groups.v, m.groups.cmp || "", un, resto.trim()];
}
function linhasDoHistorico(linhas, i, atualValor) {
  let datas = [], valores = [], j = i;
  while (j < linhas.length && j <= i + 6) {
    const s = linhas[j].trim();
    if (s && !datas.length && /^data\b/i.test(s)) datas = [...iter(DATA, s)].map((g) => dataIso(g[1], g[2], g[3], false));
    else if (s && datas.length && /^resultados?\b/i.test(s)) {
      const fim = /^resultados?/i.exec(s)[0].length;
      valores = [...iter(VAL, s.slice(fim).replace(new RegExp(DATA.source, "g"), " "))].map((g) => g.groups.v);
      j += 1;
      break;
    }
    j += 1;
  }
  const saida = [];
  if (datas.length && valores.length && datas.length === valores.length) {
    let pares = datas.map((d, k) => [d, valores[k]]);
    if (pares.length && pares[pares.length - 1][1] === atualValor) pares = pares.slice(0, -1);
    for (const [dia, v] of pares) {
      let n;
      try { n = num(v); } catch { continue; }
      if (dia) saida.push({ dia, valor: n, valor_texto: limpo(v, 20) });
    }
  }
  return [saida, j];
}
function faixaDeIdade(rotulo) {
  const r = norm(rotulo);
  let m = /(\d+) a (\d+) anos?/.exec(r);
  if (m) return [Number(m[1]), Number(m[2])];
  m = /(?:superior|maior|acima)(?: ou igual)?(?: a| de) (\d+) anos?/.exec(r);
  if (m) return [Number(m[1]), 200];
  m = /(?:inferior|menor|abaixo)(?: a| de) (\d+) anos?/.exec(r);
  if (m) return [0, Number(m[1]) - 1];
  m = /(\d+) anos?/.exec(r);
  if (m) return [Number(m[1]), Number(m[1])];
  return null;
}
const temFaixa = (ref) => parseRef((ref || "").replace(/^\s*(?:de\s+)?/i, "")).some((x) => x !== null);
const ROTULO_RISCO = { intermediario: "intermediário" };
function resolverTabela(linhas, sexo, idade) {
  if (!linhas.length) return { ref: "", alternativas: null, sem_sinal: false };
  const jejum = {}, risco = [], idades = [];
  for (const [secao, rot, ref] of linhas) {
    const n = norm(rot);
    if (/\bcom jejum\b/.test(n)) jejum.com = ref;
    else if (/\bsem jejum\b/.test(n)) jejum.sem = ref;
    else if (/^(?:extremo|muito alto|alto|intermediario|baixo)$/.test(n)) risco.push([n, ref]);
    else if (faixaDeIdade(rot)) idades.push([secao, rot, ref]);
  }
  if (Object.keys(jejum).length) {
    const com = jejum.com || "", sem = jejum.sem || "";
    if (com && sem && norm(com) === norm(sem)) return { ref: `${com} (com ou sem jejum)`, alternativas: null, sem_sinal: false };
    if (com && sem) return { ref: `${com} (com jejum); ${sem} (sem jejum)`, alternativas: [com, sem], sem_sinal: false };
    const ref = com || sem;
    return { ref: `${ref} (${com ? "com" : "sem"} jejum)`, alternativas: null, sem_sinal: false };
  }
  if (risco.length) {
    const itens = []; let un = "";
    for (const [n, ref] of risco) {
      const m = new RegExp(String.raw`(?<op>inferior|menor|<|superior|maior|>)[${W}]*\s*(?:a|que)?\s*(?<v>${NUM})\s*(?<u>\S+)?`, "i").exec(ref);
      if (!m) continue;
      const op = m.groups.op.toLowerCase();
      const sinal = ["inf", "men", "<"].some((p) => op.startsWith(p)) ? "<" : ">";
      itens.push(`${ROTULO_RISCO[n] || n} ${sinal}${m.groups.v}`);
      un = un || (m.groups.u || "");
    }
    if (itens.length) return { ref: `Meta conforme o risco cardiovascular: ${itens.join(", ")} ${un}`.trim(), alternativas: null, sem_sinal: true };
  }
  if (idades.length) {
    const achadas = [];
    for (const [secao, rot, ref] of idades) {
      if (secao && sexo && secao !== sexo) continue;
      if (secao && !sexo) continue;
      const f = faixaDeIdade(rot);
      if (idade !== null && f && f[0] <= idade && idade <= f[1]) achadas.push([rot, ref]);
    }
    if (achadas.length && achadas.some(([, r]) => temFaixa(r))) {
      const [rot, ref] = achadas.find((x) => temFaixa(x[1])) || achadas[0];
      let texto = ref;
      if (/popula[cç][aã]o/i.test(rot)) texto = `${ref} (${limpo(rot, 50).toLowerCase()})`;
      const extras = idades.filter(([, r, ref2]) => /grupos? de risco/i.test(r) && norm(r) !== norm(rot) && temFaixa(ref2));
      if (extras.length) {
        const rx = idades.find(([, r]) => /grupos? de risco/i.test(r) && norm(r) !== norm(rot));
        if (rx) texto += `; grupos de risco: ${rx[2]}`;
      }
      return { ref: texto, alternativas: null, sem_sinal: false, base: ref };
    }
    return { ref: "Depende de idade e sexo; consulte o laudo", alternativas: null, sem_sinal: true };
  }
  return { ref: "", alternativas: null, sem_sinal: false };
}
const novo = (nome, valor, cmp, un, ref) => ({ nome, valor, cmp, un, ref, tabela: [], secao: "", historico: [], extra: false, espera_tabela: REMETE_TABELA.test(ref || "") && !temFaixa(ref || "") });

export function registrosDoLaudo(texto, diag = null) {
  const linhas = splitlines(lig(texto)), n = linhas.length;
  const regs = [];
  let marcados = 0, emUrina = false, urinaAntes = false, atual = null, modoNota = false, aposCab = false, refPendente = "", i = 0;
  while (i < n) {
    const l = linhas[i], s = l.trim();
    i += 1;
    for (const r_ of regs.slice(marcados)) r_.urina = urinaAntes;
    marcados = regs.length; urinaAntes = emUrina;
    if (!s) continue;
    if (/^\s*(?:urina\b|exame\s+de\s+urina|sedimento\b|eas\b)/i.test(s)) emUrina = true;
    else if (/^\s*(?:liberado\s+por|respons[aá]vel\s*:)/i.test(s)) emUrina = false;
    if (cabecalhoDeResultados(s)) { modoNota = false; aposCab = true; refPendente = ""; continue; }
    const eraAposCab = aposCab; aposCab = false;
    const mh = HISTORICO.exec(s);
    if (mh) {
      modoNota = false;
      let alvo = atual;
      const k = acharAnalito(mh.groups.nome);
      if (k) for (const r of regs.slice(-8).reverse()) if (acharAnalito(r.nome) === k) { alvo = r; break; }
      const [hist, j] = linhasDoHistorico(linhas, i, alvo ? alvo.valor : "");
      i = j;
      if (alvo !== null && hist.length) alvo.historico = hist;
      if (atual !== null) atual.espera_tabela = false;
      continue;
    }
    if (TITULO_NOTA.test(s)) { modoNota = true; if (atual !== null) atual.espera_tabela = false; continue; }
    if (modoNota) { if (!FORTE.test(l)) continue; modoNota = false; }
    if (META.test(s)) continue;
    if (TITULO_TABELA.test(s)) { if (atual !== null) atual.espera_tabela = true; continue; }
    if (atual !== null && atual.espera_tabela) {
      if (/^\s*(?:n[aã]o\s+apresenta|sem\s+valor)/i.test(s)) { atual.sem_ref = true; continue; }
      const mr = /^(?<rot>[^:]{1,100}?)\s*:\s*(?<ref>.*)$/.exec(s);
      if (mr && !mr.groups.ref.trim()) {
        const rot = mr.groups.rot;
        if (/\bmasculino\b/i.test(rot)) atual.secao = "m"; else if (/\bfeminino\b/i.test(rot)) atual.secao = "f";
        continue;
      }
      if (mr && acharAnalito(mr.groups.rot) === null) { atual.tabela.push([atual.secao, mr.groups.rot.trim(), mr.groups.ref.trim()]); continue; }
      atual.espera_tabela = false;
    }
    const ml = LEUCOGRAMA.exec(l);
    if (ml) {
      const gp = ml.groups, base = gp.nome.trim();
      let un;
      if (gp.g) un = "g/dL";
      else un = ["u", "µ", "μ"].some((p) => gp.u.toLowerCase().startsWith(p)) ? "/" + gp.u.replace(/μ/g, "µ").replace(/u/g, "µ") : "/" + gp.u;
      if (["albumina", "proteinas totais"].includes(norm(base))) regs.push(novo(base, gp.a, "", un, gp.ra));
      else if (!["leucocitos", "leucocitos totais", "total"].includes(norm(base))) { regs.push(novo(base, gp.p, "", "%", gp.rp)); regs.push(novo(base + " absolutos", gp.a, "", un, gp.ra)); }
      else regs.push(novo(base, gp.a, "", un, gp.ra));
      atual = regs[regs.length - 1];
      continue;
    }
    if (eraAposCab) {
      const vsn = valorSemNome(s);
      if (vsn) {
        let nome = "", j = i;
        while (j < n && j <= i + 6) {
          const t = linhas[j].trim(); j += 1;
          if (!t || META.test(t)) continue;
          if (/[A-Za-zÀ-ú]{3,}/.test(t) && !cabecalhoDeResultados(t)) nome = t;
          break;
        }
        if (nome && nomeValido(nome)) { atual = novo(nome, vsn[0], vsn[1], vsn[2], vsn[3]); regs.push(atual); i = j; continue; }
      }
    }
    if (REF_SOLTA.test(s) && s.length <= 60 && linhaDeResultado(l) === null) { refPendente = s; continue; }
    const r = linhaDeResultado(l, i >= 2 ? linhas[i - 2] : "");
    if (!r) {
      if (diag !== null && [...iter(VAL, l)].some((m) => unidadeDaCauda(l.slice(m.index + m[0].length))[0])) diag.sobras = (diag.sobras || 0) + 1;
      continue;
    }
    let [nome, valor, cmp, un, resto] = r;
    let ref = resto;
    if (norm(ref).length < 3 && refPendente) ref = refPendente;
    else if (norm(ref).length < 3 && i < n && INICIO_REF.test(linhas[i])) ref = linhas[i];
    else if (norm(ref).length < 3 && i < n && REF_SOLTA.test(linhas[i].trim()) && linhaDeResultado(linhas[i]) === null) { ref = linhas[i].trim(); i += 1; }
    refPendente = "";
    if (count(nome, "(") > count(nome, ")") && i < n && linhas[i].trim() && !META.test(linhas[i])) {
      const cont = linhas[i].trim();
      if (cont.includes(")") && cont.length <= 60 && !/\d/.test(cont)) { nome = `${nome} ${cont}`; i += 1; }
    }
    atual = novo(nome, valor, cmp, un, ref);
    regs.push(atual);
  }
  for (const r_ of regs.slice(marcados)) r_.urina = urinaAntes;
  return regs;
}
export function lerResultadosRegra(texto) {
  const [sexo, idade] = perfilDoDocumento(texto);
  const saida = [], descartados = [], vistos = new Set();
  for (const reg of registrosDoLaudo(texto)) {
    let ref = reg.ref, alternativas = null, semSinal = false, base = null;
    if (reg.tabela.length) { const t = resolverTabela(reg.tabela, sexo, idade); ref = t.ref; alternativas = t.alternativas; semSinal = t.sem_sinal; base = t.base ?? null; }
    else if ((reg.sem_ref || REMETE_TABELA.test(ref || "")) && !temFaixa(ref || "")) { ref = "Sem intervalo numérico definido no laudo; consulte as notas"; semSinal = true; }
    const nomeReg = reg.urina && acharAnalito("urina " + reg.nome) ? "Urina " + reg.nome : reg.nome;
    const [linha, motivo] = montar(nomeReg, reg.valor, reg.cmp, reg.un, ref, "regra", alternativas, semSinal, base);
    if (motivo) { descartados.push({ texto: `${limpo(reg.nome, 40)} ${limpo(reg.valor, 12)}`, motivo }); continue; }
    const k = JSON.stringify([linha.chave, linha.valor_texto, linha.unidade]);
    if (vistos.has(k)) continue;
    vistos.add(k);
    if (reg.historico.length) linha.historico = reg.historico.filter((h) => h.valor !== null);
    saida.push(linha);
  }
  return [saida, descartados];
}
export function extrairExames(texto, ocr = false) {
  const [regra, desc] = lerResultadosRegra(texto);
  const avisos = ocr ? posOcr(regra) : [];
  return [regra, desc, avisos];
}

// ------------------------------------------------------------------------------------------------ receitas, encaminhamentos, consultas, pedidos
const UNID_DOSE = String.raw`(?:mg|mcg|µg|ug|g|ml|ui|%)`;
const MEMED_ITEM = new RegExp(String.raw`^\s*\d{1,2}\s*[.)]\s+(?<nome>[A-Za-zÀ-ú][^,\n]*?)\s+(?<dose>\d+(?:[.,]\d+)?\s*${UNID_DOSE}(?:\s*/\s*(?:ml|dose|comprimido|cp))?)\s*(?:,|\s{3,}|$)(?<resto>.*)$`, "i");
const POSOLOGIA = /\b(tomar|usar|aplicar|ingerir|administrar|1\s+comprimido|\d+\s+comprimidos?|\d+\s+gotas|a cada|\d+\s*\/\s*\d+\s*h|de\s+\d+\s+em\s+\d+|1x|2x|3x|ao dia|por dia|manh[ãa]|noite|jejum)/i;
function receitasMemed(linhas) {
  const saida = [];
  linhas.forEach((l, i) => {
    const m = MEMED_ITEM.exec(l);
    if (!m) return;
    const marca = limpo(m.groups.nome, 60), dose = limpo(m.groups.dose, 30), resto = m.groups.resto;
    const q = /(\d+)\s+(embalagens?|caixas?|frascos?|cartelas?|unidades?|ampolas?|bisnagas?)\s*$/i.exec(resto.trim());
    const un = /\((\d+\s*(?:un|comprimidos?|c[aá]psulas?|ml))\)/i.exec(resto);
    const quantidade = limpo([q ? `${q[1]} ${q[2]}` : "", un ? `(${un[1]})` : ""].filter(Boolean).join(" "), 40);
    let principio = "", posologia = "";
    const restoL = linhas.slice(i + 1, i + 7).filter(Boolean);
    for (const x of restoL.slice(0, 3)) {
      const mp = new RegExp(String.raw`^([A-Za-zÀ-ú][A-Za-zÀ-ú ,]+?)\s+\d+(?:[.,]\d+)?\s*${UNID_DOSE}\b`, "i").exec(x);
      if (mp && !POSOLOGIA.test(x)) { principio = limpo(mp[1], 60); break; }
    }
    for (const x of restoL) { if (MEMED_ITEM.test(x)) break; if (POSOLOGIA.test(x)) { posologia = limpo(x, 160); break; } }
    const nome = principio && norm(principio) !== norm(marca) ? `${marca} (${principio.toLowerCase()})` : marca;
    saida.push({ medicamento: nome, dose, posologia, duracao: "", quantidade });
  });
  return saida;
}
export function lerReceitasRegra(texto) {
  const linhas = splitlines(texto).map((l) => l.trim());
  const memed = receitasMemed(linhas), saida = [];
  linhas.forEach((l, i) => {
    const m = new RegExp(String.raw`^(?:\d{1,2}\s*[).\-]\s*)?([A-Za-zÀ-ú][A-Za-zÀ-ú0-9 ().+\-]{2,48}?)\s+(\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|ug|g|ml|ui|%)(?:\s*/\s*(?:ml|dose|comprimido|cp))?)\b(.*)$`, "i").exec(l);
    if (!m) return;
    const nome = m[1].replace(/[\s\-–:]+$/, "").trim(), n = norm(nome);
    if (n.length < 3 || ["crm", "cpf", "paciente", "data", "dr ", "dra "].some((p) => n.includes(p))) return;
    let posologia = "";
    for (const prox of [m[3].trim().replace(/^[ \-–:,]+|[ \-–:,]+$/g, ""), ...linhas.slice(i + 1, i + 3)]) {
      if (POSOLOGIA.test(prox || "")) { posologia = limpo(prox, 160); break; }
    }
    const dose = limpo(m[2], 30);
    if (memed.some((x) => norm(dose) === norm(x.dose) && (norm(x.medicamento).includes(norm(nome)) || norm(x.medicamento).startsWith(norm(nome))))) return;
    saida.push({ medicamento: limpo(nome, 60), dose, posologia, duracao: "", quantidade: "" });
  });
  return [...memed, ...saida];
}
function unicos(itens, chave) { const vistos = new Set(), saida = []; for (const it of itens) { const k = chave(it); if (!vistos.has(k)) { vistos.add(k); saida.push(it); } } return saida; }
export function extrairReceitas(texto) { return [unicos(lerReceitasRegra(texto), (it) => norm(it.medicamento) + "\u0000" + norm(it.dose)), []]; }

export const ESPECIALIDADES = [
  ["Cardiologia", "cardiolog"], ["Endocrinologia", "endocrinolog"], ["Neurologia", "neurolog"], ["Oftalmologia", "oftalmolog"], ["Otorrinolaringologia", "otorrino"], ["Ortopedia", "ortoped|traumatolog"],
  ["Dermatologia", "dermatolog"], ["Gastroenterologia", "gastroenterolog"], ["Nefrologia", "nefrolog"], ["Urologia", "urolog"], ["Ginecologia", "ginecolog"], ["Psiquiatria", "psiquiatr"], ["Psicologia", "psicolog"],
  ["Reumatologia", "reumatolog"], ["Hematologia", "hematolog"], ["Pneumologia", "pneumolog"], ["Infectologia", "infectolog"], ["Oncologia", "oncolog"], ["Nutrição", "nutri[cç][aã]o|nutricionist"],
  ["Fisioterapia", "fisioterap"], ["Fonoaudiologia", "fonoaudiolog"], ["Geriatria", "geriatr"], ["Cirurgia vascular", "vascular|angiolog"], ["Proctologia", "proctolog|coloproctolog"], ["Mastologia", "mastolog"],
  ["Alergologia e imunologia", "alergolog|imunolog"], ["Clínica médica", "cl[ií]nic[ao] m[eé]dic|clinico geral"], ["Neurocirurgia", "neurocirurg"]];
export function lerPedidoExame(texto) {
  const medico = acharPrescritor(texto), saida = [], vistos = new Set();
  for (const l of splitlines(texto)) {
    const m = /^\s*(?<nome>\S.{2,90}?)\s{2,}TUSS\s*:?\s*(?<c>\d{6,10})\s*$/i.exec(l);
    if (m && !vistos.has(norm(m.groups.nome))) { vistos.add(norm(m.groups.nome)); saida.push({ exame: limpo(m.groups.nome, 90), tuss: m.groups.c, medico }); }
  }
  return saida;
}
export function lerEncaminhamentoLivre(texto) {
  const linhas = splitlines(texto).map((l) => l.trim());
  const ini = linhas.findIndex((l) => /^encaminhamento$/i.test(l));
  if (ini < 0) return [];
  const corpo = [];
  for (const l of linhas.slice(ini + 1)) {
    if (/^(memed|assinado\s+digitalmente|\*?para\s+validar|att\b|grato|atenciosamente|obrigad)/i.test(l)) break;
    if (l) corpo.push(l);
  }
  let cid = "", hip = "", destino = "";
  const pedido = [];
  for (const l of corpo) {
    const mc = CID_SOZINHO.exec(l), mh = /^(?:HD|hip[oó]tese\s+diagn[oó]stica)\s*[=:]\s*(.+)$/i.exec(l);
    if (mc) cid = mc[1].toUpperCase();
    else if (mh) hip = limpo(mh[1], 140).replace(/[ .]+$/, "");
    else if (l.split(/\s+/).filter(Boolean).length <= 3 && /^[A-ZÀ-Ú0-9 ./\-]{2,30}$/.test(l) && !destino && !pedido.length) destino = l;
    else pedido.push(limpo(l, 160));
  }
  if (!(pedido.length || hip || cid)) return [];
  const base = [...pedido, hip].join(" ");
  const nb = norm(base);
  let esp = (ESPECIALIDADES.find(([, p]) => new RegExp(p).test(nb)) || [""])[0];
  if (!esp && /retirada\s+de\s+pontos/.test(nb)) esp = "Retirada de pontos" + (destino ? ` (${destino})` : "");
  esp = esp || destino || limpo(pedido.length ? pedido[0] : "Encaminhamento", 60);
  const motivo = limpo(pedido.map((x) => x.replace(/[ .]+$/, "")).join("; ") + (hip ? `; hipótese diagnóstica: ${hip}` : ""), 300);
  return [{ especialidade: esp, motivo, cid }];
}
export function lerEncaminhamentosRegra(texto) {
  const livre = lerEncaminhamentoLivre(texto);
  if (livre.length) return livre;
  const linhas = splitlines(texto), achados = [];
  for (const [nome, pad] of ESPECIALIDADES) {
    for (let i = 0; i < linhas.length; i++) {
      const vizinhas = linhas.slice(Math.max(0, i - 1), i + 2).join(" ");
      if (new RegExp(pad).test(norm(linhas[i])) && /encaminh|avalia|refer[eê]nc|consulta|parecer|especialist|solicit/.test(norm(vizinhas))) { achados.push(nome); break; }
    }
  }
  let motivo = "";
  let m = /(?:motivo|hip[oó]tese diagn[oó]stica|diagn[oó]stico|queixa|justificativa)\s*[:\-]\s*([^\n]{3,200})/i.exec(texto);
  if (m) motivo = limpo(m[1], 200);
  else { m = /(solicito (?:avalia[cç][aã]o|parecer)[^\n]{3,200})/i.exec(texto); motivo = m ? limpo(m[1], 200) : ""; }
  return achados.slice(0, 4).map((a) => ({ especialidade: a, motivo, cid: "" }));
}
export function extrairEncaminhamentos(texto) { return [unicos(lerEncaminhamentosRegra(texto), (it) => it.especialidade), []]; }
export function lerConsultasRegra(texto) {
  const avisos = []; let achada = null;
  const linhas = splitlines(texto);
  for (const linha of linhas) {
    if (/nasc|idade|emiss|cpf|protocolo/i.test(linha)) continue;
    const g = DATA.exec(linha);
    const h = g ? HORA.exec(linha.slice(g.index + g[0].length)) : null;
    if (g && h) { const iso = dataIso(g[1], g[2], g[3], true); if (iso) { achada = [iso, `${String(Number(h[1])).padStart(2, "0")}:${String(Number(h[2] || 0)).padStart(2, "0")}`]; break; } }
  }
  if (!achada) {
    for (const linha of linhas) {
      const g = DATA.exec(linha);
      if (g && !/nasc|idade|emiss|cpf|protocolo/i.test(linha) && /consulta|agend|marcad|retorno|comparec/i.test(linha)) {
        const iso = dataIso(g[1], g[2], g[3], true);
        if (iso) { achada = [iso, ""]; avisos.push("Achei a data da consulta, mas não o horário; o evento vai no Calendário como dia inteiro."); break; }
      }
    }
  }
  if (!achada) return [[], ["Não achei data e horário de consulta neste documento."]];
  const tn = norm(texto);
  const esp = (ESPECIALIDADES.find(([, p]) => new RegExp(p).test(tn)) || [""])[0];
  const m = /(?:local|endere[cç]o|unidade|cl[ií]nica|consult[oó]rio)\s*[:\-]\s*([^\n]{3,120})/i.exec(texto);
  return [[{ dia: achada[0], hora: achada[1], medico: acharPrescritor(texto), especialidade: esp, local: m ? limpo(m[1], 120) : "" }], avisos];
}
export function acharValidade(texto, dia) {
  let m = /validade\s*[:\-]?\s*(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})/i.exec(texto);
  if (m) {
    const g = DATA.exec(m[1]);
    if (g) { let a = Number(g[3]); a = a < 100 ? a + 2000 : a; const v = isoOk(a, Number(g[2]), Number(g[1])); if (v) return v; }
  }
  m = new RegExp(String.raw`v[aá]lid[ao][${W}]*\s*(?:por|:)?\s*(\d{1,3})\s*dias`, "i").exec(texto);
  if (m && dia) { try { return somaDias(dia, Number(m[1])); } catch { /* sem data */ } }
  return "";
}

// ------------------------------------------------------------------------------------------------ atestados e laudos
const DIAS_PADROES = [
  /(?:afastamento|afastar|afastad[oa]|repouso|licen[cç]a|dispensa|inapt[oa]|incapacidade)[^\n.]{0,70}?\b(\d{1,3})\s*(?:\([^)]{0,40}\)\s*)?dias?\b/i,
  /\b(\d{1,3})\s*(?:\([^)]{0,40}\)\s*)?dias?\s+(?:corridos\s+)?(?:de\s+|para\s+)?(?:afastamento|repouso|licen[cç]a|descanso|atestado)/i,
  /\bpor\s+(\d{1,3})\s*(?:\([^)]{0,40}\)\s*)?dias?\b/i,
  /\bpelo\s+per[ií]odo\s+de\s+(\d{1,3})\s*(?:\([^)]{0,40}\)\s*)?dias?\b/i];
const datasDoTrecho = (t) => [...iter(DATA, t)].map((g) => dataIso(g[1], g[2], g[3], true)).filter(Boolean);
export function lerAtestadoRegra(texto, diaDoc = "") {
  const cids = [], vistos = new Set();
  for (const m of iter(CID_LISTA, texto)) {
    for (const c of m.groups.l.toUpperCase().match(new RegExp(CID_CODIGO, "g")) || []) {
      if (vistos.has(c)) continue;
      vistos.add(c);
      const trecho = texto.slice(m.index, m.index + 200);
      const mt = new RegExp(c.replace(/\./g, "\\.") + String.raw`\s*[-–:]\s*([^\n]{3,80})`).exec(trecho);
      cids.push([c, limpo(mt ? mt[1] : "", 80)]);
    }
  }
  if (!cids.length) for (const m of iter(CID_SOZINHO, texto)) { const c = m[1].toUpperCase(); if (!vistos.has(c)) { vistos.add(c); cids.push([c, ""]); } }
  let dias = null;
  for (const pad of DIAS_PADROES) { const m = pad.exec(texto); if (m && Number(m[1]) >= 1 && Number(m[1]) <= 730) { dias = Number(m[1]); break; } }
  let inicio = "", fim = "";
  let m = /(?:a\s+partir\s+(?:de|do\s+dia)|per[ií]odo\s+de|do\s+dia|de)\s+(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})\s*(?:a|at[eé]|ao\s+dia|-)\s*(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})/i.exec(texto);
  if (m) { const d = datasDoTrecho(m[1] + " " + m[2]); if (d.length === 2 && d[0] <= d[1]) [inicio, fim] = d; }
  if (!inicio) { m = /a\s+partir\s+(?:de|do\s+dia)\s+(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})/i.exec(texto); if (m) { const d = datasDoTrecho(m[1]); inicio = d.length ? d[0] : ""; } }
  if (!inicio && dias && diaDoc) inicio = diaDoc;
  if (inicio && dias && !fim) fim = somaDias(inicio, dias - 1);
  if (dias === null && inicio && fim) dias = Math.round((Date.parse(fim + "T00:00:00Z") - Date.parse(inicio + "T00:00:00Z")) / 86400000) + 1;
  let obs = "";
  m = /[^\n.]{0,60}(?:afast|repouso|licen[cç]a)[^.]{0,120}\.?/i.exec(texto);
  if (m) obs = limpo(m[0].replace(/\s+/g, " "), 160);
  const medico = acharPrescritor(texto);
  if (!(cids.length || dias)) return [];
  const base = { dia: diaDoc, inicio, fim, dias, medico, observacao: obs };
  return (cids.length ? cids : [["", ""]]).map(([c, t]) => ({ ...base, cid: c, cid_texto: t }));
}
export function extrairAtestados(texto, diaDoc = "") {
  const avisos = [];
  const r = lerAtestadoRegra(texto, diaDoc);
  if (r.length && !r.some((x) => x.cid)) avisos.push("O atestado não traz o CID. Guardei só os dias de afastamento.");
  if (r.length && r[0].dias && r[0].fim && !new RegExp(norm(br(r[0].fim))).test(norm(texto))) avisos.push("O dia final do afastamento foi calculado a partir dos dias informados; confira com o documento.");
  return [r, avisos];
}
function modalidadeDoTexto(texto) {
  const topo = splitlines(texto).filter((l) => l.trim()).join("\n").slice(0, 3000);
  let melhor = null;
  for (const [nome, pad] of MODALIDADES) { const m = new RegExp(pad, "i").exec(topo); if (m && (melhor === null || m.index < melhor[0])) melhor = [m.index, nome]; }
  if (!melhor) return ["", ""];
  const pad = MODALIDADES.find(([n]) => n === melhor[1])[1];
  for (const l of splitlines(topo).slice(0, 60)) {
    if (new RegExp(pad, "i").test(l) && l.trim().length >= 6 && l.trim().length <= 100) return [melhor[1], limpo(l.replace(/^\s*laudo\s*(?:de|do)?\s*:?\s*/i, ""), 100)];
  }
  return [melhor[1], melhor[1].charAt(0).toUpperCase() + melhor[1].slice(1).toLowerCase()];
}
const FIM_DA_CONCLUSAO = /^\s*(?:dr\.?|dra\.?|m[eé]dic[oa]|crm|assinad|respons[aá]vel|data\b|liberad|laudado|atenciosamente|observa[cç][aã]o|obs\b)/i;
const FIM_DO_LAUDO = /^\s*(?:dr|dra|doutor|doutora)(?![A-Za-zÀ-ú])|^\s*CRM\b|^\s*este\s+laudo|^\s*p[aá]gina\s+\d|^\s*assinado/i;
function achadosDoLaudo(linhas) {
  for (let i = 0; i < linhas.length; i++) {
    const m = /^\s*(?:an[aá]lise|achados|descri[cç][aã]o|relat[oó]rio|resultado)\s*[:\-]\s*(.*)$/i.exec(linhas[i]);
    if (m) {
      const partes = m[1].trim() ? [m[1].trim()] : [];
      for (const t of linhas.slice(i + 1)) { if (FIM_DO_LAUDO.test(t)) break; if (t.trim()) partes.push(t.trim().replace(/\s{2,}/g, " ")); }
      return limpo(partes.join(" "), 3000);
    }
  }
  return "";
}
export function lerLaudoRegra(texto) {
  const [modalidade, titulo] = modalidadeDoTexto(texto);
  if (!modalidade) return [];
  const linhas = splitlines(texto);
  let concl = "";
  for (let i = 0; i < linhas.length; i++) {
    const m = /^\s*(conclus[aã]o|impress[aã]o\s+diagn[oó]stica|impress[aã]o|opini[aã]o|parecer)\s*[:\-]?\s*(.*)$/i.exec(linhas[i]);
    if (m) {
      const partes = m[2].trim() ? [m[2].trim()] : [];
      for (let j = i + 1; j < Math.min(i + 25, linhas.length); j++) {
        const t = linhas[j].trim();
        if (FIM_DA_CONCLUSAO.test(t)) break;
        if (t) partes.push(t);
        if (partes.reduce((a, x) => a + x.length, 0) > 900) break;
      }
      concl = limpo(partes.join(" "), 900);
      break;
    }
  }
  return [{ modalidade, titulo, conclusao: concl, achados: achadosDoLaudo(linhas), medico: acharPrescritor(texto) }];
}
export function extrairLaudos(texto) {
  const avisos = [], r = lerLaudoRegra(texto);
  if (r.length && !r[0].conclusao) avisos.push(r[0].achados ? "Este laudo não traz conclusão escrita; guardei a análise, como está no documento." : "Não achei a conclusão do laudo; guardei só o título.");
  return [r, avisos];
}

// ------------------------------------------------------------------------------------------------ documento inteiro
export function extrair(texto0, ocr = false) {
  let texto = lig(texto0);
  if (ocr) texto = limpaOcr(texto);
  let avisos = [];
  const [regra] = lerResultadosRegra(texto);
  const tipo = classificar(texto, regra.length);
  const out = { tipo, dia: acharData(texto), emissor: "", solicitante: "", ocr, resultados: [], receitas: [], encaminhamentos: [], consultas: [], atestados: [], laudos: [], pedidos: [], descartados: [], avisos: [] };
  if (tipo === "exame") {
    const [resultados, descartados, av] = extrairExames(texto, ocr);
    avisos = av;
    out.emissor = acharEmissor(texto); out.solicitante = acharSolicitante(texto);
    out.resultados = resultados; out.descartados = descartados;
    if (!resultados.length) avisos.push("Não encontrei resultados numéricos neste exame.");
  } else if (tipo === "receita") {
    [out.receitas, avisos] = extrairReceitas(texto);
    out.emissor = acharPrescritor(texto);
    const v = acharValidade(texto, out.dia);
    for (const r of out.receitas) { r.prescritor = out.emissor; r.validade = v; }
    if (!out.receitas.length) avisos.push("Não identifiquei medicamentos nesta receita.");
  } else if (tipo === "encaminhamento") {
    [out.encaminhamentos, avisos] = extrairEncaminhamentos(texto);
    out.emissor = acharPrescritor(texto);
    const v = acharValidade(texto, out.dia);
    for (const e of out.encaminhamentos) { e.prescritor = out.emissor; e.validade = v; }
    if (!out.encaminhamentos.length) avisos.push("Não identifiquei a especialidade deste encaminhamento.");
  } else if (tipo === "pedido") {
    out.pedidos = lerPedidoExame(texto);
    out.emissor = acharPrescritor(texto);
    avisos = out.pedidos.length ? [] : ["Não identifiquei os exames pedidos."];
  } else if (tipo === "consulta") {
    [out.consultas, avisos] = lerConsultasRegra(texto);
    if (out.consultas.length) out.dia = out.consultas[0].dia;
    out.emissor = acharPrescritor(texto);
  } else if (tipo === "atestado") {
    [out.atestados, avisos] = extrairAtestados(texto, out.dia);
    out.emissor = acharPrescritor(texto);
    if (!out.atestados.length) avisos.push("Não identifiquei dias de afastamento nem CID neste atestado.");
  } else if (tipo === "laudo") {
    [out.laudos, avisos] = extrairLaudos(texto);
    out.emissor = acharPrescritor(texto);
    if (!out.laudos.length) avisos.push("Não identifiquei o tipo de exame deste laudo.");
  } else avisos.push("Não consegui dizer se é exame, receita, encaminhamento, consulta, atestado ou laudo; guardei o arquivo sem dados.");
  if (!out.dia) avisos.push("Não achei a data do documento; ao confirmar, informe com --date AAAA-MM-DD.");
  if (ocr) avisos.push("O texto veio de reconhecimento de imagem, que pode trocar números: confira cada valor com o documento.");
  out.avisos = [...out.avisos, ...avisos];
  return out;
}

// ------------------------------------------------------------------------------------------------ entrada de um documento
// Guarda um documento já transformado em texto (PDF com texto ou reconhecimento de imagem do aparelho) como PENDENTE; o mesmo arquivo (hash) nunca entra duas vezes.
export async function registrarTexto(db, p, { hash, nome, texto, ocr = false, origem = "iphone", agora = new Date(), offMin = -180 }) {
  const R = new Relogio(agora, offMin);
  const ja = await lerBanco(db, "SELECT id, estado FROM documentos_saude WHERE pessoa = ? AND hash = ?", p, hash);
  if (ja.length) return { duplicado: true, id: ja[0].id, estado: ja[0].estado };
  const ext = extrair(texto, ocr);
  const nItens = ["resultados", "receitas", "encaminhamentos", "consultas", "atestados", "laudos", "pedidos"].reduce((a, k) => a + ext[k].length, 0);
  await execBanco(db, "INSERT INTO documentos_saude (pessoa, hash, tipo, arquivo, dia, emissor, solicitante, origem, estado, extraido, avisos, criado, atualizado) VALUES (?,?,?,?,?,?,?,?,'pendente',?,?,?,?)",
    p, hash, ext.tipo, limpo(String(nome).split("/").pop(), 120), ext.dia, ext.emissor, ext.solicitante, origem, JSON.stringify(ext), JSON.stringify(ext.avisos), R.stamp, R.stamp);
  const novo = await lerBanco(db, "SELECT id FROM documentos_saude WHERE pessoa = ? AND hash = ?", p, hash);
  return { duplicado: false, id: novo[0].id, tipo: ext.tipo, dia: ext.dia, itens: nItens, avisos: ext.avisos };
}

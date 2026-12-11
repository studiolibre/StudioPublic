// Regras das sugestões clínicas (receita de acompanhamento, joelho e fisioterapia, pedido sem resultado, retirada de pontos, validade de encaminhamento):
// porta de studio_clinico.py (_regras, itens 1 a 4b). Função pura: recebe os fatos (linhas dos documentos confirmados) e devolve as candidatas.
import { norm, br, acharAnalito } from "./saude_documentos.js";
import { somaDias, diffDias } from "./saude_registros.js";

const ANTECEDENCIA_RETORNO = 7, IDADE_MAXIMA_DIAS = 180, RETORNO_VENCIDO_DIAS = 60, SEM_QUANTIDADE_DIAS = 30;
const DIA = /^\d{4}-\d{2}-\d{2}$/;
const txt = (v) => (v === undefined || v === null ? "" : String(v));
const CLASSES = [
  ["antidepressivo", ["escitalopram", "citalopram", "sertralina", "fluoxetina", "paroxetina", "fluvoxamina", "venlafaxina", "desvenlafaxina", "duloxetina", "bupropiona", "mirtazapina", "amitriptilina", "nortriptilina", "clomipramina", "trazodona", "vortioxetina"]],
  ["antipsicótico", ["quetiapina", "olanzapina", "risperidona", "aripiprazol", "haloperidol", "clozapina", "ziprasidona", "lurasidona", "amissulprida"]],
  ["ansiolítico ou calmante", ["clonazepam", "alprazolam", "diazepam", "lorazepam", "bromazepam", "buspirona"]],
  ["estabilizador de humor ou anticonvulsivante", ["litio", "lamotrigina", "valproato", "acido valproico", "carbamazepina", "oxcarbazepina", "topiramato"]],
  ["para atenção e hiperatividade", ["metilfenidato", "lisdexanfetamina", "atomoxetina"]],
  ["para dormir", ["zolpidem", "zopiclona", "melatonina"]]];

export function classeDoMedicamento(nome) {
  const n = norm(nome);
  for (const [classe, nomes] of CLASSES) for (const p of nomes) if (new RegExp("(?<![a-z])" + p).test(n)) return [classe, p];
  return [null, null];
}
function porDia(posologia) {
  const p = norm(posologia);
  let n = 1;
  const m = /(\d+)\s*(?:cp|comprimid|capsul|caps\b)/.exec(p);
  if (m) n = Number(m[1]);
  if (/12\s*(?:em|\/)\s*12|2\s*x\b|2\s+vezes|duas\s+vezes/.test(p)) return n * 2;
  if (/8\s*(?:em|\/)\s*8|3\s*x\b|3\s+vezes|tres\s+vezes/.test(p)) return n * 3;
  if (/6\s*(?:em|\/)\s*6|4\s*x\b|4\s+vezes/.test(p)) return n * 4;
  if (p.includes("manha") && p.includes("noite")) return n * 2;
  return n;
}
export function diasDeSuprimento(r) {
  const q = txt(r.quantidade);
  const m = /(\d+)\s*(?:embalagens?|caixas?|frascos?)/.exec(q), u = /\((\d+)\s*(?:un|comprimidos?|c[aá]psulas?)/.exec(q);
  if (m && u) return [Math.max(1, Math.trunc(Number(m[1]) * Number(u[1]) / porDia(r.posologia))), true];
  return [SEM_QUANTIDADE_DIAS, false];
}
export const antigo = (dia, hoje, limite = IDADE_MAXIMA_DIAS) => (DIA.test(txt(dia)) ? diffDias(hoje, dia) > limite : false);
const titulo = (s) => s.toLowerCase().replace(/(^|[^\p{L}])(\p{L})/gu, (_, a, b) => a + b.toUpperCase());   // str.title()
const dataOk = (a, m, d) => { const t = new Date(Date.UTC(a, m - 1, d)); return t.getUTCFullYear() === a && t.getUTCMonth() === m - 1 && t.getUTCDate() === d ? t.toISOString().slice(0, 10) : ""; };
const maior = (a, b) => (a >= b ? a : b);
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

export function regrasClinicas(f, hoje, cand) {
  const cands = [];
  // 1. remédio de acompanhamento médico: retorno e renovação antes de acabar
  const grupos = new Map();
  for (const r of f.receitas) {
    const [classe, p] = classeDoMedicamento(r.medicamento);
    if (classe) { const k = JSON.stringify([r.prescritor, r.dia]); if (!grupos.has(k)) grupos.set(k, []); grupos.get(k).push([r, classe, p]); }
  }
  for (const [k, itens] of grupos) {
    const [prescritor, dia] = JSON.parse(k);
    if (!DIA.test(dia || "")) continue;
    const abertos = itens.filter(([, , p]) => !f.receitas.some((o) => o.dia > dia && classeDoMedicamento(o.medicamento)[1] === p));
    if (!abertos.length) continue;
    const calc = abertos.map(([r, c, p]) => [diasDeSuprimento(r), r, c, p]);
    let melhor = calc[0];
    for (const x of calc) if (x[0][0] < melhor[0][0]) melhor = x;
    const [[dias, calculado]] = melhor;
    const fim = somaDias(dia, dias);
    if (fim < somaDias(hoje, -RETORNO_VENCIDO_DIAS)) continue;
    const quando = maior(somaDias(fim, -ANTECEDENCIA_RETORNO), hoje);
    const lista = abertos.map(([r, c]) => `${r.medicamento} ${r.dose} (${c})`.replaceAll("  ", " ")).join("; ");
    const quem = titulo(txt(prescritor).split("(")[0].trim()) || "quem prescreveu";
    let baseTxt = calculado
      ? `A receita de ${br(dia)} (${lista}) cobre cerca de ${dias} dia(s), pela quantidade e pela posologia, até ${br(fim)}.`
      : `A receita de ${br(dia)} (${lista}) não informa a quantidade de forma que dê para calcular; considerei ${dias} dias, até ${br(fim)}.`;
    if (fim <= hoje) baseTxt += " Esse prazo já passou; se já renovou, recuse.";
    cands.push(cand(`retorno_receita|${prescritor}|${dia}`, "consulta", `Marcar retorno com ${quem} e pedir a renovação da receita`,
      baseTxt + " Para quê: conversar com o médico sobre a renovação e o acompanhamento, sem ficar sem o remédio.", quando, abertos.map(([r]) => r.documento_id)));
  }
  // 2. joelho e ortopedia
  const fisio = f.encaminhamentos.filter((e) => e.especialidade === "Fisioterapia");
  const joelhoCid = f.atestados.filter((a) => /^M23/i.test(a.cid || ""));
  const posop = [...f.encaminhamentos.filter((e) => /p[oó]s[\s-]*op|cirurg|reconstru/i.test(e.motivo || "")), ...f.perfil.filter((x) => x.tipo === "cirurgia" && /joelho|lca|menisc/i.test(x.texto))];
  if (joelhoCid.length && !fisio.length && !antigo(joelhoCid[joelhoCid.length - 1].dia, hoje)) {
    const a = joelhoCid[joelhoCid.length - 1];
    cands.push(cand(`joelho_fisio|${a.documento_id}`, "consulta", "Perguntar ao médico sobre fisioterapia para o joelho",
      `O atestado de ${br(a.dia)} tem CID ${a.cid} (joelho) e ainda não há encaminhamento de fisioterapia registrado. Para quê: se houve algum procedimento no joelho, perguntar ao médico se a fisioterapia ajuda na recuperação.`,
      hoje, [a.documento_id], "", "perguntar ao médico sobre fisioterapia"));
  }
  for (const e of fisio.slice(-1).filter((x) => !antigo(x.dia, hoje))) {
    const sessoes = /(\d+)\s*sess/.exec(norm(e.motivo)), diaOk = DIA.test(e.dia || "");
    let quando, texto;
    if (sessoes && diaOk && Number(sessoes[1]) > 0) {
      const total = Number(sessoes[1]), fim = somaDias(e.dia, 7 * Math.ceil(total / 2));
      quando = maior(fim, hoje);
      const situacao = fim < hoje ? `a previsão de término foi em ${br(fim)}` : `a previsão de término é ${br(fim)}`;
      texto = `O último encaminhamento de fisioterapia é de ${br(e.dia)}, com ${total} sessões. Com duas sessões por semana, ${situacao}. Para quê: perguntar ao médico se há necessidade de novas sessões depois do fim do ciclo.`;
    } else {
      quando = diaOk ? maior(somaDias(e.dia, 30), hoje) : hoje;
      texto = `O último encaminhamento de fisioterapia é de ${br(e.dia)} (${e.motivo}). Se as sessões terminaram, Para quê: pedir ao médico um novo encaminhamento, se ainda houver necessidade.`;
    }
    cands.push(cand(`fisio|${e.documento_id}`, "consulta", "Avaliar a continuação da fisioterapia", texto, quando, [e.documento_id], "", "avaliar novo encaminhamento de fisioterapia"));
  }
  if (posop.length && (joelhoCid.length || fisio.length)) {
    const ultimos = [...joelhoCid, ...fisio, ...f.laudos].map((x) => x.dia).filter(Boolean);
    const ultimo = ultimos.length ? ultimos.reduce((a, b) => (a >= b ? a : b)) : "";
    const futura = f.consultas.some((c) => c.dia >= hoje && /ortop/i.test(c.especialidade || ""));
    if (ultimo && !futura) {
      const d = diffDias(hoje, ultimo);
      if (d > 60 && d <= 365) {
        const meses = Math.floor(d / 30);
        cands.push(cand("joelho_retorno|" + ultimo, "consulta", "Verificar o acompanhamento ortopédico após a cirurgia no joelho",
          `Os documentos indicam pós-operatório do joelho e o último é de ${br(ultimo)}, há cerca de ${meses} mês(es), sem consulta de ortopedia marcada. Para quê: conferir se o retorno com o ortopedista já aconteceu ou está acontecendo, se a evolução está satisfatória e se há novos procedimentos previstos, e para quando.`,
          hoje, [...joelhoCid, ...fisio].map((x) => x.documento_id).slice(-3), "", "verificar o acompanhamento da cirurgia"));
      }
    }
  }
  // 3. pedido de exame sem resultado
  const porDiaPed = new Map();
  for (const p of f.pedidos) { const k = JSON.stringify([p.documento_id, p.dia]); if (!porDiaPed.has(k)) porDiaPed.set(k, []); porDiaPed.get(k).push(p); }
  const ult = Object.fromEntries(f.resultados.map((r) => [r.chave, r.dia]));
  const pend = [];
  for (const [k, ps] of porDiaPed) {
    const [doc, dia] = JSON.parse(k);
    if (!DIA.test(dia || "") || diffDias(hoje, dia) < 14 || antigo(dia, hoje)) continue;
    const sem = ps.filter((p) => { const ch = acharAnalito(p.exame); return ch && (ult[ch] || "") < dia; }).map((p) => p.exame);
    if (sem.length) pend.push([dia, doc, sem]);
  }
  if (pend.length) {
    pend.sort((a, b) => cmp(a[0], b[0]) || cmp(a[1], b[1]));
    const doc = pend[pend.length - 1][1];
    const todos = [...new Set(pend.flatMap(([, , xs]) => xs))];
    const lista = todos.slice(0, 8).join(", ") + (todos.length > 8 ? ` e mais ${todos.length - 8}` : "");
    const datas = [...new Set(pend.map((x) => x[0]))].sort().map(br).join(" e ");
    cands.push(cand(`pedido_sem_resultado|${doc}`, "exame", "Fazer os exames pedidos que ainda não têm resultado",
      `Pedido de ${datas} sem resultado registrado depois: ${lista}. Para quê: ter o resultado para o médico avaliar. Se já fez, adicione o laudo em Documentos; se não, faça os exames.`,
      hoje, pend.map((x) => x[1]), "", "fazer os exames pedidos"));
  }
  // 4. retirada de pontos com data futura
  const convenio = f.perfil.filter((x) => x.tipo === "convenio").map((x) => x.texto);
  for (const e of f.encaminhamentos) {
    const m = /(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(e.motivo || "");
    if (!(m && /retirada de pontos/i.test(e.especialidade))) continue;
    const alvo = dataOk(Number(m[3]), Number(m[2]), Number(m[1]));
    if (!alvo || alvo < hoje) continue;
    const extra = convenio.length ? ` Você registrou o convênio ${convenio.join(", ")}: pergunte se a rede credenciada atende esse procedimento.`
      : " Se você tem convênio, também pode ser feito em clínica ou hospital particular; registre o convênio no perfil para eu considerar isso.";
    cands.push(cand(`pontos|${e.documento_id}`, "consulta", `Retirada de pontos em ${br(alvo)}`,
      `O encaminhamento pede a retirada de pontos em ${br(alvo)} e cita a UBS, mas o local pode ser outro serviço.` + extra, maior(somaDias(alvo, -3), hoje), [e.documento_id], alvo, "retirada de pontos"));
  }
  // 4b. encaminhamento com validade
  for (const e of f.encaminhamentos) {
    const esp = txt(e.especialidade).trim();
    if (!esp || /fisioterap|retirada de pontos/i.test(esp) || antigo(e.dia, hoje)) continue;
    const val = e.validade || "";
    if (!DIA.test(val) || val < hoje) continue;
    if (f.consultas.some((c) => (c.dia || "") >= e.dia && (norm(c.especialidade)).includes(norm(esp).slice(0, 6)))) continue;
    const faltam = diffDias(val, hoje);
    cands.push(cand(`encaminhamento_validade|${e.documento_id}|${norm(esp).slice(0, 20)}`, "consulta", `Usar o encaminhamento de ${esp} antes de vencer`,
      `O encaminhamento de ${br(e.dia)} para ${esp} vale até ${br(val)} (faltam ${faltam} dia(s)) e não há consulta dessa especialidade registrada depois dele. Para quê: marcar a consulta dentro da validade, sem precisar pedir um novo encaminhamento.`,
      maior(somaDias(val, -14), hoje), [e.documento_id], "", `marcar consulta de ${esp}`));
  }
  return cands;
}

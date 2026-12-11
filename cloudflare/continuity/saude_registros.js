// Registros da própria pessoa no Studio Health (remédios, humor, sintomas, alimentação, ciclo, metas, lembretes, perfil): porta de
// studio_remedios.py, studio_humor.py, studio_sintomas.py, studio_alimentacao.py, studio_metas.py, studio_lembretes.py e studio_perfil.py,
// com as mesmas regras e as mesmas respostas da API do app. Roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.

// Arredondamento como o do Python: empate vai para o par (round, e format com .1f sobre valores exatos como 2,25).
export const arred = (x) => { const f = Math.floor(x), d = x - f; return d < 0.5 ? f : d > 0.5 ? f + 1 : (f % 2 === 0 ? f : f + 1); };
export const f1 = (x) => { const t = x * 10, ex = Number.isInteger(x * 4) && (x * 4) % 2 !== 0; return ex ? (arred(t) / 10).toFixed(1) : x.toFixed(1); };
export const milhar = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const DIAS_EDITAVEIS = 7;
const SONO_MIN = 180;
const COPO_ML = 250;
const p2 = (n) => String(n).padStart(2, "0");
const txt = (v) => (v === undefined || v === null ? "" : String(v));
const espacos = (s) => txt(s).replace(/\s+/g, " ").trim();
const DIA = /^\d{4}-\d{2}-\d{2}$/;

export class Relogio {
  constructor(agora = new Date(), offMin = -180) { this.agora = agora; this.off = offMin; this.l = new Date(agora.getTime() + offMin * 60000); }
  get hoje() { return this.l.toISOString().slice(0, 10); }
  get hhmm() { return this.l.toISOString().slice(11, 16); }
  get stamp() { return this.l.toISOString().slice(0, 19); }
}
export const somaDias = (dia, n) => new Date(Date.parse(dia + "T00:00:00Z") + n * 86400000).toISOString().slice(0, 10);
export const diffDias = (a, b) => Math.round((Date.parse(a + "T00:00:00Z") - Date.parse(b + "T00:00:00Z")) / 86400000);
export const diaSemana = (dia) => (new Date(dia + "T00:00:00Z").getUTCDay() + 6) % 7;
const diaValido = (d) => DIA.test(d) && new Date(d + "T00:00:00Z").toISOString().slice(0, 10) === d;

export class ErroRegistro extends Error {}
export const erro = (m) => { throw new ErroRegistro(m); };

export async function ler(db, sql, ...p) { const { results } = await db.prepare(sql).bind(...p).all(); return results; }
export async function exec(db, sql, ...p) { await db.prepare(sql).bind(...p).run(); }

// Chave de um nome: sem acento, minúsculas, sem o que vem entre parênteses (remédio) e com hífen entre as palavras.
export function chaveNome(nome, tirarParenteses) {
  let n = txt(nome).normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase();
  if (tirarParenteses) n = n.replace(/\([^)]*\)/g, " ");
  return n.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
}
export const brData = (d) => (DIA.test(d || "") ? `${d.slice(8, 10)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : "");

function dataDoRegistro(dia, R, max = DIAS_EDITAVEIS) {
  const d = dia || R.hoje;
  if (!diaValido(d)) erro("Data inválida.");
  if (d > R.hoje || diffDias(R.hoje, d) > max) erro(`Só dá para registrar o dia de hoje e os ${max} dias anteriores.`);
  return d;
}

// ------------------------------------------------------------------------------------------------ humor
const NIVEIS = [[1, "Muito baixo"], [2, "Baixo"], [3, "Regular"], [4, "Bom"], [5, "Muito bom"]];
const ROT_HUMOR = Object.fromEntries(NIVEIS);

async function humorDoDia(db, p, dia) { const r = await ler(db, "SELECT nivel FROM humor_diario WHERE pessoa = ? AND dia = ?", p, dia); return r.length ? r[0].nivel : 0; }
async function humorSemana(db, p, R) {
  const dias = []; for (let i = 6; i >= 0; i--) dias.push(somaDias(R.hoje, -i));
  const s = new Map((await ler(db, "SELECT dia, nivel FROM humor_diario WHERE pessoa = ? AND dia >= ?", p, dias[0])).map((r) => [r.dia, r.nivel]));
  return dias.map((d) => { const n = s.get(d) || 0; return { dia: d, nivel: n, rotulo: ROT_HUMOR[n] || "sem registro" }; });
}
async function humorPorPeriodos(db, p) {
  const r = await ler(db, "SELECT horarios FROM lembretes WHERE pessoa = ? AND tipo = 'humor' AND alvo = '' AND ativo = 1", p);
  return r.length > 0 && r[0].horarios.split(",").filter(Boolean).length > 1;
}
async function humorRegistrar(db, p, R, nivel, dia, acrescentar) {
  const n = Number.parseInt(nivel, 10);
  if (!(n in ROT_HUMOR)) erro("Escolha uma nota de humor de 1 a 5.");
  const d = dataDoRegistro(dia, R);
  if (!acrescentar) await exec(db, "DELETE FROM humor_leituras WHERE pessoa = ? AND dia = ?", p, d);
  await exec(db, "INSERT INTO humor_leituras (pessoa, dia, nivel, criado) VALUES (?,?,?,?)", p, d, n, R.stamp);
  const medias = (await ler(db, "SELECT nivel FROM humor_leituras WHERE pessoa = ? AND dia = ?", p, d)).map((r) => r.nivel);
  const nota = Math.min(5, Math.max(1, Math.trunc(medias.reduce((a, b) => a + b, 0) / medias.length + 0.5)));
  await exec(db, "INSERT INTO humor_diario (pessoa, dia, nivel, atualizado) VALUES (?,?,?,?) ON CONFLICT(pessoa, dia) DO UPDATE SET nivel=excluded.nivel, atualizado=excluded.atualizado", p, d, nota, R.stamp);
  return { dia: d, nivel: nota, rotulo: ROT_HUMOR[nota], leituras: medias.length };
}

// ------------------------------------------------------------------------------------------------ sintomas
const CATALOGO = ["Dor de cabeça", "Dor nas costas", "Dor no corpo", "Dor abdominal", "Cansaço", "Tontura", "Náusea", "Febre", "Tosse", "Falta de ar",
  "Dor de garganta", "Congestão nasal", "Insônia", "Ansiedade", "Palpitação", "Inchaço", "Azia", "Diarreia", "Cólica", "Dor no peito"];
const INTENSIDADES = [[1, "Leve"], [2, "Moderada"], [3, "Forte"]];
const ROT_INT = Object.fromEntries(INTENSIDADES);
const ALERTA = /dor no peito|falta de ar|palpita/i;
const TEXTO_ALERTA = "Dor no peito, falta de ar forte ou que começou de repente precisam de atendimento de urgência: procure um serviço de saúde ou ligue 192.";
const maiuscula = (s) => s.slice(0, 1).toUpperCase() + s.slice(1);

async function sintomasRegistrar(db, p, R, sintoma, intensidade, dia) {
  let nome = espacos(sintoma);
  if (!nome) erro("Escolha ou escreva o sintoma.");
  if ([...nome].length > 60 || /[<>{}]/.test(nome)) erro("Escreva só o nome do sintoma, com até 60 letras.");
  const n = Number.parseInt(intensidade, 10);
  if (!(n in ROT_INT)) erro("Escolha a intensidade: leve, moderada ou forte.");
  const d = dataDoRegistro(dia, R);
  nome = CATALOGO.find((c) => chaveNome(c) === chaveNome(nome)) || maiuscula(nome);
  await exec(db, "INSERT INTO sintomas_registro (pessoa, dia, chave, sintoma, intensidade, atualizado) VALUES (?,?,?,?,?,?) ON CONFLICT(pessoa, dia, chave) DO UPDATE SET intensidade=excluded.intensidade, atualizado=excluded.atualizado",
    p, d, chaveNome(nome), nome, n, R.stamp);
  return { dia: d, sintoma: nome, intensidade: n, rotulo: ROT_INT[n], alerta: ALERTA.test(nome) && n >= 3 ? TEXTO_ALERTA : "" };
}
async function sintomasRemover(db, p, sid) {
  const i = Number.parseInt(sid, 10);
  if (!Number.isFinite(i)) erro("Registro inválido.");
  if (!(await ler(db, "SELECT id FROM sintomas_registro WHERE pessoa = ? AND id = ?", p, i)).length) erro("Esse registro não existe mais.");
  await exec(db, "DELETE FROM sintomas_registro WHERE pessoa = ? AND id = ?", p, i);
}
async function sintomasSemana(db, p, R) {
  const rs = await ler(db, "SELECT id, dia, sintoma, intensidade FROM sintomas_registro WHERE pessoa = ? AND dia >= ? AND dia <= ? ORDER BY dia DESC, id DESC", p, somaDias(R.hoje, -6), R.hoje);
  return rs.map((r) => ({ ...r, rotulo: ROT_INT[r.intensidade] || "" }));
}

// ------------------------------------------------------------------------------------------------ alimentação
const GRUPOS = [["frutas", "Frutas"], ["legumes", "Legumes e verduras"], ["integrais", "Alimentos integrais"], ["agua", "Copos de água"]];
async function alimentacaoDoDia(db, p, dia) {
  const por = new Map((await ler(db, "SELECT grupo, porcoes FROM alimentacao_diaria WHERE pessoa = ? AND dia = ?", p, dia)).map((r) => [r.grupo, r.porcoes]));
  return GRUPOS.map(([g]) => por.get(g) || 0);
}
async function alimentacaoRegistrar(db, p, R, grupo, porcoes, dia) {
  if (!GRUPOS.some(([g]) => g === grupo)) erro("Grupo inválido.");
  const n = Number.parseInt(porcoes, 10);
  if (!Number.isFinite(n)) erro("Informe um número de porções.");
  if (!(n >= 0 && n <= 20)) erro("Informe de 0 a 20 porções.");
  const d = dataDoRegistro(dia, R);
  await exec(db, "INSERT INTO alimentacao_diaria (pessoa, dia, grupo, porcoes, atualizado) VALUES (?,?,?,?,?) ON CONFLICT(pessoa, dia, grupo) DO UPDATE SET porcoes=excluded.porcoes, atualizado=excluded.atualizado", p, d, grupo, n, R.stamp);
  return { dia: d, grupo, porcoes: n };
}
async function alimentacaoSemana(db, p, R) {
  const de = somaDias(R.hoje, -6), por = new Map();
  for (const r of await ler(db, "SELECT dia, grupo, porcoes FROM alimentacao_diaria WHERE pessoa = ? AND dia >= ?", p, de)) (por.get(r.dia) || por.set(r.dia, {}).get(r.dia))[r.grupo] = r.porcoes;
  const saida = [];
  for (let i = 6; i >= 0; i--) { const d = somaDias(R.hoje, -i); const o = { dia: d }; for (const [g] of GRUPOS) o[g] = (por.get(d) || {})[g] || 0; saida.push(o); }
  return saida;
}

// ------------------------------------------------------------------------------------------------ remédios
const TIPOS_REM = { medicamento: "Medicamento", suplemento: "Suplemento", procedimento: "Procedimento" };
const SAIS = new Set("cloridrato hemifumarato fumarato oxalato sulfato maleato succinato tartarato besilato bromidrato mesilato acetato citrato sodico potassica calcica comprimido comprimidos capsula capsulas".split(" "));
const tokens = (nome) => new Set(txt(nome).normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().split(/[^a-z0-9]+/).filter((t) => t.length >= 5 && !SAIS.has(t)));
const mesmo = (a, b) => { for (const x of a) for (const y of b) if (x === y || (x.length >= 7 && y.length >= 7 && x.slice(0, 7) === y.slice(0, 7))) return true; return false; };

export function textoHoras(horas) {
  const h = horas.filter((x) => /^\d\d:\d\d$/.test(x || "")).map((x) => x.slice(0, 2) + "h" + (x.slice(3, 5) !== "00" ? x.slice(3, 5) : ""));
  if (!h.length) return "";
  return "tomado às " + (h.length === 1 ? h[0] : h.slice(0, -1).join(", ") + " e " + h[h.length - 1]);
}

export async function remediosOpcoes(db, p, R) {
  const corte = somaDias(R.hoje, -360), saida = [], vistos = new Set();
  for (const r of await ler(db, "SELECT medicamento, dia FROM receitas WHERE pessoa = ? AND dia >= ? ORDER BY dia DESC, id DESC", p, corte)) {
    const k = chaveNome(r.medicamento, true);
    if (!k || vistos.has(k)) continue;
    vistos.add(k);
    saida.push({ chave: k, nome: r.medicamento.trim(), origem: "receita", detalhe: `receita de ${brData(r.dia)}`, id: 0, tipo: "medicamento" });
  }
  for (const m of await ler(db, "SELECT id, nome, chave, tipo, dose, frequencia FROM remedios_manuais WHERE pessoa = ? ORDER BY nome", p)) {
    if (vistos.has(m.chave)) continue;
    vistos.add(m.chave);
    const partes = [(TIPOS_REM[m.tipo || "medicamento"] || "Medicamento").toLowerCase() + ", sem receita", m.dose, m.frequencia].filter(Boolean);
    saida.push({ chave: m.chave, nome: m.nome, origem: "manual", detalhe: partes.join(", "), id: m.id, tipo: m.tipo || "medicamento" });
  }
  const tomados = new Set((await ler(db, "SELECT chave FROM remedios_tomados WHERE pessoa = ? AND dia = ?", p, R.hoje)).map((r) => r.chave));
  const doses = new Map();
  for (const r of await ler(db, "SELECT chave, hora FROM remedios_doses WHERE pessoa = ? AND dia = ? ORDER BY id", p, R.hoje)) (doses.get(r.chave) || doses.set(r.chave, []).get(r.chave)).push(r.hora);
  for (const o of saida) {
    const d = doses.get(o.chave) || [];
    o.tomado = tomados.has(o.chave);
    o.doses = Math.max(d.length, o.tomado ? 1 : 0);
    o.ultima_dose = [...d].reverse().find((h) => h) || "";
    o.horas = d.filter((h) => h);
    o.tomado_texto = textoHoras(o.horas);
  }
  return saida;
}

async function remediosAdicionar(db, p, R, nome, tipo, dose, frequencia) {
  nome = espacos(nome); tipo = txt(tipo || "medicamento").trim().toLowerCase(); dose = espacos(dose); frequencia = espacos(frequencia);
  if (!nome) erro("Informe o nome.");
  if (!(tipo in TIPOS_REM)) erro("Escolha o tipo: medicamento, suplemento ou procedimento.");
  if ([...nome].length > 80 || /[<>{}]/.test(nome + dose + frequencia)) erro("Informe só o nome, com até 80 letras, sem símbolos.");
  if ([...dose].length > 40 || [...frequencia].length > 60) erro("A dose aceita até 40 letras e a frequência até 60.");
  const k = chaveNome(nome, true);
  if (!k) erro("Informe o nome.");
  if ((await remediosOpcoes(db, p, R)).some((o) => o.chave === k)) erro("Esse item já está na lista.");
  await exec(db, "INSERT INTO remedios_manuais (pessoa, nome, chave, criado, tipo, dose, frequencia) VALUES (?,?,?,?,?,?,?)", p, nome, k, R.stamp, tipo, dose, frequencia);
  return { nome, chave: k, tipo };
}
async function remediosRemover(db, p, mid) {
  const i = Number.parseInt(mid, 10);
  if (!Number.isFinite(i)) erro("Remédio inválido.");
  const r = await ler(db, "SELECT chave FROM remedios_manuais WHERE pessoa = ? AND id = ?", p, i);
  if (!r.length) erro("Esse remédio não está cadastrado à mão.");
  await exec(db, "DELETE FROM remedios_tomados WHERE pessoa = ? AND chave = ?", p, r[0].chave);
  await exec(db, "DELETE FROM remedios_doses WHERE pessoa = ? AND chave = ?", p, r[0].chave);
  await exec(db, "DELETE FROM remedios_manuais WHERE pessoa = ? AND id = ?", p, i);
}
async function remediosMarcar(db, p, R, chave, tomado, dia) {
  const d = dataDoRegistro(dia, R);
  const op = (await remediosOpcoes(db, p, R)).find((o) => o.chave === chave);
  if (!op) erro("Remédio não encontrado na lista.");
  const sim = [true, 1, "1", "true", "on", "sim"].includes(tomado);
  if (sim) {
    const n = (await ler(db, "SELECT COUNT(*) AS n FROM remedios_doses WHERE pessoa = ? AND dia = ? AND chave = ?", p, d, chave))[0].n;
    if (d === R.hoje || n === 0) await exec(db, "INSERT INTO remedios_doses (pessoa, dia, chave, nome, hora, criado) VALUES (?,?,?,?,?,?)", p, d, chave, op.nome, d === R.hoje ? R.hhmm : "", R.stamp);
    await exec(db, "INSERT INTO remedios_tomados (pessoa, dia, chave, nome, atualizado) VALUES (?,?,?,?,?) ON CONFLICT(pessoa, dia, chave) DO UPDATE SET atualizado=excluded.atualizado", p, d, chave, op.nome, R.stamp);
  } else {
    const ultima = await ler(db, "SELECT id FROM remedios_doses WHERE pessoa = ? AND dia = ? AND chave = ? ORDER BY id DESC LIMIT 1", p, d, chave);
    if (ultima.length) await exec(db, "DELETE FROM remedios_doses WHERE pessoa = ? AND id = ?", p, ultima[0].id);
    const restantes = (await ler(db, "SELECT COUNT(*) AS n FROM remedios_doses WHERE pessoa = ? AND dia = ? AND chave = ?", p, d, chave))[0].n;
    if (restantes === 0) await exec(db, "DELETE FROM remedios_tomados WHERE pessoa = ? AND dia = ? AND chave = ?", p, d, chave);
  }
  const atual = d === R.hoje ? ((await remediosOpcoes(db, p, R)).find((o) => o.chave === chave) || {}) : {};
  return { dia: d, chave, nome: op.nome, tomado: sim, doses: atual.doses === undefined ? (sim ? 1 : 0) : atual.doses };
}

async function remediosLista(db, p, R, dias = 30) {
  dias = Math.max(7, Math.min(Number.parseInt(dias, 10) || 30, 365));
  const de = somaDias(R.hoje, -dias);
  const ops = await remediosOpcoes(db, p, R);
  const receitas = new Map();
  for (const r of await ler(db, "SELECT medicamento, dia, validade FROM receitas WHERE pessoa = ? ORDER BY dia DESC, id DESC", p)) { const k = chaveNome(r.medicamento, true); if (!receitas.has(k)) receitas.set(k, r); }
  const feitas = new Map();
  for (const r of await ler(db, "SELECT dia, chave FROM remedios_tomados WHERE pessoa = ? AND dia >= ?", p, de)) (feitas.get(r.chave) || feitas.set(r.chave, new Set()).get(r.chave)).add(r.dia);
  const coletadas = new Map();
  for (const e of await ler(db, "SELECT titulo, dia, texto FROM saude_eventos WHERE pessoa = ? AND tipo = 'medicamento' AND dia >= ? ORDER BY inicio", p, de)) {
    const t = txt(e.texto).trim().toLowerCase();
    const estado = t.includes("interagido") || t.includes("registrad") ? "sem_registro" : t.startsWith("ignorad") ? "ignoradas" : t.startsWith("tomad") ? "tomadas" : "outras";
    const k = chaveNome(e.titulo, true);
    const d = coletadas.get(k) || coletadas.set(k, { nome: e.titulo, tokens: tokens(e.titulo), tomadas: 0, ignoradas: 0, sem_registro: 0, outras: 0, ultima: "" }).get(k);
    d[estado] += 1;
    if (estado === "tomadas" && e.dia > d.ultima) d.ultima = e.dia;
  }
  const usadas = new Set(), saida = [];
  for (const o of ops) {
    const item = { ...o }, r = receitas.get(o.chave);
    let c = null;
    for (const [k, x] of coletadas) if (!usadas.has(k) && mesmo(x.tokens, tokens(o.nome))) { c = x; break; }
    if (c) usadas.add(chaveNome(c.nome, true));
    const partes = [];
    if (r) { const v = r.validade; partes.push(`receita de ${brData(r.dia)}` + (v ? `, validade ${brData(v)}` + (v < R.hoje ? " (vencida)" : "") : "")); } else partes.push(o.detalhe);
    const nDias = (feitas.get(o.chave) || new Set()).size;
    if (nDias) partes.push(`${nDias} dia(s) marcados por você nos últimos ${dias} dias`);
    if (c && (c.tomadas || c.ignoradas)) partes.push(`app Saúde: ${c.tomadas} tomada(s), ${c.ignoradas} ignorada(s)` + (c.ultima ? `, a última em ${brData(c.ultima)}` : ""));
    else if (c && c.sem_registro) partes.push(`app Saúde: ${c.sem_registro} dose(s) previstas sem registro`);
    if (!nDias && !(c && (c.tomadas || c.ignoradas))) partes.push("nenhuma dose registrada no período");
    item.resumo = partes.join("; ");
    saida.push(item);
  }
  for (const [k, c] of coletadas) {
    if (usadas.has(k)) continue;
    saida.push({ chave: "saude-" + k, nome: c.nome, origem: "saude", tipo: "medicamento", id: 0, tomado: false, doses: 0, tomado_texto: "", horas: [], ultima_dose: "",
      detalhe: "só no app Saúde, sem receita no Prontuário", resumo: `só no app Saúde, sem receita no Prontuário; ${c.tomadas} tomada(s), ${c.ignoradas} ignorada(s), ${c.sem_registro} sem registro` });
  }
  return saida;
}

// ------------------------------------------------------------------------------------------------ perfil
const SEXOS = [["feminino", "Feminino"], ["masculino", "Masculino"], ["nao_informado", "Prefiro não dizer"]];
const GENEROS = [["mulher", "Mulher"], ["homem", "Homem"], ["nao_binario", "Não binário"], ["nao_informado", "Prefiro não dizer"]];
const ATIVIDADE = [["nao_informado", "Prefiro não informar"], ["assexual", "Assexual"], ["nao", "Sem atividade sexual no momento"], ["fixa", "Com parceria fixa"], ["varias", "Com mais de uma parceria"]];
export const FASES = [["nenhuma", "Nenhuma"], ["adulto_jovem", "Adulto jovem"], ["meia_idade", "Meia-idade"], ["terceira_idade", "Terceira idade"], ["planejando", "Planejando ter filhos"], ["terapia_hormonal", "Em terapia hormonal"],
  ["gestante", "Gestante"], ["pos_parto", "Pós-parto"], ["amamentando", "Amamentando"], ["climaterio", "Climatério"], ["menopausa", "Menopausa"], ["pos_menopausa", "Pós-menopausa"],
  ["paternidade_recente", "Paternidade recente"], ["andropausa", "Andropausa"]];
const FASES_DO_SEXO = { gestante: "feminino", pos_parto: "feminino", amamentando: "feminino", climaterio: "feminino", menopausa: "feminino", pos_menopausa: "feminino", paternidade_recente: "masculino", andropausa: "masculino" };
const SANGUE = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
const FLUXOS = [[1, "Leve"], [2, "Moderado"], [3, "Intenso"]];
const CAMPOS = ["nome", "sexo", "genero", "ciclo", "nascimento", "sangue", "atividade", "fase"];
const PADRAO = { nome: "", sexo: "nao_informado", genero: "nao_informado", ciclo: "0", nascimento: "", sangue: "", atividade: "nao_informado", fase: "nenhuma" };
const PERFIL_TIPOS = { condicao: "condição ou doença", cirurgia: "cirurgia ou procedimento", alergia: "alergia", convenio: "convênio ou plano", medico: "médico ou serviço de confiança", outro: "outra informação" };
const faseServe = (fase, sexo) => { const ex = FASES_DO_SEXO[fase]; return ex === undefined || sexo === ex || sexo === "nao_informado"; };

export async function ajuste(db, p, chave) { const r = await ler(db, "SELECT valor FROM perfil_ajustes WHERE pessoa = ? AND chave = ?", p, chave); return r.length ? r[0].valor : ""; }
export async function definirAjuste(db, p, chave, valor) { await exec(db, "INSERT INTO perfil_ajustes (pessoa, chave, valor) VALUES (?,?,?) ON CONFLICT(pessoa, chave) DO UPDATE SET valor = excluded.valor", p, chave, valor); }

export async function perfilLer(db, p) {
  const bruto = {};
  for (const r of await ler(db, "SELECT chave, valor FROM perfil_ajustes WHERE pessoa = ? AND (chave LIKE 'p\\_%' ESCAPE '\\' OR chave LIKE 'po\\_%' ESCAPE '\\')", p)) bruto[r.chave] = r.valor;
  const pf = {};
  for (const c of CAMPOS) pf[c] = bruto["p_" + c] || PADRAO[c];
  pf.nome = bruto.p_nome || ""; pf.nascimento = bruto.p_nascimento || ""; pf.sangue = bruto.p_sangue || "";
  const antigo = bruto.p_gestacao || "";
  if (pf.fase === "nenhuma" && (antigo === "gestante" || antigo === "amamentando")) pf.fase = antigo;
  if (!ATIVIDADE.some((x) => x[0] === pf.atividade)) pf.atividade = "nao_informado";
  if (pf.sexo === "masculino") pf.ciclo = "0"; else if (pf.sexo === "feminino") pf.ciclo = "1";
  if (!faseServe(pf.fase, pf.sexo)) pf.fase = "nenhuma";
  if (!GENEROS.some((x) => x[0] === pf.genero)) pf.genero = "nao_informado";
  pf.origem = {}; for (const c of CAMPOS) pf.origem[c] = bruto["po_" + c] || "";
  return pf;
}
export const cicloAtivo = (pf) => pf.sexo === "feminino" || (pf.sexo === "nao_informado" && pf.ciclo === "1");
export function idade(pf, R) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(pf.nascimento || "");
  if (!m) return 0;
  const [a, me, d] = [+m[1], +m[2], +m[3]], [ha, hm, hd] = [+R.hoje.slice(0, 4), +R.hoje.slice(5, 7), +R.hoje.slice(8, 10)];
  return ha - a - ((hm < me || (hm === me && hd < d)) ? 1 : 0);
}
function perfilOpcoes(pf) {
  const s = pf.sexo;
  return { mostrar_caixa_ciclo: s === "nao_informado", fases: FASES.filter((f) => faseServe(f[0], s)).map(([valor, rotulo]) => ({ valor, rotulo })),
    sexos: SEXOS.map(([valor, rotulo]) => ({ valor, rotulo })), generos: GENEROS.map(([valor, rotulo]) => ({ valor, rotulo })), atividade: ATIVIDADE.map(([valor, rotulo]) => ({ valor, rotulo })), sangue: SANGUE.filter(Boolean) };
}
async function perfilDefinir(db, p, R, campo, valor, origem = "usuario") {
  if (!CAMPOS.includes(campo)) erro("Campo desconhecido.");
  let v = txt(valor).trim();
  const validos = { sexo: SEXOS.map((x) => x[0]), genero: GENEROS.map((x) => x[0]), atividade: ATIVIDADE.map((x) => x[0]), fase: FASES.map((x) => x[0]), sangue: SANGUE, ciclo: ["0", "1"] };
  if (campo === "ciclo") v = ["1", "true", "True", "on", "sim"].includes(v) ? "1" : "0";
  if (campo in validos && !validos[campo].includes(v)) erro("Escolha uma das opções da lista.");
  if (campo === "nome") v = [...espacos(v)].slice(0, 80).join("");
  if (campo === "nascimento" && v) {
    if (!diaValido(v)) erro("A data de nascimento é AAAA-MM-DD.");
    if (!(v >= "1900-01-01" && v <= R.hoje)) erro("Data de nascimento inválida.");
  }
  const atual = await perfilLer(db, p);
  if (campo === "fase" && !faseServe(v, atual.sexo)) erro("Essa opção não se aplica ao sexo informado.");
  if (campo === "ciclo" && v === "1" && atual.sexo === "masculino") erro("O registro de ciclo não se aplica ao sexo informado.");
  await definirAjuste(db, p, "p_" + campo, v); await definirAjuste(db, p, "po_" + campo, origem);
}
async function perfilAparelho(db, p, R, dados) {
  const pf = await perfilLer(db, p), feito = [];
  for (const campo of ["sexo", "nascimento", "sangue"]) {
    const v = txt((dados || {})[campo]).trim();
    if (!v || pf.origem[campo] === "usuario") continue;
    try { await perfilDefinir(db, p, R, campo, v, "aparelho"); feito.push(campo); } catch (e) { if (!(e instanceof ErroRegistro)) throw e; }
  }
  return { aplicados: feito };
}
async function perfilItens(db, p) { return (await ler(db, "SELECT id, tipo, texto, desde FROM perfil_clinico WHERE pessoa = ? ORDER BY tipo, id", p)).map((r) => ({ id: r.id, tipo: r.tipo, texto: r.texto, desde: r.desde })); }
async function perfilAdicionar(db, p, R, tipo, texto, desde) {
  tipo = txt(tipo).normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().trim().replace(/ /g, "_");
  if (!(tipo in PERFIL_TIPOS)) erro("Tipo inválido. Use: " + Object.keys(PERFIL_TIPOS).join(", ") + ".");
  texto = [...espacos(texto)].slice(0, 200).join("");
  if ([...texto].length < 2) erro("Escreva a informação (por exemplo: asma, uma alergia ou o nome do convênio).");
  if (desde && !/^\d{4}(?:-\d{2}-\d{2})?$/.test(desde)) erro("A data de início é AAAA ou AAAA-MM-DD.");
  await exec(db, "INSERT OR IGNORE INTO perfil_clinico (pessoa, tipo, texto, desde, fonte, criado) VALUES (?,?,?,?,?,?)", p, tipo, texto, desde, "usuario", R.stamp);
}
async function perfilRemover(db, p, pid) {
  const i = Number.parseInt(pid, 10) || 0;
  if (!(await ler(db, "SELECT id FROM perfil_clinico WHERE pessoa = ? AND id = ?", p, i)).length) erro(`Não há item ${i} no perfil.`);
  await exec(db, "DELETE FROM perfil_clinico WHERE pessoa = ? AND id = ?", p, i);
}

// ------------------------------------------------------------------------------------------------ ciclo
async function cicloRegistrar(db, p, R, dia, fluxo) {
  if (!cicloAtivo(await perfilLer(db, p))) erro("O ciclo menstrual não está ativo no perfil.");
  const n = Number.parseInt(fluxo, 10);
  if (!FLUXOS.some((f) => f[0] === n)) erro("Escolha o fluxo: leve, moderado ou intenso.");
  const d = dataDoRegistro(dia, R, 365);
  await exec(db, "INSERT INTO ciclo_menstrual (pessoa, dia, fluxo, atualizado) VALUES (?,?,?,?) ON CONFLICT(pessoa, dia) DO UPDATE SET fluxo=excluded.fluxo, atualizado=excluded.atualizado", p, d, n, R.stamp);
  return { dia: d, fluxo: n, rotulo: FLUXOS.find((f) => f[0] === n)[1] };
}
export async function cicloResumo(db, p, R) {
  const inicios = [];
  let anterior = null;
  for (const r of await ler(db, "SELECT dia, fluxo FROM ciclo_menstrual WHERE pessoa = ? ORDER BY dia", p)) {
    if (anterior === null || diffDias(r.dia, anterior) > 3) inicios.push(r.dia);
    anterior = r.dia;
  }
  const duracoes = inicios.slice(1).map((b, i) => diffDias(b, inicios[i]));
  const ult = duracoes.slice(-6);
  const x = ult.length ? ult.reduce((a, b) => a + b, 0) / ult.length : 0, f = Math.floor(x);
  const mediaPy = x - f === 0.5 ? (f % 2 === 0 ? f : f + 1) : Math.round(x);   // round() do Python: no meio vai para o par
  const prox = inicios.length && mediaPy ? somaDias(inicios[inicios.length - 1], mediaPy) : "";
  return { inicios, duracoes, media: mediaPy, ultimo_inicio: inicios.length ? inicios[inicios.length - 1] : "", proximo_previsto: prox, dias_desde_o_ultimo: inicios.length ? diffDias(R.hoje, inicios[inicios.length - 1]) : 0 };
}

// ------------------------------------------------------------------------------------------------ metas e hábitos
const METAS = { agua: ["Água", "copos por dia", 1, 30, 8, 1], frutas_legumes: ["Frutas e legumes", "porções por dia", 1, 20, 5, 1], passos: ["Passos", "passos por dia", 1000, 50000, 6000, 500], sono: ["Sono", "horas por noite", 4, 12, 7, 0.5] };
const g = (v) => String(Number(v));   // formato %g para números simples
export async function metasDefinidas(db, p) {
  const saida = {};
  for (const m of Object.keys(METAS)) { const v = await ajuste(db, p, `meta|${m}`); if (v) { const n = Number(v); if (Number.isFinite(n)) saida[m] = n; } }
  return saida;
}
async function metasDefinir(db, p, metrica, valor) {
  if (!(metrica in METAS)) erro("Meta inválida.");
  const [rot, un, mn, mx] = METAS[metrica];
  if (valor === null || valor === undefined || valor === "") { await definirAjuste(db, p, `meta|${metrica}`, ""); return { metrica, valor: null }; }
  const v = Number(txt(valor).replace(",", "."));
  if (!Number.isFinite(v) || txt(valor).trim() === "") erro(`Informe um número para a meta de ${rot.toLowerCase()}.`);
  if (!(v >= mn && v <= mx)) erro(`A meta de ${rot.toLowerCase()} fica entre ${g(mn)} e ${g(mx)} (${un}).`);
  await definirAjuste(db, p, `meta|${metrica}`, g(v));
  return { metrica, valor: v };
}
export async function serieMeta(db, p, metrica, de) {
  const bruta = async (m) => new Map((await ler(db, "SELECT dia, valor FROM saude_diaria WHERE pessoa = ? AND metrica = ? AND dia >= ? ORDER BY dia", p, m, de)).map((r) => [r.dia, r.valor]));
  const copos = async (grupo) => new Map((await ler(db, "SELECT dia, porcoes FROM alimentacao_diaria WHERE pessoa = ? AND grupo = ? AND dia >= ? ORDER BY dia", p, grupo, de)).map((r) => [r.dia, r.porcoes]));
  if (metrica === "agua") {
    const por = await bruta("x:dietary_water");
    for (const [d, c] of await copos("agua")) por.set(d, Math.max(por.get(d) || 0, c * COPO_ML));
    return new Map([...por].map(([d, v]) => [d, v / COPO_ML]));
  }
  if (metrica === "frutas_legumes") {
    const fr = await copos("frutas"), lg = await copos("legumes"), saida = new Map();
    for (const d of new Set([...fr.keys(), ...lg.keys()])) saida.set(d, (fr.get(d) || 0) + (lg.get(d) || 0));
    return saida;
  }
  if (metrica === "passos") return bruta("passos");
  if (metrica === "sono") return new Map([...await bruta("sono_total")].filter(([, v]) => v >= SONO_MIN).map(([d, v]) => [d, v / 60]));
  return new Map();
}
export function fmtMeta(metrica, v) {
  if (metrica === "sono" || metrica === "agua" || metrica === "frutas_legumes") return f1(v).replace(".", ",");
  return milhar(arred(v));
}
async function metasProgresso(db, p, R) {
  const fim = somaDias(R.hoje, -1), ini = somaDias(R.hoje, -7), def = await metasDefinidas(db, p), saida = [];
  for (const [m, [rot, un, mn, mx, pad, passo]] of Object.entries(METAS)) {
    const s = [...(await serieMeta(db, p, m, ini))].filter(([d]) => d >= ini && d <= fim).map(([, v]) => v);
    const meta = def[m] === undefined ? null : def[m];
    saida.push({ chave: m, rotulo: rot, unidade: un, minimo: mn, maximo: mx, passo, sugerida: pad, meta, media: s.length ? s.reduce((a, b) => a + b, 0) / s.length : null,
      dias_com_dado: s.length, dias_na_meta: meta !== null ? s.filter((v) => v >= meta).length : null });
  }
  return saida;
}
function textoProgresso(x) {
  if (x.meta === null) return "Sem meta definida.";
  if (!x.dias_com_dado) return "Sem registro nos últimos 7 dias.";
  return `Meta cumprida em ${x.dias_na_meta} de ${x.dias_com_dado} dias com registro (média de ${fmtMeta(x.chave, x.media)}).`;
}

// ------------------------------------------------------------------------------------------------ lembretes
const TIPOS_LEMB = {
  remedio: { rotulo: "Remédio", por_alvo: true, contagem: false, maximo: 6 }, humor: { rotulo: "Humor", por_alvo: false, contagem: true, maximo: 3 },
  agua: { rotulo: "Água", por_alvo: false, contagem: false, maximo: 12 }, frutas: { rotulo: "Frutas", por_alvo: false, contagem: false, maximo: 4 },
  legumes: { rotulo: "Legumes", por_alvo: false, contagem: false, maximo: 4 },
  ciclo: { rotulo: "Ciclo menstrual", por_alvo: false, contagem: false, maximo: 2, so: "ciclo" },
  prenatal: { rotulo: "Pré-natal", por_alvo: false, contagem: false, maximo: 2, so: "gestante" },
};
// Tipos que dependem do perfil (ciclo menstrual ativo; fase gestante) só aparecem para quem os tem.
const tipoServe = (info, pf) => !info.so || (info.so === "ciclo" ? cicloAtivo(pf) : pf.fase === "gestante");
const DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];
const HORA = /^([01]\d|2[0-3]):([0-5]\d)$/;
const ORDEM_DIAS = { segunda: 0, "2a": 0, terca: 1, "3a": 1, quarta: 2, "4a": 2, quinta: 3, "5a": 3, sexta: 4, "6a": 4, sabado: 5, domingo: 6 };
function horariosLista(valor) {
  if (typeof valor === "string") valor = valor.split(",");
  const saida = [];
  for (let h of valor || []) { h = txt(h).trim(); if (!h) continue; if (!HORA.test(h)) erro("Horário inválido. Use horas e minutos, como 08:00."); if (!saida.includes(h)) saida.push(h); }
  return saida.sort();
}
function diasLista(valor) {
  if (Array.isArray(valor)) valor = valor.map(String).join("");
  return [...new Set([...txt(valor)].filter((c) => "0123456".includes(c)))].sort().join("");
}
export function diasDaPosologia(texto) {
  let t = txt(texto).normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase();
  t = t.replace(/(\d)\s*[ªº]/g, "$1a").replace(/-feira/g, "").replace(/feira/g, "");
  const nomes = Object.keys(ORDEM_DIAS).sort((a, b) => b.length - a.length).join("|");
  if (/dias? uteis/.test(t)) return "01234";
  if (/fins? de semana|final de semana/.test(t)) return "56";
  const m = new RegExp(`\\b(${nomes})s?\\s*(?:a|ate|-)\\s*(${nomes})s?\\b`).exec(t);
  if (m) {
    const a = ORDEM_DIAS[m[1]], b = ORDEM_DIAS[m[2]], ds = [];
    if (a <= b) for (let i = a; i <= b; i++) ds.push(i); else { for (let i = a; i < 7; i++) ds.push(i); for (let i = 0; i <= b; i++) ds.push(i); }
    return ds.map(String).sort().join("");
  }
  const achados = [...new Set(Array.from(t.matchAll(new RegExp(`\\b(${nomes})s?\\b`, "g")), (x) => ORDEM_DIAS[x[1]]))].sort((a, b) => a - b);
  return achados.length && /\bs?(?:aos?|nas?|nos?|toda|todo|todas|todos|e)\b/.test(t) ? achados.join("") : "";
}
async function sugestaoDias(db, p, chave) {
  for (const x of await ler(db, "SELECT medicamento, posologia FROM receitas WHERE pessoa = ? ORDER BY dia DESC, id DESC", p)) if (chaveNome(x.medicamento, true) === chave) return diasDaPosologia(x.posologia);
  return "";
}
async function lembretesDefinir(db, p, R, tipo, alvo, ativo, horarios, dias, mostrarNome) {
  if (!(tipo in TIPOS_LEMB)) erro("Tipo de lembrete desconhecido.");
  if (!tipoServe(TIPOS_LEMB[tipo], await perfilLer(db, p))) erro("Esse lembrete não se aplica ao seu perfil.");
  alvo = txt(alvo);
  if (tipo !== "remedio") alvo = "";
  if (TIPOS_LEMB[tipo].por_alvo && !(await remediosOpcoes(db, p, R)).some((o) => o.chave === alvo)) erro("Esse remédio não está na lista.");
  const hs = horariosLista(horarios);
  if (hs.length > TIPOS_LEMB[tipo].maximo) erro(`No máximo ${TIPOS_LEMB[tipo].maximo} horários por dia.`);
  const ds = diasLista(dias === undefined ? "0123456" : dias);
  const lig = !!ativo && !["0", "false", "nao", "não"].includes(txt(ativo).toLowerCase());
  if (lig && !hs.length) erro("Escolha ao menos um horário para ligar o lembrete.");
  if (lig && !ds) erro("Escolha ao menos um dia da semana.");
  const mostrar = (mostrarNome === undefined ? true : !!mostrarNome) && !["0", "false", "nao", "não"].includes(txt(mostrarNome === undefined ? 1 : mostrarNome).toLowerCase());
  await exec(db, "INSERT INTO lembretes (pessoa, tipo, alvo, ativo, horarios, dias, mostrar_nome, atualizado) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(pessoa, tipo, alvo) DO UPDATE SET ativo=excluded.ativo, horarios=excluded.horarios, dias=excluded.dias, mostrar_nome=excluded.mostrar_nome, atualizado=excluded.atualizado",
    p, tipo, alvo, lig ? 1 : 0, hs.join(","), ds || "0123456", mostrar ? 1 : 0, R.stamp);
  return { tipo, alvo, ativo: lig, horarios: hs, dias: ds };
}
async function lembretesListar(db, p, R) {
  const salvos = new Map((await ler(db, "SELECT * FROM lembretes WHERE pessoa = ?", p)).map((r) => [r.tipo + "\0" + r.alvo, r]));
  const saida = [], pf = await perfilLer(db, p);
  for (const [tipo, info] of Object.entries(TIPOS_LEMB)) {
    if (!tipoServe(info, pf)) continue;
    const alvos = tipo === "remedio" ? (await remediosOpcoes(db, p, R)).map((o) => [o.chave, o.nome]) : [["", ""]];
    for (const [alvo, nome] of alvos) {
      const r = salvos.get(tipo + "\0" + alvo), sug = tipo === "remedio" ? await sugestaoDias(db, p, alvo) : "";
      saida.push({ tipo, alvo, rotulo: nome || info.rotulo, grupo: info.rotulo, ativo: !!(r && r.ativo), horarios: (r ? r.horarios : "").split(",").filter(Boolean),
        dias: r ? r.dias : (sug || "0123456"), dias_sugeridos: sug, mostrar_nome: r ? !!r.mostrar_nome : true, maximo: info.maximo, contagem: info.contagem });
    }
  }
  return saida;
}
const horaTexto = (h) => { const [hh, mm] = h.split(":"); return mm === "00" ? `${hh}h` : `${hh}h${mm}`; };
function textoLembrete(item, h, n, total) {
  if (item.tipo === "remedio") return `Está na hora de tomar seu remédio${item.mostrar_nome ? " " + item.rotulo : ""}. Lembrete das ${horaTexto(h)}.`;
  if (item.tipo === "agua") return `Hora de beber água. Lembrete das ${horaTexto(h)}.`;
  if (item.tipo === "frutas") return `Que tal uma fruta agora? Lembrete das ${horaTexto(h)}.`;
  if (item.tipo === "legumes") return `Lembre-se de incluir legumes na sua refeição. Lembrete das ${horaTexto(h)}.`;
  if (item.tipo === "ciclo") return `Registre o seu ciclo menstrual de hoje: fluxo e sintomas.`;
  if (item.tipo === "prenatal") return `Pré-natal: confira as próximas consultas e os exames e registre como você está hoje.`;
  return `Como está o seu humor agora?${total > 1 ? ` Registro ${n}/${total}.` : ""}`;
}
async function lembretesProximos(db, p, R, dias = 3) {
  const doses = new Map((await remediosOpcoes(db, p, R)).map((o) => [o.chave, o.doses]));
  const feitasHumor = (await ler(db, "SELECT COUNT(*) AS n FROM humor_leituras WHERE pessoa = ? AND dia = ?", p, R.hoje))[0].n;
  const agoraLocal = `${R.hoje} ${R.hhmm}`, saida = [];
  for (const item of await lembretesListar(db, p, R)) {
    if (!item.ativo) continue;
    const total = item.horarios.length;
    for (let delta = 0; delta < dias; delta++) {
      const d = somaDias(R.hoje, delta);
      if (!item.dias.includes(String(diaSemana(d)))) continue;
      item.horarios.forEach((h, i) => {
        const n = i + 1;
        if (`${d} ${h}` <= agoraLocal) return;
        if (delta === 0 && item.tipo === "remedio" && (doses.get(item.alvo) || 0) >= n) return;
        if (delta === 0 && item.tipo === "humor" && feitasHumor >= n) return;
        saida.push({ id: `${item.tipo}:${item.alvo}:${d}:${h}`, tipo: item.tipo, alvo: item.alvo, dia: d, hora: h, titulo: "Studio Health", corpo: textoLembrete(item, h, n, total), n, total, ultima: n === total, destino: "habitos" });
      });
    }
  }
  return saida.sort((a, b) => (a.dia < b.dia ? -1 : a.dia > b.dia ? 1 : a.hora < b.hora ? -1 : a.hora > b.hora ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

// ------------------------------------------------------------------------------------------------ rotas do app
// Mesmas rotas e mesmas respostas de /api/app/v1/<rota> do servidor: `corpo` nulo é leitura, com corpo é gravação.
export async function rotaApp(db, p, caminho, corpo, agora = new Date(), offMin = -180) {
  const R = new Relogio(agora, offMin), c = corpo || {}, dia10 = txt(c.dia).slice(0, 10);
  if (corpo) {
    let r = {};
    switch (caminho) {
      case "humor": r = await humorRegistrar(db, p, R, c.nivel, dia10, await humorPorPeriodos(db, p)); break;
      case "metas": r = await metasDefinir(db, p, txt(c.metrica), c.valor); break;
      case "lembretes": r = await lembretesDefinir(db, p, R, txt(c.tipo), txt(c.alvo), c.ativo, c.horarios || [], c.dias === undefined ? "0123456" : c.dias, c.mostrar_nome === undefined ? true : c.mostrar_nome); break;
      case "perfil":
        if (c.aparelho && typeof c.aparelho === "object") r = await perfilAparelho(db, p, R, c.aparelho);
        else if (c.acao === "adicionar_item") await perfilAdicionar(db, p, R, txt(c.tipo), txt(c.texto), txt(c.desde).trim());
        else if (c.acao === "remover_item") await perfilRemover(db, p, c.id);
        else await perfilDefinir(db, p, R, txt(c.campo), c.valor);
        break;
      case "ciclo":
        if (txt(c.acao || "registrar") === "remover") await exec(db, "DELETE FROM ciclo_menstrual WHERE pessoa = ? AND dia = ?", p, txt(c.dia).slice(0, 10));
        else r = await cicloRegistrar(db, p, R, dia10, c.fluxo === undefined ? 2 : c.fluxo);
        break;
      case "sintomas":
        if (txt(c.acao || "registrar") === "remover") await sintomasRemover(db, p, c.id);
        else r = await sintomasRegistrar(db, p, R, txt(c.sintoma), c.intensidade === undefined ? 2 : c.intensidade, dia10);
        break;
      case "remedios": {
        const a = txt(c.acao || "marcar");
        if (a === "adicionar") r = await remediosAdicionar(db, p, R, txt(c.nome), txt(c.tipo || "medicamento"), txt(c.dose), txt(c.frequencia));
        else if (a === "remover") await remediosRemover(db, p, c.id);
        else r = await remediosMarcar(db, p, R, txt(c.chave), c.tomado, dia10);
        break;
      }
      case "alimentacao": r = await alimentacaoRegistrar(db, p, R, txt(c.grupo), c.porcoes, dia10); break;
      default: erro("rota desconhecida");
    }
    return { ok: true, ...r };
  }
  switch (caminho) {
    case "habitos": return { ok: true, metas: (await metasProgresso(db, p, R)).map((x) => ({ chave: x.chave, rotulo: x.rotulo, unidade: x.unidade, minimo: x.minimo, maximo: x.maximo, passo: x.passo, sugerida: x.sugerida, meta: x.meta, dias_com_dado: x.dias_com_dado, dias_na_meta: x.dias_na_meta, progresso: textoProgresso(x) })), andamento: [] };
    case "humor": return { ok: true, dia: R.hoje, nivel: await humorDoDia(db, p, R.hoje), niveis: NIVEIS.map(([nivel, rotulo]) => ({ nivel, rotulo })), semana: await humorSemana(db, p, R) };
    case "perfil": { const pf = await perfilLer(db, p); const campos = {}; for (const k of CAMPOS) campos[k] = pf[k];
      return { ok: true, perfil: campos, idade: idade(pf, R), ciclo_ativo: cicloAtivo(pf), opcoes: perfilOpcoes(pf), itens: await perfilItens(db, p), tipos: Object.entries(PERFIL_TIPOS).map(([valor, r]) => ({ valor, rotulo: maiuscula(r) })) }; }
    case "ciclo": return { ok: true, ativo: cicloAtivo(await perfilLer(db, p)), fluxos: FLUXOS.map(([nivel, rotulo]) => ({ nivel, rotulo })), resumo: await cicloResumo(db, p, R),
      dias: await ler(db, "SELECT dia, fluxo FROM ciclo_menstrual WHERE pessoa = ? AND dia >= ? ORDER BY dia", p, somaDias(R.hoje, -90)) };
    case "sintomas": return { ok: true, dia: R.hoje, catalogo: CATALOGO, intensidades: INTENSIDADES.map(([nivel, rotulo]) => ({ nivel, rotulo })), semana: await sintomasSemana(db, p, R) };
    case "lembretes": return { ok: true, lembretes: await lembretesListar(db, p, R), proximos: await lembretesProximos(db, p, R), dias: DIAS_SEMANA };
    case "remedios": return { ok: true, dia: R.hoje, remedios: (await remediosLista(db, p, R)).map((o) => { const x = {}; for (const k of ["chave", "nome", "origem", "detalhe", "id", "tomado", "tipo", "doses", "tomado_texto", "resumo"]) x[k] = o[k] === undefined ? "" : o[k]; return x; }) };
    case "alimentacao": { const n = await alimentacaoDoDia(db, p, R.hoje); return { ok: true, dia: R.hoje, grupos: GRUPOS.map(([chave, rotulo], i) => ({ chave, rotulo, porcoes: n[i] })), semana: await alimentacaoSemana(db, p, R) }; }
    default: erro("rota desconhecida");
  }
}
// O que o aparelho cuida sozinho: as rotas acima.
export const ROTAS_LOCAIS = ["habitos", "humor", "perfil", "ciclo", "sintomas", "lembretes", "remedios", "alimentacao", "metas"];

// ------------------------------------------------------------------------------------------------ importação única
// Traz para o banco do aparelho o que já estava no servidor (linhas como o servidor as exporta). Nunca sobrescreve o que já existe aqui.
export const IMPORTAVEIS = ["humor_diario", "humor_leituras", "sintomas_registro", "alimentacao_diaria", "ciclo_menstrual", "remedios_manuais", "remedios_tomados", "remedios_doses", "lembretes",
  "perfil_ajustes", "perfil_clinico", "receitas", "documentos_saude", "exames_resultados", "encaminhamentos", "consultas", "atestados", "laudos", "pedidos_exame", "sugestoes_saude", "agenda_saude", "perguntas_saude"];
export async function importarLinhas(db, p, tabela, linhas) {
  if (!IMPORTAVEIS.includes(tabela)) erro("tabela não importável");
  const cols = new Set((await db.prepare(`PRAGMA table_info(${tabela})`).bind().all()).results.map((c) => c.name));
  const cmds = [];
  for (const l of linhas || []) {
    const ks = Object.keys(l).filter((k) => k !== "pessoa" && k !== "_rid" && cols.has(k));
    const sql = `INSERT OR IGNORE INTO ${tabela} (pessoa${ks.map((k) => ", " + k).join("")}) VALUES (?${ks.map(() => ", ?").join("")})`;
    cmds.push(db.prepare(sql).bind(p, ...ks.map((k) => (l[k] === undefined ? null : l[k]))));
  }
  if (cmds.length) await db.batch(cmds);
  return { recebidas: (linhas || []).length };
}

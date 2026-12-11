// Sugestões de hábitos, sugestões em geral (listar, aceitar, adiar, recusar), agenda e andamento dos hábitos no Studio Health: porta de
// studio_habitos.py, das partes de studio_clinico.py que cuidam da lista e do aceite, de studio_metas.em_andamento e da agenda de studio_exames.py.
// Mesmas regras e mesmas respostas da API do app; roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.
// As sugestões que nascem dos documentos (consulta, exame) chegam pela importação e, depois, pela leitura dos documentos no aparelho.
import { ROTAS_DOCUMENTOS, rotaDocumentos } from "./saude_documentos.js";
import { serieGrafico, ultimaNoite } from "./saude_graficos.js";
import { regrasClinicas, antigo } from "./saude_clinico.js";
import { Relogio, ErroRegistro, somaDias, diffDias, erro, brData, chaveNome, ler, exec, remediosOpcoes, serieMeta, ajuste, definirAjuste, perfilLer, cicloAtivo, idade as idadeDoPerfil, cicloResumo, FASES, metasDefinidas, fmtMeta, arred, f1, milhar, rotaApp } from "./saude_registros.js";

const txt = (v) => (v === undefined || v === null ? "" : String(v));
const SONO_MIN = 180;
const JANELA = 7, BASE_DIAS = 28, MINIMO_DIAS = 4, PAUSA_RECUSA = 28;
const SONO_BAIXO_MIN = 6 * 60 + 30, PASSOS_BAIXO = 4000, LUZ_BAIXA_MIN = 30, EXERCICIO_BAIXO_MIN = 15, FC_SOBE_BPM = 4, HRV_CAI_PCT = 0.20;
const AGUA_BAIXA_ML = 1500, FRUTAS_LEGUMES_BAIXO = 3, INTEGRAIS_BAIXO = 2, HUMOR_BAIXO = 2.5, TREINO_ALTO_MIN = 45, COPO_ML = 250;
const SINTOMA_DIAS = 4;
const ANTIDEPRESSIVOS = ["sertralina", "fluoxetina", "escitalopram", "citalopram", "paroxetina", "venlafaxina", "desvenlafaxina", "duloxetina", "bupropiona", "mirtazapina", "vortioxetina", "amitriptilina", "nortriptilina", "fluvoxamina", "clomipramina", "imipramina"];
const PARA_DORMIR = ["zolpidem", "zopiclona", "eszopiclona", "melatonina", "trazodona", "flurazepam", "doxepina"];
const HUMOR_MIN_LEITURAS = 3, HUMOR_BOM = 3.5, HUMOR_RUIM = 2.5, DOSES_MINIMAS = 3, HORA_TARDE_ANTIDEPRESSIVO = 10 * 60, HORA_TARDE_SONO = 23 * 60, HISTORICO_BLOQUEIO = 56;
const TEXTO_ALERTA = "Dor no peito, falta de ar forte ou que começou de repente precisam de atendimento de urgência: procure um serviço de saúde ou ligue 192.";
const ALERTA = /dor no peito|falta de ar|palpita/i;
const METAS = { agua: ["Água", "copos por dia"], frutas_legumes: ["Frutas e legumes", "porções por dia"], passos: ["Passos", "passos por dia"], sono: ["Sono", "horas por noite"] };
const ACAO_METRICA = { "dormir mais cedo": "sono", "caminhar 20 minutos": "passos", "beber água": "agua", "incluir frutas e legumes": "frutas_legumes" };
const DIAS_PARA_AVALIAR = 14, MELHORA_PCT = 0.10, MELHORA_SONO_MIN = 15;
const HORA_DO_LEMBRETE = { "dormir mais cedo": 21, "beber água": 10, "incluir frutas e legumes": 11 };
const RENOVACAO_DIAS = 7;
const p2 = (n) => String(n).padStart(2, "0");

export class ErroClinico extends ErroRegistro {}
const falha = (m) => { throw new ErroClinico(m); };

// ------------------------------------------------------------------------------------------------ utilidades
const duracao = (min) => { const m = arred(min); return m >= 60 ? `${Math.floor(m / 60)}h${p2(m % 60)}min` : `${m}min`; };
const semanaIso = (dia) => {   // 2026-W50, como isocalendar()
  const d = new Date(dia + "T00:00:00Z"), dow = (d.getUTCDay() + 6) % 7;
  const quinta = new Date(d.getTime() + (3 - dow) * 86400000), ano = quinta.getUTCFullYear();
  const jan4 = new Date(Date.UTC(ano, 0, 4)), semana = 1 + Math.round(((quinta - jan4) / 86400000 - 3 + ((jan4.getUTCDay() + 6) % 7)) / 7);
  return `${ano}-W${p2(semana)}`;
};
const limpo = (t, tam = 600) => txt(t).replace(/[^\p{L}\p{N}_\s().,;:%/+\-?!ºª°']/gu, " ").replace(/\s+/g, " ").trim().slice(0, tam);
const norm = (t) => txt(t).toLowerCase().normalize("NFKD").replace(/[^\x00-\x7f]/g, "").replace(/[^a-z0-9%/\s]/g, " ").replace(/\s+/g, " ").trim();
const media = (serie, ini, fim) => { const v = [...serie].filter(([d]) => d >= ini && d <= fim).map(([, x]) => x); return v.length ? [v.reduce((a, b) => a + b, 0) / v.length, v.length] : [null, 0]; };
const mediana = (v) => { const o = [...v].sort((a, b) => a - b); return o.length ? o[Math.floor(o.length / 2)] : null; };
const minutos = (hhmm) => { const [h, m] = hhmm.split(":"); return Number(h) * 60 + Number(m); };
const virgula = (s) => s.replace(".", ",");
const pascoa = (ano) => {
  const a = ano % 19, b = Math.floor(ano / 100), c = ano % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const mes = Math.floor((h + l - 7 * m + 114) / 31), dia = ((h + l - 7 * m + 114) % 31) + 1;
  return `${ano}-${p2(mes)}-${p2(dia)}`;
};
export function feriadosNacionais(ano) {
  const fixos = ["01-01", "04-21", "05-01", "09-07", "10-12", "11-02", "11-15", "12-25"];
  if (ano >= 2024) fixos.push("11-20");
  const s = new Set(fixos.map((x) => `${ano}-${x}`)), p = pascoa(ano);
  for (const n of [-48, -47, -2, 60]) s.add(somaDias(p, n));
  return s;
}
const diaUtil = (dia) => {
  for (let i = 0; i < 10; i++) {
    const dow = (new Date(dia + "T00:00:00Z").getUTCDay() + 6) % 7;
    if (dow < 5 && !feriadosNacionais(Number(dia.slice(0, 4))).has(dia)) return dia;
    dia = somaDias(dia, 1);
  }
  return dia;
};

const cand = (chave, tipo, titulo, motivo, quando = "", base = [], compromisso = "", acao = "") =>
  ({ chave, tipo, titulo: limpo(titulo, 160), motivo: limpo(motivo, 600), quando, base: [...new Set(base.filter(Boolean).map(Number))].sort((a, b) => a - b), origem: "regra", compromisso, acao });

// ------------------------------------------------------------------------------------------------ dados
async function serieSaude(db, p, metrica, de) {
  const m = new Map((await ler(db, "SELECT dia, valor FROM saude_diaria WHERE pessoa = ? AND metrica = ? AND dia >= ? ORDER BY dia", p, metrica, de)).map((r) => [r.dia, r.valor]));
  return metrica === "sono_total" ? new Map([...m].filter(([, v]) => v >= SONO_MIN)) : m;
}
const serieAlim = async (db, p, grupo, de) => new Map((await ler(db, "SELECT dia, porcoes FROM alimentacao_diaria WHERE pessoa = ? AND grupo = ? AND dia >= ? ORDER BY dia", p, grupo, de)).map((r) => [r.dia, r.porcoes]));
async function aguaMl(db, p, de) {
  const por = new Map((await ler(db, "SELECT dia, valor FROM saude_diaria WHERE pessoa = ? AND metrica = 'x:dietary_water' AND dia >= ? ORDER BY dia", p, de)).map((r) => [r.dia, r.valor]));
  for (const [d, c] of await serieAlim(db, p, "agua", de)) por.set(d, Math.max(por.get(d) || 0, c * COPO_ML));
  return por;
}
async function limite(db, p, metrica, padrao) {
  const v = (await metasDefinidas(db, p))[metrica];
  return v === undefined ? padrao : metrica === "agua" ? v * 250 : metrica === "sono" ? v * 60 : v;
}
async function fatos(db, p) {
  return {
    horarios_historico: await ler(db, "SELECT chave, estado, atualizado FROM sugestoes_saude WHERE pessoa = ? AND chave LIKE 'habito|horario-%'", p),
    habitos_recusados: await ler(db, "SELECT chave, atualizado FROM sugestoes_saude WHERE pessoa = ? AND chave LIKE 'habito|%' AND estado = 'recusada' AND resposta = ''", p),
    receitas: await ler(db, "SELECT * FROM receitas WHERE pessoa = ? ORDER BY dia, id", p),
    encaminhamentos: await ler(db, "SELECT * FROM encaminhamentos WHERE pessoa = ? ORDER BY dia, id", p),
    atestados: await ler(db, "SELECT * FROM atestados WHERE pessoa = ? ORDER BY dia, id", p),
    laudos: await ler(db, "SELECT id, documento_id, dia, modalidade, titulo FROM laudos WHERE pessoa = ? ORDER BY dia, id", p),
    pedidos: await ler(db, "SELECT * FROM pedidos_exame WHERE pessoa = ? ORDER BY dia, id", p),
    consultas: await ler(db, "SELECT * FROM consultas WHERE pessoa = ? ORDER BY dia, id", p),
    resultados: await ler(db, "SELECT chave, MAX(dia) AS dia FROM exames_resultados WHERE pessoa = ? GROUP BY chave", p),
    perfil: await ler(db, "SELECT * FROM perfil_clinico WHERE pessoa = ? ORDER BY tipo, id", p),
  };
}
const emPausa = (f, habito, hoje) => { const corte = somaDias(hoje, -PAUSA_RECUSA); return f.habitos_recusados.some((r) => r.chave.startsWith(`habito|${habito}|`) && txt(r.atualizado).slice(0, 10) >= corte); };

// ------------------------------------------------------------------------------------------------ regras de hábito
async function regraRemedios(db, p, R, f, ini, fim, semana) {
  if (emPausa(f, "remedios", R.hoje)) return [];
  const tomadas = new Map();
  for (const r of await ler(db, "SELECT dia, chave FROM remedios_tomados WHERE pessoa = ? AND dia >= ?", p, ini)) (tomadas.get(r.chave) || tomadas.set(r.chave, new Set()).get(r.chave)).add(r.dia);
  const ativos = new Set();
  for (const dias of tomadas.values()) for (const d of dias) if (d >= ini && d <= fim) ativos.add(d);
  if (ativos.size < MINIMO_DIAS) return [];
  const pos = new Map();
  for (const r of await ler(db, "SELECT medicamento, posologia FROM receitas WHERE pessoa = ? ORDER BY dia DESC, id DESC", p)) { const k = chaveNome(r.medicamento, true); if (!pos.has(k)) pos.set(k, r.posologia || ""); }
  const saida = [];
  for (const o of await remediosOpcoes(db, p, R)) {
    if (o.origem !== "receita" || /necess|\bsos\b|se dor|quando precis/i.test(pos.get(o.chave) || "")) continue;
    const t = tomadas.get(o.chave) || new Set();
    let n = 0; for (const d of t) if (ativos.has(d)) n++;
    if (n * 2 < ativos.size) saida.push(cand(`habito|remedio|${o.chave}|${semana}`, "habito", `Conferir o uso de ${o.nome}`,
      `Nos últimos ${ativos.size} dias com registro de remédios, ${o.nome} aparece como tomado em ${n}. Para quê: se foram esquecimentos, um alarme diário ajuda; se há dificuldade para tomar, vale conversar com o médico ou o farmacêutico. Não pare nem troque o remédio por conta própria.`,
      R.hoje, [], "", "conferir o uso do remédio"));
  }
  return saida;
}

const chaveSintoma = (nome) => txt(nome).normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
async function regraSintomas(db, p, R, f, ini, fim, semana) {
  if (emPausa(f, "sintomas", R.hoje)) return [];
  const por = new Map();
  for (const r of await ler(db, "SELECT dia, sintoma, intensidade FROM sintomas_registro WHERE pessoa = ? AND dia >= ?", p, ini)) {
    const m = por.get(r.sintoma) || por.set(r.sintoma, new Map()).get(r.sintoma);
    m.set(r.dia, Math.max(r.intensidade, m.get(r.dia) || 0));
  }
  for (const r of await ler(db, "SELECT dia, titulo FROM saude_eventos WHERE pessoa = ? AND tipo = 'sintoma' AND dia >= ?", p, ini)) {
    const nome = txt(r.titulo).trim();
    if (!nome) continue;
    const k = nome.slice(0, 1).toUpperCase() + nome.slice(1), m = por.get(k) || por.set(k, new Map()).get(k);
    if (!m.has(r.dia)) m.set(r.dia, 1);
  }
  const saida = [];
  for (const [nome, dias] of por) {
    const ate = [...dias.keys()].filter((d) => d >= ini && d <= fim);
    if (ate.length < SINTOMA_DIAS) continue;
    const forte = ate.some((d) => dias.get(d) >= 3), urgente = forte && ALERTA.test(nome) ? " " + TEXTO_ALERTA : "";
    saida.push(cand(`habito|sintoma|${chaveSintoma(nome)}|${semana}`, "consulta", `Conversar com o médico sobre ${nome.toLowerCase()} frequente`,
      `Nos últimos ${ate.length} dias com registro você anotou ${nome.toLowerCase()}${forte ? ", com episódios fortes" : ""}. Para quê: levar ao médico o histórico dos dias e da intensidade ajuda a entender o que está acontecendo e a combinar o acompanhamento.` + urgente,
      R.hoje, [], "", "conversar com o médico sobre o sintoma"));
  }
  return saida;
}

const direcaoJaTratada = (f, direcao, hoje) => {
  const corte = somaDias(hoje, -HISTORICO_BLOQUEIO);
  for (const r of f.horarios_historico) {
    if (!r.chave.startsWith(`habito|${direcao}|`)) continue;
    if (r.estado === "recusada") return true;
    if (txt(r.atualizado).slice(0, 10) >= corte) return true;
  }
  return false;
};
async function humorPorPeriodo(db, p, de) {
  const g = { manha: [], tarde: [], noite: [] };
  for (const r of await ler(db, "SELECT nivel, criado FROM humor_leituras WHERE pessoa = ? AND dia >= ?", p, de)) {
    const h = parseInt(txt(r.criado).slice(11, 13), 10);
    if (Number.isNaN(h)) continue;
    g[h < 12 ? "manha" : h < 18 ? "tarde" : "noite"].push(r.nivel);
  }
  const o = {}; for (const [k, v] of Object.entries(g)) o[k] = [v.length ? v.reduce((a, b) => a + b, 0) / v.length : null, v.length];
  return o;
}
const horasDasDoses = async (db, p, chave, de) => (await ler(db, "SELECT hora FROM remedios_doses WHERE pessoa = ? AND chave = ? AND dia >= ? AND hora != '' ORDER BY id", p, chave, de)).map((r) => r.hora);

async function regraHorarioRemedios(db, p, R, f, ini, fim, semana) {
  const saida = [], de14 = somaDias(R.hoje, -14), opcoes = await remediosOpcoes(db, p, R);
  const per = await humorPorPeriodo(db, p, de14);
  const [mm, nm] = per.manha, [mt, nt] = per.tarde, [mn] = per.noite;
  if (mm !== null && mt !== null && nm >= HUMOR_MIN_LEITURAS && nt >= HUMOR_MIN_LEITURAS && mm <= HUMOR_RUIM && mt >= HUMOR_BOM && (mn === null || mn >= mt)) {
    for (const o of opcoes) {
      if (!ANTIDEPRESSIVOS.some((a) => chaveNome(o.nome, true).includes(a))) continue;
      const horas = (await horasDasDoses(db, p, o.chave, de14)).map(minutos), med = mediana(horas), direcao = `horario-humor|${o.chave}`;
      if (horas.length < DOSES_MINIMAS || med < HORA_TARDE_ANTIDEPRESSIVO || direcaoJaTratada(f, direcao, R.hoje)) continue;
      const noite = mn !== null ? ` e ${f1(mn)} à noite` : "";
      saida.push(cand(`habito|${direcao}|${semana}`, "consulta", `Conversar com o médico sobre o horário de ${o.nome}`,
        `Nos últimos 14 dias, seu humor ficou em média ${f1(mm)} de manhã e ${f1(mt)} à tarde${noite}, e você costuma tomar ${o.nome} por volta das ${p2(Math.floor(med / 60))}h${p2(med % 60)}. Para quê: vale perguntar ao médico se tomar mais cedo no dia faz sentido. Não mude o horário nem o remédio por conta própria.`,
        R.hoje, [], "", "conversar com o médico sobre o horário do remédio"));
    }
  }
  const sono = await serieSaude(db, p, "sono_total", somaDias(fim, -(JANELA + BASE_DIAS)));
  const [ms, ns] = media(sono, ini, fim);
  if (ms !== null && ns >= MINIMO_DIAS && ms < await limite(db, p, "sono", SONO_BAIXO_MIN)) {
    for (const o of opcoes) {
      if (!PARA_DORMIR.some((a) => chaveNome(o.nome, true).includes(a))) continue;
      const horas = (await horasDasDoses(db, p, o.chave, de14)).map((h) => minutos(h) + (minutos(h) < 5 * 60 ? 24 * 60 : 0)), med = mediana(horas), direcao = `horario-sono|${o.chave}`;
      if (horas.length < DOSES_MINIMAS || med < HORA_TARDE_SONO || direcaoJaTratada(f, direcao, R.hoje)) continue;
      const mh = med % (24 * 60);
      saida.push(cand(`habito|${direcao}|${semana}`, "consulta", `Conversar com o médico sobre o horário de ${o.nome}`,
        `Nos últimos ${ns} dias com registro, você dormiu em média ${duracao(ms)} por noite e costuma tomar ${o.nome} por volta das ${p2(Math.floor(mh / 60))}h${p2(mh % 60)}. Para quê: vale perguntar ao médico se tomar mais cedo ajuda no sono. Não mude o horário nem o remédio por conta própria.`,
        R.hoje, [], "", "conversar com o médico sobre o horário do remédio"));
    }
  }
  return saida;
}

export async function regrasDeHabito(db, p, R, f) {
  const hoje = R.hoje, fim = somaDias(hoje, -1), ini = somaDias(fim, -(JANELA - 1)), baseFim = somaDias(ini, -1), baseIni = somaDias(ini, -BASE_DIAS), de = baseIni;
  const semana = semanaIso(hoje), saida = [];
  const sono = await serieSaude(db, p, "sono_total", de);
  let [m, n] = media(sono, ini, fim);
  const sonoBaixo = m !== null && n >= MINIMO_DIAS && m < await limite(db, p, "sono", SONO_BAIXO_MIN);
  if (sonoBaixo && !emPausa(f, "sono", hoje)) {
    const [b, nb] = media(sono, baseIni, baseFim), ref = b && nb >= MINIMO_DIAS ? ` Nas 4 semanas anteriores a média era ${duracao(b)}.` : "";
    saida.push(cand(`habito|sono|${semana}`, "habito", "Dormir mais cedo esta semana",
      `Nos últimos ${n} dias com registro você dormiu em média ${duracao(m)} por noite.${ref} Antecipar a hora de deitar ajuda a recuperar o descanso. Ao aceitar, o lembrete avisa às 21h.`, hoje, [], "", "dormir mais cedo"));
  }
  const passos = await serieSaude(db, p, "passos", de);
  [m, n] = media(passos, ini, fim);
  if (m !== null && n >= MINIMO_DIAS && m < await limite(db, p, "passos", PASSOS_BAIXO) && !emPausa(f, "caminhada", hoje)) {
    const [luz, nl] = media(await serieSaude(db, p, "x:time_in_daylight", de), ini, fim);
    const extra = luz !== null && nl >= MINIMO_DIAS && luz < LUZ_BAIXA_MIN ? " De preferência de dia: a luz natural também ajuda o sono." : "";
    const [b, nb] = media(passos, baseIni, baseFim), ref = b && nb >= MINIMO_DIAS && b > m * 1.15 ? ` Nas 4 semanas anteriores a média era ${milhar(arred(b))} passos.` : "";
    saida.push(cand(`habito|caminhada|${semana}`, "habito", "Fazer uma caminhada de 20 minutos",
      `Nos últimos ${n} dias com registro a média foi de ${milhar(arred(m))} passos por dia.` + ref + " Uma caminhada curta e regular já faz diferença." + extra, hoje, [], "", "caminhar 20 minutos"));
  }
  const [agua, na] = media(await aguaMl(db, p, de), ini, fim);
  const aguaBaixa = agua !== null && na >= MINIMO_DIAS && agua < await limite(db, p, "agua", AGUA_BAIXA_ML);
  if (aguaBaixa && !emPausa(f, "agua", hoje))
    saida.push(cand(`habito|agua|${semana}`, "habito", "Beber mais água ao longo do dia",
      `Nos últimos ${na} dias com registro você bebeu em média ${virgula(f1(agua / 1000))} L de água por dia. Distribuir copos de água ao longo do dia ajuda a manter a hidratação. Ao aceitar, o lembrete avisa às 10h.`, hoje, [], "", "beber água"));
  const fr = await serieAlim(db, p, "frutas", de), lg = await serieAlim(db, p, "legumes", de);
  const diasReg = [...new Set([...fr.keys(), ...lg.keys()])].sort().filter((d) => d >= ini && d <= fim);
  if (diasReg.length >= MINIMO_DIAS && !emPausa(f, "alimentacao", hoje)) {
    const mediaFl = diasReg.reduce((a, d) => a + (fr.get(d) || 0) + (lg.get(d) || 0), 0) / diasReg.length;
    if (mediaFl < await limite(db, p, "frutas_legumes", FRUTAS_LEGUMES_BAIXO))
      saida.push(cand(`habito|alimentacao|${semana}`, "habito", "Incluir mais frutas e legumes nas refeições",
        `Nos últimos ${diasReg.length} dias com registro você anotou em média ${virgula(f1(mediaFl))} porções de frutas e legumes por dia. A orientação geral é de pelo menos cinco por dia; um legume no almoço e no jantar e uma fruta no lanche já aproximam disso.`, hoje, [], "", "incluir frutas e legumes"));
  }
  const integ = await serieAlim(db, p, "integrais", de);
  const diasInt = [...integ.keys()].sort().filter((d) => d >= ini && d <= fim);
  if (diasInt.length >= MINIMO_DIAS && !emPausa(f, "fibras", hoje)) {
    const mediaInt = diasInt.reduce((a, d) => a + integ.get(d), 0) / diasInt.length;
    if (mediaInt < await limite(db, p, "integrais", INTEGRAIS_BAIXO))
      saida.push(cand(`habito|fibras|${semana}`, "habito", "Incluir mais alimentos integrais e fibras",
        `Nos últimos ${diasInt.length} dias com registro você anotou em média ${virgula(f1(mediaInt))} porções de alimentos integrais por dia. Pão, arroz e massas integrais, aveia e leguminosas são fontes de fibras, que ajudam a digestão e o controle do açúcar e do colesterol no sangue.`, hoje, [], "", "incluir alimentos integrais"));
  }
  const humor = new Map((await ler(db, "SELECT dia, nivel FROM humor_diario WHERE pessoa = ? AND dia >= ?", p, de)).map((r) => [r.dia, Number(r.nivel)]));
  const [hm, nh] = media(humor, ini, fim);
  if (hm !== null && nh >= MINIMO_DIAS && hm <= HUMOR_BAIXO && !emPausa(f, "humor", hoje)) {
    const cruz = sonoBaixo ? " No mesmo período o sono também ficou curto, e dormir pouco costuma pesar no humor." : "";
    saida.push(cand(`habito|humor|${semana}`, "habito", "Reservar um tempo para o bem-estar esta semana",
      `Nos últimos ${nh} dias com registro o seu humor ficou em média ${virgula(f1(hm))} de 5.${cruz} Uma pausa no dia, um passeio ou uma conversa com alguém de confiança ajudam; se esse humor continuar, vale conversar com um profissional de saúde.`, hoje, [], "", "reservar um tempo para o bem-estar"));
  }
  saida.push(...await regraRemedios(db, p, R, f, ini, fim, semana));
  saida.push(...await regraSintomas(db, p, R, f, ini, fim, semana));
  saida.push(...await regraHorarioRemedios(db, p, R, f, ini, fim, semana));
  const [exer, ne] = media(await serieSaude(db, p, "x:apple_exercise_time", de), ini, fim);
  if (exer !== null && ne >= MINIMO_DIAS && exer < EXERCICIO_BAIXO_MIN && !emPausa(f, "exercicio", hoje))
    saida.push(cand(`habito|exercicio|${semana}`, "habito", "Fazer uma atividade física moderada",
      `Nos últimos ${ne} dias com registro a média foi de ${arred(exer)} minutos de exercício por dia. Combinar um horário fixo na semana ajuda a manter a rotina.`, hoje, [], "", "fazer atividade física"));
  if (exer !== null && ne >= MINIMO_DIAS && exer >= TREINO_ALTO_MIN && !aguaBaixa && !emPausa(f, "hidratacao", hoje))
    saida.push(cand(`habito|hidratacao|${semana}`, "habito", "Reforçar a hidratação nos dias de treino",
      `Nos últimos ${ne} dias com registro você fez em média ${arred(exer)} minutos de exercício por dia. Beber água ao longo do dia, e não só durante o treino, ajuda a recuperação.`, hoje, [], "", "beber água"));
  const fcs = await serieSaude(db, p, "fc_repouso", de), [fc, nf] = media(fcs, ini, fim), [bfc, nbf] = media(fcs, baseIni, baseFim);
  if (fc !== null && bfc !== null && nf >= MINIMO_DIAS && nbf >= MINIMO_DIAS && fc - bfc >= FC_SOBE_BPM && !emPausa(f, "recuperacao", hoje)) {
    saida.push(cand(`habito|recuperacao|${semana}`, "habito", "Dar à semana um dia de descanso",
      `Seu pulso em repouso está em média ${arred(fc)} bpm, acima dos ${arred(bfc)} bpm das 4 semanas anteriores. Isso costuma acompanhar cansaço, pouco sono ou excesso de treino. Um dia mais leve ajuda a recuperar.`, hoje, [], "", "descansar"));
  } else if (!emPausa(f, "recuperacao", hoje)) {
    const hrvs = await serieSaude(db, p, "hrv", de), [hv, nhv] = media(hrvs, ini, fim), [bhv, nbh] = media(hrvs, baseIni, baseFim);
    if (hv !== null && bhv && nhv >= MINIMO_DIAS && nbh >= MINIMO_DIAS && hv <= bhv * (1 - HRV_CAI_PCT))
      saida.push(cand(`habito|recuperacao|${semana}`, "habito", "Dar à semana um dia de descanso",
        `Sua variabilidade cardíaca está em média ${arred(hv)} ms, abaixo dos ${arred(bhv)} ms das 4 semanas anteriores. Isso costuma acompanhar cansaço ou estresse. Um dia mais leve ajuda a recuperar.`, hoje, [], "", "descansar"));
  }
  return saida;
}

// ------------------------------------------------------------------------------------------------ sem duplicadas
const PALAVRAS_VAZIAS = new Set("de da do das dos com para em o a os as e ao um uma que ja ainda novo nova marcar fazer pedir levar conversar perguntar avaliar agendar consulta retorno exame exames medico pedidos pedido".split(" "));
const tokensTitulo = (t) => new Set((norm(t).match(/[a-z0-9]+/g) || []).filter((w) => w.length > 2 && !PALAVRAS_VAZIAS.has(w)));
const ESPECIALIDADES = ["ortoped", "cardio", "endocrin", "dermat", "neuro", "gineco", "urolog", "oftalmo", "otorrino", "psiquiat", "gastro", "reumat", "pneumo", "nefro", "fisiat", "nutri"];
const POSOP = /p[oó]s[\s-]*op|cirurg|evolu[cç][aã]o/i;
const assunto = (t) => { const n = norm(t), tags = new Set(ESPECIALIDADES.filter((e) => n.includes(e))); if (POSOP.test(t || "")) tags.add("posop"); return tags; };
const mesmaEspecialidade = (a, b) => {
  const ta = assunto(a.titulo), tb = assunto(b.titulo);
  for (const x of ta) if (x !== "posop" && tb.has(x)) return true;
  return (ta.has("posop") && tb.has("ortoped")) || (tb.has("posop") && ta.has("ortoped")) || (ta.has("posop") && tb.has("posop"));
};
export function parecidas(a, b) {
  if (a.tipo !== b.tipo || a.tipo === "habito") return false;
  if (a.tipo === "consulta" && mesmaEspecialidade(a, b)) return true;
  const ta = tokensTitulo(a.titulo), tb = tokensTitulo(b.titulo);
  if (!ta.size || !tb.size) return norm(a.titulo) === norm(b.titulo);
  let i = 0; for (const x of ta) if (tb.has(x)) i++;
  return i / Math.min(ta.size, tb.size) >= 0.8;
}
const EXAME_GENERICO = new Set(["acompanhamento", "controle", "periodico", "rotina", "geral", "laboratorial", "laboratorio", "repetir", "repeticao"]);
function semExameSobreposto(cands) {
  const cobertos = new Set();
  for (const c of cands) if (c.chave.startsWith("conclusao|") || c.chave.startsWith("conclusao-consulta|")) for (const t of tokensTitulo(c.titulo)) if (!["levar", "resultado", "laudo"].includes(t)) cobertos.add(t);
  return cands.filter((c) => {
    if (c.tipo === "exame" && c.origem === "modelo") { const t = [...tokensTitulo(c.titulo)].filter((x) => !EXAME_GENERICO.has(x)); return t.length && !t.some((x) => cobertos.has(x)); }
    return true;
  });
}
export function semDuplicadas(cands, existentes = []) {
  let saida = [];
  for (const c of semExameSobreposto(cands)) {
    const igual = saida.find((o) => parecidas(o, c) && o.chave !== c.chave);
    if (!igual) { saida.push(c); continue; }
    const base = [...new Set([...igual.base, ...c.base])].sort((a, b) => a - b);
    let [manter] = (igual.quando || "9") <= (c.quando || "9") ? [igual] : [c];
    if (igual.origem.startsWith("regra") && !c.origem.startsWith("regra")) manter = igual;
    else if (c.origem.startsWith("regra") && !igual.origem.startsWith("regra")) manter = c;
    manter.base = base;
    saida = saida.map((o) => (o === igual ? manter : o));
  }
  const chaves = new Set(existentes.map((c) => c.chave));
  return saida.filter((c) => chaves.has(c.chave) || !existentes.some((o) => parecidas(c, o)));
}

// ------------------------------------------------------------------------------------------------ regras do perfil
// Porta de studio_perfil.sugestoes: acompanhamento da gestação, regularidade do ciclo e consulta de rotina por sexo e fase da vida.
function consultaRecente(f, padrao, dias, hoje) {
  const re = new RegExp(padrao, "i");
  return f.consultas.some((c) => re.test(txt(c.especialidade)) && /^\d{4}-\d{2}-\d{2}$/.test(txt(c.dia)) && diffDias(hoje, c.dia) <= dias);
}
export async function regrasDePerfil(db, p, R, f) {
  const pf = await perfilLer(db, p), hoje = R.hoje, saida = [];
  pf.gestacao = ["gestante", "amamentando"].includes(pf.fase) ? pf.fase : "nao";
  const sem = semanaIso(hoje).replace("-W", "-"), gineco = "ginecolog|obstetr";
  if (pf.gestacao === "gestante" && !consultaRecente(f, gineco, 60, hoje))
    saida.push(cand(`perfil|prenatal|${sem}`, "consulta", "Manter o acompanhamento pré-natal em dia",
      "Você informou que está gestante e não há consulta de obstetrícia ou ginecologia registrada nos últimos 60 dias. Para quê: as consultas regulares permitem acompanhar a gestação e tirar dúvidas.", hoje, [], "", "marcar consulta de pré-natal"));
  if (cicloAtivo(pf) && pf.gestacao === "nao" && !["menopausa", "pos_menopausa", "pos_parto", "amamentando"].includes(pf.fase)) {
    const c = await cicloResumo(db, p, R), ult = c.duracoes.slice(-6);
    const irregular = c.duracoes.length >= 3 && (Math.min(...ult) < 21 || Math.max(...ult) > 38 || Math.max(...ult) - Math.min(...ult) > 9);
    const atrasado = c.duracoes.length >= 2 && c.dias_desde_o_ultimo > Math.max(45, c.media + 14);
    if ((irregular || atrasado) && !consultaRecente(f, gineco, 90, hoje)) {
      const motivo = irregular ? `Os últimos ciclos registrados tiveram de ${Math.min(...ult)} a ${Math.max(...ult)} dias, uma variação maior que a usual.`
        : `Já se passaram ${c.dias_desde_o_ultimo} dias desde o início da última menstruação registrada, mais que o seu intervalo habitual de ${c.media} dias.`;
      saida.push(cand(`perfil|ciclo|${sem}`, "consulta", "Conversar com o ginecologista sobre o ciclo menstrual", motivo + " Para quê: levar o registro dos ciclos ajuda o médico a entender o padrão e a combinar o acompanhamento.", hoje, [], "", "conversar com o ginecologista sobre o ciclo"));
    }
  }
  const a = idadeDoPerfil(pf, R);
  if (pf.sexo === "feminino" && (["climaterio", "menopausa", "pos_menopausa", "pos_parto"].includes(pf.fase) || a >= 40) && !consultaRecente(f, gineco, 365, hoje)) {
    const rotuloFase = FASES.find((x) => x[0] === pf.fase)[1].toLowerCase();
    saida.push(cand("perfil|ginecologia", "consulta", "Marcar a consulta ginecológica de acompanhamento",
      "Não há consulta de ginecologia registrada no último ano" + (pf.fase !== "nenhuma" ? ` e você informou a fase ${rotuloFase}.` : ".") + " Para quê: o acompanhamento regular nesta fase da vida ajuda a cuidar de sintomas e de exames de rotina.", hoje, [], "", "marcar consulta ginecológica"));
  }
  if (pf.sexo === "masculino" && (pf.fase === "andropausa" || a >= 45) && !consultaRecente(f, "urolog|endocrin|clinic", 365, hoje))
    saida.push(cand("perfil|urologia", "consulta", "Marcar a consulta de acompanhamento da saúde do homem",
      "Não há consulta de urologia, endocrinologia ou clínica geral registrada no último ano" + (pf.fase === "andropausa" ? " e você informou andropausa." : ".") + " Para quê: a consulta regular permite conversar sobre sintomas e sobre os exames de rotina indicados para a sua idade.", hoje, [], "", "marcar consulta de rotina"));
  return saida;
}

// ------------------------------------------------------------------------------------------------ conclusões dos exames
// Porta de studio_conclusoes (exames fora da faixa, condutas gerais e laudo sem consulta). A camada do modelo de IA fica para a nuvem.
const MESES_VALIDOS = 18;
const CONDUTAS = [
  [/ferritina|ferro/, "abaixo", "Incluir alimentos ricos em ferro no dia a dia",
    "{nome} está abaixo da faixa ({valor}; referência {ref}). Feijão, lentilha, folhas verdes escuras e carnes ajudam a elevar o ferro, e uma fonte de vitamina C na mesma refeição (laranja, acerola, limão) melhora o aproveitamento. Evite café e chá logo depois das refeições principais. Confira o efeito no próximo exame.",
    "incluir alimentos ricos em ferro"],
  [/hemoglobina(?!.*glic)|hematocrito/, "abaixo", "Incluir alimentos ricos em ferro e conversar com o médico",
    "{nome} está abaixo da faixa ({valor}; referência {ref}). Alimentos ricos em ferro (feijão, lentilha, folhas verdes escuras, carnes) com uma fonte de vitamina C ajudam; vale levar o resultado ao médico para investigar a causa.", "incluir alimentos ricos em ferro"],
  [/vitamina_?d|25.?oh/, "abaixo", "Tomar sol da manhã e conversar sobre vitamina D",
    "{nome} está abaixo da faixa ({valor}; referência {ref}). Alguns minutos de sol da manhã, com braços e pernas expostos, ajudam o corpo a produzir vitamina D; converse com o médico sobre a suplementação e confira o efeito no próximo exame.", "tomar sol da manhã"],
  [/b12|cobalamina/, "abaixo", "Incluir alimentos ricos em vitamina B12",
    "{nome} está abaixo da faixa ({valor}; referência {ref}). Ovos, laticínios, peixes e carnes são as principais fontes; converse com o médico sobre a causa e o acompanhamento.", "incluir alimentos ricos em vitamina B12"],
  [/hemoglobina_?glicada|hba1c|glicada/, "acima", "Cuidar da alimentação e do movimento depois das refeições",
    "{nome} está acima da faixa ({valor}; referência {ref}). Menos açúcar e farináceos refinados, mais fibras (legumes, folhas, feijão, aveia) e uma caminhada curta depois das refeições ajudam o controle. Confira o efeito no próximo exame.", "caminhar depois das refeições"],
  [/glicose|glicemia/, "acima", "Cuidar da alimentação e do movimento depois das refeições",
    "{nome} está acima da faixa ({valor}; referência {ref}). Menos açúcar e farináceos refinados, mais fibras e uma caminhada curta depois das refeições ajudam o controle. Vale conversar com o médico sobre esse resultado.", "caminhar depois das refeições"],
  [/colesterol_?ldl|^ldl/, "acima", "Incluir mais fibras e menos gordura saturada",
    "{nome} está acima da faixa ({valor}; referência {ref}). Mais fibras (aveia, feijão, frutas, legumes e castanhas) ajudam; frituras, embutidos e gordura de carne pedem moderação. Atividade física regular também ajuda. Confira o efeito no próximo exame.", "incluir mais fibras na alimentação"],
  [/colesterol_?total/, "acima", "Incluir mais fibras e menos gordura saturada",
    "{nome} está acima da faixa ({valor}; referência {ref}). Mais fibras (aveia, feijão, frutas, legumes e castanhas) ajudam; frituras e embutidos pedem moderação.", "incluir mais fibras na alimentação"],
  [/triglic/, "acima", "Moderar açúcar e álcool e se movimentar mais",
    "{nome} está acima da faixa ({valor}; referência {ref}). Menos doces, refrigerantes e bebida alcoólica, mais atividade física e mais fibras ajudam. Confira o efeito no próximo exame.", "moderar açúcar e álcool"],
  [/hdl/, "abaixo", "Praticar atividade física regular e incluir gorduras boas",
    "{nome} está abaixo da faixa ({valor}; referência {ref}). Atividade física regular e gorduras boas (azeite, castanhas, peixes) ajudam. Confira o efeito no próximo exame.", "fazer atividade física"],
  [/acido_?urico/, "acima", "Beber mais água e moderar álcool e carnes vermelhas",
    "{nome} está acima da faixa ({valor}; referência {ref}). Beber água ao longo do dia e moderar bebida alcoólica, carnes vermelhas e embutidos ajuda; converse com o médico.", "beber água"]];
const SO_CONSULTA = [[/glicose|glicemia/, "abaixo"], [/tsh|t4|creatinina|ureia|tgo|tgp|\bast\b|\balt\b|gama|psa|plaquetas|leucocitos/, "*"]];
const numPy = (v) => { const x = Number(v); if (v === null || v === undefined || Number.isNaN(x)) return txt(v); return x === Math.trunc(x) ? String(Math.trunc(x)) : x.toFixed(2).replace(/0+$/, "").replace(".", ","); };
function distancia(r) {
  const v = r.valor, lo = r.ref_min, hi = r.ref_max;
  if (v === null || v === undefined) return 0;
  if (r.sinal === "abaixo" && lo) return lo === null ? 0 : (lo - v) / Math.abs(lo);
  if (r.sinal === "acima" && hi) return (v - hi) / Math.abs(hi);
  return 0;
}
async function examesForaDaFaixa(db, p, hoje) {
  const corte = somaDias(hoje, -30 * MESES_VALIDOS);
  const todas = await ler(db, "SELECT chave, nome, dia, valor, unidade, ref_texto, ref_min, ref_max, sinal FROM exames_resultados WHERE pessoa = ? AND dia >= ? AND sinal IN ('abaixo','acima','dentro') AND valor IS NOT NULL ORDER BY dia, id", p, corte);
  const por = new Map();
  for (const r of todas) { if (!por.has(r.chave)) por.set(r.chave, []); por.get(r.chave).push(r); }
  const saida = [];
  for (const [, rs] of por) {
    const ult = rs[rs.length - 1];
    if (ult.sinal === "dentro") continue;
    const ant = rs.length > 1 ? rs[rs.length - 2] : null;
    const a = { ...ult, distancia: distancia(ult), anterior: null, tendencia: "" };
    if (ant) {
      a.anterior = { dia: ant.dia, valor: ant.valor, sinal: ant.sinal };
      const d0 = distancia(ant), d1 = a.distancia;
      a.tendencia = d1 > d0 + 0.02 ? "piorou" : d1 < d0 - 0.02 ? "melhorou" : "estável";
      a.persistente = ant.sinal === ult.sinal;
    }
    saida.push(a);
  }
  return saida.map((a, i) => [a, i]).sort((x, y) => (y[0].distancia - x[0].distancia) || (x[1] - y[1])).map((x) => x[0]);
}
async function laudosSemConsulta(db, p, hoje) {
  const saida = [], corte = somaDias(hoje, -120);
  for (const l of await ler(db, "SELECT id, documento_id, dia, titulo FROM laudos WHERE pessoa = ? AND dia >= ? AND dia != '' ORDER BY dia, id", p, corte)) {
    if (!(await ler(db, "SELECT 1 FROM consultas WHERE pessoa = ? AND dia >= ? LIMIT 1", p, l.dia)).length)
      saida.push(cand(`conclusao-laudo|${l.id}`, "consulta", `Levar o laudo ${txt(l.titulo).slice(0, 80)} ao médico`,
        `O laudo de ${l.dia.slice(8)}/${l.dia.slice(5, 7)}/${l.dia.slice(0, 4)} ainda não tem uma consulta registrada depois dele. Levar o resultado ao médico ajuda a entender o que ele significa e combinar o acompanhamento.`, hoje, [l.documento_id], "", "levar o laudo ao médico"));
  }
  return saida;
}
// ------------------------------------------------------------------------------------------------ interações entre remédios
// Espelho de studio_conclusoes.interacoes (tabela curada de interações graves; só receitas válidas; nunca manda parar nem trocar remédio).
export const GRUPOS_INTERACAO = {"aine": ["ibuprofeno", "naproxeno", "diclofenaco", "cetoprofeno", "nimesulida", "meloxicam", "piroxicam", "etoricoxibe", "celecoxibe", "cetorolaco", "advil", "alivium", "voltaren", "cataflam", "flanax", "mobic", "arcoxia"], "anticoagulante": ["varfarina", "marevan", "rivaroxabana", "xarelto", "apixabana", "eliquis", "dabigatrana", "pradaxa", "edoxabana"], "antiagregante": ["clopidogrel", "plavix", "acido acetilsalicilico", "aas", "aspirina", "prasugrel", "ticagrelor"], "ieca": ["enalapril", "captopril", "lisinopril", "ramipril", "perindopril"], "bra": ["losartana", "valsartana", "candesartana", "olmesartana", "telmisartana", "irbesartana"], "poupador_potassio": ["espironolactona", "amilorida", "cloreto de potassio"], "diuretico": ["hidroclorotiazida", "clortalidona", "furosemida", "indapamida"], "serotoninergico": ["fluoxetina", "sertralina", "paroxetina", "citalopram", "escitalopram", "venlafaxina", "desvenlafaxina", "duloxetina", "trazodona", "tramadol", "linezolida", "sumatriptano", "rizatriptana"], "imao": ["selegilina", "moclobemida", "tranilcipromina", "rasagilina"], "sedativo": ["clonazepam", "alprazolam", "diazepam", "lorazepam", "bromazepam", "midazolam", "zolpidem", "rivotril", "lexotan"], "opioide": ["tramadol", "codeina", "morfina", "oxicodona", "metadona", "fentanil", "tapentadol"], "nitrato": ["isossorbida", "nitroglicerina", "propatilnitrato"], "pde5": ["sildenafila", "tadalafila", "vardenafila", "viagra", "cialis"], "estatina_cyp": ["sinvastatina", "lovastatina"], "inibidor_cyp": ["claritromicina", "eritromicina", "itraconazol", "cetoconazol"], "metotrexato": ["metotrexato", "metotrexate"], "sulfa_trimetoprima": ["sulfametoxazol", "trimetoprima", "bactrim"], "antibiotico_varfarina": ["metronidazol", "ciprofloxacino", "fluconazol", "claritromicina", "sulfametoxazol"], "litio": ["litio", "carbolitium"], "amiodarona": ["amiodarona", "ancoron"], "digoxina": ["digoxina", "digitalis"], "varfarina": ["varfarina", "marevan"]};
export const INTERACOES = [["anticoag-aine", "anticoagulante", "aine", "Anti-inflamatórios aumentam o risco de sangramento quando usados com anticoagulantes."], ["anticoag-antiagreg", "anticoagulante", "antiagregante", "Os dois diminuem a coagulação do sangue e somam o risco de sangramento. Às vezes a combinação é proposital e acompanhada, mas quem prescreveu cada um precisa saber."], ["antiagreg-aine", "antiagregante", "aine", "Anti-inflamatórios aumentam o risco de sangramento no estômago e podem atrapalhar o efeito protetor do antiagregante."], ["aine-ieca", "aine", "ieca", "Anti-inflamatórios podem diminuir o efeito do remédio para pressão e sobrecarregar os rins."], ["aine-bra", "aine", "bra", "Anti-inflamatórios podem diminuir o efeito do remédio para pressão e sobrecarregar os rins."], ["aine-diuretico", "aine", "diuretico", "Anti-inflamatórios podem diminuir o efeito do diurético e sobrecarregar os rins."], ["aine-aine", "aine", "aine", "Dois anti-inflamatórios juntos aumentam o risco de problemas no estômago e nos rins, sem aumentar o benefício."], ["ieca-bra", "ieca", "bra", "Usar os dois tipos de remédio para pressão juntos pode causar queda de pressão e problemas nos rins."], ["pressao-potassio", "ieca", "poupador_potassio", "A combinação pode elevar o potássio no sangue, o que afeta o ritmo do coração."], ["bra-potassio", "bra", "poupador_potassio", "A combinação pode elevar o potássio no sangue, o que afeta o ritmo do coração."], ["serotonina", "serotoninergico", "serotoninergico", "Juntos, esses remédios podem acumular serotonina no organismo e causar agitação, tremores, febre e alterações no coração."], ["serotonina-imao", "serotoninergico", "imao", "Esta combinação pode acumular serotonina no organismo de forma perigosa."], ["sedativo-opioide", "sedativo", "opioide", "Juntos, aumentam a sonolência e podem prejudicar a respiração."], ["sedativo-sedativo", "sedativo", "sedativo", "Dois remédios que dão sono, juntos, aumentam a sonolência, o risco de queda e de confusão."], ["nitrato-pde5", "nitrato", "pde5", "A combinação pode causar uma queda grave da pressão."], ["estatina-cyp", "estatina_cyp", "inibidor_cyp", "O antibiótico ou antifúngico aumenta a quantidade da estatina no sangue e o risco de dano nos músculos."], ["metotrexato-aine", "metotrexato", "aine", "Anti-inflamatórios podem aumentar a toxicidade do metotrexato."], ["metotrexato-sulfa", "metotrexato", "sulfa_trimetoprima", "A combinação pode aumentar a toxicidade do metotrexato no sangue."], ["varfarina-antibiotico", "varfarina", "antibiotico_varfarina", "Esse remédio pode aumentar o efeito da varfarina e o risco de sangramento."], ["litio-aine", "litio", "aine", "Anti-inflamatórios podem elevar o lítio no sangue além do seguro."], ["litio-ieca", "litio", "ieca", "Esse remédio de pressão pode elevar o lítio no sangue além do seguro."], ["litio-bra", "litio", "bra", "Esse remédio de pressão pode elevar o lítio no sangue além do seguro."], ["litio-diuretico", "litio", "diuretico", "Diuréticos podem elevar o lítio no sangue além do seguro."], ["amiodarona-digoxina", "amiodarona", "digoxina", "A amiodarona aumenta a quantidade de digoxina no sangue."], ["amiodarona-varfarina", "amiodarona", "varfarina", "A amiodarona aumenta o efeito da varfarina e o risco de sangramento."]];
const DUPLICIDADE = "Os dois contêm o mesmo princípio ativo, o que pode levar a tomar o remédio em dobro sem perceber.";
export const MARCAS_INTERACAO = {"marevan": "varfarina", "xarelto": "rivaroxabana", "eliquis": "apixabana", "pradaxa": "dabigatrana", "plavix": "clopidogrel", "aspirina": "acido acetilsalicilico", "aas": "acido acetilsalicilico", "rivotril": "clonazepam", "lexotan": "bromazepam", "advil": "ibuprofeno", "alivium": "ibuprofeno", "voltaren": "diclofenaco", "cataflam": "diclofenaco", "flanax": "naproxeno", "mobic": "meloxicam", "arcoxia": "etoricoxibe", "bactrim": "sulfametoxazol", "viagra": "sildenafila", "cialis": "tadalafila", "ancoron": "amiodarona", "carbolitium": "litio"};
const CONHECIDOS = [...new Set([...Object.values(GRUPOS_INTERACAO).flat(), ...Object.keys(MARCAS_INTERACAO)])].sort((x, y) => y.length - x.length || (x < y ? -1 : 1));
const ingrediente = (t) => { const n = ` ${norm(t)} `; for (const k of CONHECIDOS) if (n.includes(` ${k} `)) return MARCAS_INTERACAO[k] || k; return ""; };
const nomeCurto = (m) => {
  const mm = txt(m).match(/^(.*?)\(([^)]*)\)(.*)$/);
  const [fora, dentro] = mm ? [(mm[1] + " " + mm[3]).trim(), mm[2].trim()] : [txt(m).trim(), ""];
  let n = dentro && !ingrediente(fora) && ingrediente(dentro) ? dentro : (fora || dentro);
  n = n.replace(/\s+\d[\d.,]*\s*(mg|mcg|g|ml|ui|%).*$/i, "").trim();
  return n.slice(0, 40) || txt(m).slice(0, 40);
};
const chaveAtivo = (m) => { const k = ingrediente(m); if (k) return k; const w = norm(nomeCurto(m)).split(" ").filter((x) => x.length >= 4 && !/^\d/.test(x)); return w[0] || ""; };
const gruposDoRemedio = (m) => { const n = ` ${norm(m)} `; return new Set(Object.entries(GRUPOS_INTERACAO).filter(([, nomes]) => nomes.some((k) => n.includes(` ${k} `))).map(([g]) => g)); };
export async function regraInteracoes(db, p, hoje) {
  const receitas = await ler(db, "SELECT id, documento_id, dia, medicamento, prescritor, validade FROM receitas WHERE pessoa = ? AND ((validade != '' AND validade >= ?) OR (validade = '' AND dia >= ?)) ORDER BY dia, id", p, hoje, somaDias(hoje, -90));
  const porAtivo = new Map();
  for (const r of receitas) { const chave = chaveAtivo(r.medicamento); if (chave) porAtivo.set(`${chave}|${norm(r.prescritor)}`, { ...r, chave, grupos: gruposDoRemedio(r.medicamento), nome: nomeCurto(r.medicamento) }); }
  const itens = [...porAtivo.values()].sort((x, y) => (x.dia < y.dia ? -1 : x.dia > y.dia ? 1 : x.id - y.id));
  const saida = [], vistos = new Set();
  const emitir = (regra, a, b, porque) => {
    if (a.chave === b.chave && regra !== "duplicidade") return;
    const [ka, kb] = [a.chave, b.chave].sort(), chave = `conclusao-interacao|${regra}|${ka}|${kb}`;
    if (vistos.has(chave)) return;
    vistos.add(chave);
    const pa = txt(a.prescritor).trim(), pb = txt(b.prescritor).trim();
    let quem, pergunta;
    if (pa && pb && norm(pa) !== norm(pb)) {
      quem = `${pa} prescreveu ${a.nome} (receita de ${brData(a.dia)}) e ${pb} prescreveu ${b.nome} (receita de ${brData(b.dia)}).`;
      pergunta = `Vale perguntar a um dos médicos (${pa} ou ${pb}) ou a um farmacêutico se a combinação é adequada no seu caso.`;
    } else {
      quem = `${a.nome} e ${b.nome} constam nas suas receitas válidas.`;
      pergunta = "Vale perguntar ao médico que prescreveu ou a um farmacêutico se a combinação é adequada no seu caso.";
    }
    saida.push(cand(chave, "consulta", regra === "duplicidade" ? `Conversar sobre ${a.nome} em duas receitas` : `Conversar sobre a combinação de ${a.nome} e ${b.nome}`, `${quem} ${porque} ${pergunta} Não pare nem troque nenhum remédio por conta própria.`, hoje,
      [a.documento_id, b.documento_id], "", "conversar com o médico ou o farmacêutico sobre a combinação"));
  };
  for (let i = 0; i < itens.length; i++) for (let j = i + 1; j < itens.length; j++) {
    const a = itens[i], b = itens[j], pa = txt(a.prescritor).trim(), pb = txt(b.prescritor).trim();
    if (a.chave === b.chave) { if (pa && pb && norm(pa) !== norm(pb)) emitir("duplicidade", a, b, DUPLICIDADE); continue; }
    for (const [regra, ga, gb, porque] of INTERACOES) if ((a.grupos.has(ga) && b.grupos.has(gb)) || (b.grupos.has(ga) && a.grupos.has(gb))) emitir(regra, a, b, porque);
  }
  return saida;
}

export async function regrasDeConclusao(db, p, R) {
  const hoje = R.hoje, saida = [];
  for (const a of await examesForaDaFaixa(db, p, hoje)) {
    const nomeN = `${a.chave} ${a.nome}`.toLowerCase().replace(/\s+/g, "_");
    const valor = `${numPy(a.valor)} ${a.unidade || ""}`.trim(), ref = a.ref_texto || "sem referência informada";
    let feita = false;
    for (const [padrao, sinal, titulo, motivo, acao] of CONDUTAS) {
      if (sinal === a.sinal && padrao.test(nomeN)) {
        let extra = "";
        if (a.tendencia === "melhorou" && a.anterior) extra = ` Em relação ao exame anterior (${numPy(a.anterior.valor)}), melhorou: vale manter o que tem feito.`;
        else if (a.tendencia === "piorou" && a.anterior) extra = ` Em relação ao exame anterior (${numPy(a.anterior.valor)}), piorou.`;
        saida.push(cand(`conclusao|${a.chave}|${a.dia}`, "habito", titulo, motivo.replace("{nome}", a.nome).replace("{valor}", valor).replace("{ref}", ref) + extra, hoje, [], "", acao));
        feita = true;
        break;
      }
    }
    const soConsulta = SO_CONSULTA.some(([pad, sinal]) => (sinal === "*" || sinal === a.sinal) && pad.test(nomeN));
    if ((!feita && (soConsulta || a.tendencia === "piorou" || a.persistente)) || (feita && a.tendencia === "piorou")) {
      const ant = a.anterior ? ` O exame anterior foi ${numPy(a.anterior.valor)}.` : "";
      saida.push(cand(`conclusao-consulta|${a.chave}|${a.dia}`, "consulta", `Levar o resultado de ${a.nome} ao médico`,
        `${a.nome} está ${a.sinal === "abaixo" ? "abaixo" : "acima"} da faixa (${valor}; referência ${ref}).${ant} Vale conversar com o médico para entender o resultado e combinar o acompanhamento.`, hoje, [], "", "conversar com o médico sobre o exame"));
    }
  }
  return [...saida, ...await laudosSemConsulta(db, p, hoje), ...await regraInteracoes(db, p, hoje)];
}

// ------------------------------------------------------------------------------------------------ contexto do Perguntar
// Texto enxuto com o que a pessoa já confirmou (perfil, receitas, encaminhamentos, consultas, pedidos, laudos, atestados e exames). O gabarito de
// documentos ainda pendentes nunca entra. Serve de complemento ao contexto dos relatórios; a nuvem só redige a resposta.
const dm = (d) => (/^\d{4}-\d{2}-\d{2}$/.test(txt(d)) ? `${d.slice(8)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : txt(d));
const junta = (...xs) => xs.map((x) => txt(x).trim()).filter(Boolean).join("; ");
export async function textoParaPerguntar(db, p, R) {
  const f = await fatos(db, p), corte = somaDias(R.hoje, -30 * MESES_VALIDOS);
  const exames = await ler(db, "SELECT nome, dia, valor, unidade, ref_texto, sinal FROM exames_resultados WHERE pessoa = ? AND dia >= ? ORDER BY dia DESC, id LIMIT 60", p, corte);
  const blocos = [
    ["PERFIL CLÍNICO", f.perfil.map((x) => `${txt(x.tipo)}: ${txt(x.texto)}`)],
    ["RECEITAS", f.receitas.slice(-15).reverse().map((x) => `${dm(x.dia)} ${junta(x.medicamento, x.posologia, x.duracao, x.prescritor && "prescrita por " + x.prescritor, x.validade && "validade " + dm(x.validade))}`)],
    ["ENCAMINHAMENTOS", f.encaminhamentos.slice(-10).reverse().map((x) => `${dm(x.dia)} ${junta(x.especialidade, x.motivo, x.validade && "validade " + dm(x.validade))}`)],
    ["CONSULTAS", f.consultas.slice(-15).reverse().map((x) => `${dm(x.dia)} ${junta(x.especialidade, x.medico)}`)],
    ["PEDIDOS DE EXAME", f.pedidos.slice(-15).reverse().map((x) => `${dm(x.dia)} ${txt(x.exame)}`)],
    ["LAUDOS", f.laudos.slice(-8).reverse().map((x) => `${dm(x.dia)} ${junta(x.modalidade, x.titulo)}`)],
    ["ATESTADOS", f.atestados.slice(-5).reverse().map((x) => `${dm(x.dia)} ${junta(x.dias && x.dias + " dia(s)", x.cid_texto)}`)],
    ["RESULTADOS DE EXAMES", exames.map((x) => `${dm(x.dia)} ${txt(x.nome)}: ${numPy(x.valor)} ${txt(x.unidade)}`.trim() + (x.ref_texto ? ` (referência ${x.ref_texto})` : "") + (x.sinal && x.sinal !== "dentro" ? `, ${x.sinal} da faixa` : ""))],
  ];
  return blocos.filter(([, l]) => l.length).map(([t, l]) => `## ${t}\n${l.join("\n")}`).join("\n\n");
}

// ------------------------------------------------------------------------------------------------ guardar e listar
// Procura as sugestões (hábito, sintoma, horário do remédio e as que nascem dos documentos confirmados) e guarda as novas.
// As famílias de regra ainda não portadas para o aparelho (perfil e conclusões de exame) ficam como estão, sem serem retiradas.
const PORTADAS = ["conclusao|", "conclusao-consulta|", "conclusao-laudo|", "conclusao-interacao|", "perfil|", "habito|", "retorno_receita|", "joelho_fisio|", "fisio|", "joelho_retorno|", "pedido_sem_resultado|", "pontos|", "encaminhamento_validade|"];
const portada = (chave) => PORTADAS.some((x) => chave.startsWith(x));
export async function atualizarHabitos(db, p, R) {
  const f = await fatos(db, p), hoje = R.hoje;
  const cands0 = [...regrasClinicas(f, hoje, cand), ...await regrasDeHabito(db, p, R, f), ...await regrasDePerfil(db, p, R, f), ...await regrasDeConclusao(db, p, R)];
  const linhas = await ler(db, "SELECT chave, tipo, titulo, estado, atualizado, base, origem FROM sugestoes_saude WHERE pessoa = ?", p);
  const existentes = new Set(linhas.map((r) => r.chave));
  const vivas0 = new Set([...cands0.map((c) => c.chave), ...linhas.filter((r) => !portada(r.chave)).map((r) => r.chave)]);
  const recentes = linhas.filter((r) => ["aberta", "adiada"].includes(r.estado) && !(r.estado === "aberta" && r.origem.startsWith("regra") && !vivas0.has(r.chave)));
  const cands = semDuplicadas(cands0, recentes), novas = cands.filter((c) => !existentes.has(c.chave)), agora = R.stamp;
  const datas = {};
  for (const k of ["receitas", "encaminhamentos", "atestados", "laudos", "pedidos"]) for (const x of f[k]) datas[x.documento_id] = x.dia || "";
  for (const r of linhas) {   // sugestão da IA que nasceu de documentos que hoje já são antigos deixa de valer
    const ids = JSON.parse(r.base || "[]");
    if (r.estado === "aberta" && r.origem === "modelo" && ids.length && ids.every((i) => antigo(datas[i] || "", hoje)))
      await exec(db, "UPDATE sugestoes_saude SET estado='recusada', resposta='Os documentos de origem já são antigos.', atualizado=? WHERE pessoa = ? AND chave=?", agora, p, r.chave);
  }
  for (const c of cands) if (existentes.has(c.chave) && c.origem === "regra") await exec(db, "UPDATE sugestoes_saude SET tipo=?, titulo=?, motivo=?, quando=?, base=?, compromisso=?, acao=?, atualizado=? WHERE pessoa = ? AND chave=? AND estado='aberta' AND origem='regra'",
    c.tipo, c.titulo, c.motivo, c.quando, JSON.stringify(c.base), c.compromisso || "", c.acao || "", agora, p, c.chave);
  for (const c of novas) await exec(db, "INSERT OR IGNORE INTO sugestoes_saude (pessoa, chave, tipo, titulo, motivo, quando, base, origem, estado, criado, atualizado, compromisso, acao) VALUES (?,?,?,?,?,?,?,?,'aberta',?,?,?,?)",
    p, c.chave, c.tipo, c.titulo, c.motivo, c.quando, JSON.stringify(c.base), c.origem, agora, agora, c.compromisso || "", c.acao || "");
  await exec(db, "UPDATE sugestoes_saude SET estado='recusada', resposta='Substituída por sugestões que levam a uma ação.', atualizado=? WHERE pessoa = ? AND tipo='pergunta' AND estado IN ('aberta','adiada')", agora, p);
  const vivas = new Set(cands.map((c) => c.chave));
  for (const r of await ler(db, "SELECT id, chave FROM sugestoes_saude WHERE pessoa = ? AND estado = 'aberta' AND origem LIKE 'regra%'", p))
    if (portada(r.chave) && !vivas.has(r.chave)) await exec(db, "UPDATE sugestoes_saude SET estado='recusada', resposta='Não se aplica mais (os documentos mudaram).', atualizado=? WHERE pessoa = ? AND id=?", agora, p, r.id);
  return { novas: novas.length };
}

async function origemTexto(db, p, base) {
  const ids = (base || []).filter((b) => /^\d+$/.test(String(b))).map(Number);
  if (!ids.length) return "";
  const marcas = ids.map(() => "?").join(","), partes = [];
  for (const [tabela, rotulo, campo] of [["receitas", "receita", "medicamento"], ["encaminhamentos", "encaminhamento", "especialidade"], ["laudos", "laudo", "titulo"], ["pedidos_exame", "pedido de exame", "exame"], ["atestados", "atestado", "''"], ["consultas", "consulta", "especialidade"]]) {
    const grupos = new Map();
    for (const r of await ler(db, `SELECT dia, ${campo} AS x FROM ${tabela} WHERE pessoa = ? AND documento_id IN (${marcas}) ORDER BY dia, ${campo}`, p, ...ids)) (grupos.get(r.dia) || grupos.set(r.dia, []).get(r.dia)).push(r.x);
    for (const [dia, xs0] of grupos) {
      const xs = [...new Set(xs0)].filter(Boolean).slice(0, 3), d = dia || "";
      partes.push([d, `${rotulo}${d ? " de " + brData(d) : ""}${xs.length ? ` (${xs.join(", ")})` : ""}`]);
    }
  }
  if (!partes.length) return "";
  partes.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  return partes.slice(0, 4).map((x) => x[1]).join("; ");
}
const destinoDaSugestao = (s, hoje, data = "") => { const fixa = data || s.compromisso || ""; return fixa && fixa >= hoje ? "evento" : "lembrete"; };

export async function listarSugestoes(db, p, R) {
  await exec(db, "UPDATE sugestoes_saude SET estado='aberta', atualizado=? WHERE pessoa = ? AND estado='adiada' AND quando != '' AND quando <= ?", R.stamp, p, R.hoje);
  const linhas = await ler(db, "SELECT * FROM sugestoes_saude WHERE pessoa = ? AND estado = 'aberta' ORDER BY quando, id", p);
  for (const r of linhas) { try { r.contexto = await origemTexto(db, p, JSON.parse(r.base || "[]")); } catch { r.contexto = ""; } }
  return linhas;
}
async function sug(db, p, sid) {
  const r = await ler(db, "SELECT * FROM sugestoes_saude WHERE pessoa = ? AND id = ?", p, Number(sid));
  if (!r.length) falha(`Não há sugestão ${sid}.`);
  return r[0];
}
async function pendente(db, p, sid) {
  const s = await sug(db, p, sid);
  if (!["aberta", "adiada"].includes(s.estado)) falha(`A sugestão ${sid} está ${s.estado}.`);
  return s;
}
async function preparar(db, p, R, sid, data, hora) {
  const s = await pendente(db, p, sid);
  if (data && !/^\d{4}-\d{2}-\d{2}$/.test(data)) falha("A data é AAAA-MM-DD.");
  if (data && data < R.hoje) falha("A data informada já passou.");
  if (hora && !/^([01]?\d|2[0-3]):[0-5]\d$/.test(hora)) falha("A hora é HH:MM, por exemplo 14:30.");
  const dest = destinoDaSugestao(s, R.hoje, data);
  const titulo = s.acao ? "Studio Health: " + s.acao : s.tipo === "consulta" ? "Studio Health: marcar consulta" : "Studio Health: fazer exame";
  const notas = "Criado pelo StudioLibre a partir de uma sugestão que você aceitou.";
  let dia, dado, feito;
  if (dest === "evento") {
    dia = data || s.compromisso;
    dado = { titulo, data: dia, duracao_min: 60, alertas_min_antes: [60, 1440], notas };
    if (hora) dado.hora = hora;
    feito = `Evento criado no Calendário para ${brData(dia)}` + (hora ? ` às ${hora}` : " (dia inteiro)") + ".";
  } else {
    dia = diaUtil(s.quando && s.quando >= R.hoje ? s.quando : R.hoje);
    const h = HORA_DO_LEMBRETE[s.acao || ""] || 9;
    dado = { titulo, vencimento: dia, hora: h, notas };
    feito = `Lembrete criado para ${brData(dia)}.`;
    hora = hora || `${p2(h)}:00`;
  }
  return { destino: dest, dia, hora, titulo, notas, dado, feito, tipo: s.tipo };
}

// ------------------------------------------------------------------------------------------------ andamento dos hábitos
export async function emAndamento(db, p, R) {
  await exec(db, "UPDATE sugestoes_saude SET estado='aberta', atualizado=? WHERE pessoa = ? AND estado='adiada' AND quando != '' AND quando <= ?", R.stamp, p, R.hoje);
  const saida = [];
  for (const s of await ler(db, "SELECT * FROM sugestoes_saude WHERE pessoa = ? ORDER BY id DESC", p)) {
    const metrica = ACAO_METRICA[s.acao || ""];
    if (s.tipo !== "habito" || s.estado !== "aceita" || !metrica) continue;
    const aceite = txt(s.atualizado || s.criado || R.hoje).slice(0, 10), dias = diffDias(R.hoje, aceite);
    const item = { id: s.id, titulo: s.titulo, situacao: "andamento", texto: `Aceito há ${dias} dias. A avaliação vem depois de ${DIAS_PARA_AVALIAR} dias.` };
    if (dias >= DIAS_PARA_AVALIAR) {
      const ini0 = somaDias(aceite, -DIAS_PARA_AVALIAR);
      const [antes, na] = media(await serieMeta(db, p, metrica, ini0), ini0, somaDias(aceite, -1));
      const [depois, nd] = media(await serieMeta(db, p, metrica, aceite), aceite, somaDias(R.hoje, -1));
      const rot = METAS[metrica][0].toLowerCase(), un = METAS[metrica][1];
      if (antes === null || depois === null || na < MINIMO_DIAS || nd < MINIMO_DIAS) {
        item.situacao = "sem_dados"; item.texto = `Ainda não há registros suficientes de ${rot} antes e depois do aceite para comparar.`;
      } else {
        const melhorou = metrica === "sono" ? (depois - antes) * 60 >= MELHORA_SONO_MIN : antes === 0 ? depois > 0 : (depois - antes) / antes >= MELHORA_PCT;
        item.situacao = melhorou ? "melhorou" : "sem_mudanca";
        const comp = `${fmtMeta(metrica, antes)} para ${fmtMeta(metrica, depois)} (${un})`;
        item.texto = melhorou ? `A média de ${rot} subiu de ${comp} depois que você aceitou.` : `A média de ${rot} ficou em ${fmtMeta(metrica, depois)} (${un}), perto dos ${fmtMeta(metrica, antes)} de antes do aceite.`;
      }
    }
    saida.push({ id: item.id, titulo: item.titulo, situacao: item.situacao, texto: item.texto });
  }
  return saida;
}

// ------------------------------------------------------------------------------------------------ agenda
async function eventosPendentes(db, p, R) {
  const itens = [];
  for (const c of await ler(db, "SELECT * FROM consultas WHERE pessoa = ? AND dia >= ? ORDER BY dia, hora", p, R.hoje)) {
    const det = [c.especialidade, c.medico].filter(Boolean).join(", ");
    itens.push({ chave: `consulta|${c.id}|${c.dia}`, tipo: "consulta", dia: c.dia, dado: { titulo: "Consulta médica" + (det ? `: ${det}` : ""), data: c.dia, hora: c.hora, duracao_min: 60, local: c.local, alertas_min_antes: [60, 1440], notas: "Criado pelo StudioLibre." } });
  }
  const grupos = new Map();
  for (const r of await ler(db, "SELECT * FROM receitas WHERE pessoa = ? AND validade >= ? AND validade != '' ORDER BY validade, id", p, R.hoje)) {
    const k = `${r.documento_id}|${r.validade}`;
    (grupos.get(k) || grupos.set(k, { doc: r.documento_id, val: r.validade, rs: [] }).get(k)).rs.push(r);
  }
  for (const { doc, val, rs } of grupos.values()) {
    let quando = somaDias(val, -RENOVACAO_DIAS); if (quando < R.hoje) quando = R.hoje;
    const nomes = rs.slice(0, 3).map((r) => r.medicamento).join(", ") + (rs.length > 3 ? ` e mais ${rs.length - 3}` : "");
    itens.push({ chave: `renovacao_receita|${doc}|${val}`, tipo: "renovacao_receita", dia: quando, dado: { titulo: "Pedir renovação de receita" + (nomes ? `: ${nomes}` : ""), data: quando, notas: `Criado pelo StudioLibre. A receita vence em ${brData(val)}.`, alerta_dias_antes: 1 } });
  }
  for (const a of await ler(db, "SELECT * FROM atestados WHERE pessoa = ? ORDER BY dia, id", p)) {
    const ultimo = a.fim || (a.inicio && a.dias ? somaDias(a.inicio, a.dias - 1) : "");
    if (!ultimo) continue;
    const volta = somaDias(ultimo, 1);
    if (volta < R.hoje) continue;
    itens.push({ chave: `retorno_atestado|${a.id}|${volta}`, tipo: "retorno_atestado", dia: volta, dado: { titulo: "Fim do afastamento do atestado", data: volta, notas: `Criado pelo StudioLibre. O atestado cobre até ${brData(ultimo)}.`, alerta_dias_antes: 1 } });
  }
  const pf = await perfilLer(db, p);
  if (cicloAtivo(pf)) {
    const prox = (await cicloResumo(db, p, R)).proximo_previsto;
    if (prox && prox >= R.hoje) itens.push({ chave: `ciclo_previsto|${prox}`, tipo: "ciclo_previsto", dia: prox, dado: { titulo: "Início previsto do ciclo menstrual", data: prox, notas: "Criado pelo StudioLibre. Previsão pela média dos seus ciclos registrados.", alerta_dias_antes: 1 } });
  }
  return itens;
}
export async function agendaDoAparelho(db, p, R) {
  const feitos = new Set((await ler(db, "SELECT chave FROM agenda_saude WHERE pessoa = ? AND estado = 'feito'", p)).map((r) => r.chave));
  return (await eventosPendentes(db, p, R)).filter((it) => !feitos.has(it.chave)).map((it) => {
    const d = it.dado, notas = txt(d.notas).replace(/\s*Detalhes:.*$/, "").trim();
    return { chave: it.chave, tipo: it.tipo, titulo: d.titulo, dia: d.data, hora: d.hora || "", local: d.local || "", duracao_min: d.duracao_min || 60, alertas_min_antes: d.alertas_min_antes || [], alerta_dias_antes: d.alerta_dias_antes || 0, notas, evento: true };
  });
}
async function agendaMarcar(db, p, R, chave) {
  if ((await ler(db, "SELECT 1 FROM agenda_saude WHERE pessoa = ? AND chave = ? AND estado = 'feito'", p, chave)).length) return { chave, estado: "feito" };
  for (const it of await eventosPendentes(db, p, R)) if (it.chave === chave) {
    await exec(db, "INSERT INTO agenda_saude (pessoa, chave, tipo, dia, titulo, estado, detalhe, atualizado) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(pessoa, chave) DO UPDATE SET estado = excluded.estado, detalhe = excluded.detalhe, atualizado = excluded.atualizado",
      p, it.chave, it.tipo, it.dia, it.dado.titulo, "feito", "aparelho", R.stamp);
    return { chave, estado: "feito" };
  }
  falha("Esse item não está mais na agenda.");
}

// ------------------------------------------------------------------------------------------------ rotas do app
export const ROTAS_ACOMPANHAMENTO = ["sugestoes", "agenda", "conferir", "categorias"];
export async function rotaAcompanhamento(db, p, caminho, corpo, agora = new Date(), offMin = -180) {
  const R = new Relogio(agora, offMin);
  if (caminho === "sugestoes" && !corpo) {
    // Uma vez por dia o aparelho procura sugestões de hábito nos dados dele; sem dado suficiente não há sugestão.
    if (await ajuste(db, p, "habitos_atualizados") !== R.hoje) { await atualizarHabitos(db, p, R); await definirAjuste(db, p, "habitos_atualizados", R.hoje); }
    return { ok: true, modo: "aparelho", sugestoes: (await listarSugestoes(db, p, R)).map((x) => ({ id: x.id, tipo: x.tipo, titulo: x.titulo, motivo: x.motivo, quando: x.quando || "", sugerido: txt(x.criado).slice(0, 10), compromisso: x.compromisso || "", contexto: x.contexto || "",
      destino: destinoDaSugestao(x, R.hoje), pede_data: ["consulta", "exame"].includes(x.tipo) && !x.compromisso })) };
  }
  if (caminho === "agenda" && !corpo) return { ok: true, modo: "aparelho", itens: await agendaDoAparelho(db, p, R) };
  const c = corpo || {};
  if (caminho === "agenda") { if (txt(c.acao) !== "concluir") erro("ação desconhecida"); return { ok: true, ...await agendaMarcar(db, p, R, txt(c.chave).slice(0, 200)) }; }
  if (caminho === "sugestoes") {
    const sid = Number(c.id);
    if (!Number.isInteger(sid)) erro("pedido inválido");
    const acao = txt(c.acao), data = txt(c.data).slice(0, 10), hora = txt(c.hora).slice(0, 5);
    if (acao === "aceitar") {
      const q = await preparar(db, p, R, sid, data, hora);
      return { ok: true, modo: "aparelho", texto: q.feito, criar: { destino: q.destino, titulo: q.titulo, dia: q.dia, hora: q.hora, notas: q.notas, duracao_min: q.dado.duracao_min || 60, alertas_min_antes: q.dado.alertas_min_antes || [] } };
    }
    if (acao === "concluir") {
      const s = await sug(db, p, sid);
      if (s.estado === "aceita") return { ok: true, id: s.id, estado: "aceita" };
      await pendente(db, p, sid);
      await exec(db, "UPDATE sugestoes_saude SET estado='aceita', atualizado=? WHERE pessoa = ? AND id=?", R.stamp, p, s.id);
      return { ok: true, id: s.id, estado: "aceita" };
    }
    if (acao === "recusar") { const s = await pendente(db, p, sid); await exec(db, "UPDATE sugestoes_saude SET estado='recusada', atualizado=? WHERE pessoa = ? AND id=?", R.stamp, p, s.id); return { ok: true, id: s.id, estado: "recusada" }; }
    if (acao === "adiar") { const s = await pendente(db, p, sid), volta = somaDias(R.hoje, 14); await exec(db, "UPDATE sugestoes_saude SET estado='adiada', quando=?, atualizado=? WHERE pessoa = ? AND id=?", volta, R.stamp, p, s.id); return { ok: true, id: s.id, volta_em: volta }; }
    erro("ação desconhecida");
  }
  erro("rota desconhecida");
}

// Entrada única do app: as rotas dos registros e as do acompanhamento (hábitos com o andamento, sugestões e agenda).
export async function rotaCompleta(db, p, caminho, corpo, agora = new Date(), offMin = -180) {
  if (ROTAS_DOCUMENTOS.includes(caminho)) {
    // Ao confirmar um documento o aparelho procura de novo as sugestões que nascem dele (retorno da receita, exame pedido, validade do encaminhamento).
    const sugestoes = async (R) => { const r = await atualizarHabitos(db, p, R); return r.novas; };
    return rotaDocumentos(db, p, caminho, corpo, agora, offMin, { sugestoes });
  }
  if (caminho === "serie") {
    const sr = await serieGrafico(db, p, txt(corpo && corpo.metrica), corpo && corpo.dias, agora);
    if (!sr) throw new ErroRegistro("métrica sem gráfico");
    return { ok: true, ...sr };
  }
  if (caminho === "noite") return { ok: true, ...(await ultimaNoite(db, p, agora)) };
  if (caminho === "presenca") {
    // Contagens para os avisos de retorno ao app (a hora e os intervalos são decididos pelo aparelho).
    const R = new Relogio(agora, offMin);
    const pend = await ler(db, "SELECT id FROM documentos_saude WHERE pessoa = ? AND estado = 'pendente'", p);
    return { ok: true, pendentes: pend.length, abertas: (await listarSugestoes(db, p, R)).length };
  }
  if (caminho === "perguntar_documentos") return { texto: await textoParaPerguntar(db, p, new Relogio(agora, offMin)) };
  if (ROTAS_ACOMPANHAMENTO.includes(caminho)) return rotaAcompanhamento(db, p, caminho, corpo, agora, offMin);
  const r = await rotaApp(db, p, caminho, corpo, agora, offMin);
  if (caminho === "habitos" && !corpo) r.andamento = await emAndamento(db, p, new Relogio(agora, offMin));
  return r;
}
export const ROTAS_COMPLETAS = ["habitos", "humor", "perfil", "ciclo", "sintomas", "lembretes", "remedios", "alimentacao", "metas", "sugestoes", "agenda", "conferir", "categorias", "perguntar_documentos", "serie", "noite", "presenca"];

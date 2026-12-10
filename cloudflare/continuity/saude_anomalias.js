// Anomalias da saúde: porta de studio_anomalias.py (compara cada medida com o normal da pessoa, junta sinais, resumo do dia), lendo do D1.
// Mesmas regras e mesmos textos do Python, conferidos por teste (cloudflare/teste_saude_anomalias.mjs). Não é diagnóstico.
// O módulo não usa nada do Worker: roda igual no aparelho (JavaScriptCore) quando o app calcular localmente.
import { arredondar } from "./saude_diaria.js";
import { num, dur } from "./saude_relatorios.js";

// chave: [nome, unidade, sentido ruim (1 subir, -1 cair, 0 os dois), variação mínima absoluta, variação mínima relativa, mede o dia inteiro?, casas]
const METRICAS = {
  fc_repouso: ["Pulso em repouso", "bpm", 0, 4, 0.05, false, 0],
  hrv: ["Variabilidade cardíaca (HRV)", "ms", -1, 8, 0.2, false, 0],
  resp: ["Respiração no sono", "rpm", 0, 1, 0.05, false, 1],
  spo2: ["Oxigênio no sangue (média)", "%", -1, 1.5, 0.0, false, 1],
  spo2_min: ["Oxigênio no sangue (menor leitura)", "%", -1, 2, 0.0, false, 1],
  sono_total: ["Duração do sono", "min", -1, 60, 0.15, false, 0],
  sono_profundo: ["Sono profundo", "min", -1, 20, 0.25, false, 0],
  sono_rem: ["Sono REM", "min", -1, 20, 0.25, false, 0],
  fc_min: ["Frequência cardíaca mínima do dia", "bpm", 1, 4, 0.05, true, 0],
  fc_media: ["Frequência cardíaca média do dia", "bpm", 1, 6, 0.07, true, 0],
  passos: ["Passos", "", -1, 0, 0.4, true, 0],
  energia: ["Energia ativa", "kcal", -1, 0, 0.4, true, 0],
  "x:body_temperature": ["Temperatura corporal", "°C", 1, 0.6, 0.0, false, 1],
  "x:apple_exercise_time": ["Minutos de exercício", "min", -1, 10, 0.4, true, 0],
  "x:apple_stand_hour": ["Horas em pé", "h", -1, 2, 0.3, true, 0],
  "x:flights_climbed": ["Andares subidos", "", -1, 0, 0.5, true, 0],
  "x:walking_running_distance": ["Distância a pé", "km", -1, 0, 0.4, true, 1],
  "x:time_in_daylight": ["Tempo à luz do dia", "min", -1, 0, 0.5, true, 0],
  "x:basal_energy_burned": ["Energia em repouso", "kcal", 0, 0, 0.15, true, 0],
  "x:breathing_disturbances": ["Distúrbios respiratórios no sono", "", 1, 8, 0.3, false, 1],
  "x:walking_heart_rate_average": ["Frequência cardíaca ao caminhar", "bpm", 1, 5, 0.05, false, 0],
  "x:walking_speed": ["Velocidade de caminhada", "", -1, 0, 0.1, false, 1],
  "x:walking_step_length": ["Comprimento do passo", "", -1, 0, 0.1, false, 1],
  "x:walking_asymmetry_percentage": ["Assimetria ao caminhar", "%", 1, 0, 0.3, false, 1],
  "x:walking_double_support_percentage": ["Apoio duplo ao caminhar", "%", 1, 0, 0.15, false, 1],
  "x:apple_sleeping_wrist_temperature": ["Temperatura do pulso no sono", "°C", 0, 0.3, 0.0, false, 2],
  "x:vo2_max": ["VO2 máximo", "", -1, 1.5, 0.0, false, 1],
  "x:environmental_audio_exposure": ["Ruído do ambiente", "dB", 1, 0, 0.15, false, 0],
  "x:weight_body_mass": ["Peso", "kg", 0, 1.5, 0.0, false, 1],
};
const IGNORAR = new Set(["sono_cama", "x:heart_rate", "fc_max", "x:physical_effort", "x:apple_stand_time", "x:apple_move_time", "x:stair_speed_up", "x:stair_speed_down"]);
const LIMITES = {
  "x:basal_energy_burned": [800, 4500], fc_media: [35, 180], fc_min: [30, 140], fc_repouso: [30, 130], spo2: [80, 100], spo2_min: [60, 100],
  "x:environmental_audio_exposure": [20, 130], hrv: [5, 300], resp: [6, 40], "x:body_temperature": [30, 43], "x:weight_body_mass": [20, 400],
};
const SISTEMA = {
  fc_repouso: "coração", fc_madrugada: "coração", fc_min: "coração", fc_horas: "coração", hrv: "autonômico", resp: "respiração", spo2: "respiração", spo2_min: "respiração",
  "x:breathing_disturbances": "respiração", sono_total: "sono", sono_profundo: "sono", sono_rem: "sono", "x:apple_sleeping_wrist_temperature": "temperatura", "x:body_temperature": "temperatura",
};
const EFEITO_ESFORCO = new Set(["fc_repouso", "fc_madrugada", "fc_min", "fc_horas", "hrv", "resp"]);
const EXPOSICAO = { "x:environmental_audio_exposure": [70.0, 75.0] };
const CONTEXTO_NORMAL = ["sono_total", "fc_repouso", "hrv", "resp", "spo2", "passos", "energia", "x:apple_exercise_time"];
const BASE_DIAS = 30, BASE_MIN = 10, Z_ALERTA = 2.5, Z_FORTE = 3.5, MAX_ATRASO = 2, SONO_MIN = 180;

const fmean = (v) => v.reduce((a, b) => a + b, 0) / v.length;
const median = (v) => { const s = [...v].sort((a, b) => a - b), n = s.length, m = n >> 1; return n % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const pstdev = (v) => { const m = fmean(v); return Math.sqrt(fmean(v.map((x) => (x - m) ** 2))); };
const br = (t) => (typeof t === "string" ? t.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, "$3/$2/$1") : t);
const somaDias = (dia, n) => new Date(Date.parse(dia + "T00:00:00Z") + n * 86400000).toISOString().slice(0, 10);
const diasEntre = (a, b) => Math.round((Date.parse(a + "T00:00:00Z") - Date.parse(b + "T00:00:00Z")) / 86400000);
const pyRound = (x) => { const f = Math.floor(x), d = x - f; return d < 0.5 ? f : d > 0.5 ? f + 1 : (f % 2 === 0 ? f : f + 1); };   // round() do Python: metade vai ao par
const capitalizar = (t) => (t ? t[0].toUpperCase() + t.slice(1).toLowerCase() : t);

function especificacao(chave) {
  if (METRICAS[chave]) return METRICAS[chave];
  if (IGNORAR.has(chave) || chave.startsWith("x:anel_")) return null;
  if (chave.startsWith("x:")) return [capitalizar(chave.slice(2).replace(/_/g, " ")), "", 0, 0, 0.25, false, 1];
  return null;
}
function fmtV(chave, v, casas, un) {
  if (chave.startsWith("sono_")) return dur(v);
  return num(v, casas) + (un && un !== "%" ? ` ${un}` : (un === "%" ? " %" : ""));
}
function sdRobusto(base, med, minAbs) {
  const mad = 1.4826 * median(base.map((x) => Math.abs(x - med)));
  return Math.max(mad, 0.5 * pstdev(base), minAbs / 2.0, Math.abs(med) * 0.005, 1e-6);
}
const maxChave = (m) => { let r = null; for (const k of m.keys()) if (r === null || k > r) r = k; return r; };

async function serie(L, metrica, de) {
  const d = await L.serieBruta(metrica, de);
  if (metrica === "sono_total") for (const [k, v] of [...d]) if (v < SONO_MIN) d.delete(k);
  return d;
}

export async function esforcoRecente(L, dia) {
  const ontem = somaDias(dia, -1);
  let linhas = [];
  try { linhas = await L.ler("SELECT dia, tipo, duracao_min, energia_kcal FROM treinos WHERE pessoa = ? AND dia IN (?, ?)", ontem, dia); } catch (e) { linhas = []; }
  const fortes = linhas.filter((r) => (r.duracao_min || 0) >= 40 || (r.energia_kcal || 0) >= 300);
  const hoje = fortes.filter((r) => r.dia === dia);
  const partes = fortes.filter((r) => r.duracao_min).map((r) => `${r.tipo} de ${dur(r.duracao_min)} ${r.dia === dia ? "hoje" : "ontem"}`);
  return { hoje: hoje.length > 0, recente: fortes.length > 0, texto: partes.length ? "treino forte recente (" + partes.join("; ") + ")" : (fortes.length ? "treino forte recente" : "") };
}

// Pulso da madrugada bem acima do normal (pelo menos 10 bpm e 2,5 desvios); null quando não há alerta.
export async function alertaFc(L, dia) {
  const m = await L.fcMadrugada(dia);
  if (m.hoje === null || m.normal === null || m.n_dias < 7) return null;
  const dif = m.hoje - m.normal;
  if (dif < 10 || dif / Math.max(m.sd || 0, 2.0) < 2.5) return null;
  if ((await esforcoRecente(L, dia)).recente) {
    const mo = await L.fcMadrugada(somaDias(dia, -1));
    if (mo.hoje === null || mo.normal === null || mo.hoje - mo.normal < 8) return null;
  }
  return true;
}

async function analisaMetrica(L, chave, hoje) {
  const spec = especificacao(chave);
  if (!spec) return null;
  const [nome, un, sentido, minAbs, minRel, diaTodo, casas] = spec;
  let s = await serie(L, chave, somaDias(hoje, -(BASE_DIAS + 10)));
  const lim = LIMITES[chave];
  let suspeito = null;
  if (diaTodo) { const ontem = somaDias(hoje, -1); s = new Map([...s].filter(([d]) => d <= ontem)); }
  if (lim) {
    const fora = new Map([...s].filter(([, v]) => !(lim[0] <= v && v <= lim[1])));
    s = new Map([...s].filter(([d]) => !fora.has(d)));
    if (fora.size && maxChave(fora) >= (s.size ? maxChave(s) : "")) {
      const dRuim = maxChave(fora);
      suspeito = `${nome} em ${br(dRuim)} (${num(fora.get(dRuim), 0)}${un ? " " + un : ""}), fora do que é possível medir em um dia inteiro`;
    }
  }
  const limite = !diaTodo ? hoje : somaDias(hoje, -1);
  const dias = [...s.keys()].filter((d) => d <= limite).sort();
  if (suspeito) return { dado_suspeito: suspeito };
  if (!dias.length) return null;
  const dia = dias[dias.length - 1];
  if (diasEntre(hoje, dia) > MAX_ATRASO + (diaTodo ? 1 : 0)) return { sem_dado_recente: nome };
  const baseDe = somaDias(dia, -BASE_DIAS);
  const base = dias.filter((d) => baseDe <= d && d < dia).map((d) => s.get(d));
  if (base.length < BASE_MIN) return { sem_base: nome };
  const med = median(base), sd = sdRobusto(base, med, minAbs);
  let v = s.get(dia);
  let dif = v - med, z = dif / sd;
  const rel = med ? Math.abs(dif) / Math.abs(med) : 0;
  const ruim = sentido === 0 || (dif > 0) === (sentido > 0);
  const achado = { chave, nome, dia, valor: v, normal: med, z, dif, ruim, sentido, seguidos: 0, tipo: "dia" };
  const pct = med ? 100 * dif / med : 0.0;
  const tao = base.filter((x) => (dif < 0 ? x <= v : x >= v)).length;
  achado.pct = pct; achado.tao_extremo = tao; achado.n_base = base.length;
  const palavra = dif < 0 ? "baixo" : "alto";
  const raridade = tao === 0 ? `o mais ${palavra} dos últimos ${base.length} dias`
    : tao <= Math.max(2, Math.floor(base.length / 6)) ? `só em ${tao} dos últimos ${base.length} dias o valor foi tão ${palavra}`
    : `em ${tao} dos últimos ${base.length} dias o valor foi tão ${palavra}, ou seja, não é raro`;
  if (EXPOSICAO[chave]) {
    const [aviso, forte] = EXPOSICAO[chave];
    if (v < aviso) { achado.nivel = "normal"; return achado; }
    Object.assign(achado, { nivel: v >= forte ? "forte" : "moderada", ruim: true, tipo: "exposicao",
      texto: `${nome}: média de ${fmtV(chave, v, casas, un)} em ${br(dia)}, acima de ${fmtV(chave, aviso, 0, un)}, o limite de referência para 24 horas de exposição (OMS e EPA); ruído assim por muito tempo pode prejudicar a audição` });
    const hp = chave === "x:environmental_audio_exposure" ? (await serie(L, "ruido_pico_hora", dia)).get(dia) : undefined;
    if (hp !== undefined) achado.texto += `; a hora mais barulhenta começou às ${String(Math.floor(hp / 60)).padStart(2, "0")}h${String(Math.floor(hp) % 60).padStart(2, "0")}`;
    return achado;
  }
  const grande = ruim && minAbs > 0 && Math.abs(dif) >= 2 * minAbs && Math.abs(z) >= 1.5;
  if ((Math.abs(z) >= Z_ALERTA || grande) && Math.abs(dif) >= minAbs && rel >= minRel) {
    achado.nivel = ruim ? (Math.abs(z) >= Z_FORTE ? "forte" : "moderada") : "positivo";
    let n = 0;
    for (const d of dias.filter((x) => x <= dia).slice(-7).reverse()) {
      if ((s.get(d) - med) / sd * (dif > 0 ? 1 : -1) >= 1.5) n++; else break;
    }
    achado.seguidos = n;
    const sinal = dif > 0 ? "acima" : "abaixo";
    let quando = "";
    if (chave === "spo2_min") {
      const hm = (await serie(L, "spo2_min_hora", dia)).get(dia);
      if (hm !== undefined) quando = ` às ${String(Math.floor(hm / 60)).padStart(2, "0")}h${String(Math.floor(hm) % 60).padStart(2, "0")}`;
    }
    achado.texto = `${nome}: ${fmtV(chave, v, casas, un)} em ${br(dia)}${quando}, ${sinal} do seu normal de ${fmtV(chave, med, casas, un)} `
      + `(${dif > 0 ? "+" : "-"}${fmtV(chave, Math.abs(dif), casas, un)}, ${Math.abs(pyRound(pct))} por cento ${sinal}; ${raridade})` + (n >= 3 ? `; ${n} dias seguidos fora do normal` : "");
    return achado;
  }
  const ult = dias.filter((d) => d <= dia).slice(-7).map((d) => s.get(d));
  if (ult.length >= 5) {
    const m7 = fmean(ult), z7 = (m7 - med) / sd;
    const ruim7 = sentido === 0 || (m7 - med > 0) === (sentido > 0);
    if (ruim7 && Math.abs(z7) >= 1.5 && Math.abs(m7 - med) >= Math.max(minAbs * 0.75, 1e-9) && (med ? Math.abs(m7 - med) / Math.abs(med) : 0) >= minRel * 0.75) {
      Object.assign(achado, { nivel: "moderada", tipo: "tendencia", z: z7, valor: m7, dif: m7 - med,
        texto: `${nome}: média dos últimos ${ult.length} dias de ${fmtV(chave, m7, casas, un)}, ${m7 > med ? "acima" : "abaixo"} do seu normal de ${fmtV(chave, med, casas, un)} (uma mudança gradual; o último dia isolado não saiu do normal)` });
      return achado;
    }
  }
  achado.nivel = "normal";
  return achado;
}

async function fcHoras(L, hoje) {
  const linhas = await L.ler("SELECT hora, fc_media, leituras FROM fc_hora WHERE pessoa = ? AND dia = ? AND fc_media IS NOT NULL", hoje);
  const hojeH = new Map(linhas.map((r) => [r.hora, r.fc_media]));
  if (hojeH.size < 6) return null;
  const de = somaDias(hoje, -14), porDia = new Map();
  for (const r of await L.ler("SELECT dia, hora, fc_media FROM fc_hora WHERE pessoa = ? AND dia >= ? AND dia < ? AND fc_media IS NOT NULL", de, hoje)) {
    if (hojeH.has(r.hora)) (porDia.get(r.dia) || porDia.set(r.dia, new Map()).get(r.dia)).set(r.hora, r.fc_media);
  }
  const base = [...porDia.values()].filter((h) => h.size >= 0.8 * hojeH.size).map((h) => fmean([...h.values()]));
  if (base.length < 7) return null;
  const mHoje = fmean([...hojeH.values()]), normal = fmean(base), sd = Math.max(pstdev(base), 2.0), dif = mHoje - normal;
  if (dif >= 8 && dif / sd >= Z_ALERTA) {
    return { chave: "fc_horas", nome: "Frequência cardíaca nas horas já medidas de hoje", dia: hoje, valor: mHoje, normal, z: dif / sd, dif, ruim: true, sentido: 1, seguidos: 0, tipo: "dia", nivel: dif >= 15 ? "forte" : "moderada",
      texto: `Frequência cardíaca nas ${hojeH.size} horas já medidas de hoje (${br(hoje)}): média de ${num(mHoje)} bpm, ${num(dif)} bpm acima do normal para essas mesmas horas (${num(normal)} bpm)` };
  }
  return null;
}

async function fcMadrugadaAchado(L, hoje) {
  if (!(await alertaFc(L, hoje))) return null;
  const m = await L.fcMadrugada(hoje);
  return { chave: "fc_madrugada", nome: "Frequência cardíaca na madrugada", dia: hoje, valor: m.hoje, normal: m.normal, z: (m.hoje - m.normal) / Math.max(m.sd || 0, 2.0), dif: m.hoje - m.normal, ruim: true, sentido: 1, seguidos: 0, tipo: "dia", nivel: "forte",
    texto: `Frequência cardíaca na madrugada de ${br(hoje)} (0h às 7h): média de ${num(m.hoje)} bpm, ${num(m.hoje - m.normal)} bpm acima do seu normal de ${num(m.normal)} bpm` };
}

function combos(f) {
  const sobe = (...ks) => ks.some((k) => k in f && f[k].dif > 0);
  const cai = (...ks) => ks.some((k) => k in f && f[k].dif < 0);
  const fcAlta = sobe("fc_repouso", "fc_media", "fc_min", "fc_madrugada", "fc_horas", "x:walking_heart_rate_average");
  const sinais = { "pulso alto": fcAlta, "variabilidade (HRV) baixa": cai("hrv"), "respiração mais rápida": sobe("resp"), "oxigênio baixo": cai("spo2", "spo2_min"),
    "sono curto ou pior": cai("sono_total", "sono_profundo", "sono_rem"), "temperatura do pulso alta": sobe("x:apple_sleeping_wrist_temperature") };
  const ativos = Object.keys(sinais).filter((k) => sinais[k]);
  const out = [];
  if (ativos.length >= 3) out.push({ chave: "combo_estresse", nivel: "forte", texto: "Vários sinais fora do normal ao mesmo tempo (" + ativos.join(", ") + "). É um padrão comum quando o corpo está sob estresse, com infecção ou com má recuperação, mas também pode ter outras causas. Não é diagnóstico: observe febre, falta de ar, palpitação ou tontura e procure atendimento se houver." });
  const apneia = { "distúrbios respiratórios altos": sobe("x:breathing_disturbances"), "oxigênio baixo": cai("spo2", "spo2_min"), "sono curto ou pior": cai("sono_total", "sono_profundo", "sono_rem"), "pulso alto na madrugada": sobe("fc_madrugada", "fc_min") };
  const aAtivos = Object.keys(apneia).filter((k) => apneia[k]);
  if (aAtivos.length >= 3 || (apneia["distúrbios respiratórios altos"] && apneia["oxigênio baixo"])) out.push({ chave: "combo_sono_respiracao", nivel: "forte", texto: "Sinais de respiração e sono alterados juntos (" + aAtivos.join(", ") + "). Esse conjunto costuma ser investigado quando há suspeita de apneia do sono. Não é diagnóstico: vale levar os números a um médico, que pode pedir uma avaliação do sono." });
  return out;
}

// Devolve {dia, achados, combos, positivos, sem_base, sem_dado_recente, analisadas, suspeitos, esforco, normais}.
export async function analisar(L, hoje = null) {
  hoje = hoje || L.hoje;
  const chaves = (await L.ler("SELECT DISTINCT metrica FROM saude_diaria WHERE pessoa = ? AND dia >= ?", somaDias(hoje, -(BASE_DIAS + 10)))).map((r) => r.metrica).sort();
  const achados = [], positivos = [], semBase = [], semRecente = [], suspeitos = [], normais = [];
  let analisadas = 0;
  for (const ch of chaves) {
    const r = await analisaMetrica(L, ch, hoje);
    if (!r) continue;
    if ("dado_suspeito" in r) { suspeitos.push(r.dado_suspeito); continue; }
    if ("sem_base" in r) { semBase.push(r.sem_base); continue; }
    if ("sem_dado_recente" in r) { semRecente.push(r.sem_dado_recente); continue; }
    analisadas++;
    if (r.nivel === "forte" || r.nivel === "moderada") achados.push(r);
    else if (r.nivel === "positivo") positivos.push(r);
    else if (r.nivel === "normal" && CONTEXTO_NORMAL.includes(r.chave) && "normal" in r) {
      const u = METRICAS[r.chave];
      normais.push(`${u[0]}: ${fmtV(r.chave, r.valor, u[6], u[1])} em ${br(r.dia)}, dentro do seu normal de ${fmtV(r.chave, r.normal, u[6], u[1])}`);
    }
  }
  for (const extra of [await fcMadrugadaAchado(L, hoje), await fcHoras(L, hoje)]) if (extra) { analisadas++; achados.push(extra); }
  const esforco = await esforcoRecente(L, hoje);
  for (const a of achados) {
    if (EFEITO_ESFORCO.has(a.chave) && a.seguidos < 3 && (a.chave === "fc_horas" ? esforco.hoje : esforco.recente)) {
      a.explicado = esforco.texto;
      a.texto += ` (provável efeito de ${esforco.texto}, não necessariamente um problema)`;
    }
    a.contexto = !(a.chave in SISTEMA) && a.tipo !== "exposicao";
  }
  achados.sort((a, b) => (a.nivel !== "forte") - (b.nivel !== "forte") || -Math.abs(a.z) + Math.abs(b.z));
  const f = {};
  for (const a of achados) if (a.ruim && a.chave in SISTEMA && !a.explicado) f[a.chave] = a;
  return { dia: hoje, achados, combos: combos(f), positivos, sem_base: semBase, sem_dado_recente: semRecente, analisadas, suspeitos, esforco, normais };
}

export async function relatorioAnomalias(L, hoje = null) {
  const r = await analisar(L, hoje);
  const linhas = [];
  if (r.combos.length) { linhas.push("Padrões que juntam sinais:"); for (const c of r.combos) linhas.push(c.texto + "."); }
  const fortes = r.achados.filter((a) => a.nivel === "forte"), outros = r.achados.filter((a) => a.nivel !== "forte");
  if (fortes.length) { linhas.push("Muito fora do seu normal:"); for (const a of fortes) linhas.push(a.texto + "."); }
  if (outros.length) { linhas.push("Um pouco fora do seu normal:"); for (const a of outros) linhas.push(a.texto + "."); }
  if (!r.achados.length && !r.analisadas) linhas.push("Ainda não há medidas com histórico suficiente (pelo menos 10 dias) para comparar com o seu normal.");
  else if (!r.achados.length) linhas.push("Nenhuma medida saiu do seu normal.");
  if (r.positivos.length) { linhas.push("Melhor que o seu normal:"); for (const a of r.positivos.slice(0, 6)) linhas.push(a.texto + "."); }
  let rodape = `Medidas comparadas com o seu normal dos últimos ${BASE_DIAS} dias: ${r.analisadas}.`;
  if (r.suspeitos.length) rodape += " Dados que parecem incorretos ou incompletos (ignorados, não são alerta de saúde): " + r.suspeitos.join("; ") + ".";
  if (r.sem_dado_recente.length) rodape += " Sem dado recente (não entraram): " + [...r.sem_dado_recente].sort().join(", ") + ".";
  if (r.sem_base.length) rodape += " Ainda sem histórico suficiente: " + [...r.sem_base].sort().join(", ") + ".";
  linhas.push(rodape + " Isto não é diagnóstico.");
  return br("Anomalias de " + br(r.dia) + ":\n" + linhas.join("\n"));
}

// Texto do resumo do dia: sono da noite, passos de ontem e o que saiu do normal (ou que nada saiu).
export async function montarResumo(L, hoje = null) {
  hoje = hoje || L.hoje;
  const ontem = somaDias(hoje, -1);
  const valor = async (dia, m) => { const r = await L.ler("SELECT valor FROM saude_diaria WHERE pessoa = ? AND dia = ? AND metrica = ?", dia, m); return r.length ? r[0].valor : null; };
  const linhas = [];
  const sono = await valor(hoje, "sono_total"), passos = await valor(ontem, "passos");
  if (sono) linhas.push(`Sono da noite: ${durResumo(sono)}.`);
  if (passos) linhas.push(`Passos de ontem: ${Math.trunc(passos)}.`);
  const r = await analisar(L, hoje);
  const fortes = r.achados.filter((a) => a.nivel === "forte"), outros = r.achados.filter((a) => a.nivel !== "forte");
  for (const c of r.combos) linhas.push(c.texto + ".");
  if (fortes.length || outros.length) linhas.push("Mudanças em relação ao seu normal dos últimos 30 dias: " + [...fortes, ...outros].slice(0, 5).map((a) => a.texto).join("; ") + ".");
  else if (r.analisadas) linhas.push("Nada saiu do esperado em relação ao seu normal dos últimos 30 dias.");
  else linhas.push("Ainda estou formando o seu normal de referência; os números acima são só registro.");
  linhas.push("Procure atendimento médico se houver febre, falta de ar, dor no peito, palpitação forte, desmaio ou confusão. Este resumo não é diagnóstico.");
  return linhas.join("\n");
}
// O resumo usa a duração do Python em "h min" (studio_saude_rotina._duracao), diferente da do relatório.
function durResumo(min) { const m = Math.round(arredondar(min, 0)); return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`; }

// Início do aviso para a notificação: o texto até o fim de uma frase, no máximo n caracteres.
export function inicio(texto, n = 180) {
  const t = String(texto).replace(/\s+/g, " ").trim();
  if (t.length <= n) return t;
  const c = t.slice(0, n), i = c.lastIndexOf(". ");
  return i > n * 0.5 ? c.slice(0, i + 1) : c.trimEnd() + "...";
}

// O que justifica o alerta do dia: combinação de sinais ou sinal forte, ruim e não explicado em medidas de sistema do corpo. Texto vazio se nada justifica.
const SISTEMA_ALERTA = { fc_repouso: 1, fc_madrugada: 1, fc_min: 1, fc_horas: 1, hrv: 1, resp: 1, spo2: 1, spo2_min: 1, "x:breathing_disturbances": 1, sono_total: 1, "x:body_temperature": 1 };
export function motivoAlerta(a) {
  const fortes = a.achados.filter((x) => x.nivel === "forte" && x.ruim && x.chave in SISTEMA_ALERTA && !x.explicado);
  return a.combos.length ? a.combos[0].texto : (fortes.length ? fortes[0].texto : "");
}

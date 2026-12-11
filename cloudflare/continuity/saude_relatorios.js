// Relatórios de leitura da saúde na nuvem: porta de studio_saude.py (hoje, agora, tendências, sono, atividade, recuperação, coração, ECG, treinos, eventos e widget),
// lendo do D1 studio-saude. Mesmas regras e mesmos textos do Python, conferidos por teste contra o resultado dele.
import { arredondar } from "./saude_diaria.js";

const FUSO_MIN = -180;
const AVISO = "Isto é informação do seu histórico, não diagnóstico. Qualquer dúvida sobre o coração, converse com um médico.";
const DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];
const NOMES = {
  fc_repouso: ["Pulso em repouso", "bpm", 0], hrv: ["Variabilidade (HRV)", "ms", 0], resp: ["Respiração no sono", "rpm", 1], spo2: ["Oxigênio no sangue", "por cento", 1],
  spo2_min: ["Oxigênio mínimo", "por cento", 1], sono_total: ["Sono", "min", 0], passos: ["Passos", "", 0], energia: ["Energia ativa", "kcal", 0],
  "x:vo2_max": ["VO2 máx", "mL/min·kg", 1], "x:walking_heart_rate_average": ["Frequência ao caminhar", "bpm", 0], "x:apple_exercise_time": ["Minutos de exercício", "min", 0],
  "x:dietary_water": ["Água", "mL", 0],
};
const SONO_MIN = 180;

// ------------------------------------------------------------------ utilidades (mesmo comportamento do Python)
const p2 = (n) => String(n).padStart(2, "0");
export function fmt(v, casas) {
  const r = arredondar(Math.abs(v), casas);
  return (v < 0 ? "-" : "") + r.toFixed(casas);
}
export function num(v, casas = 0) {
  if (v === null || v === undefined) return "sem dado";
  let s = fmt(v, casas);
  if (Math.abs(v) >= 1000) {
    const neg = s.startsWith("-"); if (neg) s = s.slice(1);
    const [i, f] = s.split(".");
    s = (neg ? "-" : "") + i.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + (f !== undefined ? "," + f : "");
    return s;
  }
  return s.replace(".", ",");
}
export function dur(min) {
  if (min === null || min === undefined) return "sem duração";
  const m = Math.round(arredondar(min, 0));
  return m >= 60 ? `${Math.floor(m / 60)}h${p2(m % 60)}min` : `${m}min`;
}
const soma = (v) => v.reduce((a, b) => a + b, 0);
const fmean = (v) => soma(v) / v.length;
const mediaN = (v) => { const x = v.filter((n) => n !== null && n !== undefined); return x.length ? fmean(x) : null; };
function median(v) { const s = [...v].sort((a, b) => a - b), n = s.length, m = n >> 1; return n % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }
const pstdev = (v) => { const m = fmean(v); return Math.sqrt(fmean(v.map((x) => (x - m) ** 2))); };
function correlacao(xs, ys) {
  if (xs.length < 20) return null;
  const mx = fmean(xs), my = fmean(ys);
  let sxy = 0, sxx = 0, syy = 0;
  for (let i = 0; i < xs.length; i++) { sxy += (xs[i] - mx) * (ys[i] - my); sxx += (xs[i] - mx) ** 2; syy += (ys[i] - my) ** 2; }
  return sxx === 0 || syy === 0 ? null : sxy / Math.sqrt(sxx * syy);
}
const br = (t) => (typeof t === "string" ? t.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, "$3/$2/$1") : t);
const semAcento = (t) => String(t || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
const somaDias = (dia, n) => new Date(Date.parse(dia + "T00:00:00Z") + n * 86400000).toISOString().slice(0, 10);
const diaSemana = (dia) => (new Date(dia + "T00:00:00Z").getUTCDay() + 6) % 7;   // segunda = 0
const semana = (dia) => somaDias(dia, -diaSemana(dia));
const artigo = (i) => (i >= 5 ? "no" : "na");
const topo = (obj, cmp) => { let melhor = null; for (const [k, v] of obj) if (melhor === null || cmp(v, melhor[1])) melhor = [k, v]; return melhor; };
const porDiaSemana = (serie) => { const ds = new Map(); for (const [d, x] of serie) { const k = diaSemana(d); (ds.get(k) || ds.set(k, []).get(k)).push(x); } return ds; };
export const diaLocal = (agora = new Date()) => new Date(agora.getTime() + FUSO_MIN * 60000).toISOString().slice(0, 10);
const horaLocal = (agora = new Date()) => new Date(agora.getTime() + FUSO_MIN * 60000).toISOString().slice(11, 16);

// ------------------------------------------------------------------ acesso ao D1 (sempre filtrado pela pessoa)
export class Leitor {
  constructor(db, pessoa, agora = new Date()) { this.db = db; this.pessoa = pessoa; this.agora = agora; this.hoje = diaLocal(agora); this.cache = new Map(); }
  async ler(sql, ...params) {   // o SQL leva `pessoa = ?` como primeiro parâmetro
    const chave = sql + "|" + params.join("|");
    if (this.cache.has(chave)) return this.cache.get(chave);
    const { results } = await this.db.prepare(sql).bind(this.pessoa, ...params).all();
    this.cache.set(chave, results || []);
    return results || [];
  }
  atras(n) { return somaDias(this.hoje, -n); }
  async serieBruta(m, de) { return new Map((await this.ler("SELECT dia, valor FROM saude_diaria WHERE pessoa = ? AND metrica = ? AND dia >= ? ORDER BY dia", m, de)).map((r) => [r.dia, r.valor])); }
  async serie(m, de) {
    const d = await this.serieBruta(m, de);
    if (m === "sono_total") for (const [k, v] of [...d]) if (v < SONO_MIN) d.delete(k);
    return d;
  }
  async fcMadrugada(dia, diasBase = 14) {
    const de = somaDias(dia, -diasBase), porDia = new Map();
    for (const r of await this.ler("SELECT dia, fc_media, leituras FROM fc_hora WHERE pessoa = ? AND dia >= ? AND dia <= ? AND hora <= 6 AND fc_media IS NOT NULL", de, dia)) (porDia.get(r.dia) || porDia.set(r.dia, []).get(r.dia)).push([r.fc_media, r.leituras || 1]);
    const medias = new Map();
    for (const [d, rs] of porDia) if (rs.length >= 4) medias.set(d, soma(rs.map(([v, n]) => v * n)) / soma(rs.map(([, n]) => n)));
    const base = [...medias].filter(([d]) => d < dia).map(([, v]) => v);
    return { dia, hoje: medias.has(dia) ? medias.get(dia) : null, normal: base.length ? fmean(base) : null, sd: base.length >= 2 ? pstdev(base) : null, n_dias: base.length };
  }
}
export const fmtV = (m, v) => {
  if (v === null || v === undefined) return "sem dado";
  if (m.startsWith("sono")) return dur(v);
  const [, un, casas] = NOMES[m] || ["", "", 0];
  return num(v, casas) + (un ? ` ${un}` : "");
};

// ------------------------------------------------------------------ relatórios
export async function relatorioHoje(L) {
  const hoje = L.hoje, de = L.atras(31), linhas = [], faltam = [];
  for (const [m, nome, acumula] of [["sono_total", "Sono da última noite", false], ["fc_repouso", "Pulso em repouso", false], ["hrv", "Variabilidade (HRV)", false], ["resp", "Respiração no sono", false],
    ["spo2", "Oxigênio no sangue", false], ["passos", "Passos até agora", true], ["x:apple_exercise_time", "Minutos de exercício até agora", true], ["energia", "Energia ativa até agora", true]]) {
    const serie = await L.serie(m, de), v = serie.get(hoje), tipico = [...serie].filter(([d]) => d < hoje).map(([, x]) => x);
    if (v === undefined) { faltam.push(nome.replace(" da última noite", "").replace(" até agora", "").toLowerCase()); continue; }
    let t = `${nome}: ${fmtV(m, v)}`;
    if (tipico.length >= 7) t += `; o seu dia típico (mediana de 30 dias) é ${fmtV(m, median(tipico))}` + (acumula ? ", e o dia ainda não acabou" : "");
    linhas.push(t + ".");
  }
  const omin = (await L.serie("spo2_min", de)).get(hoje);
  if (omin !== undefined) linhas.push(`Oxigênio no sangue, menor leitura de hoje: ${fmtV("spo2_min", omin)}` + (omin <= 90 ? ". Abaixo de 91 por cento merece atenção; a leitura no pulso pode errar, mas vale conversar com um médico se se repetir." : "."));
  const horas = await L.ler("SELECT hora, fc_min, fc_media, fc_max FROM fc_hora WHERE pessoa = ? AND dia = ? ORDER BY hora", hoje);
  if (horas.length) {
    const mins = horas.filter((h) => h.fc_min).map((h) => h.fc_min), maxs = horas.filter((h) => h.fc_max).map((h) => h.fc_max);
    if (!mins.length || !maxs.length) throw new Error("sem leituras");
    linhas.push(`Frequência cardíaca de hoje: ${horas.length} hora(s) com leitura, mínima de ${num(Math.min(...mins))} bpm, máxima de ${num(Math.max(...maxs))} bpm; a última leitura chegou na faixa das ${horas[horas.length - 1].hora}h.`);
    const fm = await L.fcMadrugada(hoje);
    if (fm.hoje !== null && fm.normal !== null && fm.n_dias >= 7) {
      const dif = fm.hoje - fm.normal;
      linhas.push(`Frequência cardíaca na madrugada (0h às 7h): média de ${num(fm.hoje)} bpm; o seu normal nos últimos ${fm.n_dias} dias é ${num(fm.normal)} bpm` + (Math.abs(dif) >= 3 ? `, ${num(Math.abs(dif))} bpm ${dif > 0 ? "acima" : "abaixo"}.` : ", sem diferença importante."));
    }
  } else faltam.push("frequência cardíaca por hora");
  for (const t of await L.ler("SELECT tipo, inicio, duracao_min, distancia_km FROM treinos WHERE pessoa = ? AND dia = ? ORDER BY inicio", hoje)) linhas.push(`Treino de hoje: ${t.tipo}, ${dur(t.duracao_min)}` + (t.distancia_km ? `, ${num(t.distancia_km, 1)} km` : "") + ".");
  for (const x of await L.ler("SELECT classificacao, inicio FROM ecg WHERE pessoa = ? AND dia = ? ORDER BY inicio", hoje)) linhas.push(`ECG de hoje: ${x.classificacao || "sem classificação"}.`);
  const ev = await L.ler("SELECT tipo, titulo FROM saude_eventos WHERE pessoa = ? AND dia = ? AND tipo != 'aviso_fc'", hoje);
  for (const [tipo, rot] of [["sintoma", "Sintomas de hoje"], ["medicamento", "Medicamentos de hoje"]]) {
    const t = [...new Set(ev.filter((e) => e.tipo === tipo).map((e) => e.titulo))].sort();
    if (t.length) linhas.push(`${rot}: ${t.join(", ")}.`);
  }
  const ult = (await L.ler("SELECT MAX(atualizado) AS a FROM saude_diaria WHERE pessoa = ? AND dia = ?", hoje))[0].a;
  if (!linhas.length) {
    const anterior = (await L.ler("SELECT MAX(dia) AS d FROM saude_diaria WHERE pessoa = ?"))[0].d;
    return br("Hoje:\nAinda não chegou nenhum dado de hoje. " + (anterior ? `O último dado recebido é de ${anterior}. ` : "Ainda não há dados no banco. ") +
      "Se as automações do Health Auto Export estão ligadas, elas podem simplesmente ainda não ter rodado hoje (as de uma vez por dia rodam num horário só). Veja a página Estado dos dados do painel.");
  }
  let fim = "";
  if (faltam.length) fim = "Ainda sem dado de hoje: " + faltam.join(", ") + ". Isso é normal para o sono e as métricas da manhã antes da exportação diária, mas se continuar assim à noite vale conferir a automação.";
  if (ult) fim += ` Última atualização dos números diários: ${ult.slice(0, 10)} às ${ult.slice(11, 16)}.`;
  return br("Hoje:\n" + linhas.join("\n") + (fim.trim() ? "\n" + fim.trim() : ""));
}

export async function relatorioEstadoAtual(L) {
  const deRec = L.atras(7), deBase = L.atras(97), linhas = [], pioras = [];
  for (const [m, sentido, limAbs] of [["fc_repouso", 1, 3], ["hrv", -1, 0], ["resp", 1, 1], ["spo2", -1, 1], ["sono_total", -1, 45]]) {
    const todos = await L.serie(m, deBase);
    const rec = [...todos].filter(([d]) => d >= deRec).map(([, v]) => v), base = [...todos].filter(([d]) => d < deRec).map(([, v]) => v);
    if (rec.length < 3 || base.length < 15) continue;
    const mr = fmean(rec), mb = fmean(base), dp = pstdev(base) || 1e-9, pct = mb ? (100 * (mr - mb)) / mb : 0, z = (mr - mb) / dp, nome = NOMES[m][0];
    let texto = `${nome}: média de ${fmtV(m, mr)} nos últimos 7 dias, contra ${fmtV(m, mb)} nos 90 dias anteriores (${pct >= 0 ? "+" : ""}${fmt(pct, 0)} por cento)`;
    let pior = sentido * (mr - mb) > 0 && (Math.abs(z) >= 1.0 || (limAbs && Math.abs(mr - mb) >= limAbs));
    if (m === "hrv") pior = mr < mb * 0.85;
    if (pior) { pioras.push(nome.includes("HRV") ? "hrv" : nome.toLowerCase()); texto += Math.abs(z) >= 1.0 ? ", fora do seu padrão" : ", um pouco pior que o seu padrão"; }
    else if (sentido * (mr - mb) < 0 && Math.abs(z) >= 1.0) texto += ", melhor que o seu padrão";
    linhas.push(texto + ".");
  }
  if (!linhas.length) return "";
  const fecho = pioras.length >= 3 ? "Vários sinais de recuperação pioraram juntos (" + pioras.join(", ") + "): vale dormir mais, aliviar a carga e observar febre, cansaço ou falta de ar."
    : pioras.length === 1 ? `Sinal isolado de piora (${pioras[0]}), sem um padrão claro de recuperação ruim.`
    : pioras.length === 2 ? "Sinais em mais de uma frente (" + pioras.join(", ") + "), mas ainda sem um padrão forte."
    : "Nada saiu do seu padrão nos últimos 7 dias.";
  return br("Como você está agora:\n" + linhas.join("\n") + "\n" + fecho);
}

export async function relatorioTendencias(L, dias = 90) {
  dias = Math.max(14, Math.min(Math.trunc(dias), 1825));
  const deRec = L.atras(dias), deAnt = L.atras(2 * dias), itens = [];
  for (const [m, [nome]] of Object.entries(NOMES)) {
    const todos = await L.serie(m, deAnt);
    const rec = [...todos].filter(([d]) => d >= deRec).map(([, v]) => v), ant = [...todos].filter(([d]) => d < deRec).map(([, v]) => v);
    if (rec.length < 5) continue;
    const mr = fmean(rec);
    if (ant.length >= 5) {
      const ma = fmean(ant), pct = ma ? (100 * (mr - ma)) / ma : 0, sentido = pct > 3 ? "subiu" : pct < -3 ? "caiu" : "ficou estável";
      itens.push([Math.abs(pct), `${nome}: média de ${fmtV(m, mr)} nos últimos ${dias} dias (${rec.length} dias com dado); ${sentido}` +
        (sentido !== "ficou estável" ? ` ${fmt(Math.abs(pct), 0)} por cento em relação aos ${dias} dias anteriores (${fmtV(m, ma)})` : ` em relação aos ${dias} dias anteriores (${fmtV(m, ma)})`) + "."]);
    } else itens.push([0, `${nome}: média de ${fmtV(m, mr)} nos últimos ${dias} dias (${rec.length} dias com dado); ainda não há período anterior para comparar.`]);
  }
  if (!itens.length) return "";
  itens.sort((a, b) => b[0] - a[0]);
  return br(`Tendências (${dias} dias contra os ${dias} anteriores), das maiores mudanças para as menores:\n` + itens.map((x) => x[1]).join("\n"));
}

export async function relatorioSono(L, dias = 90) {
  dias = Math.max(7, Math.min(Math.trunc(dias), 1825));
  const de = L.atras(dias), tot = await L.serie("sono_total", de);
  if (tot.size < 5) return "";
  const prof = await L.serie("sono_profundo", de), rem = await L.serie("sono_rem", de), cama = await L.serie("sono_cama", de), v = [...tot.values()];
  const out = [`Sono (${v.length} noites com dado nos últimos ${dias} dias): média de ${dur(fmean(v))} por noite, mediana de ${dur(median(v))}.`];
  const curtas = v.filter((x) => x < 360).length, boas = v.filter((x) => x >= 420).length;
  const incompletas = await L.ler("SELECT dia, valor FROM saude_diaria WHERE pessoa = ? AND metrica = 'sono_total' AND dia >= ? AND valor < ? ORDER BY dia", de, SONO_MIN);
  if (incompletas.length) out.push(`Ficaram fora das médias ${incompletas.length} noite(s) com menos de 3 horas registradas (${incompletas.slice(0, 4).map((r) => r.dia.slice(8, 10) + "/" + r.dia.slice(5, 7) + ": " + dur(r.valor)).join("; ")}), provavelmente registro cortado ou relógio fora do pulso.`);
  out.push(`${curtas} noite(s) com menos de 6 horas (${fmt((100 * curtas) / v.length, 0)} por cento) e ${boas} com 7 horas ou mais (${fmt((100 * boas) / v.length, 0)} por cento). A recomendação para adultos é de 7 a 9 horas.`);
  let pares = [...prof].filter(([d]) => tot.has(d) && tot.get(d) > 0).map(([d, p]) => [p, tot.get(d)]);
  if (pares.length >= 5) out.push(`Sono profundo: média de ${dur(fmean(pares.map((p) => p[0])))}, cerca de ${fmt(100 * fmean(pares.map(([p, t]) => p / t)), 0)} por cento da noite.`);
  pares = [...rem].filter(([d]) => tot.has(d) && tot.get(d) > 0).map(([d, p]) => [p, tot.get(d)]);
  if (pares.length >= 5) out.push(`Sono REM: média de ${dur(fmean(pares.map((p) => p[0])))}, cerca de ${fmt(100 * fmean(pares.map(([p, t]) => p / t)), 0)} por cento da noite.`);
  const pcs = [...tot].filter(([d, t]) => cama.has(d) && cama.get(d) > 0 && t <= cama.get(d)).map(([d, t]) => t / cama.get(d));
  if (pcs.length >= 5) out.push(`Eficiência do sono (tempo dormindo sobre o tempo na cama): ${fmt(100 * fmean(pcs), 0)} por cento.`);
  const meds = new Map([...porDiaSemana(tot)].filter(([, x]) => x.length >= 3).map(([k, x]) => [k, fmean(x)]));
  if (meds.size >= 5) {
    const mx = topo(meds, (a, b) => a > b)[0], mn = topo(meds, (a, b) => a < b)[0];
    out.push(`Por dia da semana, você dorme mais na noite que termina ${artigo(mx)} ${DIAS_SEMANA[mx]} (${dur(meds.get(mx))}) e menos ${artigo(mn)} ${DIAS_SEMANA[mn]} (${dur(meds.get(mn))}).`);
  }
  const ordem = [...tot.keys()].sort();
  if (ordem.length >= 20) {
    const t3 = Math.floor(ordem.length / 3), a = fmean(ordem.slice(0, t3).map((d) => tot.get(d))), b = fmean(ordem.slice(-t3).map((d) => tot.get(d)));
    out.push(`Tendência: o último terço do período teve média de ${dur(b)}, contra ${dur(a)} no primeiro terço (${b > a + 10 ? "mais" : b < a - 10 ? "menos" : "o mesmo"} sono).`);
  }
  const pior = [...tot].sort((a, b) => a[1] - b[1]).slice(0, 3);
  out.push("Noites mais curtas (de 3 horas ou mais): " + pior.map(([d, x]) => `${d.slice(8, 10)}/${d.slice(5, 7)}: ${dur(x)}`).join("; ") + ".");
  return br(out.join("\n"));
}

export async function relatorioAtividade(L, dias = 90) {
  dias = Math.max(7, Math.min(Math.trunc(dias), 1825));
  const de = L.atras(dias), passos = await L.serie("passos", de), ex = await L.serie("x:apple_exercise_time", de), ene = await L.serie("energia", de), out = [];
  if (passos.size >= 5) {
    const v = [...passos.values()], bons = v.filter((x) => x >= 7500).length;
    out.push(`Passos (${v.length} dias com dado): média de ${num(fmean(v))} por dia, mediana de ${num(median(v))}; ${bons} dia(s) com 7.500 passos ou mais (${fmt((100 * bons) / v.length, 0)} por cento) e ${v.filter((x) => x < 3000).length} dia(s) com menos de 3.000.`);
    const meds = new Map([...porDiaSemana(passos)].filter(([, x]) => x.length >= 3).map(([k, x]) => [k, fmean(x)]));
    if (meds.size >= 5) { const mx = topo(meds, (a, b) => a > b)[0], mn = topo(meds, (a, b) => a < b)[0]; out.push(`Dia mais ativo da semana: ${DIAS_SEMANA[mx]} (${num(meds.get(mx))} passos). Menos ativo: ${DIAS_SEMANA[mn]} (${num(meds.get(mn))}).`); }
  }
  if (ex.size >= 5) {
    const v = [...ex.values()], semanas = new Map();
    for (const [d, x] of ex) semanas.set(semana(d), (semanas.get(semana(d)) || 0) + x);
    const cheias = new Map([...semanas].filter(([k]) => [...ex.keys()].filter((d) => semana(d) === k).length >= 6));
    const trinta = v.filter((x) => x >= 30).length;
    out.push(`Minutos de exercício (o que o relógio conta como atividade acima de uma caminhada leve): média de ${num(fmean(v))} por dia; ${trinta} dia(s) com 30 minutos ou mais (${fmt((100 * trinta) / v.length, 0)} por cento).`
      + (cheias.size ? ` Semanas completas com 150 minutos ou mais (meta da OMS): ${[...cheias.values()].filter((x) => x >= 150).length} de ${cheias.size}.` : ""));
  }
  if (ene.size >= 5) out.push(`Energia ativa: média de ${num(fmean([...ene.values()]))} kcal por dia.`);
  const horas = await L.ler("SELECT dia, hora, fc_media, fc_max FROM fc_hora WHERE pessoa = ? AND dia >= ?", de);
  if (horas.length) {
    const picos = new Map();
    for (const h of horas) if (h.fc_max && h.fc_max >= 130 && h.hora >= 6 && h.hora <= 23) (picos.get(h.dia) || picos.set(h.dia, []).get(h.dia)).push(h.hora);
    if (picos.size) {
      const top = [...picos].sort((a, b) => b[1].length - a[1].length).slice(0, 3);
      out.push(`Esforço sem treino registrado: em ${picos.size} dia(s) o pulso passou de 130 bpm em algum momento da vigília (pode ser subida de escada, caminhada rápida, correria ou estresse). Mais horas com pico: ` + top.map(([d, hs]) => `${d} (${hs.length} hora(s))`).join("; ") + ".");
    }
  }
  return out.length ? br("Atividade (medida o dia todo pelo relógio, sem precisar iniciar treino):\n" + out.join("\n")) : "";
}

export async function relatorioOxigenio(L, dias = 30) {
  dias = Math.max(7, Math.min(Math.trunc(dias), 1825));
  const de = L.atras(dias), spo2 = await L.serie("spo2", de), minimo = await L.serie("spo2_min", de), resp = await L.serie("resp", de), out = [];
  const tendencia = (serie, un, casas, limite) => {
    const v = [...serie.keys()].sort().map((d) => serie.get(d));
    if (v.length < 6) return "";
    const meio = Math.floor(v.length / 2), a = fmean(v.slice(0, meio)), b = fmean(v.slice(meio));
    return ` Entre a primeira e a segunda metade do período a média ${b > a + limite ? "subiu" : b < a - limite ? "caiu" : "ficou estável"} (${num(a, casas)} para ${num(b, casas)} ${un}).`;
  };
  if (spo2.size >= 3) { const v = [...spo2.values()]; out.push(`Oxigênio no sangue (${v.length} dias com dado): média de ${num(fmean(v), 1)} por cento, de ${num(Math.min(...v), 1)} a ${num(Math.max(...v), 1)}.` + tendencia(spo2, "por cento", 1, 0.5)); }
  if (minimo.size) {
    const baixos = [...minimo.values()].filter((x) => x <= 90).length;
    out.push(`Menor leitura do período: ${num(Math.min(...minimo.values()), 1)} por cento. Dias com leitura mínima de 90 por cento ou menos: ${baixos} de ${minimo.size}.` + (baixos ? " Uma leitura isolada no pulso pode errar; se isso se repetir, vale conversar com um médico." : ""));
  }
  if (resp.size >= 3) { const v = [...resp.values()]; out.push(`Respiração no sono (${v.length} dias com dado): média de ${num(fmean(v), 1)} respirações por minuto, de ${num(Math.min(...v), 1)} a ${num(Math.max(...v), 1)}.` + tendencia(resp, "rpm", 1, 0.3)); }
  return br(out.join("\n"));
}

export async function relatorioRecuperacao(L, dias = 180) {
  dias = Math.max(30, Math.min(Math.trunc(dias), 1825));
  const de = L.atras(dias), hrv = await L.serie("hrv", de), fcr = await L.serie("fc_repouso", de), sono = await L.serie("sono_total", de), passos = await L.serie("passos", de), ex = await L.serie("x:apple_exercise_time", de), out = [];
  const ant = (d) => somaDias(d, -1);
  const frase = (nx, ny, xs, ys) => {
    const r = correlacao(xs, ys);
    if (r === null || Math.abs(r) < 0.2) return null;
    return `Relação ${Math.abs(r) >= 0.5 ? "forte" : Math.abs(r) >= 0.3 ? "moderada" : "fraca"} entre ${nx} e ${ny} (correlação ${num(r, 2)}, ${xs.length} dias).`;
  };
  const par = (a, b, f = (d) => d) => [...b.keys()].filter((d) => a.has(f(d))).map((d) => [a.get(f(d)), b.get(d)]);
  let pares = par(sono, hrv), f = frase("sono da noite", "variabilidade (HRV) do dia", pares.map((p) => p[0]), pares.map((p) => p[1]));
  if (f) out.push(f);
  const curto = [...hrv].filter(([d]) => sono.has(d) && sono.get(d) < 360).map(([, v]) => v), longo = [...hrv].filter(([d]) => sono.has(d) && sono.get(d) >= 420).map(([, v]) => v);
  if (curto.length >= 4 && longo.length >= 4) out.push(`Depois de noites com menos de 6 horas, a HRV média foi de ${num(fmean(curto), 1)} ms; depois de noites com 7 horas ou mais, ${num(fmean(longo), 1)} ms.`);
  pares = par(sono, fcr); f = frase("sono da noite", "pulso em repouso do dia", pares.map((p) => p[0]), pares.map((p) => p[1])); if (f) out.push(f);
  pares = par(passos, hrv, ant); f = frase("passos do dia anterior", "variabilidade (HRV)", pares.map((p) => p[0]), pares.map((p) => p[1])); if (f) out.push(f);
  pares = par(ex, hrv, ant); f = frase("minutos de exercício do dia anterior", "variabilidade (HRV)", pares.map((p) => p[0]), pares.map((p) => p[1])); if (f) out.push(f);
  if (hrv.size >= 20) {
    const vals = [...hrv.values()], mh = fmean(vals), dh = pstdev(vals);
    const ruins = [...hrv].filter(([, v]) => v < mh - dh).sort((a, b) => a[1] - b[1]).slice(0, 5).map(([d]) => d);
    if (ruins.length) {
      const det = ruins.map((d) => { const p = [`${d}: HRV ${num(hrv.get(d), 0)} ms`]; if (sono.has(d)) p.push(`sono ${dur(sono.get(d))}`); if (passos.has(ant(d))) p.push(`${num(passos.get(ant(d)))} passos no dia anterior`); return p.join(", "); });
      out.push(`Dias com a HRV mais baixa que o seu normal (abaixo de ${num(mh - dh, 0)} ms): ` + det.join("; ") + ".");
    }
    const meds = new Map([...porDiaSemana(hrv)].filter(([, x]) => x.length >= 4).map(([k, x]) => [k, fmean(x)]));
    if (meds.size >= 5) { const mx = topo(meds, (a, b) => a > b)[0], mn = topo(meds, (a, b) => a < b)[0]; out.push(`A HRV é mais alta ${artigo(mx)} ${DIAS_SEMANA[mx]} (${num(meds.get(mx), 1)} ms) e mais baixa ${artigo(mn)} ${DIAS_SEMANA[mn]} (${num(meds.get(mn), 1)} ms).`); }
  }
  return out.length ? br("Recuperação (o que costuma acompanhar a sua HRV e o seu pulso em repouso):\n" + out.join("\n")) : "";
}

export async function relatorioFc(L, dias = 14) {
  dias = Math.max(1, Math.min(Math.trunc(dias), 3650));
  const de = L.atras(dias);
  const diario = await L.ler("SELECT dia, metrica, valor FROM saude_diaria WHERE pessoa = ? AND dia >= ? AND metrica IN ('fc_repouso','hrv','fc_min','fc_max','fc_media','x:walking_heart_rate_average','x:cardio_recovery','x:vo2_max') ORDER BY dia", de);
  const por = new Map();
  for (const r of diario) (por.get(r.metrica) || por.set(r.metrica, []).get(r.metrica)).push([r.dia, r.valor]);
  const out = [], nomes = { fc_repouso: "Frequência em repouso", hrv: "Variabilidade (HRV)", "x:walking_heart_rate_average": "Frequência média ao caminhar", "x:cardio_recovery": "Recuperação cardíaca", "x:vo2_max": "VO2 máx" };
  const un = { fc_repouso: "bpm", hrv: "ms", "x:walking_heart_rate_average": "bpm", "x:cardio_recovery": "bpm", "x:vo2_max": "mL/min·kg" };
  for (const [k, nome] of Object.entries(nomes)) {
    const v = por.get(k);
    if (!v) continue;
    const vals = v.map((x) => x[1]);
    let fr = `${nome}: média de ${num(fmean(vals), 1)} ${un[k]} em ${vals.length} dia(s), último ${num(vals[vals.length - 1], 1)} em ${v[v.length - 1][0]}`;
    if (vals.length >= 6) { const m = Math.floor(vals.length / 2), a = fmean(vals.slice(0, m)), b = fmean(vals.slice(m)); fr += `; metade mais recente do período (${num(b, 1)}) ${b > a + 0.5 ? "acima" : b < a - 0.5 ? "abaixo" : "igual"} à metade mais antiga (${num(a, 1)})`; }
    out.push(fr + ".");
  }
  const horas = await L.ler("SELECT dia, hora, fc_min, fc_media, fc_max, leituras FROM fc_hora WHERE pessoa = ? AND dia >= ?", de);
  if (horas.length) {
    const noite = horas.filter((h) => h.hora >= 0 && h.hora <= 5 && h.fc_min).map((h) => h.fc_min);
    if (noite.length) out.push(`Frequência mínima de madrugada (0h às 6h): média de ${num(mediaN(noite))} bpm; a menor foi ${num(Math.min(...noite))} bpm.`);
    const porHora = new Map();
    for (const h of horas) (porHora.get(h.hora) || porHora.set(h.hora, []).get(h.hora)).push(h.fc_media);
    const alta = topo(porHora, (a, b) => (mediaN(a) || 0) > (mediaN(b) || 0));
    out.push(`A hora do dia com a frequência média mais alta é ${alta[0]}h (${num(mediaN(alta[1]))} bpm).`);
    const diasMax = new Map();
    for (const h of horas) diasMax.set(h.dia, Math.max(diasMax.get(h.dia) || 0, h.fc_max || 0));
    const pico = topo(diasMax, (a, b) => a > b);
    out.push(`Maior pico no período: ${num(pico[1])} bpm em ${pico[0]}.`);
  }
  const av = await L.ler("SELECT dia, titulo, texto FROM saude_eventos WHERE pessoa = ? AND tipo = 'aviso_fc' AND dia >= ? ORDER BY inicio", de);
  if (av.length) out.push(`Avisos do relógio no período: ${av.length}. ` + av.slice(-5).map((a) => `${a.dia}: ${a.titulo} (${a.texto})`).join("; ") + ".");
  return br(out.length ? out.join("\n") : `Sem dados de frequência cardíaca nos últimos ${dias} dias no banco.`);
}

export async function relatorioEcg(L, dias = 365) {
  dias = Math.max(1, Math.min(Math.trunc(dias), 3650));
  const linhas = await L.ler("SELECT * FROM ecg WHERE pessoa = ? AND dia >= ? ORDER BY inicio", L.atras(dias));
  if (!linhas.length) return br(`Nenhum ECG nos últimos ${dias} dias. Os registros chegam com os dados enviados pelo aplicativo de saúde.`);
  const cont = new Map();
  for (const l of linhas) { const k = l.classificacao || "Sem classificação"; cont.set(k, (cont.get(k) || 0) + 1); }
  const out = [`ECG dos últimos ${dias} dias: ${linhas.length} gravação(ões). ` + [...cont].sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k}: ${v}`).join("; ") + "."];
  const af = linhas.filter((l) => l.classificacao === "Fibrilação atrial");
  if (af.length) out.push("Atenção: houve gravação classificada pela Apple como fibrilação atrial em " + af.slice(-5).map((l) => l.dia).join(", ") + ". Mostre ao seu médico; o StudioLibre não faz diagnóstico.");
  const inc = linhas.filter((l) => (l.classificacao || "").startsWith("Inconclusivo"));
  if (inc.length) {
    const ruins = inc.filter((l) => l.classificacao.includes("gravação ruim"));
    out.push(`${inc.length} de ${linhas.length} gravação(ões) inconclusiva(s)` + (ruins.length ? `, ${ruins.length} por gravação ruim` : "") +
      ". Costuma ser movimento ou contato fraco: sente, apoie o braço do relógio numa mesa, mantenha o dedo da outra mão na coroa sem apertar e respire normalmente durante os 30 segundos. Frequência muito baixa ou alta também gera resultado inconclusivo.");
  }
  const u = linhas[linhas.length - 1];
  let fr = `Último ECG: ${u.dia}, ${u.classificacao || "sem classificação"}`;
  if (u.fc_media) fr += `, frequência média de ${num(u.fc_media)} bpm`;
  if (u.rr_medio_ms) fr += `. Pela forma de onda (análise do StudioLibre, qualidade ${u.qualidade}): ${u.picos} batimentos, intervalo médio de ${num(u.rr_medio_ms)} ms, variação entre batimentos (RMSSD) de ${num(u.rmssd_ms)} ms, irregularidade de ${num(u.cv_rr, 1)} por cento`;
  out.push(fr + ".");
  const boas = linhas.filter((l) => l.qualidade === "boa" && l.cv_rr !== null && l.classificacao === "Ritmo sinusal");
  if (boas.length >= 5) out.push(`Em ritmo sinusal com boa qualidade, a irregularidade típica dos seus ECG é de ${num(mediaN(boas.map((l) => l.cv_rr)), 1)} por cento (varia com a respiração; valores bem acima disso aparecem em arritmias).`);
  out.push(AVISO);
  return br(out.join("\n"));
}

async function carga(L) {
  const todos = await L.ler("SELECT dia, duracao_min FROM treinos WHERE pessoa = ? AND dia >= ?", L.atras(35));
  if (!todos.length) return [];
  const hoje = semana(L.hoje), sem = new Map();
  for (const l of todos) sem.set(semana(l.dia), (sem.get(semana(l.dia)) || 0) + (l.duracao_min || 0));
  const atual = sem.get(hoje) || 0, base = fmean([1, 2, 3, 4].map((k) => sem.get(somaDias(hoje, -7 * k)) || 0));
  const out = [`Carga de treino: esta semana ${dur(atual)}; média das 4 semanas anteriores ${dur(base)}.`];
  if (base >= 30 && atual > 0) {
    const razao = atual / base;
    if (razao > 1.5) out.push("A semana está com carga mais de 50 por cento acima da média recente: aumento rápido, vale observar cansaço, pulso em repouso e variabilidade.");
    else if (razao < 0.5) out.push("A semana está com menos da metade da carga recente.");
  }
  return out;
}
export async function relatorioTreinos(L, dias = 30, tipo = "") {
  dias = Math.max(1, Math.min(Math.trunc(dias), 3650));
  let linhas = await L.ler("SELECT * FROM treinos WHERE pessoa = ? AND dia >= ? ORDER BY inicio", L.atras(dias));
  if (tipo) { const alvo = semAcento(tipo); linhas = linhas.filter((l) => semAcento(l.tipo).includes(alvo)); }
  if (!linhas.length) return br(`Nenhum treino${tipo ? " de " + tipo : ""} nos últimos ${dias} dias. Os registros chegam com os dados enviados pelo aplicativo de saúde.`);
  const porTipo = new Map();
  for (const l of linhas) (porTipo.get(l.tipo) || porTipo.set(l.tipo, []).get(l.tipo)).push(l);
  const out = [`Treinos dos últimos ${dias} dias: ${linhas.length} no total, ${dur(soma(linhas.map((l) => l.duracao_min || 0)))} de atividade.`];
  for (const [t, ls] of [...porTipo].sort((a, b) => b[1].length - a[1].length)) {
    let fr = `${t}: ${ls.length} treino(s), ${dur(soma(ls.map((l) => l.duracao_min || 0)))}`;
    const km = soma(ls.map((l) => l.distancia_km || 0)); if (km > 0) fr += `, ${num(km, 1)} km`;
    const kcal = soma(ls.map((l) => l.energia_kcal || 0)); if (kcal) fr += `, ${num(kcal)} kcal ativas`;
    const fm = mediaN(ls.map((l) => l.fc_media)); if (fm) fr += `, frequência cardíaca média ${num(fm)} bpm`;
    out.push(fr + ".");
  }
  const u = linhas[linhas.length - 1];
  let ultimo = `Último treino: ${u.tipo} em ${u.dia}, ${dur(u.duracao_min)}`;
  if (u.distancia_km) ultimo += `, ${num(u.distancia_km, 2)} km`;
  if (u.fc_media) ultimo += `, frequência cardíaca média ${num(u.fc_media)} e máxima ${num(u.fc_max)} bpm`;
  if (u.fc_recuperacao !== null) ultimo += `, recuperação de ${num(u.fc_recuperacao)} bpm no primeiro minuto`;
  out.push(ultimo + ".");
  const mais = linhas.reduce((a, l) => ((l.duracao_min || 0) > (a.duracao_min || 0) ? l : a), linhas[0]);
  out.push(`Treino mais longo: ${mais.tipo} em ${mais.dia}, ${dur(mais.duracao_min)}.`);
  const rec = linhas.filter((l) => l.fc_recuperacao !== null).map((l) => l.fc_recuperacao);
  if (rec.length >= 4) { const meio = Math.floor(rec.length / 2), a = mediaN(rec.slice(0, meio)), b = mediaN(rec.slice(meio)); out.push(`Recuperação da frequência cardíaca no primeiro minuto: média de ${num(a)} bpm na primeira metade do período e ${num(b)} bpm na segunda (${b > a + 1 ? "melhorou" : b < a - 1 ? "piorou" : "ficou estável"}; quanto maior a queda, melhor o condicionamento).`); }
  out.push(...(await carga(L)));
  return br(out.join("\n"));
}

function estadoDose(texto) {
  const t = (texto || "").trim().toLowerCase();
  if (t.includes("interagido") || t.includes("registrad")) return "sem registro";
  return t ? t.split(" ")[0] : "sem estado";
}

export async function relatorioEventos(L, dias = 30) {
  const ev = await L.ler("SELECT tipo, dia, titulo, valor, texto FROM saude_eventos WHERE pessoa = ? AND dia >= ? AND tipo != 'aviso_fc' ORDER BY inicio", L.atras(dias));
  if (!ev.length) return "";
  const out = [], sint = ev.filter((e) => e.tipo === "sintoma");
  if (sint.length) { const cont = new Map(); for (const e of sint) cont.set(e.titulo, (cont.get(e.titulo) || 0) + 1); out.push("Sintomas registrados: " + [...cont].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k, v]) => `${k} (${v}x)`).join("; ") + "."); }
  const hum = ev.filter((e) => e.tipo === "humor" && e.valor !== null).map((e) => e.valor);
  if (hum.length) out.push(`Humor registrado: ${hum.length} entrada(s), valor médio ${num(fmean(hum), 2)} (de menos 1, muito desagradável, a 1, muito agradável).`);
  const med = ev.filter((e) => e.tipo === "medicamento");
  if (med.length) { const cont = new Map(); for (const e of med) { const k = e.titulo + "\u0000" + estadoDose(e.texto); cont.set(k, (cont.get(k) || 0) + 1); } out.push("Medicamentos: " + [...cont].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k, v]) => { const [t, s] = k.split("\u0000"); return `${t} ${s} (${v}x)`; }).join("; ") + "."); }
  return br(out.join("\n"));
}

const WIDGET_NOITE = [["sono_total", "Sono", "", 0, false], ["sono_profundo", "Sono profundo", "", 0, false], ["sono_rem", "Sono REM", "", 0, false], ["fc_repouso", "Pulso em repouso", "bpm", 0, false],
  ["hrv", "Variabilidade (HRV)", "ms", 0, false], ["resp", "Respiração no sono", "rpm", 1, false], ["spo2", "Oxigênio no sangue", "%", 1, false]];
const WIDGET_DIA = [["passos", "Passos", "", 0, true], ["x:apple_exercise_time", "Exercício", "min", 0, true], ["energia", "Energia ativa", "kcal", 0, true]];
export async function resumoWidget(L) {
  const hoje = L.hoje, de = L.atras(31);
  const bloco = async (medidas) => {
    const saida = [];
    for (const [m, rotulo, un, casas, acumula] of medidas) {
      const serie = m !== "sono_profundo" && m !== "sono_rem" ? await L.serie(m, de) : await L.serieBruta(m, de);
      let diaUsado = hoje, v = serie.get(hoje);
      if (v === undefined || v === null) {
        const ant = [...serie].filter(([d, x]) => d < hoje && x !== null).map(([d]) => d).sort();
        if (ant.length) { diaUsado = ant[ant.length - 1]; v = serie.get(diaUsado); } else v = null;
      }
      const tipico = [...serie].filter(([d]) => d < diaUsado).map(([, x]) => x);
      const texto = (x) => (m.startsWith("sono") ? dur(x) : num(x, casas));
      const item = { chave: m, rotulo, unidade: un, valor: v === null ? null : texto(v), tipico: null, acumula };
      if (v !== null && diaUsado !== hoje) item.quando = diaUsado === somaDias(hoje, -1) ? "ontem" : br(diaUsado).slice(0, 5);
      if (v !== null && tipico.length >= 7) {
        const med = median(tipico), lim = Math.max(Math.abs(med) * 0.05, 1e-9);
        item.tipico = texto(med); item.situacao = v > med + lim ? "acima" : v < med - lim ? "abaixo" : "igual";
      }
      saida.push(item);
    }
    return saida;
  };
  return { dia: hoje, gerado: `${hoje}T${horaLocal(L.agora)}`, noite: await bloco(WIDGET_NOITE), dia_atual: await bloco(WIDGET_DIA) };
}

// Os relatórios do app (a mesma lista de studio_app_api._relatorios que depende só dos dados de saúde)
export const RELATORIOS = {
  hoje: ["Hoje", async (L) => ((await relatorioEstadoAtual(L)) + "\n\n" + (await relatorioHoje(L))).trim()],
  tendencias: ["Tendências", (L, d) => relatorioTendencias(L, d)],
  sono: ["Sono", (L, d) => relatorioSono(L, d)],
  atividade: ["Atividade", async (L, d) => ((await relatorioAtividade(L, d)) + "\n\n" + (await relatorioTreinos(L, d))).trim()],
  recuperacao: ["Recuperação", (L, d) => relatorioRecuperacao(L, Math.max(d, 30))],
  coracao: ["Coração", (L, d) => relatorioFc(L, d)],
  treinos: ["Treinos", (L, d) => relatorioTreinos(L, d)],
  oxigenio: ["Oxigênio", (L, d) => relatorioOxigenio(L, d)],
  registro: ["Registro diário", (L, d) => relatorioEventos(L, d)],
};
export async function relatorio(db, pessoa, chave, dias = 30, agora = new Date()) {
  const rel = RELATORIOS[chave];
  if (!rel) return null;
  dias = Math.max(1, Math.min(Math.trunc(dias), 365));
  let texto = "";
  try { texto = ((await rel[1](new Leitor(db, pessoa, agora), dias)) || "").trim(); } catch (e) { texto = ""; }
  return { chave, titulo: rel[0], texto: texto || "Ainda não há dados suficientes para este relatório.", gerado: `${diaLocal(agora)} ${new Date(agora.getTime() + FUSO_MIN * 60000).toISOString().slice(11, 19)} -0300` };
}

export const CHAVES_NUVEM = new Set([...Object.keys(RELATORIOS), "widget"]);
// Resposta de GET /api/app/v1/<chave> (mesmo formato do painel do Mac) ou null se a chave não é desta porta.
export async function responder(db, pessoa, chave, dias, agora = new Date()) {
  if (chave === "widget") return { ok: true, ...(await resumoWidget(new Leitor(db, pessoa, agora))) };
  const r = await relatorio(db, pessoa, chave, dias, agora);
  return r ? { ok: true, ...r } : null;
}

// Gerado por scripts/empacotar_saude_js.mjs: não edite. Mesmo código do Worker de continuidade.
"use strict";
const __mod = {};
const __B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
function __b64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i], b = bytes[i + 1], c = bytes[i + 2];
    s += __B64[a >> 2] + __B64[((a & 3) << 4) | ((b ?? 0) >> 4)] + (b === undefined ? "=" : __B64[((b & 15) << 2) | ((c ?? 0) >> 6)]) + (c === undefined ? "=" : __B64[c & 63]);
  }
  return s;
}
function __zlib(int16) {   // inteiros de 16 bits little-endian, comprimidos em zlib pelo aparelho
  const bytes = new Uint8Array(int16.length * 2);
  for (let i = 0; i < int16.length; i++) { bytes[2 * i] = int16[i] & 255; bytes[2 * i + 1] = (int16[i] >> 8) & 255; }
  return { b64: __nativo.zlib(__b64(bytes)) };
}
const __conv = (v) => (v instanceof Uint8Array ? { b64: __b64(v) } : v === undefined ? null : v);
const __db = {
  prepare(sql) {
    return {
      sql, params: [],
      bind(...p) { this.params = p.map(__conv); return this; },
      async all() { return { results: JSON.parse(__nativo.consultar(this.sql, JSON.stringify(this.params))) }; },
      async run() { __nativo.executar(this.sql, JSON.stringify(this.params)); return { success: true }; },
    };
  },
  async batch(cmds) { __nativo.lote(JSON.stringify(cmds.map((c) => [c.sql, c.params]))); return []; },
};
__mod.saude_diaria = (() => {
// Métricas diárias de saúde na nuvem: porta de studio_saude_diaria.py (mesmas regras, conferidas por teste contra o resultado do Python).
// A função `registros` é pura (recebe e atualiza a memória das horas); `ingerir` grava no D1 studio-saude.
const SOMA = /^(basal_energy_burned|flights_climbed|walking_running_distance|cycling_distance|swimming_distance|wheelchair_distance|push_count|swimming_stroke_count|apple_exercise_time|apple_move_time|apple_stand_time|apple_stand_hour|time_in_daylight|mindful_minutes|number_of_times_fallen|handwashing|toothbrushing|dietary_.*|carbohydrates|protein|total_fat|saturated_fat|caffeine|fiber|alcohol_consumption|inhaler_usage|insulin_delivery|uv_exposure)$/;
const SUBSTITUI = new Set(["x:basal_energy_burned"]);
const UNIDADE = { passos: "count", energia: "kcal", fc_repouso: "bpm", hrv: "ms", resp: "rpm", spo2: "%", spo2_min: "%", glicose: "mg/dL", glicose_min: "mg/dL",
  sono_total: "min", sono_profundo: "min", sono_rem: "min", sono_cama: "min", sono_acordado: "min", sono_despertares: "count", sono_inicio: "min",
  "x:pressao_sistolica": "mmHg", "x:pressao_diastolica": "mmHg" };
const DIA = /^\d{4}-\d{2}-\d{2}$/;
const KJ_POR_KCAL = 4.184, UNIDADES_KJ = ["kj", "kilojoule", "kilojoules"];

function num(v) {
  if (typeof v === "boolean") return null;
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "string" && v.trim()) { const n = Number(v.trim()); return Number.isFinite(n) ? n : null; }
  return null;
}
function val(p) { for (const k of ["qty", "Avg", "avg"]) { const v = num(p[k]); if (v !== null) return v; } return null; }
const horasMin = (v) => { const x = num(v); return x === null ? null : (x <= 24 ? x * 60 : x); };
// round() do Python: arredonda pelo valor exato do número e, no empate exato, vai para o par.
function arredondar(v, casas) {
  const exato = Math.abs(v).toFixed(Math.min(100, casas + 25));
  const [, frac = ""] = exato.split(".");
  const resto = frac.slice(casas);
  const empate = resto.length > 0 && /^50*$/.test(resto);
  let r = Number(Math.abs(v).toFixed(casas));
  if (empate) {
    const baixo = Number((Math.abs(v) - 0.5 / 10 ** casas).toFixed(casas));   // o vizinho de baixo
    r = Math.round(baixo * 10 ** casas) % 2 === 0 ? baixo : Number((baixo + 1 / 10 ** casas).toFixed(casas));
  }
  return v < 0 ? -r : r;
}
const hhmm = (s) => { const m = /^(\d\d):(\d\d)$/.exec(String(s || "").slice(11, 16)); return m ? [Number(m[1]), Number(m[2])] : null; };
const str = (v) => (v === undefined || v === null ? "" : String(v));

function acumular(payload) {
  const d = payload && typeof payload === "object" ? (payload.data !== undefined ? payload.data : payload) : {};
  const mets = d && typeof d === "object" ? d.metrics : null;
  const acc = new Map();
  const reg = (dia, k, v, modo, p, un = "") => {
    if (!dia || v === null || !DIA.test(dia)) return;
    const id = dia + "\u0000" + k;
    let c = acc.get(id);
    if (!c) { c = { dia, k, modo, soma: 0, n: 0, horas: {}, pts: 0, min: null, un: "" }; acc.set(id, c); }
    c.soma += v; c.n += 1; c.min = c.min === null ? v : Math.min(c.min, v); c.modo = modo;
    if (un) c.un = un;
    if (modo === "soma") {
      let hh = str((p || {}).date).slice(11, 13);
      if (!/^\d\d$/.test(hh)) hh = "00";
      c.horas[hh] = (c.horas[hh] || 0) + v; c.pts += 1;
    }
  };
  const poe = (dia, k, c) => { if (dia && DIA.test(dia)) acc.set(dia + "\u0000" + k, { dia, k, horas: {}, pts: 0, min: null, un: "", n: 1, ...c }); };
  const ultimo = (dia, k, v) => poe(dia, k, { modo: "ultimo", soma: v });
  for (const m of Array.isArray(mets) ? mets : []) {
    if (!m || typeof m !== "object" || Array.isArray(m)) continue;
    const nome = str(m.name), un = str(m.units);
    for (const p of Array.isArray(m.data) ? m.data : []) {
      if (!p || typeof p !== "object" || Array.isArray(p)) continue;
      const dia = str(p.date || p.sleepEnd || p.sleepStart).slice(0, 10);
      let v = val(p);
      if (nome === "step_count") reg(dia, "passos", v, "soma", p);
      else if (nome === "active_energy") reg(dia, "energia", v !== null && un.toLowerCase().includes("kj") ? v / 4.184 : v, "soma", p);
      else if (nome === "resting_heart_rate") reg(dia, "fc_repouso", v, "media");
      else if (nome === "heart_rate_variability") reg(dia, "hrv", v, "media");
      else if (nome === "respiratory_rate") reg(dia, "resp", v, "media");
      else if (nome === "blood_oxygen_saturation") {
        if (v !== null && v <= 1) v *= 100;
        reg(dia, "spo2", v, "media");
        let mn = num(p.Min !== undefined ? p.Min : p.min);
        mn = mn !== null && mn <= 1 ? mn * 100 : mn;
        const cand = mn !== null ? mn : v;
        if (cand !== null && DIA.test(dia)) {
          const ant = acc.get(dia + "\u0000spo2_min");
          poe(dia, "spo2_min", { modo: "minimo", soma: ant === undefined ? cand : Math.min(ant.soma, cand) });
          const hm = hhmm(p.date);
          if (hm && (ant === undefined || cand < ant.soma)) poe(dia, "spo2_min_hora", { modo: "ultimo", soma: hm[0] * 60 + hm[1] });
        }
      } else if (nome === "blood_glucose") reg(dia, "glicose", v !== null && un.toLowerCase().includes("mmol") ? v * 18.0182 : v, "media");
      else if (nome === "sleep_analysis") {
        const dd = str(p.sleepEnd || p.date).slice(0, 10);
        let tot = horasMin(p.totalSleep);
        if (tot === null) tot = horasMin(p.asleep);
        const [deep, rem, core, cama] = ["deep", "rem", "core", "inBed"].map((k) => horasMin(p[k]));
        if (tot === null && [deep, rem, core].some((x) => x !== null)) tot = (deep || 0) + (rem || 0) + (core || 0);
        if ((tot === null || tot <= 0) && cama && cama > 0) ultimo(dd, "sono_cama", cama);
        if (tot !== null && tot > 0) {
          ultimo(dd, "sono_total", tot);
          if (deep !== null) ultimo(dd, "sono_profundo", deep);
          if (rem !== null) ultimo(dd, "sono_rem", rem);
          const acordado = horasMin(p.awake);
          if (acordado !== null) {
            ultimo(dd, "sono_acordado", acordado);
            const nA = num(p.awakeCount);
            if (nA !== null) ultimo(dd, "sono_despertares", nA);
          }
          const hm = /^(\d\d):(\d\d)$/.exec(str(p.asleepStart).slice(11, 16));
          if (hm) ultimo(dd, "sono_inicio", (((Number(hm[1]) * 60 + Number(hm[2]) - 720) % 1440) + 1440) % 1440);
        }
      } else if (nome === "blood_pressure") {
        for (const [chave, k] of [["systolic", "x:pressao_sistolica"], ["diastolic", "x:pressao_diastolica"]]) reg(dia, k, num(p[chave]), "media");
      } else if (nome && nome !== "heart_rate") {
        if (v === null) continue;
        if (nome === "body_temperature" && un.toLowerCase().includes("f") && !un.toLowerCase().includes("c")) v = ((v - 32) * 5) / 9;
        reg(dia, "x:" + nome, v, SOMA.test(nome) ? "soma" : "media", p, nome === "body_temperature" ? "°C" : un);
        if (nome === "environmental_audio_exposure" && DIA.test(dia)) {
          const hm = hhmm(p.date), ant = acc.get(dia + "\u0000ruido_pico_hora");
          if (hm && str(p.date).slice(11, 16) !== "00:00" && (ant === undefined || v > ant.min)) poe(dia, "ruido_pico_hora", { modo: "ultimo", soma: hm[0] * 60 + hm[1], min: v });
        }
      }
    }
  }
  return acc;
}

// Registros prontos para saude_diaria. `mem` é a memória das horas ({"dia|metrica": {h:{hh:valor}, dia:total}}) e é atualizada aqui.
function registros(payload, mem = {}) {
  const acc = acumular(payload);
  const lista = [...acc.values()].sort((a, b) => (a.dia < b.dia ? -1 : a.dia > b.dia ? 1 : a.k < b.k ? -1 : a.k > b.k ? 1 : 0));
  const saida = [];
  for (const c of lista) {
    const { dia, k } = c;
    let valor;
    if (c.modo === "soma") {
      const id = `${dia}|${k}`;
      const m = mem[id] || (mem[id] = { h: {}, dia: 0 });
      if (c.pts === 1 && "00" in c.horas) m.dia = Math.max(m.dia, c.horas["00"]);
      else for (const [hh, v] of Object.entries(c.horas)) m.h[hh] = SUBSTITUI.has(k) ? v : Math.max(m.h[hh] || 0, v);
      const soma = Object.values(m.h).reduce((a, b) => a + b, 0);
      valor = SUBSTITUI.has(k) ? soma : Math.max(m.dia, soma);
    } else if (c.modo === "ultimo" || c.modo === "minimo") valor = c.soma;
    else valor = c.soma / c.n;
    saida.push({ dia, metrica: k, valor: arredondar(valor, k.startsWith("x:") ? 2 : 1), unidade: UNIDADE[k] || c.un || "" });
    if (k === "glicose" && c.min !== null) saida.push({ dia, metrica: "glicose_min", valor: arredondar(c.min, 0), unidade: "mg/dL" });
  }
  return saida;
}

// A gravação converte energia que chegou em kJ para kcal (como studio_banco.gravar).
function normalizar(r) {
  if (UNIDADES_KJ.includes(String(r.unidade || "").trim().toLowerCase())) return { ...r, valor: r.valor / KJ_POR_KCAL, unidade: "kcal" };
  return r;
}

// Grava no D1. Devolve quantos registros entraram. Cada pessoa só enxerga a própria chave.
async function ingerir(db, pessoa, payload, agora = new Date()) {
  const acc = acumular(payload);
  const chaves = [...acc.values()].filter((c) => c.modo === "soma").map((c) => `${c.dia}|${c.k}`);
  const mem = {};
  for (let i = 0; i < chaves.length; i += 40) {
    const parte = chaves.slice(i, i + 40);
    const { results } = await db.prepare(`SELECT chave, horas, dia_total FROM saude_horas WHERE pessoa = ? AND chave IN (${parte.map(() => "?").join(",")})`).bind(pessoa, ...parte).all();
    for (const r of results || []) { try { mem[r.chave] = { h: JSON.parse(r.horas || "{}"), dia: Number(r.dia_total) || 0 }; } catch (e) { mem[r.chave] = { h: {}, dia: Number(r.dia_total) || 0 }; } }
  }
  const regs = registros(payload, mem).map(normalizar).filter((r) => Number.isFinite(r.valor));
  const carimbo = agora.toISOString().replace("T", " ").slice(0, 19);
  const cmds = [];
  for (const r of regs) cmds.push(db.prepare("INSERT INTO saude_diaria (pessoa, dia, metrica, valor, unidade, atualizado) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (pessoa, dia, metrica) DO UPDATE SET valor = excluded.valor, unidade = excluded.unidade, atualizado = excluded.atualizado").bind(pessoa, r.dia, r.metrica, r.valor, r.unidade, carimbo));
  for (const id of chaves) { const m = mem[id]; if (m) cmds.push(db.prepare("INSERT INTO saude_horas (pessoa, chave, horas, dia_total) VALUES (?, ?, ?, ?) ON CONFLICT (pessoa, chave) DO UPDATE SET horas = excluded.horas, dia_total = excluded.dia_total").bind(pessoa, id, JSON.stringify(m.h), m.dia)); }
  for (let i = 0; i < cmds.length; i += 90) await db.batch(cmds.slice(i, i + 90));
  const ult = regs.reduce((a, r) => (r.dia > a ? r.dia : a), "");
  if (ult) {   // a memória das horas só interessa para os últimos dias (o Python guarda 75 dias)
    const corte = new Date(Date.parse(ult + "T00:00:00Z") - 75 * 86400000).toISOString().slice(0, 10);
    await db.prepare("DELETE FROM saude_horas WHERE pessoa = ? AND substr(chave, 1, 10) < ?").bind(pessoa, corte).run();
  }
  return regs.length;
}

// Migração do histórico do Mac: grava linhas de saude_diaria e a memória das horas de uma pessoa (até 3000 linhas por pedido).
async function migrar(db, pessoa, corpo, agora = new Date()) {
  const carimbo = agora.toISOString().replace("T", " ").slice(0, 19);
  const diaria = (Array.isArray(corpo.diaria) ? corpo.diaria : []).slice(0, 3000).filter((r) => r && DIA.test(String(r.dia)) && r.metrica && Number.isFinite(Number(r.valor)));
  const horas = Object.entries(corpo.horas && typeof corpo.horas === "object" ? corpo.horas : {}).slice(0, 3000);
  const cmds = [];
  for (const r of diaria) cmds.push(db.prepare("INSERT INTO saude_diaria (pessoa, dia, metrica, valor, unidade, atualizado) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (pessoa, dia, metrica) DO UPDATE SET valor = excluded.valor, unidade = excluded.unidade, atualizado = excluded.atualizado").bind(pessoa, String(r.dia), String(r.metrica).slice(0, 80), Number(r.valor), String(r.unidade || "").slice(0, 20), String(r.atualizado || carimbo)));
  for (const [id, m] of horas) if (m && typeof m === "object") cmds.push(db.prepare("INSERT INTO saude_horas (pessoa, chave, horas, dia_total) VALUES (?, ?, ?, ?) ON CONFLICT (pessoa, chave) DO UPDATE SET horas = excluded.horas, dia_total = excluded.dia_total").bind(pessoa, String(id).slice(0, 120), JSON.stringify(m.h || {}), Number(m.dia) || 0));
  for (let i = 0; i < cmds.length; i += 90) await db.batch(cmds.slice(i, i + 90));
  return { diaria: diaria.length, horas: horas.length };
}

return { arredondar, acumular, registros, ingerir, migrar };
})();

__mod.saude_relatorios = (() => {
// Relatórios de leitura da saúde na nuvem: porta de studio_saude.py (hoje, agora, tendências, sono, atividade, recuperação, coração, ECG, treinos, eventos e widget),
// lendo do D1 studio-saude. Mesmas regras e mesmos textos do Python, conferidos por teste contra o resultado dele.
const {arredondar} = __mod.saude_diaria;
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
function fmt(v, casas) {
  const r = arredondar(Math.abs(v), casas);
  return (v < 0 ? "-" : "") + r.toFixed(casas);
}
function num(v, casas = 0) {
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
function dur(min) {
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
const diaLocal = (agora = new Date()) => new Date(agora.getTime() + FUSO_MIN * 60000).toISOString().slice(0, 10);
const horaLocal = (agora = new Date()) => new Date(agora.getTime() + FUSO_MIN * 60000).toISOString().slice(11, 16);

// ------------------------------------------------------------------ acesso ao D1 (sempre filtrado pela pessoa)
class Leitor {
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
const fmtV = (m, v) => {
  if (v === null || v === undefined) return "sem dado";
  if (m.startsWith("sono")) return dur(v);
  const [, un, casas] = NOMES[m] || ["", "", 0];
  return num(v, casas) + (un ? ` ${un}` : "");
};

// ------------------------------------------------------------------ relatórios
async function relatorioHoje(L) {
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

async function relatorioEstadoAtual(L) {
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

async function relatorioTendencias(L, dias = 90) {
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

async function relatorioSono(L, dias = 90) {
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

async function relatorioAtividade(L, dias = 90) {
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

async function relatorioOxigenio(L, dias = 30) {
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

async function relatorioRecuperacao(L, dias = 180) {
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

async function relatorioFc(L, dias = 14) {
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

async function relatorioEcg(L, dias = 365) {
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
async function relatorioTreinos(L, dias = 30, tipo = "") {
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

async function relatorioEventos(L, dias = 30) {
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
async function resumoWidget(L) {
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
const RELATORIOS = {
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
async function relatorio(db, pessoa, chave, dias = 30, agora = new Date()) {
  const rel = RELATORIOS[chave];
  if (!rel) return null;
  dias = Math.max(1, Math.min(Math.trunc(dias), 365));
  let texto = "";
  try { texto = ((await rel[1](new Leitor(db, pessoa, agora), dias)) || "").trim(); } catch (e) { texto = ""; }
  return { chave, titulo: rel[0], texto: texto || "Ainda não há dados suficientes para este relatório.", gerado: `${diaLocal(agora)} ${new Date(agora.getTime() + FUSO_MIN * 60000).toISOString().slice(11, 19)} -0300` };
}

const CHAVES_NUVEM = new Set([...Object.keys(RELATORIOS), "widget"]);
// Resposta de GET /api/app/v1/<chave> (mesmo formato do painel do Mac) ou null se a chave não é desta porta.
async function responder(db, pessoa, chave, dias, agora = new Date()) {
  if (chave === "widget") return { ok: true, ...(await resumoWidget(new Leitor(db, pessoa, agora))) };
  const r = await relatorio(db, pessoa, chave, dias, agora);
  return r ? { ok: true, ...r } : null;
}

return { fmt, num, dur, diaLocal, Leitor, fmtV, relatorioHoje, relatorioEstadoAtual, relatorioTendencias, relatorioSono, relatorioAtividade, relatorioOxigenio, relatorioRecuperacao, relatorioFc, relatorioEcg, relatorioTreinos, relatorioEventos, resumoWidget, RELATORIOS, relatorio, CHAVES_NUVEM, responder };
})();

__mod.saude_hae = (() => {
// Treinos, ECG, avisos do relógio, eventos e frequência cardíaca por hora na nuvem: porta de studio_saude.processar_hae
// (mesmas regras, conferidas por teste contra o resultado do Python). Funções puras devolvem linhas; `ingerir` grava no D1.
const {arredondar} = __mod.saude_diaria;
const FUSO_MIN = -180;   // horário de parede do local (Brasil, sem horário de verão)
const MAX_SERIE_FC = 600, MAX_ROTA = 400;
const p2 = (n) => String(n).padStart(2, "0");

function num(v) {
  if (typeof v === "boolean" || v === null || v === undefined) return null;
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  const n = Number(String(v).trim().replace(",", "."));
  return String(v).trim() !== "" && Number.isFinite(n) ? n : null;
}
const R = (v, casas = 1) => (v === null || v === undefined ? null : arredondar(v, casas));
const semAcento = (t) => String(t === undefined || t === null ? "" : t).normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
const txt = (v) => (v === undefined || v === null ? "" : String(v));

function fmtOffset(min) { const s = min < 0 ? "-" : "+"; const a = Math.abs(min); return `${s}${p2(Math.floor(a / 60))}:${p2(a % 60)}`; }
function partes(ms, off) {   // horário de parede de um instante em um deslocamento (minutos)
  const d = new Date(ms + off * 60000);
  return { dia: `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}`, hora: d.getUTCHours(), hms: `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}:${p2(d.getUTCSeconds())}` };
}
// Data e hora: 'AAAA-MM-DD HH:MM:SS -0300', ISO com Z ou deslocamento, sem fuso (vale o local) ou segundos desde 1970.
function dt(s) {
  if (s === undefined || s === null || s === "") return null;
  let ms, off;
  if (typeof s === "number") { if (!Number.isFinite(s)) return null; ms = s * 1000; off = FUSO_MIN; }
  else {
    const t = String(s).trim();
    const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?$/.exec(t);
    if (!m) return null;
    const base = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]) + (m[7] ? Math.round(Number("0" + m[7]) * 1000) : 0);
    const z = m[8];
    if (z === undefined) { off = FUSO_MIN; ms = base - off * 60000; }
    else if (z === "Z") { off = 0; ms = base; }
    else { const sg = z[0] === "-" ? -1 : 1, d = z.replace(":", ""); off = sg * (Number(d.slice(1, 3)) * 60 + Number(d.slice(3, 5))); ms = base - off * 60000; }
  }
  const sem = off === 0;   // UTC ('Z') vira o fuso do local; o resto vale como está escrito
  const wall = partes(ms, sem ? FUSO_MIN : off);
  const loc = partes(ms, off);
  return { ms, epoch: ms / 1000, dia: wall.dia, hora: wall.hora, hms: wall.hms, iso: `${loc.dia}T${loc.hms}${fmtOffset(off)}` };
}

function qty(o) {
  if (o && typeof o === "object" && !Array.isArray(o)) return [num(o.qty !== undefined ? o.qty : o.value), txt(o.units || o.unit)];
  return [num(o), ""];
}
const km = (q, u) => (q === null ? null : ({ mi: 1.609344, mile: 1.609344, miles: 1.609344, m: 0.001, meter: 0.001, meters: 0.001 }[(u || "km").toLowerCase()] || 1) * q);
const metros = (q, u) => (q === null ? null : ({ ft: 0.3048, foot: 0.3048, feet: 0.3048, cm: 0.01 }[(u || "m").toLowerCase()] || 1) * q);
const kcal = (q, u) => (q === null ? null : ["kj", "kilojoule", "kilojoules"].includes((u || "").toLowerCase()) ? q / 4.184 : q);
const kmh = (q, u) => { if (q === null) return null; const x = (u || "").toLowerCase().replace(/ /g, ""); return ["mi/hr", "mi/h", "mph"].includes(x) ? q * 1.609344 : ["m/s", "m/sec"].includes(x) ? q * 3.6 : q; };
const celsius = (q, u) => (q === null ? null : (u || "").toLowerCase().includes("f") ? ((q - 32) * 5) / 9 : q);
function reduz(l, max) { if (l.length <= max) return l; const passo = l.length / max; return Array.from({ length: max }, (_, i) => l[Math.floor(i * passo)]); }

const TIPOS = {
  running: "Corrida", outdoorrun: "Corrida ao ar livre", indoorrun: "Corrida na esteira", treadmillrunning: "Corrida na esteira",
  walking: "Caminhada", outdoorwalk: "Caminhada ao ar livre", indoorwalk: "Caminhada em local fechado", treadmillwalking: "Caminhada na esteira",
  hiking: "Trilha", cycling: "Ciclismo", outdoorcycling: "Ciclismo ao ar livre", indoorcycling: "Ciclismo em local fechado",
  swimming: "Natação", poolswim: "Natação na piscina", openwaterswim: "Natação em águas abertas",
  traditionalstrengthtraining: "Musculação", strengthtraining: "Musculação", functionalstrengthtraining: "Treino funcional de força",
  highintensityintervaltraining: "Treino intervalado de alta intensidade", hiit: "Treino intervalado de alta intensidade",
  coretraining: "Treino de core", yoga: "Ioga", pilates: "Pilates", elliptical: "Elíptico", rowing: "Remo", stairclimbing: "Escada",
  stairs: "Escada", mixedcardio: "Cardio misto", cardiodance: "Dança", socialdance: "Dança", dance: "Dança", cooldown: "Volta à calma",
  flexibility: "Alongamento", mindandbody: "Mente e corpo", kickboxing: "Kickboxing", boxing: "Boxe", martialarts: "Artes marciais",
  soccer: "Futebol", basketball: "Basquete", tennis: "Tênis", volleyball: "Vôlei", golf: "Golfe", jumprope: "Pular corda",
  wheelchairwalkpace: "Cadeira de rodas (caminhada)", wheelchairrunpace: "Cadeira de rodas (corrida)", other: "Outro", preparationandrecovery: "Preparação e recuperação",
  trainingwithweights: "Musculação", skatingsports: "Patinação", surfingsports: "Surfe", paddlesports: "Remo e canoa", play: "Brincadeira ativa",
};
function tipoPt(nome) {
  const base = txt(nome).trim().replace(/^HKWorkoutActivityType/, "");
  const chave = base.toLowerCase().replace(/[^a-z]/g, "");
  if (chave in TIPOS) return TIPOS[chave];
  return base.replace(/(?<=[a-z])(?=[A-Z])/g, " ").trim() || "Treino";
}
function classificacaoPt(s) {
  const t = semAcento(s);
  if (!t || t.includes("not set") || t.includes("nao defin")) return "Sem classificação";
  if (t.includes("fibril") || t.includes("atrial fib")) return "Fibrilação atrial";
  if (t.includes("inconclu")) {
    if (t.includes("low") || t.includes("baix")) return "Inconclusivo (frequência cardíaca baixa)";
    if (t.includes("high") || t.includes("alta") || t.includes("elevad")) return "Inconclusivo (frequência cardíaca alta)";
    if (t.includes("poor") || t.includes("ruim") || t.includes("qualidade")) return "Inconclusivo (gravação ruim)";
    return "Inconclusivo";
  }
  if (t.includes("sinus")) return "Ritmo sinusal";
  if (t.includes("gravacao ruim") || t.includes("gravacao de baixa") || t.includes("baixa qualidade")) return "Inconclusivo (gravação ruim)";
  if (t.includes("frequencia cardiaca") && (t.includes("baixa") || t.includes("alta"))) return t.includes("baixa") ? "Inconclusivo (frequência cardíaca baixa)" : "Inconclusivo (frequência cardíaca alta)";
  if (t.includes("unrecogn") || t.includes("nao reconhec")) return "Não reconhecida";
  return txt(s).trim().slice(0, 80);
}

// ---------------------------------------------------------------- Treinos
const media = (v) => v.reduce((a, b) => a + b, 0) / v.length;
function treinoDeHae(w, rota = true) {
  const ini = dt(w.start), fim = dt(w.end);
  if (!ini) return null;
  const nome = txt(w.name);
  let segTotal = num(w.duration);
  if (segTotal === null && fim) segTotal = fim.epoch - ini.epoch;   // o Python usa o horário de parede; no mesmo fuso dá o mesmo valor
  const dist = qty(w.distance);
  let eneObj = w.activeEnergyBurned;
  if (!eneObj || typeof eneObj !== "object" || Array.isArray(eneObj)) eneObj = w.activeEnergy && typeof w.activeEnergy === "object" && !Array.isArray(w.activeEnergy) ? w.activeEnergy : null;
  const ene = qty(eneObj), tot = qty(w.totalEnergy), subida = qty(w.elevationUp), vel = qty(w.avgSpeed || w.speed), temp = qty(w.temperature);
  const met = qty(w.intensity)[0], esforco = qty(w.effortScore || w.estimatedEffortScore)[0];
  const fc = w.heartRate && typeof w.heartRate === "object" && !Array.isArray(w.heartRate) ? w.heartRate : {};
  let fmin = qty(fc.min)[0], fmed = qty(fc.avg)[0], fmax = qty(fc.max)[0];
  if (fmed === null) fmed = qty(w.avgHeartRate)[0];
  if (fmax === null) fmax = qty(w.maxHeartRate)[0];
  const pontos = [];
  for (const p of Array.isArray(w.heartRateData) ? w.heartRateData : []) {
    if (!p || typeof p !== "object") continue;
    const d = dt(p.date || p.start);
    const avg = num(p.Avg !== undefined ? p.Avg : p.avg !== undefined ? p.avg : p.qty);
    if (!d || avg === null) continue;
    pontos.push([d.epoch, avg, num(p.Min !== undefined ? p.Min : p.min), num(p.Max !== undefined ? p.Max : p.max)]);
  }
  const t0 = ini.epoch;
  let serie = [];
  if (pontos.length) {
    serie = pontos.map(([e, a]) => [Math.round(e - t0), arredondar(a, 1)]);
    if (fmed === null) fmed = media(pontos.map((p) => p[1]));
    const mins = pontos.map(([, a, m]) => (m !== null ? m : a)), maxs = pontos.map(([, a, , m]) => (m !== null ? m : a));
    if (fmin === null) fmin = Math.min(...mins);
    if (fmax === null) fmax = Math.max(...maxs);
  }
  let recup = null;
  const rec = (Array.isArray(w.heartRateRecovery) ? w.heartRateRecovery : []).filter((p) => p && typeof p === "object");
  if (rec.length && pontos.length && fim) {
    const fimE = fim.epoch;
    let final = pontos.filter(([e]) => e >= fimE - 20).map((p) => p[1]);
    if (!final.length) final = [pontos[pontos.length - 1][1]];
    const base = media(final);
    let alvo = null;
    for (const p of rec) {
      const d = dt(p.date || p.start), a = num(p.Avg !== undefined ? p.Avg : p.qty);
      if (!d || a === null) continue;
      const dif = Math.abs(d.epoch - (fimE + 60));
      if (alvo === null || dif < alvo[0]) alvo = [dif, a];
    }
    if (alvo && alvo[0] <= 45) recup = base - alvo[1];
  }
  const passos = Array.isArray(w.stepCount) ? w.stepCount.filter((p) => p && typeof p === "object").reduce((a, p) => a + (num(p.qty) || 0), 0) : qty(w.stepCount)[0];
  const rt = [];
  for (const p of Array.isArray(w.route) ? w.route : []) {
    if (!p || typeof p !== "object") continue;
    const la = num(p.latitude !== undefined ? p.latitude : p.lat), lo = num(p.longitude !== undefined ? p.longitude : p.lon);
    if (la !== null && lo !== null) rt.push([R(la, 5), R(lo, 5), R(num(p.altitude !== undefined ? p.altitude : p.alt), 0)]);
  }
  const loc = txt(w.location);
  const local = { indoor: "interno", outdoor: "externo", pool: "piscina", "open water": "águas abertas" }[loc.toLowerCase()] || (w.isIndoor === true ? "interno" : "");
  const fonte = w.source && typeof w.source === "object" ? w.source.name : w.source;
  const chave = txt(w.id || sha1curto(nome + txt(w.start)));
  return {
    id: chave, dia: ini.dia, inicio: ini.iso, fim: fim ? fim.iso : "", tipo: tipoPt(nome), tipo_original: nome.slice(0, 80),
    duracao_min: R(segTotal !== null ? segTotal / 60 : null, 1), local, distancia_km: R(km(dist[0], dist[1]), 3), energia_kcal: R(kcal(ene[0], ene[1]), 1),
    energia_total_kcal: R(kcal(tot[0], tot[1]), 1), met: R(met, 2), fc_min: R(fmin), fc_media: R(fmed), fc_max: R(fmax), fc_recuperacao: R(recup),
    subida_m: R(metros(subida[0], subida[1]), 1), passos: R(passos, 0), velocidade_kmh: R(kmh(vel[0], vel[1]), 2), esforco: R(esforco, 1),
    temperatura_c: R(celsius(temp[0], temp[1]), 1), fc_serie: JSON.stringify(reduz(serie, MAX_SERIE_FC)), rota: rota ? JSON.stringify(reduz(rt, MAX_ROTA)) : "[]",
    fonte: txt(fonte).slice(0, 80), extra: JSON.stringify(w.metadata && typeof w.metadata === "object" && !Array.isArray(w.metadata) ? w.metadata : {}).slice(0, 4000),
  };
}
function sha1curto(s) {   // identificador estável quando o treino não traz id (não precisa ser igual ao do Python: o id só vale na nuvem)
  let h = 5381; for (const c of s) h = ((h << 5) + h + c.codePointAt(0)) >>> 0;
  return "w" + h.toString(16).padStart(8, "0");
}

// ---------------------------------------------------------------- ECG
function mediaMovel(x, janela) {
  const n = x.length, cs = [0];
  for (const v of x) cs.push(cs[cs.length - 1] + v);
  const meio = Math.floor(janela / 2), s = new Array(n);
  for (let i = 0; i < n; i++) { const a = Math.max(0, i - meio), b = Math.min(n, i + meio + 1); s[i] = (cs[b] - cs[a]) / (b - a); }
  return s;
}
function picosR(x, fs) {
  const n = x.length;
  if (fs <= 0 || n < fs * 5) return [];
  const base = mediaMovel(x, Math.max(3, Math.trunc(fs * 0.6)) | 1);
  const y = x.map((v, i) => v - base[i]);
  const d = new Array(n).fill(0);
  for (let i = 1; i < n - 1; i++) d[i] = (y[i + 1] - y[i - 1]) ** 2;
  const sm = mediaMovel(d, Math.max(3, Math.trunc(fs * 0.08)) | 1);
  const ord = Float64Array.from(sm).sort();
  const p99 = ord[Math.trunc(0.995 * (n - 1))];
  if (p99 <= 0) return [];
  const limiar = 0.22 * p99, refrat = Math.trunc(fs * 0.25), folga = Math.trunc(fs * 0.06);
  const picos = [];
  let i = 0;
  while (i < n) {
    if (sm[i] > limiar) {
      let j = i;
      while (j < n && sm[j] > limiar) j++;
      const a = Math.max(0, i - folga), b = Math.min(n, j + folga);
      let k = a;
      for (let q = a; q < b; q++) if (Math.abs(y[q]) > Math.abs(y[k])) k = q;
      if (!picos.length || k - picos[picos.length - 1] >= refrat) picos.push(k);
      else if (Math.abs(y[k]) > Math.abs(y[picos[picos.length - 1]])) picos[picos.length - 1] = k;
      i = j;
    } else i++;
  }
  return picos;
}
function analisarOnda(x, fs, fcRelogio = null) {
  const vazio = { picos: 0, fc_forma_onda: null, rr_medio_ms: null, sdnn_ms: null, rmssd_ms: null, pnn50: null, cv_rr: null, qualidade: "ruim" };
  const p = picosR(x, fs);
  if (p.length < 5) return { ...vazio, picos: p.length };
  const rrBruto = []; for (let i = 0; i < p.length - 1; i++) rrBruto.push(((p[i + 1] - p[i]) * 1000) / fs);
  const rr = rrBruto.filter((v) => v >= 300 && v <= 2000);
  if (rr.length < 4) return { ...vazio, picos: p.length };
  const med = media(rr), sdnn = Math.sqrt(media(rr.map((v) => (v - med) ** 2)));
  const difs = []; for (let i = 0; i < rr.length - 1; i++) difs.push(rr[i + 1] - rr[i]);
  const rmssd = difs.length ? Math.sqrt(media(difs.map((v) => v * v))) : null;
  const pnn50 = difs.length ? (100 * difs.filter((v) => Math.abs(v) > 50).length) / difs.length : null;
  const fc = 60000 / med, okRr = rr.length / rrBruto.length, okFc = fcRelogio === null || Math.abs(fc - fcRelogio) <= 10;
  const qual = okRr >= 0.95 && okFc ? "boa" : okRr >= 0.8 || okFc ? "regular" : "ruim";
  return { picos: p.length, fc_forma_onda: arredondar(fc, 1), rr_medio_ms: arredondar(med, 1), sdnn_ms: arredondar(sdnn, 1), rmssd_ms: R(rmssd), pnn50: R(pnn50), cv_rr: arredondar((100 * sdnn) / med, 1), qualidade: qual };
}
// microvolts em inteiros de 16 bits (little-endian), comprimidos com zlib (o formato do Mac)
async function empacotarOnda(x) {
  const buf = new Int16Array(x.length);
  x.forEach((v, i) => { buf[i] = Math.max(-32768, Math.min(32767, Math.round(v))); });
  return __zlib(buf);
}
function ecgDeHae(e) {
  const ini = dt(e.start);
  if (!ini) return null;
  const volts = [];
  for (const p of Array.isArray(e.voltageMeasurements) ? e.voltageMeasurements : []) { const v = num(p && typeof p === "object" ? p.voltage : p); if (v !== null) volts.push(v); }
  const fs = num(e.samplingFrequency) || 512, fcMedia = num(e.averageHeartRate), total = Math.trunc(num(e.numberOfVoltageMeasurements) || 0) || null;
  const an = analisarOnda(volts, fs, fcMedia);
  const orig = txt(e.classification), n = volts.length;
  const fonte = e.source && typeof e.source === "object" ? txt(e.source.name) : txt(e.source);
  const linha = {
    id: "ecg|" + Math.trunc(ini.epoch), dia: ini.dia, inicio: ini.iso, classificacao: classificacaoPt(orig), classificacao_original: orig.slice(0, 80),
    fc_media: R(fcMedia), freq_hz: fs, amostras: total || n, duracao_s: arredondar(n / fs, 1), completo: total && n < 0.98 * total ? 0 : 1,
    sintomas: "", fonte: fonte.slice(0, 80), ...an,
  };
  return { linha, volts, fs };
}

// ---------------------------------------------------------------- Eventos
const AVISOS_FC = { high_heart_rate_notification: "Aviso de frequência cardíaca alta", low_heart_rate_notification: "Aviso de frequência cardíaca baixa",
  irregular_rhythm_notification: "Aviso de ritmo irregular", irregular_heart_rhythm_notification: "Aviso de ritmo irregular" };
function evento(tipo, inicio, titulo, valor = null, texto = "", extra = {}) {
  const d = dt(inicio);
  if (!d) return null;
  return { id: `${tipo}|${Math.trunc(d.epoch)}|${semAcento(titulo).slice(0, 40)}`, tipo, dia: d.dia, inicio: d.iso, titulo: txt(titulo).slice(0, 120), valor, texto: txt(texto).slice(0, 400), extra: JSON.stringify(extra).slice(0, 2000) };
}
const lista = (v) => (Array.isArray(v) ? v : []);
const objs = (v) => lista(v).filter((x) => x && typeof x === "object" && !Array.isArray(x));
function eventosDeHae(d) {
  const ev = [];
  for (const s of objs(d.symptoms)) if (s.name) ev.push(evento("sintoma", s.start, s.name, null, txt(s.severity), { inicio_ciclo: !!s.cycleStart }));
  for (const m of objs(d.stateOfMind)) {
    const rotulos = lista(m.labels).map(txt).join(", ") || txt(m.kind || "humor");
    const partesT = [txt(m.kind), lista(m.associations).length ? "contextos: " + lista(m.associations).map(txt).join(", ") : "", txt(m.valenceClassification)].filter(Boolean);
    ev.push(evento("humor", m.start, rotulos, num(m.valence), partesT.join(" | ")));
  }
  for (const m of objs(d.medications)) if (m.displayText || m.nickname) ev.push(evento("medicamento", m.start || m.scheduledDate, m.nickname || m.displayText, num(m.dosage), `${txt(m.status)} ${txt(m.units)}`.trim()));
  for (const a of objs(d.heartRateNotifications)) {
    const tipo = txt(a.heartNotification);
    const lei = objs(a.heartRateData).map((p) => num(p.qty)).filter((x) => x !== null);
    const lim = num(a.threshold);
    const texto = (lei.length ? `${lei.length} leituras, de ${Math.min(...lei).toFixed(0)} a ${Math.max(...lei).toFixed(0)} bpm` : "sem leituras") + (lim ? `; limite ${lim.toFixed(0)} bpm` : "");
    ev.push(evento("aviso_fc", a.start, AVISOS_FC[tipo] || tipo.replace(/_/g, " ") || "Aviso do relógio", lim, texto));
  }
  for (const c of objs(d.cycleTracking)) ev.push(evento("ciclo", c.start || c.date, txt(c.name || c.type || c.category || "ciclo"), null, txt(c.value || c.severity || c.flow)));
  return ev.filter(Boolean);
}

// ---------------------------------------------------------------- Frequência por hora
function fcPorHora(d) {
  const h = new Map(), diarias = [];
  for (const m of objs(d.metrics)) {
    if (m.name !== "heart_rate") continue;
    const pts = objs(m.data);
    const horario = pts.some((p) => !["", "00:00:00"].includes(txt(p.date).slice(11, 19)));
    for (const p of pts) {
      const dh = dt(p.date), mediaFc = num(p.Avg !== undefined ? p.Avg : p.avg !== undefined ? p.avg : p.qty);
      if (!dh || mediaFc === null) continue;
      if (horario) {
        const mn = num(p.Min !== undefined ? p.Min : p.min), mx = num(p.Max !== undefined ? p.Max : p.max);
        const chave = dh.dia + "|" + dh.hora, c = h.get(chave), lo = mn === null ? mediaFc : mn, hi = mx === null ? mediaFc : mx;
        if (!c) h.set(chave, { dia: dh.dia, hora: dh.hora, mn: lo, mx: hi, soma: mediaFc, n: 1 });
        else { c.mn = Math.min(c.mn, lo); c.mx = Math.max(c.mx, hi); c.soma += mediaFc; c.n += 1; }
      } else for (const [k, v] of [["fc_media", mediaFc], ["fc_min", num(p.Min)], ["fc_max", num(p.Max)]]) if (v !== null) diarias.push({ dia: dh.dia, metrica: k, valor: v, unidade: "bpm" });
    }
  }
  const linhas = [...h.values()].filter((c) => c.hora >= 0 && c.hora <= 23).map((c) => ({ dia: c.dia, hora: c.hora, fc_min: arredondar(c.mn, 1), fc_media: arredondar(c.soma / c.n, 1), fc_max: arredondar(c.mx, 1), leituras: c.n }));
  return { linhas, diarias };
}

// ---------------------------------------------------------------- Gravação no D1
const COL = {
  treinos: ["id", "dia", "inicio", "fim", "tipo", "tipo_original", "duracao_min", "local", "distancia_km", "energia_kcal", "energia_total_kcal", "met", "fc_min", "fc_media", "fc_max", "fc_recuperacao", "subida_m", "passos", "velocidade_kmh", "esforco", "temperatura_c", "fc_serie", "rota", "fonte", "extra"],
  ecg: ["id", "dia", "inicio", "classificacao", "classificacao_original", "fc_media", "freq_hz", "amostras", "duracao_s", "completo", "sintomas", "picos", "fc_forma_onda", "rr_medio_ms", "sdnn_ms", "rmssd_ms", "pnn50", "cv_rr", "qualidade", "fonte"],
  saude_eventos: ["id", "tipo", "dia", "inicio", "titulo", "valor", "texto", "extra"],
  fc_hora: ["dia", "hora", "fc_min", "fc_media", "fc_max", "leituras"],
};
const CHAVE = { treinos: ["id"], ecg: ["id"], saude_eventos: ["id"], fc_hora: ["dia", "hora"] };
function upsert(db, tabela, pessoa, l, carimbo) {
  const cols = ["pessoa", ...COL[tabela], "atualizado"], chave = ["pessoa", ...CHAVE[tabela]];
  const sql = `INSERT INTO ${tabela} (${cols.join(", ")}) VALUES (${cols.map(() => "?").join(", ")}) ON CONFLICT (${chave.join(", ")}) DO UPDATE SET ${cols.filter((c) => !chave.includes(c)).map((c) => `${c} = excluded.${c}`).join(", ")}`;
  return db.prepare(sql).bind(pessoa, ...COL[tabela].map((c) => (l[c] === undefined ? null : l[c])), carimbo);
}

// Processa o corpo do app (formato do Health Auto Export). Devolve o resumo, como processar_hae.
async function ingerir(db, pessoa, payload, agora = new Date(), opcoes = {}) {
  const d = payload && typeof payload === "object" && !Array.isArray(payload) ? (payload.data !== undefined && payload.data && typeof payload.data === "object" ? payload.data : payload) : {};
  const carimbo = agora.toISOString().replace("T", " ").slice(0, 19);
  const res = { treinos: 0, ecg: 0, ecg_fibrilacao: [], eventos: 0, fc_horas: 0, recusados: 0 };
  const cmds = [];
  for (const w of lista(d.workouts)) {
    try { const t = w && typeof w === "object" ? treinoDeHae(w, opcoes.rota !== false) : null; if (t) { cmds.push(upsert(db, "treinos", pessoa, t, carimbo)); res.treinos++; } else res.recusados++; } catch (e) { res.recusados++; }
  }
  const ondas = [];
  for (const e of lista(d.ecg)) {
    try {
      const r = e && typeof e === "object" ? ecgDeHae(e) : null;
      if (!r) { res.recusados++; continue; }
      cmds.push(upsert(db, "ecg", pessoa, r.linha, carimbo)); res.ecg++;
      if (r.volts.length) ondas.push({ id: r.linha.id, fs: r.fs, volts: r.volts });
      if (r.linha.classificacao === "Fibrilação atrial") res.ecg_fibrilacao.push({ id: r.linha.id, inicio: txt(e.start) });
    } catch (e2) { res.recusados++; }
  }
  for (const o of ondas) cmds.push(db.prepare("INSERT INTO ecg_ondas (pessoa, ecg_id, freq_hz, amostras, atualizado) VALUES (?, ?, ?, ?, ?) ON CONFLICT (pessoa, ecg_id) DO UPDATE SET freq_hz = excluded.freq_hz, amostras = excluded.amostras, atualizado = excluded.atualizado").bind(pessoa, o.id, o.fs, await empacotarOnda(o.volts), carimbo));
  const ev = eventosDeHae(d);
  for (const e of ev) cmds.push(upsert(db, "saude_eventos", pessoa, e, carimbo));
  res.eventos = ev.length;
  const fc = fcPorHora(d);
  for (const l of fc.linhas) cmds.push(upsert(db, "fc_hora", pessoa, l, carimbo));
  res.fc_horas = fc.linhas.length;
  for (const r of fc.diarias) cmds.push(db.prepare("INSERT INTO saude_diaria (pessoa, dia, metrica, valor, unidade, atualizado) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (pessoa, dia, metrica) DO UPDATE SET valor = excluded.valor, unidade = excluded.unidade, atualizado = excluded.atualizado").bind(pessoa, r.dia, r.metrica, r.valor, r.unidade, carimbo));
  for (let i = 0; i < cmds.length; i += 40) await db.batch(cmds.slice(i, i + 40));
  const dias = [...new Set(fc.linhas.map((l) => l.dia))];   // fc_min, fc_media e fc_max do dia, a partir de fc_hora (como _fc_diaria)
  for (let i = 0; i < dias.length; i += 40) {
    const parte = dias.slice(i, i + 40);
    const { results } = await db.prepare(`SELECT dia, MIN(fc_min) AS mn, MAX(fc_max) AS mx, SUM(fc_media * leituras) AS soma, SUM(leituras) AS n FROM fc_hora WHERE pessoa = ? AND dia IN (${parte.map(() => "?").join(",")}) GROUP BY dia`).bind(pessoa, ...parte).all();
    const lote = [];
    for (const r of results || []) if (r.n) for (const [k, v] of [["fc_min", r.mn], ["fc_max", r.mx], ["fc_media", r.soma / r.n]]) lote.push(db.prepare("INSERT INTO saude_diaria (pessoa, dia, metrica, valor, unidade, atualizado) VALUES (?, ?, ?, ?, 'bpm', ?) ON CONFLICT (pessoa, dia, metrica) DO UPDATE SET valor = excluded.valor, unidade = excluded.unidade, atualizado = excluded.atualizado").bind(pessoa, r.dia, k, v, carimbo));
    for (let j = 0; j < lote.length; j += 40) await db.batch(lote.slice(j, j + 40));
  }
  return res;
}

// Migração do histórico do Mac: linhas prontas das tabelas (até 400 linhas por tabela e pedido; as ondas do ECG vêm em base64).
const b64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
async function migrar(db, pessoa, corpo, agora = new Date()) {
  const carimbo = agora.toISOString().replace("T", " ").slice(0, 19), h = corpo && corpo.hae && typeof corpo.hae === "object" ? corpo.hae : {};
  const cmds = [], cont = {};
  for (const t of Object.keys(COL)) {
    const linhas = (Array.isArray(h[t]) ? h[t] : []).slice(0, 400).filter((l) => l && typeof l === "object" && CHAVE[t].every((k) => l[k] !== undefined && l[k] !== null && l[k] !== ""));
    cont[t] = linhas.length;
    for (const l of linhas) cmds.push(upsert(db, t, pessoa, l, String(l.atualizado || carimbo)));
  }
  const ondas = (Array.isArray(h.ecg_ondas) ? h.ecg_ondas : []).slice(0, 40).filter((o) => o && o.ecg_id && typeof o.amostras === "string");
  cont.ecg_ondas = ondas.length;
  for (const o of ondas) cmds.push(db.prepare("INSERT INTO ecg_ondas (pessoa, ecg_id, freq_hz, amostras, atualizado) VALUES (?, ?, ?, ?, ?) ON CONFLICT (pessoa, ecg_id) DO UPDATE SET freq_hz = excluded.freq_hz, amostras = excluded.amostras, atualizado = excluded.atualizado").bind(pessoa, String(o.ecg_id), Number(o.freq_hz) || 512, b64(o.amostras), carimbo));
  for (let i = 0; i < cmds.length; i += 40) await db.batch(cmds.slice(i, i + 40));
  return { hae: cont };
}

return { num, dt, tipoPt, classificacaoPt, treinoDeHae, picosR, analisarOnda, empacotarOnda, ecgDeHae, eventosDeHae, fcPorHora, upsert, ingerir, migrar };
})();

__mod.saude_anomalias = (() => {
// Anomalias da saúde: porta de studio_anomalias.py (compara cada medida com o normal da pessoa, junta sinais, resumo do dia), lendo do D1.
// Mesmas regras e mesmos textos do Python, conferidos por teste (cloudflare/teste_saude_anomalias.mjs). Não é diagnóstico.
// O módulo não usa nada do Worker: roda igual no aparelho (JavaScriptCore) quando o app calcular localmente.
const {arredondar} = __mod.saude_diaria;
const {num, dur} = __mod.saude_relatorios;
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

async function esforcoRecente(L, dia) {
  const ontem = somaDias(dia, -1);
  let linhas = [];
  try { linhas = await L.ler("SELECT dia, tipo, duracao_min, energia_kcal FROM treinos WHERE pessoa = ? AND dia IN (?, ?)", ontem, dia); } catch (e) { linhas = []; }
  const fortes = linhas.filter((r) => (r.duracao_min || 0) >= 40 || (r.energia_kcal || 0) >= 300);
  const hoje = fortes.filter((r) => r.dia === dia);
  const partes = fortes.filter((r) => r.duracao_min).map((r) => `${r.tipo} de ${dur(r.duracao_min)} ${r.dia === dia ? "hoje" : "ontem"}`);
  return { hoje: hoje.length > 0, recente: fortes.length > 0, texto: partes.length ? "treino forte recente (" + partes.join("; ") + ")" : (fortes.length ? "treino forte recente" : "") };
}

// Pulso da madrugada bem acima do normal (pelo menos 10 bpm e 2,5 desvios); null quando não há alerta.
async function alertaFc(L, dia) {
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
async function analisar(L, hoje = null) {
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

async function relatorioAnomalias(L, hoje = null) {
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
async function montarResumo(L, hoje = null) {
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
function inicio(texto, n = 180) {
  const t = String(texto).replace(/\s+/g, " ").trim();
  if (t.length <= n) return t;
  const c = t.slice(0, n), i = c.lastIndexOf(". ");
  return i > n * 0.5 ? c.slice(0, i + 1) : c.trimEnd() + "...";
}

// O que justifica o alerta do dia: combinação de sinais ou sinal forte, ruim e não explicado em medidas de sistema do corpo. Texto vazio se nada justifica.
const SISTEMA_ALERTA = { fc_repouso: 1, fc_madrugada: 1, fc_min: 1, fc_horas: 1, hrv: 1, resp: 1, spo2: 1, spo2_min: 1, "x:breathing_disturbances": 1, sono_total: 1, "x:body_temperature": 1 };
function motivoAlerta(a) {
  const fortes = a.achados.filter((x) => x.nivel === "forte" && x.ruim && x.chave in SISTEMA_ALERTA && !x.explicado);
  return a.combos.length ? a.combos[0].texto : (fortes.length ? fortes[0].texto : "");
}

return { esforcoRecente, alertaFc, analisar, relatorioAnomalias, montarResumo, inicio, motivoAlerta };
})();

__mod.saude_registros = (() => {
// Registros da própria pessoa no Studio Health (remédios, humor, sintomas, alimentação, ciclo, metas, lembretes, perfil): porta de
// studio_remedios.py, studio_humor.py, studio_sintomas.py, studio_alimentacao.py, studio_metas.py, studio_lembretes.py e studio_perfil.py,
// com as mesmas regras e as mesmas respostas da API do app. Roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.

// Arredondamento como o do Python: empate vai para o par (round, e format com .1f sobre valores exatos como 2,25).
const arred = (x) => { const f = Math.floor(x), d = x - f; return d < 0.5 ? f : d > 0.5 ? f + 1 : (f % 2 === 0 ? f : f + 1); };
const f1 = (x) => { const t = x * 10, ex = Number.isInteger(x * 4) && (x * 4) % 2 !== 0; return ex ? (arred(t) / 10).toFixed(1) : x.toFixed(1); };
const milhar = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const DIAS_EDITAVEIS = 7;
const SONO_MIN = 180;
const COPO_ML = 250;
const p2 = (n) => String(n).padStart(2, "0");
const txt = (v) => (v === undefined || v === null ? "" : String(v));
const espacos = (s) => txt(s).replace(/\s+/g, " ").trim();
const DIA = /^\d{4}-\d{2}-\d{2}$/;

class Relogio {
  constructor(agora = new Date(), offMin = -180) { this.agora = agora; this.off = offMin; this.l = new Date(agora.getTime() + offMin * 60000); }
  get hoje() { return this.l.toISOString().slice(0, 10); }
  get hhmm() { return this.l.toISOString().slice(11, 16); }
  get stamp() { return this.l.toISOString().slice(0, 19); }
}
const somaDias = (dia, n) => new Date(Date.parse(dia + "T00:00:00Z") + n * 86400000).toISOString().slice(0, 10);
const diffDias = (a, b) => Math.round((Date.parse(a + "T00:00:00Z") - Date.parse(b + "T00:00:00Z")) / 86400000);
const diaSemana = (dia) => (new Date(dia + "T00:00:00Z").getUTCDay() + 6) % 7;
const diaValido = (d) => DIA.test(d) && new Date(d + "T00:00:00Z").toISOString().slice(0, 10) === d;

class ErroRegistro extends Error {}
const erro = (m) => { throw new ErroRegistro(m); };

async function ler(db, sql, ...p) { const { results } = await db.prepare(sql).bind(...p).all(); return results; }
async function exec(db, sql, ...p) { await db.prepare(sql).bind(...p).run(); }

// Chave de um nome: sem acento, minúsculas, sem o que vem entre parênteses (remédio) e com hífen entre as palavras.
function chaveNome(nome, tirarParenteses) {
  let n = txt(nome).normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase();
  if (tirarParenteses) n = n.replace(/\([^)]*\)/g, " ");
  return n.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
}
const brData = (d) => (DIA.test(d || "") ? `${d.slice(8, 10)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : "");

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

function textoHoras(horas) {
  const h = horas.filter((x) => /^\d\d:\d\d$/.test(x || "")).map((x) => x.slice(0, 2) + "h" + (x.slice(3, 5) !== "00" ? x.slice(3, 5) : ""));
  if (!h.length) return "";
  return "tomado às " + (h.length === 1 ? h[0] : h.slice(0, -1).join(", ") + " e " + h[h.length - 1]);
}

async function remediosOpcoes(db, p, R) {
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
const FASES = [["nenhuma", "Nenhuma"], ["adulto_jovem", "Adulto jovem"], ["meia_idade", "Meia-idade"], ["terceira_idade", "Terceira idade"], ["planejando", "Planejando ter filhos"], ["terapia_hormonal", "Em terapia hormonal"],
  ["gestante", "Gestante"], ["pos_parto", "Pós-parto"], ["amamentando", "Amamentando"], ["climaterio", "Climatério"], ["menopausa", "Menopausa"], ["pos_menopausa", "Pós-menopausa"],
  ["paternidade_recente", "Paternidade recente"], ["andropausa", "Andropausa"]];
const FASES_DO_SEXO = { gestante: "feminino", pos_parto: "feminino", amamentando: "feminino", climaterio: "feminino", menopausa: "feminino", pos_menopausa: "feminino", paternidade_recente: "masculino", andropausa: "masculino" };
const SANGUE = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
const FLUXOS = [[1, "Leve"], [2, "Moderado"], [3, "Intenso"]];
const CAMPOS = ["nome", "sexo", "genero", "ciclo", "nascimento", "sangue", "atividade", "fase"];
const PADRAO = { nome: "", sexo: "nao_informado", genero: "nao_informado", ciclo: "0", nascimento: "", sangue: "", atividade: "nao_informado", fase: "nenhuma" };
const PERFIL_TIPOS = { condicao: "condição ou doença", cirurgia: "cirurgia ou procedimento", alergia: "alergia", convenio: "convênio ou plano", medico: "médico ou serviço de confiança", outro: "outra informação" };
const faseServe = (fase, sexo) => { const ex = FASES_DO_SEXO[fase]; return ex === undefined || sexo === ex || sexo === "nao_informado"; };

async function ajuste(db, p, chave) { const r = await ler(db, "SELECT valor FROM perfil_ajustes WHERE pessoa = ? AND chave = ?", p, chave); return r.length ? r[0].valor : ""; }
async function definirAjuste(db, p, chave, valor) { await exec(db, "INSERT INTO perfil_ajustes (pessoa, chave, valor) VALUES (?,?,?) ON CONFLICT(pessoa, chave) DO UPDATE SET valor = excluded.valor", p, chave, valor); }

async function perfilLer(db, p) {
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
const cicloAtivo = (pf) => pf.sexo === "feminino" || (pf.sexo === "nao_informado" && pf.ciclo === "1");
function idade(pf, R) {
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
async function cicloResumo(db, p, R) {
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
async function metasDefinidas(db, p) {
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
async function serieMeta(db, p, metrica, de) {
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
function fmtMeta(metrica, v) {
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
function diasDaPosologia(texto) {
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
async function rotaApp(db, p, caminho, corpo, agora = new Date(), offMin = -180) {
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
const ROTAS_LOCAIS = ["habitos", "humor", "perfil", "ciclo", "sintomas", "lembretes", "remedios", "alimentacao", "metas"];

// ------------------------------------------------------------------------------------------------ importação única
// Traz para o banco do aparelho o que já estava no servidor (linhas como o servidor as exporta). Nunca sobrescreve o que já existe aqui.
const IMPORTAVEIS = ["humor_diario", "humor_leituras", "sintomas_registro", "alimentacao_diaria", "ciclo_menstrual", "remedios_manuais", "remedios_tomados", "remedios_doses", "lembretes",
  "perfil_ajustes", "perfil_clinico", "receitas", "documentos_saude", "exames_resultados", "encaminhamentos", "consultas", "atestados", "laudos", "pedidos_exame", "sugestoes_saude", "agenda_saude", "perguntas_saude"];
async function importarLinhas(db, p, tabela, linhas) {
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

return { arred, f1, milhar, Relogio, somaDias, diffDias, diaSemana, ErroRegistro, erro, ler, exec, chaveNome, brData, textoHoras, remediosOpcoes, FASES, ajuste, definirAjuste, perfilLer, cicloAtivo, idade, cicloResumo, metasDefinidas, serieMeta, fmtMeta, diasDaPosologia, rotaApp, ROTAS_LOCAIS, IMPORTAVEIS, importarLinhas };
})();

__mod.saude_catalogo = (() => {
// Gerado por scripts/gerar_catalogo_saude.py a partir de studio_exames.py. Não edite à mão.
const CATALOGO = {
 "ANALITOS": [
  [
   "hemoglobina",
   "Hemoglobina",
   "Hemograma",
   "g/dL",
   [
    "hemoglobina",
    "hb"
   ],
   [
    2,
    26
   ]
  ],
  [
   "hematocrito",
   "Hematócrito",
   "Hemograma",
   "%",
   [
    "hematocrito",
    "ht"
   ],
   [
    8,
    75
   ]
  ],
  [
   "hemacias",
   "Hemácias",
   "Hemograma",
   "milhões/mm³",
   [
    "hemacias",
    "eritrocitos",
    "contagem de hemacias"
   ],
   [
    1,
    10
   ]
  ],
  [
   "vcm",
   "VCM",
   "Hemograma",
   "fL",
   [
    "vcm",
    "vem",
    "volume corpuscular medio"
   ],
   [
    40,
    160
   ]
  ],
  [
   "hcm",
   "HCM",
   "Hemograma",
   "pg",
   [
    "hcm",
    "hemoglobina corpuscular media"
   ],
   [
    10,
    60
   ]
  ],
  [
   "chcm",
   "CHCM",
   "Hemograma",
   "g/dL",
   [
    "chcm",
    "concentracao de hemoglobina corpuscular media"
   ],
   [
    20,
    45
   ]
  ],
  [
   "rdw",
   "RDW",
   "Hemograma",
   "%",
   [
    "rdw",
    "rdw cv"
   ],
   [
    8,
    40
   ]
  ],
  [
   "leucocitos",
   "Leucócitos",
   "Hemograma",
   "/mm³",
   [
    "leucocitos",
    "leucocitos totais",
    "globulos brancos",
    "contagem de leucocitos"
   ],
   [
    300,
    200000
   ]
  ],
  [
   "plaquetas",
   "Plaquetas",
   "Hemograma",
   "/mm³",
   [
    "plaquetas",
    "contagem de plaquetas"
   ],
   [
    5,
    2000000
   ]
  ],
  [
   "vpm",
   "VPM (volume plaquetário médio)",
   "Hemograma",
   "fL",
   [
    "vpm",
    "volume plaquetario medio"
   ],
   [
    3,
    25
   ]
  ],
  [
   "neutrofilos",
   "Neutrófilos (%)",
   "Hemograma",
   "%",
   [
    "neutrofilos",
    "neutrofilos segmentados"
   ],
   [
    0,
    100
   ]
  ],
  [
   "eosinofilos",
   "Eosinófilos (%)",
   "Hemograma",
   "%",
   [
    "eosinofilos"
   ],
   [
    0,
    100
   ]
  ],
  [
   "basofilos",
   "Basófilos (%)",
   "Hemograma",
   "%",
   [
    "basofilos"
   ],
   [
    0,
    100
   ]
  ],
  [
   "linfocitos",
   "Linfócitos (%)",
   "Hemograma",
   "%",
   [
    "linfocitos",
    "linfocitos tipicos"
   ],
   [
    0,
    100
   ]
  ],
  [
   "monocitos",
   "Monócitos (%)",
   "Hemograma",
   "%",
   [
    "monocitos"
   ],
   [
    0,
    100
   ]
  ],
  [
   "neutrofilos_abs",
   "Neutrófilos (absoluto)",
   "Hemograma",
   "/µL",
   [
    "neutrofilos absolutos",
    "neutrofilos abs"
   ],
   [
    0,
    100000
   ]
  ],
  [
   "eosinofilos_abs",
   "Eosinófilos (absoluto)",
   "Hemograma",
   "/µL",
   [
    "eosinofilos absolutos",
    "eosinofilos abs"
   ],
   [
    0,
    100000
   ]
  ],
  [
   "basofilos_abs",
   "Basófilos (absoluto)",
   "Hemograma",
   "/µL",
   [
    "basofilos absolutos",
    "basofilos abs"
   ],
   [
    0,
    100000
   ]
  ],
  [
   "linfocitos_abs",
   "Linfócitos (absoluto)",
   "Hemograma",
   "/µL",
   [
    "linfocitos absolutos",
    "linfocitos abs"
   ],
   [
    0,
    100000
   ]
  ],
  [
   "monocitos_abs",
   "Monócitos (absoluto)",
   "Hemograma",
   "/µL",
   [
    "monocitos absolutos",
    "monocitos abs"
   ],
   [
    0,
    100000
   ]
  ],
  [
   "glicemia_jejum",
   "Glicemia de jejum",
   "Glicose e insulina",
   "mg/dL",
   [
    "glicose",
    "glicemia",
    "glicemia de jejum",
    "glicose em jejum",
    "glicose jejum",
    "glicemia jejum"
   ],
   [
    10,
    1500
   ]
  ],
  [
   "glicose_media_estimada",
   "Glicose média estimada (calculada da HbA1c)",
   "Glicose e insulina",
   "mg/dL",
   [
    "glicose media estimada",
    "glicemia media estimada",
    "gme"
   ],
   [
    10,
    1500
   ]
  ],
  [
   "urina_leucocitos",
   "Leucócitos na urina (sedimento)",
   "Urina",
   "/mL",
   [
    "urina leucocitos"
   ],
   [
    0,
    100000000
   ]
  ],
  [
   "urina_hemacias",
   "Hemácias na urina (sedimento)",
   "Urina",
   "/mL",
   [
    "urina hemacias"
   ],
   [
    0,
    100000000
   ]
  ],
  [
   "hemoglobina_glicada",
   "Hemoglobina glicada (HbA1c)",
   "Glicose e insulina",
   "%",
   [
    "hemoglobina glicada",
    "hba1c",
    "hemoglobina glicosilada",
    "hemoglobina a1c",
    "hb a1c"
   ],
   [
    3,
    20
   ]
  ],
  [
   "insulina",
   "Insulina",
   "Glicose e insulina",
   "µUI/mL",
   [
    "insulina",
    "insulina basal",
    "insulina jejum",
    "insulina em jejum"
   ],
   [
    0.1,
    1000
   ]
  ],
  [
   "peptideo_c",
   "Peptídeo C",
   "Glicose e insulina",
   "ng/mL",
   [
    "peptideo c"
   ],
   [
    0.05,
    50
   ]
  ],
  [
   "colesterol_total",
   "Colesterol total",
   "Lipídios",
   "mg/dL",
   [
    "colesterol total"
   ],
   [
    40,
    800
   ]
  ],
  [
   "hdl",
   "HDL colesterol",
   "Lipídios",
   "mg/dL",
   [
    "hdl",
    "hdl colesterol",
    "colesterol hdl"
   ],
   [
    5,
    200
   ]
  ],
  [
   "ldl",
   "LDL colesterol",
   "Lipídios",
   "mg/dL",
   [
    "ldl",
    "ldl colesterol",
    "colesterol ldl"
   ],
   [
    5,
    600
   ]
  ],
  [
   "vldl",
   "VLDL colesterol",
   "Lipídios",
   "mg/dL",
   [
    "vldl",
    "vldl colesterol",
    "colesterol vldl"
   ],
   [
    1,
    500
   ]
  ],
  [
   "nao_hdl",
   "Colesterol não HDL",
   "Lipídios",
   "mg/dL",
   [
    "colesterol nao hdl",
    "nao hdl colesterol",
    "nao hdl"
   ],
   [
    10,
    700
   ]
  ],
  [
   "triglicerideos",
   "Triglicerídeos",
   "Lipídios",
   "mg/dL",
   [
    "triglicerides",
    "triglicerideos",
    "triglicerideo"
   ],
   [
    10,
    6000
   ]
  ],
  [
   "creatinina",
   "Creatinina",
   "Rins",
   "mg/dL",
   [
    "creatinina",
    "creatinina serica"
   ],
   [
    0.1,
    25
   ]
  ],
  [
   "ureia",
   "Ureia",
   "Rins",
   "mg/dL",
   [
    "ureia",
    "ureia serica"
   ],
   [
    3,
    400
   ]
  ],
  [
   "acido_urico",
   "Ácido úrico",
   "Rins",
   "mg/dL",
   [
    "acido urico"
   ],
   [
    0.5,
    25
   ]
  ],
  [
   "tfg",
   "Filtração glomerular estimada",
   "Rins",
   "mL/min/1,73m²",
   [
    "taxa de filtracao glomerular",
    "filtracao glomerular",
    "tfg",
    "egfr"
   ],
   [
    1,
    200
   ]
  ],
  [
   "tgo",
   "TGO (AST)",
   "Fígado",
   "U/L",
   [
    "tgo",
    "ast",
    "transaminase oxalacetica",
    "aspartato aminotransferase",
    "tgo ast"
   ],
   [
    1,
    5000
   ]
  ],
  [
   "tgp",
   "TGP (ALT)",
   "Fígado",
   "U/L",
   [
    "tgp",
    "alt",
    "transaminase piruvica",
    "alanina aminotransferase",
    "tgp alt"
   ],
   [
    1,
    5000
   ]
  ],
  [
   "ggt",
   "Gama GT",
   "Fígado",
   "U/L",
   [
    "gama gt",
    "gama glutamil transferase",
    "ggt",
    "gama glutamiltransferase"
   ],
   [
    1,
    3000
   ]
  ],
  [
   "fosfatase_alcalina",
   "Fosfatase alcalina",
   "Fígado",
   "U/L",
   [
    "fosfatase alcalina"
   ],
   [
    5,
    3000
   ]
  ],
  [
   "bilirrubina_total",
   "Bilirrubina total",
   "Fígado",
   "mg/dL",
   [
    "bilirrubina total",
    "bilirrubinas totais"
   ],
   [
    0.05,
    40
   ]
  ],
  [
   "bilirrubina_direta",
   "Bilirrubina direta",
   "Fígado",
   "mg/dL",
   [
    "bilirrubina direta"
   ],
   [
    0.01,
    30
   ]
  ],
  [
   "bilirrubina_indireta",
   "Bilirrubina indireta",
   "Fígado",
   "mg/dL",
   [
    "bilirrubina indireta"
   ],
   [
    0.01,
    30
   ]
  ],
  [
   "albumina",
   "Albumina",
   "Fígado",
   "g/dL",
   [
    "albumina",
    "albumina serica"
   ],
   [
    0.5,
    8
   ]
  ],
  [
   "proteinas_totais",
   "Proteínas totais",
   "Fígado",
   "g/dL",
   [
    "proteinas totais"
   ],
   [
    2,
    15
   ]
  ],
  [
   "tsh",
   "TSH",
   "Tireoide",
   "µUI/mL",
   [
    "tsh",
    "hormonio tireoestimulante"
   ],
   [
    0.001,
    300
   ]
  ],
  [
   "t4_livre",
   "T4 livre",
   "Tireoide",
   "ng/dL",
   [
    "t4 livre",
    "tiroxina livre"
   ],
   [
    0.05,
    20
   ]
  ],
  [
   "t3_total",
   "T3 total",
   "Tireoide",
   "ng/dL",
   [
    "t3 total",
    "triiodotironina",
    "t3"
   ],
   [
    5,
    800
   ]
  ],
  [
   "t3_livre",
   "T3 livre",
   "Tireoide",
   "pg/mL",
   [
    "t3 livre"
   ],
   [
    0.2,
    30
   ]
  ],
  [
   "vitamina_d",
   "Vitamina D (25-hidroxi)",
   "Vitaminas",
   "ng/mL",
   [
    "vitamina d",
    "25 hidroxivitamina d",
    "25 hidroxi vitamina d",
    "25 oh vitamina d",
    "vitamina d 25 hidroxi",
    "25 hidroxicolecalciferol",
    "vitamina d3"
   ],
   [
    1,
    400
   ]
  ],
  [
   "vitamina_b12",
   "Vitamina B12",
   "Vitaminas",
   "pg/mL",
   [
    "vitamina b12",
    "vitamina b 12",
    "cobalamina",
    "b12",
    "b 12"
   ],
   [
    30,
    10000
   ]
  ],
  [
   "acido_folico",
   "Ácido fólico",
   "Vitaminas",
   "ng/mL",
   [
    "acido folico",
    "folato",
    "folatos",
    "folato serico"
   ],
   [
    0.3,
    100
   ]
  ],
  [
   "vitamina_a",
   "Vitamina A",
   "Vitaminas",
   "µg/dL",
   [
    "vitamina a",
    "retinol"
   ],
   [
    1,
    300
   ]
  ],
  [
   "vitamina_c",
   "Vitamina C",
   "Vitaminas",
   "mg/dL",
   [
    "vitamina c",
    "acido ascorbico"
   ],
   [
    0.01,
    10
   ]
  ],
  [
   "vitamina_e",
   "Vitamina E",
   "Vitaminas",
   "mg/L",
   [
    "vitamina e",
    "alfa tocoferol"
   ],
   [
    0.5,
    100
   ]
  ],
  [
   "vitamina_b6",
   "Vitamina B6",
   "Vitaminas",
   "ng/mL",
   [
    "vitamina b6",
    "piridoxina"
   ],
   [
    0.5,
    500
   ]
  ],
  [
   "ferro_serico",
   "Ferro sérico",
   "Ferro",
   "µg/dL",
   [
    "ferro serico",
    "ferro"
   ],
   [
    3,
    800
   ]
  ],
  [
   "ferritina",
   "Ferritina",
   "Ferro",
   "ng/mL",
   [
    "ferritina"
   ],
   [
    0.5,
    10000
   ]
  ],
  [
   "transferrina",
   "Transferrina",
   "Ferro",
   "mg/dL",
   [
    "transferrina"
   ],
   [
    50,
    600
   ]
  ],
  [
   "saturacao_transferrina",
   "Saturação da transferrina",
   "Ferro",
   "%",
   [
    "saturacao de transferrina",
    "indice de saturacao da transferrina",
    "saturacao da transferrina"
   ],
   [
    1,
    100
   ]
  ],
  [
   "ctlf",
   "Capacidade total de ligação do ferro",
   "Ferro",
   "µg/dL",
   [
    "capacidade total de ligacao do ferro",
    "capacidade total de fixacao do ferro",
    "ctlf",
    "tibc"
   ],
   [
    50,
    900
   ]
  ],
  [
   "clf",
   "Capacidade latente de ligação do ferro",
   "Ferro",
   "µg/dL",
   [
    "capacidade latente de ligacao do ferro",
    "capacidade latente de fixacao do ferro",
    "capacidade de fixacao latente do ferro",
    "capacidade de ligacao latente do ferro",
    "clf"
   ],
   [
    20,
    800
   ]
  ],
  [
   "calcio",
   "Cálcio",
   "Eletrólitos e minerais",
   "mg/dL",
   [
    "calcio",
    "calcio total",
    "calcio serico"
   ],
   [
    3,
    20
   ]
  ],
  [
   "calcio_ionico",
   "Cálcio iônico",
   "Eletrólitos e minerais",
   "mmol/L",
   [
    "calcio ionico",
    "calcio ionizado"
   ],
   [
    0.3,
    3
   ]
  ],
  [
   "magnesio",
   "Magnésio",
   "Eletrólitos e minerais",
   "mg/dL",
   [
    "magnesio",
    "magnesio serico"
   ],
   [
    0.3,
    8
   ]
  ],
  [
   "sodio",
   "Sódio",
   "Eletrólitos e minerais",
   "mEq/L",
   [
    "sodio",
    "sodio serico"
   ],
   [
    100,
    180
   ]
  ],
  [
   "potassio",
   "Potássio",
   "Eletrólitos e minerais",
   "mEq/L",
   [
    "potassio",
    "potassio serico"
   ],
   [
    1.5,
    10
   ]
  ],
  [
   "fosforo",
   "Fósforo",
   "Eletrólitos e minerais",
   "mg/dL",
   [
    "fosforo",
    "fosforo inorganico",
    "fosforo serico"
   ],
   [
    0.3,
    20
   ]
  ],
  [
   "zinco",
   "Zinco",
   "Eletrólitos e minerais",
   "µg/dL",
   [
    "zinco",
    "zinco serico"
   ],
   [
    5,
    400
   ]
  ],
  [
   "pcr",
   "Proteína C reativa",
   "Inflamação",
   "mg/L",
   [
    "proteina c reativa",
    "pcr",
    "pcr ultrassensivel",
    "proteina c reativa ultrassensivel",
    "pcr us"
   ],
   [
    0.01,
    800
   ]
  ],
  [
   "vhs",
   "VHS",
   "Inflamação",
   "mm/h",
   [
    "vhs",
    "velocidade de hemossedimentacao",
    "velocidade de sedimentacao"
   ],
   [
    0,
    200
   ]
  ],
  [
   "homocisteina",
   "Homocisteína",
   "Inflamação",
   "µmol/L",
   [
    "homocisteina"
   ],
   [
    1,
    200
   ]
  ],
  [
   "testosterona_total",
   "Testosterona total",
   "Hormônios",
   "ng/dL",
   [
    "testosterona total",
    "testosterona"
   ],
   [
    1,
    3000
   ]
  ],
  [
   "testosterona_livre",
   "Testosterona livre (calculada)",
   "Hormônios",
   "ng/dL",
   [
    "testosterona livre calculada",
    "testosterona livre"
   ],
   [
    0.1,
    500
   ]
  ],
  [
   "testosterona_biodisponivel",
   "Testosterona biodisponível (calculada)",
   "Hormônios",
   "ng/dL",
   [
    "testosterona biodisponivel calculada",
    "testosterona biodisponivel"
   ],
   [
    1,
    3000
   ]
  ],
  [
   "shbg",
   "SHBG",
   "Hormônios",
   "nmol/L",
   [
    "shbg",
    "globulina transportadora de hormonios sexuais"
   ],
   [
    1,
    400
   ]
  ],
  [
   "prolactina",
   "Prolactina",
   "Hormônios",
   "ng/mL",
   [
    "prolactina"
   ],
   [
    0.5,
    1000
   ]
  ],
  [
   "cortisol",
   "Cortisol",
   "Hormônios",
   "µg/dL",
   [
    "cortisol",
    "cortisol basal",
    "cortisol serico"
   ],
   [
    0.2,
    120
   ]
  ],
  [
   "psa_total",
   "PSA total",
   "Hormônios",
   "ng/mL",
   [
    "psa total",
    "psa",
    "antigeno prostatico especifico",
    "antigeno prostatico especifico total"
   ],
   [
    0.005,
    5000
   ]
  ],
  [
   "psa_livre",
   "PSA livre",
   "Hormônios",
   "ng/mL",
   [
    "psa livre",
    "antigeno prostatico especifico livre"
   ],
   [
    0.005,
    5000
   ]
  ]
 ],
 "SUBGRUPOS": {
  "Hemograma": [
   [
    "Série vermelha",
    [
     "hemoglobina",
     "hematocrito",
     "hemacias",
     "vcm",
     "hcm",
     "chcm",
     "rdw"
    ]
   ],
   [
    "Série branca",
    [
     "leucocitos",
     "neutrofilos",
     "eosinofilos",
     "basofilos",
     "linfocitos",
     "monocitos",
     "neutrofilos_abs",
     "eosinofilos_abs",
     "basofilos_abs",
     "linfocitos_abs",
     "monocitos_abs"
    ]
   ],
   [
    "Plaquetas",
    [
     "plaquetas",
     "vpm"
    ]
   ]
  ],
  "Glicose e insulina": [
   [
    "Glicose",
    [
     "glicemia_jejum",
     "glicose_media_estimada",
     "hemoglobina_glicada"
    ]
   ],
   [
    "Insulina",
    [
     "insulina",
     "peptideo_c"
    ]
   ]
  ],
  "Lipídios": [
   [
    "Colesterol",
    [
     "colesterol_total",
     "hdl",
     "ldl",
     "vldl",
     "nao_hdl"
    ]
   ],
   [
    "Triglicerídeos",
    [
     "triglicerideos"
    ]
   ]
  ],
  "Rins": [
   [
    "Função renal",
    [
     "creatinina",
     "ureia",
     "tfg"
    ]
   ],
   [
    "Ácido úrico",
    [
     "acido_urico"
    ]
   ]
  ],
  "Fígado": [
   [
    "Enzimas",
    [
     "tgo",
     "tgp",
     "ggt",
     "fosfatase_alcalina"
    ]
   ],
   [
    "Bilirrubinas",
    [
     "bilirrubina_total",
     "bilirrubina_direta",
     "bilirrubina_indireta"
    ]
   ],
   [
    "Proteínas",
    [
     "albumina",
     "proteinas_totais"
    ]
   ]
  ],
  "Ferro": [
   [
    "Ferro e reserva",
    [
     "ferro_serico",
     "ferritina"
    ]
   ],
   [
    "Transporte",
    [
     "transferrina",
     "saturacao_transferrina",
     "ctlf",
     "clf"
    ]
   ]
  ],
  "Eletrólitos e minerais": [
   [
    "Eletrólitos",
    [
     "sodio",
     "potassio"
    ]
   ],
   [
    "Minerais",
    [
     "calcio",
     "calcio_ionico",
     "magnesio",
     "fosforo",
     "zinco"
    ]
   ]
  ],
  "Hormônios": [
   [
    "Testosterona e SHBG",
    [
     "testosterona_total",
     "testosterona_livre",
     "testosterona_biodisponivel",
     "shbg"
    ]
   ],
   [
    "Estresse e hipófise",
    [
     "cortisol",
     "prolactina"
    ]
   ],
   [
    "Próstata",
    [
     "psa_total",
     "psa_livre"
    ]
   ]
  ],
  "Vitaminas": [
   [
    "Complexo B e folato",
    [
     "vitamina_b12",
     "vitamina_b6",
     "acido_folico"
    ]
   ],
   [
    "Vitaminas A, D e E",
    [
     "vitamina_a",
     "vitamina_d",
     "vitamina_e"
    ]
   ],
   [
    "Vitamina C",
    [
     "vitamina_c"
    ]
   ]
  ]
 },
 "GRUPO_POR_NOME": [
  [
   "Lipídios",
   "colesterol|lipid|triglic|apolipoprot|lipoprote"
  ],
  [
   "Tireoide",
   "\\btsh\\b|\\bt3\\b|\\bt4\\b|tireo|tiroid|tiroxina"
  ],
  [
   "Glicose e insulina",
   "glic|insulin|peptideo c"
  ],
  [
   "Hormônios",
   "hormonio|testost|estradiol|progesteron|\\bfsh\\b|\\blh\\b|dhea|igf|cortisol|prolactina|\\bpsa\\b|shbg|\\bgh\\b|\\bacth\\b"
  ],
  [
   "Vitaminas",
   "vitamina|cobalamina|folato|folico"
  ],
  [
   "Ferro",
   "\\bferro\\b|ferritina|transferrina"
  ],
  [
   "Rins",
   "creatinina|ureia|filtracao glomerular|acido urico"
  ],
  [
   "Fígado",
   "\\btgo\\b|\\btgp\\b|transaminase|bilirrubina|fosfatase|gama ?gt|albumina"
  ],
  [
   "Eletrólitos e minerais",
   "\\bsodio\\b|potassio|calcio|magnesio|fosforo|zinco"
  ],
  [
   "Inflamação",
   "proteina c reativa|\\bpcr\\b|\\bvhs\\b|homocisteina"
  ],
  [
   "Urina",
   "urina|urinari|sedimento"
  ],
  [
   "Hemograma",
   "hemoglobina|hematocrito|hemacia|leucocit|plaqueta|neutrofil|linfocit|monocit|eosinofil|basofil|\\bvcm\\b|\\bhcm\\b|\\brdw\\b"
  ]
 ]
};

return { CATALOGO };
})();

__mod.saude_documentos = (() => {
// Conferência dos documentos e prontuário de exames no Studio Health: porta de studio_exames.py (ler, resumir, confirmar, descartar, reabrir, editar e
// agrupar por categoria). Mesmas regras e mesmas respostas da API do app; roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.
const {Relogio, ErroRegistro, erro, ler, exec, arred, f1} = __mod.saude_registros;
const {CATALOGO} = __mod.saude_catalogo;
const txt = (v) => (v === undefined || v === null ? "" : String(v));
class ErroExames extends ErroRegistro {}
const falha = (m) => { throw new ErroExames(m); };

// ------------------------------------------------------------------------------------------------ texto, números e datas
const norm = (s) => txt(s).toLowerCase().normalize("NFKD").replace(/[^\x00-\x7f]/g, "").replace(/[^a-z0-9%/\s]/g, " ").replace(/\s+/g, " ").trim();
const limpo = (s, tam = 70) => txt(s).replace(/[^\p{L}\p{N}_\s().,%/+\-ºª°µμ³²^<>≤≥:;=]/gu, " ").replace(/\s+/g, " ").trim().slice(0, tam);
function num(t) {
  t = txt(t).trim();
  if (/^[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?$/.test(t)) return parseFloat(t.replace(/\./g, "").replace(",", "."));
  if (/^\d+(?:,\d+)?$/.test(t)) return parseFloat(t.replace(",", "."));
  if (/^\d+(?:\.\d+)?$/.test(t)) return parseFloat(t);
  throw new Error(t);
}
const br = (dia) => (/^\d{4}-\d{2}-\d{2}$/.test(dia || "") ? `${dia.slice(8, 10)}/${dia.slice(5, 7)}/${dia.slice(0, 4)}` : (dia || "sem data"));
const dataValida = (v) => { const d = new Date(v + "T00:00:00Z"); return !isNaN(d) && d.toISOString().slice(0, 10) === v; };
const g = (x) => parseFloat(Number(x).toPrecision(6)).toString();      // formato %g do Python

// ------------------------------------------------------------------------------------------------ catálogo
const ANALITOS = CATALOGO.ANALITOS, POR_CHAVE = Object.fromEntries(ANALITOS.map((a) => [a[0], a]));
const SINONIMOS = ANALITOS.flatMap((a) => a[4].map((s) => [s, a[0]])).sort((x, y) => y[0].length - x[0].length);
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const SIN_RE = SINONIMOS.map(([s, k]) => [new RegExp("(?<![a-z0-9])" + esc(s) + "(?![a-z0-9])"), k]);
function acharAnalito(nome) {
  const n = norm(nome);
  if (!n) return null;
  for (const [re, k] of SIN_RE) if (re.test(n)) return k;
  return null;
}
const LEUCO_BASE = ["neutrofilos", "eosinofilos", "basofilos", "linfocitos", "monocitos"];
const ajustarChave = (chave, valor, unidade) => (LEUCO_BASE.includes(chave) && ((unidade || "").includes("/") || (!unidade && valor > 100)) ? chave + "_abs" : chave);

// ------------------------------------------------------------------------------------------------ referências
const NUM = String.raw`\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?`;
function parseRef(txt_) {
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
function calcularSinal(valor, cmp, rmin, rmax) {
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
const INICIO_REF = /^\s*(?:valor(?:es)?\s+de\s+refer[eê]ncia|refer[eê]ncia|ref\.?|desej[aá]vel|normal|valor\s+esperado)\s*[:\-]?\s*/i;

// Monta o resultado: [linha, null] ou [null, motivo] quando o valor é impossível ou ilegível.
function montar(nomeOriginal, valorTexto, cmp, unidade, refTexto, fonte, alternativas = null, semSinal = false, refCalculo = null) {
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
const TIPO_PT = { consulta: "consulta marcada", exame: "exame de laboratório", receita: "receita", encaminhamento: "encaminhamento", atestado: "atestado médico",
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

async function resumoDocumento(db, p, id) {      // versão do app (sem o comando do terminal)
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
async function detalheDocumento(db, p, id) {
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

async function itensDoDocumento(db, p, id) {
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
async function conferir(db, p, aguardando = []) {
  const pend = await ler(db, "SELECT id, tipo, arquivo, dia FROM documentos_saude WHERE pessoa = ? AND estado = 'pendente' ORDER BY id", p);
  const desc = await ler(db, "SELECT id, tipo, arquivo, dia FROM documentos_saude WHERE pessoa = ? AND estado = 'descartado' ORDER BY id DESC LIMIT 30", p);
  const conf = await ler(db, "SELECT id, tipo, arquivo, dia FROM documentos_saude WHERE pessoa = ? AND estado = 'confirmado' ORDER BY COALESCE(dia, '') DESC, id DESC LIMIT 500", p);
  const base = async (d) => ({ id: d.id, tipo: TIPO_PT[d.tipo] || d.tipo, dia: d.dia || "", arquivo: d.arquivo || "", detalhe: await detalheDocumento(db, p, d.id) });
  const documentos = [];
  for (const d of pend) documentos.push({ ...await base(d), resumo: await resumoDocumento(db, p, d.id), itens: await itensDoDocumento(db, p, d.id) });
  return { ok: true, aguardando, documentos, descartados: await Promise.all(desc.map(base)), confirmados: await Promise.all(conf.map(base)) };
}

// ------------------------------------------------------------------------------------------------ ações
async function descartar(db, p, R, id) {
  const d = await docDe(db, p, id);
  if (d.estado === "confirmado") falha(`O documento ${id} já foi confirmado; para apagar os dados dele use o banco diretamente.`);
  await exec(db, "UPDATE documentos_saude SET estado='descartado', atualizado=? WHERE pessoa = ? AND id=?", R.stamp, p, d.id);
  return { id: d.id, estado: "descartado" };
}
// Reabrir um descartado que ainda tem a leitura guardada; sem ela o aparelho lê o arquivo de novo (quem chama passa `reler`).
async function reabrir(db, p, R, id, reler = null) {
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

async function confirmar(db, p, R, id, dia = "", sem = []) {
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

async function editarItem(db, p, R, id, numero, campos) {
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
async function categorias(db, p) {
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
const ROTAS_DOCUMENTOS = ["conferir", "categorias"];
async function rotaDocumentos(db, p, caminho, corpo, agora = new Date(), offMin = -180, extras = {}) {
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

return { txt, ErroExames, norm, limpo, num, br, g, ANALITOS, acharAnalito, parseRef, calcularSinal, INICIO_REF, montar, TIPO_PT, resumoDocumento, detalheDocumento, itensDoDocumento, conferir, descartar, reabrir, confirmar, editarItem, categorias, ROTAS_DOCUMENTOS, rotaDocumentos };
})();

__mod.saude_leitor = (() => {
// Leitor de documentos de saúde por regras (exames, receitas, encaminhamentos, consultas, atestados, laudos e pedidos): porta de studio_exames.py.
// Recebe o texto do documento (PDF com texto ou OCR do aparelho) e devolve o mesmo que o Python devolve; conferido por teste contra o Python.
// A leitura com modelo (nuvem) é opcional e fica fora deste módulo: o que as regras leem aqui é o que vale quando não há modelo.
const {Relogio} = __mod.saude_registros;
const {ler: lerBanco, exec: execBanco} = __mod.saude_registros;
const {txt, norm, limpo, num, acharAnalito, parseRef, calcularSinal, montar, INICIO_REF, br, TIPO_PT} = __mod.saude_documentos;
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
const fixarHoje = (iso) => { HOJE_FIXO = iso; };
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
function lig(texto) {
  let t = texto.replace(/[\ufb00-\ufb04]/g, (c) => LIGADURAS[c]);
  t = t.replace(/([µμ])\s+L\b/g, "$1L");
  return t.replace(/\b([12])\s*[ªº](?=\s|$)/g, (_, n) => ({ 1: "primeira", 2: "segunda" }[n]));
}
function limpaOcr(texto) {
  let t = texto.replace(/\s*\|\]|\s\|\s/g, " ");
  t = t.replace(/(?<=\s)(?:OQ|O|Q|©|●|○)(?=\s+\d)/g, "");
  t = t.replace(/(\d,\d{2})10[A^]?6\s*\/\s*[uµμy]\s*L/g, "$1 10^6/µL");
  t = t.replace(/10[4A^]?6\s*\/\s*[uµμy]\s*L/g, "10^6/µL");
  t = t.replace(/\/\s*[uyμµ]\s*L\b/g, "/µL");
  return t.replace(/(\d)(g\/dL|mg\/dL|ng\/mL|ng\/dL|pg\/mL|U\/L|mU\/L|UI\/L|fL|pg|%)(?![A-Za-z])/gi, "$1 $2");
}
const REF_LIMPA = new RegExp(String.raw`^\s*(?:(?:de\s+)?(?:${NUM})\s*(?:a|à|-|–|—)\s*(?:${NUM})|(?:(?:inferior|superior|menor|maior)(?:\s+ou\s+igual)?\s+(?:a|que)|at[eé]|[<>≤≥]=?)\s*(?:${NUM}))\s*[A-Za-zµμ%/0-9^³.]{0,16}\s*(?:[(;].*)?$`, "i");
function posOcr(resultados) {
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
function acharData(texto) {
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
function acharEmissor(texto) {
  const cab = splitlines(texto).slice(0, 45).join("\n");
  const m = new RegExp(String.raw`(laborat[oó]rio[^\n]{0,50}|fleury|dasa\b|delboni[^\n]{0,20}|lavoisier|hermes pardini|sabin\b|a\+\s*medicina|alta diagn[oó]sticos|cerpe|synlab|bioclin[^\n]{0,20}|cl[ií]nica[^\n]{0,50}|hospital[^\n]{0,50}|instituto[^\n]{0,40})`, "i").exec(cab);
  return m ? limpo(m[1], 70) : "";
}
const NOME_MED = String.raw`[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*(?:[ \t]+[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*){0,4}`;
const NOME_MED_CS = String.raw`[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*(?:[ \t]+[A-ZÀ-Ú](?!RM\b)[${W}.'\-]*){0,4}`;
function acharPrescritor(texto) {
  let m = new RegExp(String.raw`^[ \t]*(?:dr|dra|doutor|doutora)(?![A-Za-zÀ-ú])\.?[ \t]*:?[ \t]*(` + NOME_MED + String.raw`)[ \t]*$`, "im").exec(texto);
  if (!m) m = new RegExp(ci("assinado") + String.raw`\s+` + ci("digitalmente") + String.raw`\s+` + ci("por") + String.raw`\s+(` + NOME_MED_CS + String.raw`)\s*[-–]`).exec(texto);
  if (!m) m = new RegExp(String.raw`\b(?:` + ci("dr") + "|" + ci("dra") + "|" + ci("doutor") + "|" + ci("doutora") + String.raw`)(?![A-Za-zÀ-ú])\.?[ \t]*:?[ \t]*(` + NOME_MED_CS + ")").exec(texto);
  const nome = m ? limpo(m[1], 60) : "";
  const c = new RegExp(String.raw`\b[Cc][Rr][Mm][\s\-/:]*(?:([A-Z]{2})\b)?[\s\-/:]*(\d{3,7})(?:[ \t]+([A-Z]{2})\b)?`).exec(texto);
  const uf = c ? (c[1] || c[3] || "") : "";
  const crm = c ? "CRM" + (uf ? `-${uf.toUpperCase()}` : "") + ` ${c[2]}` : "";
  return [nome, crm ? `(${crm})` : ""].filter(Boolean).join(" ");
}
function acharSolicitante(texto) {
  const m = /(?:m[eé]dico\s+solicitante|solicitante|requisitante|m[eé]dico)\s*[:\-]\s*([^\n]{3,60})/i.exec(texto);
  return m ? limpo(m[1], 60) : "";
}

// ------------------------------------------------------------------------------------------------ classificação
const CID_CODIGO = String.raw`[A-TV-Z]\d{2}(?:\.\d{1,2})?`;
const CID_LISTA = new RegExp(String.raw`\bCID(?:\s*-?\s*10)?\s*[:\-–]?\s*(?<l>${CID_CODIGO}(?:\s*(?:,|;|/|\be\b|\bou\b)\s*${CID_CODIGO})*)`, "i");
const CID_SOZINHO = new RegExp(String.raw`^[ \t]*(?:CID[ \t]*[:\-]?[ \t]*)?(${CID_CODIGO})[ \t]*\.?[ \t]*$`, "m");
const MODALIDADES = [
  ["ultrassonografia", String.raw`ultrassonografia|ultrassom|ultra-som|ecografia|\busg\b`], ["ressonância magnética", String.raw`resson[aâ]ncia|\brnm\b`], ["tomografia", "tomografia|angiotomografia"],
  ["radiografia", String.raw`radiografia|raios?\s*-?x\b|\brx\b`], ["ecocardiograma", "ecocardiograma|ecodopplercardiograma"],
  ["eletrocardiograma", String.raw`eletrocardiograma|\becg\b|\bholter\b|teste\s+ergom[eé]trico|ergometria`], ["mamografia", "mamografia"], ["densitometria óssea", "densitometria"],
  ["endoscopia", "endoscopia|colonoscopia|colonosc[oó]pia"], ["cintilografia", String.raw`cintilografia|\bpet\b`], ["espirometria", "espirometria"], ["polissonografia", "polissonografia"],
  ["audiometria", "audiometria"], ["doppler", String.raw`\bdoppler\b`]];
const ESTRUTURA_LAUDO = ["conclusao", "impressao diagnostica", "achados", "tecnica", "indicacao clinica", "analise", "descricao", "comparacao"];
const conta = (n, ps) => ps.reduce((a, p) => a + (n.includes(p) ? 1 : 0), 0);
function classificar(texto, nResultados = 0) {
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

function registrosDoLaudo(texto, diag = null) {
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
function lerResultadosRegra(texto) {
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
function extrairExames(texto, ocr = false) {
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
function lerReceitasRegra(texto) {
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
function extrairReceitas(texto) { return [unicos(lerReceitasRegra(texto), (it) => norm(it.medicamento) + "\u0000" + norm(it.dose)), []]; }

const ESPECIALIDADES = [
  ["Cardiologia", "cardiolog"], ["Endocrinologia", "endocrinolog"], ["Neurologia", "neurolog"], ["Oftalmologia", "oftalmolog"], ["Otorrinolaringologia", "otorrino"], ["Ortopedia", "ortoped|traumatolog"],
  ["Dermatologia", "dermatolog"], ["Gastroenterologia", "gastroenterolog"], ["Nefrologia", "nefrolog"], ["Urologia", "urolog"], ["Ginecologia", "ginecolog"], ["Psiquiatria", "psiquiatr"], ["Psicologia", "psicolog"],
  ["Reumatologia", "reumatolog"], ["Hematologia", "hematolog"], ["Pneumologia", "pneumolog"], ["Infectologia", "infectolog"], ["Oncologia", "oncolog"], ["Nutrição", "nutri[cç][aã]o|nutricionist"],
  ["Fisioterapia", "fisioterap"], ["Fonoaudiologia", "fonoaudiolog"], ["Geriatria", "geriatr"], ["Cirurgia vascular", "vascular|angiolog"], ["Proctologia", "proctolog|coloproctolog"], ["Mastologia", "mastolog"],
  ["Alergologia e imunologia", "alergolog|imunolog"], ["Clínica médica", "cl[ií]nic[ao] m[eé]dic|clinico geral"], ["Neurocirurgia", "neurocirurg"]];
function lerPedidoExame(texto) {
  const medico = acharPrescritor(texto), saida = [], vistos = new Set();
  for (const l of splitlines(texto)) {
    const m = /^\s*(?<nome>\S.{2,90}?)\s{2,}TUSS\s*:?\s*(?<c>\d{6,10})\s*$/i.exec(l);
    if (m && !vistos.has(norm(m.groups.nome))) { vistos.add(norm(m.groups.nome)); saida.push({ exame: limpo(m.groups.nome, 90), tuss: m.groups.c, medico }); }
  }
  return saida;
}
function lerEncaminhamentoLivre(texto) {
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
function lerEncaminhamentosRegra(texto) {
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
function extrairEncaminhamentos(texto) { return [unicos(lerEncaminhamentosRegra(texto), (it) => it.especialidade), []]; }
function lerConsultasRegra(texto) {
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
function acharValidade(texto, dia) {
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
function lerAtestadoRegra(texto, diaDoc = "") {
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
function extrairAtestados(texto, diaDoc = "") {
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
function lerLaudoRegra(texto) {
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
function extrairLaudos(texto) {
  const avisos = [], r = lerLaudoRegra(texto);
  if (r.length && !r[0].conclusao) avisos.push(r[0].achados ? "Este laudo não traz conclusão escrita; guardei a análise, como está no documento." : "Não achei a conclusão do laudo; guardei só o título.");
  return [r, avisos];
}

// ------------------------------------------------------------------------------------------------ documento inteiro
function extrair(texto0, ocr = false) {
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
async function registrarTexto(db, p, { hash, nome, texto, ocr = false, origem = "iphone", agora = new Date(), offMin = -180 }) {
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

return { fixarHoje, lig, limpaOcr, posOcr, acharData, acharEmissor, acharPrescritor, acharSolicitante, MODALIDADES, classificar, registrosDoLaudo, lerResultadosRegra, extrairExames, lerReceitasRegra, extrairReceitas, ESPECIALIDADES, lerPedidoExame, lerEncaminhamentoLivre, lerEncaminhamentosRegra, extrairEncaminhamentos, lerConsultasRegra, acharValidade, lerAtestadoRegra, extrairAtestados, lerLaudoRegra, extrairLaudos, extrair, registrarTexto };
})();

__mod.saude_clinico = (() => {
// Regras das sugestões clínicas (receita de acompanhamento, joelho e fisioterapia, pedido sem resultado, retirada de pontos, validade de encaminhamento):
// porta de studio_clinico.py (_regras, itens 1 a 4b). Função pura: recebe os fatos (linhas dos documentos confirmados) e devolve as candidatas.
const {norm, br, acharAnalito} = __mod.saude_documentos;
const {somaDias, diffDias} = __mod.saude_registros;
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

function classeDoMedicamento(nome) {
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
function diasDeSuprimento(r) {
  const q = txt(r.quantidade);
  const m = /(\d+)\s*(?:embalagens?|caixas?|frascos?)/.exec(q), u = /\((\d+)\s*(?:un|comprimidos?|c[aá]psulas?)/.exec(q);
  if (m && u) return [Math.max(1, Math.trunc(Number(m[1]) * Number(u[1]) / porDia(r.posologia))), true];
  return [SEM_QUANTIDADE_DIAS, false];
}
const antigo = (dia, hoje, limite = IDADE_MAXIMA_DIAS) => (DIA.test(txt(dia)) ? diffDias(hoje, dia) > limite : false);
const titulo = (s) => s.toLowerCase().replace(/(^|[^\p{L}])(\p{L})/gu, (_, a, b) => a + b.toUpperCase());   // str.title()
const dataOk = (a, m, d) => { const t = new Date(Date.UTC(a, m - 1, d)); return t.getUTCFullYear() === a && t.getUTCMonth() === m - 1 && t.getUTCDate() === d ? t.toISOString().slice(0, 10) : ""; };
const maior = (a, b) => (a >= b ? a : b);
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

function regrasClinicas(f, hoje, cand) {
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

return { classeDoMedicamento, diasDeSuprimento, antigo, regrasClinicas };
})();

__mod.saude_graficos = (() => {
// Séries para gráficos e resumo da última noite, por regra: porta de studio_graficos.py e studio_sono.py (mesmo texto, mesmas contas).
// Roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.
const {Leitor, fmtV, fmt, dur} = __mod.saude_relatorios;
const {somaDias} = __mod.saude_registros;
const METRICAS = { sono_total: "Sono", fc_repouso: "Pulso em repouso", hrv: "Variabilidade (HRV)", resp: "Respiração no sono", spo2: "Oxigênio no sangue",
  passos: "Passos", energia: "Energia ativa", "x:apple_exercise_time": "Minutos de exercício" };
const dm = (dia) => `${dia.slice(8, 10)}/${dia.slice(5, 7)}`;
const media = (v) => v.reduce((a, b) => a + b, 0) / v.length;

function descrever(titulo, metrica, pontos, dias) {
  if (!pontos.length) return `${titulo}: sem dados nos últimos ${dias} dias.`;
  const f = (v) => fmtV(metrica, v), valores = pontos.map((p) => p[1]);
  let menor = pontos[0], maior = pontos[0];
  for (const p of pontos) { if (p[1] < menor[1]) menor = p; if (p[1] > maior[1]) maior = p; }
  const ult = pontos[pontos.length - 1];
  const partes = [`${titulo}, últimos ${dias} dias, ${pontos.length} ${pontos.length === 1 ? "dia" : "dias"} com registro.`, `Último valor: ${f(ult[1])} em ${dm(ult[0])}.`, `Média: ${f(media(valores))}.`];
  if (pontos.length > 1) partes.push(`Menor: ${f(menor[1])} em ${dm(menor[0])}. Maior: ${f(maior[1])} em ${dm(maior[0])}.`);
  if (valores.length >= 8) {
    const recentes = valores.slice(-7), antes = valores.slice(-14, -7);
    if (antes.length >= 4) {
      const a = media(recentes), b = media(antes);
      if (b) {
        const v = (a - b) / Math.abs(b) * 100;
        partes.push(Math.abs(v) < 3 ? `Nos últimos 7 dias a média ficou estável em relação aos 7 anteriores (${f(a)}).`
          : `Nos últimos 7 dias a média foi ${f(a)}, ${fmt(Math.abs(v), 0)} por cento ${v > 0 ? "acima" : "abaixo"} dos 7 dias anteriores (${f(b)}).`);
      }
    }
  }
  return partes.join(" ");
}

async function serieGrafico(db, pessoa, metrica, dias = 30, agora = new Date()) {
  if (!Object.prototype.hasOwnProperty.call(METRICAS, metrica)) return null;
  const L = new Leitor(db, pessoa, agora);
  dias = Math.max(7, Math.min(parseInt(dias, 10) || 30, 365));
  const de = somaDias(L.hoje, -dias);
  const pontos = [...(await L.serie(metrica, de))].sort((a, b) => (a[0] < b[0] ? -1 : 1)).filter(([, v]) => v !== null && v !== undefined).map(([d, v]) => [d, v]);
  const titulo = METRICAS[metrica];
  return { metrica, titulo, dias, pontos, resumo: descrever(titulo, metrica, pontos, dias) };
}

const hora = (v) => { const m = (Math.round(v) + 720) % 1440; return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`; };
function classificar(inicio, total, acordado) {
  let pontos = 0, maximo = 0; const motivos = [];
  if (total !== null && total !== undefined) { maximo += 2; const p = total >= 420 ? 2 : total >= 360 ? 1 : 0; pontos += p; if (p < 2) motivos.push("dormiu menos do que o recomendado para adultos (7 horas ou mais)"); }
  if (acordado !== null && acordado !== undefined) { maximo += 2; const p = acordado <= 20 ? 2 : acordado <= 45 ? 1 : 0; pontos += p; if (p < 2) motivos.push("ficou bastante tempo acordado durante a noite"); }
  if (inicio !== null && inicio !== undefined) { maximo += 2; const p = inicio <= 690 ? 2 : inicio <= 750 ? 1 : 0; pontos += p; if (p < 2) motivos.push("foi dormir tarde"); }
  if (maximo === 0) return ["", []];
  const razao = pontos / maximo;
  return [razao >= 5 / 6 ? "alta" : razao >= 0.5 ? "média" : "baixa", motivos];
}

async function ultimaNoite(db, pessoa, agora = new Date()) {
  const L = new Leitor(db, pessoa, agora), de = somaDias(L.hoje, -7);
  const total = await L.serie("sono_total", de);
  if (!total.size) return {};
  const dia = [...total.keys()].sort().pop();
  const v = async (m) => { const x = (await L.serie(m, de)).get(dia); return x === undefined ? null : x; };
  const t = total.get(dia), ini = await v("sono_inicio"), ac = await v("sono_acordado"), n = await v("sono_despertares");
  const [classe, motivos] = classificar(ini, t, ac);
  const linhas = [];
  if (ini !== null) linhas.push(["Hora de dormir", hora(ini)]);
  if (ac !== null) {
    const vezes = n !== null ? `${Math.trunc(n)} ${Math.trunc(n) === 1 ? "vez" : "vezes"}` : "";
    linhas.push(["Interrupções", (vezes ? `acordou ${vezes}, ` : "") + (ac < 1 ? "sem tempo acordado" : `${dur(ac)} acordado`)]);
  }
  linhas.push(["Duração", dur(t)]);
  if (classe) linhas.unshift(["Qualidade do sono", classe]);
  return { dia, classe, motivos, linhas: linhas.map(([rotulo, valor]) => ({ rotulo, valor })), texto: linhas.map(([a, b]) => `${a}: ${b}`).join(". ") + "." };
}

return { METRICAS, serieGrafico, ultimaNoite };
})();

__mod.saude_acompanhamento = (() => {
// Sugestões de hábitos, sugestões em geral (listar, aceitar, adiar, recusar), agenda e andamento dos hábitos no Studio Health: porta de
// studio_habitos.py, das partes de studio_clinico.py que cuidam da lista e do aceite, de studio_metas.em_andamento e da agenda de studio_exames.py.
// Mesmas regras e mesmas respostas da API do app; roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.
// As sugestões que nascem dos documentos (consulta, exame) chegam pela importação e, depois, pela leitura dos documentos no aparelho.
const {ROTAS_DOCUMENTOS, rotaDocumentos} = __mod.saude_documentos;
const {serieGrafico, ultimaNoite} = __mod.saude_graficos;
const {regrasClinicas, antigo} = __mod.saude_clinico;
const {Relogio, ErroRegistro, somaDias, diffDias, erro, brData, chaveNome, ler, exec, remediosOpcoes, serieMeta, ajuste, definirAjuste, perfilLer, cicloAtivo, idade: idadeDoPerfil, cicloResumo, FASES, metasDefinidas, fmtMeta, arred, f1, milhar, rotaApp} = __mod.saude_registros;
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

class ErroClinico extends ErroRegistro {}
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
function feriadosNacionais(ano) {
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

async function regrasDeHabito(db, p, R, f) {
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
function parecidas(a, b) {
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
function semDuplicadas(cands, existentes = []) {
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
async function regrasDePerfil(db, p, R, f) {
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
const GRUPOS_INTERACAO = {"aine": ["ibuprofeno", "naproxeno", "diclofenaco", "cetoprofeno", "nimesulida", "meloxicam", "piroxicam", "etoricoxibe", "celecoxibe", "cetorolaco", "advil", "alivium", "voltaren", "cataflam", "flanax", "mobic", "arcoxia"], "anticoagulante": ["varfarina", "marevan", "rivaroxabana", "xarelto", "apixabana", "eliquis", "dabigatrana", "pradaxa", "edoxabana"], "antiagregante": ["clopidogrel", "plavix", "acido acetilsalicilico", "aas", "aspirina", "prasugrel", "ticagrelor"], "ieca": ["enalapril", "captopril", "lisinopril", "ramipril", "perindopril"], "bra": ["losartana", "valsartana", "candesartana", "olmesartana", "telmisartana", "irbesartana"], "poupador_potassio": ["espironolactona", "amilorida", "cloreto de potassio"], "diuretico": ["hidroclorotiazida", "clortalidona", "furosemida", "indapamida"], "serotoninergico": ["fluoxetina", "sertralina", "paroxetina", "citalopram", "escitalopram", "venlafaxina", "desvenlafaxina", "duloxetina", "trazodona", "tramadol", "linezolida", "sumatriptano", "rizatriptana"], "imao": ["selegilina", "moclobemida", "tranilcipromina", "rasagilina"], "sedativo": ["clonazepam", "alprazolam", "diazepam", "lorazepam", "bromazepam", "midazolam", "zolpidem", "rivotril", "lexotan"], "opioide": ["tramadol", "codeina", "morfina", "oxicodona", "metadona", "fentanil", "tapentadol"], "nitrato": ["isossorbida", "nitroglicerina", "propatilnitrato"], "pde5": ["sildenafila", "tadalafila", "vardenafila", "viagra", "cialis"], "estatina_cyp": ["sinvastatina", "lovastatina"], "inibidor_cyp": ["claritromicina", "eritromicina", "itraconazol", "cetoconazol"], "metotrexato": ["metotrexato", "metotrexate"], "sulfa_trimetoprima": ["sulfametoxazol", "trimetoprima", "bactrim"], "antibiotico_varfarina": ["metronidazol", "ciprofloxacino", "fluconazol", "claritromicina", "sulfametoxazol"], "litio": ["litio", "carbolitium"], "amiodarona": ["amiodarona", "ancoron"], "digoxina": ["digoxina", "digitalis"], "varfarina": ["varfarina", "marevan"]};
const INTERACOES = [["anticoag-aine", "anticoagulante", "aine", "Anti-inflamatórios aumentam o risco de sangramento quando usados com anticoagulantes."], ["anticoag-antiagreg", "anticoagulante", "antiagregante", "Os dois diminuem a coagulação do sangue e somam o risco de sangramento. Às vezes a combinação é proposital e acompanhada, mas quem prescreveu cada um precisa saber."], ["antiagreg-aine", "antiagregante", "aine", "Anti-inflamatórios aumentam o risco de sangramento no estômago e podem atrapalhar o efeito protetor do antiagregante."], ["aine-ieca", "aine", "ieca", "Anti-inflamatórios podem diminuir o efeito do remédio para pressão e sobrecarregar os rins."], ["aine-bra", "aine", "bra", "Anti-inflamatórios podem diminuir o efeito do remédio para pressão e sobrecarregar os rins."], ["aine-diuretico", "aine", "diuretico", "Anti-inflamatórios podem diminuir o efeito do diurético e sobrecarregar os rins."], ["aine-aine", "aine", "aine", "Dois anti-inflamatórios juntos aumentam o risco de problemas no estômago e nos rins, sem aumentar o benefício."], ["ieca-bra", "ieca", "bra", "Usar os dois tipos de remédio para pressão juntos pode causar queda de pressão e problemas nos rins."], ["pressao-potassio", "ieca", "poupador_potassio", "A combinação pode elevar o potássio no sangue, o que afeta o ritmo do coração."], ["bra-potassio", "bra", "poupador_potassio", "A combinação pode elevar o potássio no sangue, o que afeta o ritmo do coração."], ["serotonina", "serotoninergico", "serotoninergico", "Juntos, esses remédios podem acumular serotonina no organismo e causar agitação, tremores, febre e alterações no coração."], ["serotonina-imao", "serotoninergico", "imao", "Esta combinação pode acumular serotonina no organismo de forma perigosa."], ["sedativo-opioide", "sedativo", "opioide", "Juntos, aumentam a sonolência e podem prejudicar a respiração."], ["sedativo-sedativo", "sedativo", "sedativo", "Dois remédios que dão sono, juntos, aumentam a sonolência, o risco de queda e de confusão."], ["nitrato-pde5", "nitrato", "pde5", "A combinação pode causar uma queda grave da pressão."], ["estatina-cyp", "estatina_cyp", "inibidor_cyp", "O antibiótico ou antifúngico aumenta a quantidade da estatina no sangue e o risco de dano nos músculos."], ["metotrexato-aine", "metotrexato", "aine", "Anti-inflamatórios podem aumentar a toxicidade do metotrexato."], ["metotrexato-sulfa", "metotrexato", "sulfa_trimetoprima", "A combinação pode aumentar a toxicidade do metotrexato no sangue."], ["varfarina-antibiotico", "varfarina", "antibiotico_varfarina", "Esse remédio pode aumentar o efeito da varfarina e o risco de sangramento."], ["litio-aine", "litio", "aine", "Anti-inflamatórios podem elevar o lítio no sangue além do seguro."], ["litio-ieca", "litio", "ieca", "Esse remédio de pressão pode elevar o lítio no sangue além do seguro."], ["litio-bra", "litio", "bra", "Esse remédio de pressão pode elevar o lítio no sangue além do seguro."], ["litio-diuretico", "litio", "diuretico", "Diuréticos podem elevar o lítio no sangue além do seguro."], ["amiodarona-digoxina", "amiodarona", "digoxina", "A amiodarona aumenta a quantidade de digoxina no sangue."], ["amiodarona-varfarina", "amiodarona", "varfarina", "A amiodarona aumenta o efeito da varfarina e o risco de sangramento."]];
const DUPLICIDADE = "Os dois contêm o mesmo princípio ativo, o que pode levar a tomar o remédio em dobro sem perceber.";
const MARCAS_INTERACAO = {"marevan": "varfarina", "xarelto": "rivaroxabana", "eliquis": "apixabana", "pradaxa": "dabigatrana", "plavix": "clopidogrel", "aspirina": "acido acetilsalicilico", "aas": "acido acetilsalicilico", "rivotril": "clonazepam", "lexotan": "bromazepam", "advil": "ibuprofeno", "alivium": "ibuprofeno", "voltaren": "diclofenaco", "cataflam": "diclofenaco", "flanax": "naproxeno", "mobic": "meloxicam", "arcoxia": "etoricoxibe", "bactrim": "sulfametoxazol", "viagra": "sildenafila", "cialis": "tadalafila", "ancoron": "amiodarona", "carbolitium": "litio"};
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
async function regraInteracoes(db, p, hoje) {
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

async function regrasDeConclusao(db, p, R) {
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
async function textoParaPerguntar(db, p, R) {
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
async function atualizarHabitos(db, p, R) {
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

async function listarSugestoes(db, p, R) {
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
async function emAndamento(db, p, R) {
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
async function agendaDoAparelho(db, p, R) {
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
const ROTAS_ACOMPANHAMENTO = ["sugestoes", "agenda", "conferir", "categorias"];
async function rotaAcompanhamento(db, p, caminho, corpo, agora = new Date(), offMin = -180) {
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
async function rotaCompleta(db, p, caminho, corpo, agora = new Date(), offMin = -180) {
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
const ROTAS_COMPLETAS = ["habitos", "humor", "perfil", "ciclo", "sintomas", "lembretes", "remedios", "alimentacao", "metas", "sugestoes", "agenda", "conferir", "categorias", "perguntar_documentos", "serie", "noite", "presenca"];

return { ErroClinico, feriadosNacionais, regrasDeHabito, parecidas, semDuplicadas, regrasDePerfil, GRUPOS_INTERACAO, INTERACOES, MARCAS_INTERACAO, regraInteracoes, regrasDeConclusao, textoParaPerguntar, atualizarHabitos, listarSugestoes, emAndamento, agendaDoAparelho, ROTAS_ACOMPANHAMENTO, rotaAcompanhamento, rotaCompleta, ROTAS_COMPLETAS };
})();

const __r = __mod.saude_relatorios, __d = __mod.saude_diaria, __h = __mod.saude_hae, __a = __mod.saude_anomalias, __g = __mod.saude_registros, __ac = __mod.saude_acompanhamento, __lt = __mod.saude_leitor;
const __agora = (iso) => (iso ? new Date(iso) : new Date());
const __acoes = {
  relatorio: (p, chave, dias, iso) => __r.responder(__db, p, chave, dias, __agora(iso)),
  resumo: (p, iso) => __a.montarResumo(new __r.Leitor(__db, p, __agora(iso))),
  semana: async (p, iso) => {   // versão do aparelho: a semana em sono, atividade, oxigênio e recuperação (o estado atual fica em Hoje), sem o texto dos documentos
    const L = new __r.Leitor(__db, p, __agora(iso));
    const partes = [await __r.relatorioSono(L, 7), await __r.relatorioAtividade(L, 7), await __r.relatorioOxigenio(L, 7), await __r.relatorioRecuperacao(L, 30)];
    return partes.map((t) => (t || "").trim()).filter(Boolean).join("\n\n");
  },
  avisoDia: async (p, iso) => {   // o que o aparelho avisa hoje: resumo (início do texto) e, se houver, o motivo do alerta
    const L = new __r.Leitor(__db, p, __agora(iso));
    const texto = await __a.montarResumo(L, L.hoje), motivo = __a.motivoAlerta(await __a.analisar(L, L.hoje));
    const dados = (await L.ler("SELECT 1 AS x FROM saude_diaria WHERE pessoa = ? AND dia >= ? LIMIT 1", L.atras(2))).length > 0;
    return { resumo: __a.inicio(texto), alerta: motivo ? __a.inicio(motivo) : null, hoje: L.hoje, dados };
  },
  rota: (p, caminho, corpo, iso, off) => __ac.rotaCompleta(__db, p, caminho, corpo ? (typeof corpo === "string" ? JSON.parse(corpo) : corpo) : null, __agora(iso), off),
  documento: (p, hash, nome, texto, ocr, origem, iso, off) => __lt.registrarTexto(__db, p, { hash, nome, texto, ocr: !!ocr, origem, agora: __agora(iso), offMin: off }),
  importar: (p, tabela, linhas) => __g.importarLinhas(__db, p, tabela, typeof linhas === "string" ? JSON.parse(linhas) : linhas),
  anomalias: (p, iso) => __a.relatorioAnomalias(new __r.Leitor(__db, p, __agora(iso))),
  achados: async (p, iso) => { const r = await __a.analisar(new __r.Leitor(__db, p, __agora(iso))); return { achados: r.achados.length, combos: r.combos.map((c) => c.chave) }; },
  ingerir: async (p, payload, iso) => { if (typeof payload === "string") payload = JSON.parse(payload); return { diaria: await __d.ingerir(__db, p, payload, __agora(iso)), hae: await __h.ingerir(__db, p, payload, __agora(iso)) }; },
};
// Devolve o resultado em __resultado (JSON), porque o JavaScriptCore não espera promessas sozinho.
function studioRodar(acao, ...args) {
  globalThis.__resultado = null;
  Promise.resolve().then(() => __acoes[acao](...args)).then(
    (v) => { globalThis.__resultado = JSON.stringify({ ok: v === undefined ? null : v }); },
    (e) => { globalThis.__resultado = JSON.stringify({ erro: String((e && e.message) || e) }); });
}

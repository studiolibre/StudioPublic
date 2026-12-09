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
export function arredondar(v, casas) {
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

export function acumular(payload) {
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
export function registros(payload, mem = {}) {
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
export async function ingerir(db, pessoa, payload, agora = new Date()) {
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
export async function migrar(db, pessoa, corpo, agora = new Date()) {
  const carimbo = agora.toISOString().replace("T", " ").slice(0, 19);
  const diaria = (Array.isArray(corpo.diaria) ? corpo.diaria : []).slice(0, 3000).filter((r) => r && DIA.test(String(r.dia)) && r.metrica && Number.isFinite(Number(r.valor)));
  const horas = Object.entries(corpo.horas && typeof corpo.horas === "object" ? corpo.horas : {}).slice(0, 3000);
  const cmds = [];
  for (const r of diaria) cmds.push(db.prepare("INSERT INTO saude_diaria (pessoa, dia, metrica, valor, unidade, atualizado) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (pessoa, dia, metrica) DO UPDATE SET valor = excluded.valor, unidade = excluded.unidade, atualizado = excluded.atualizado").bind(pessoa, String(r.dia), String(r.metrica).slice(0, 80), Number(r.valor), String(r.unidade || "").slice(0, 20), String(r.atualizado || carimbo)));
  for (const [id, m] of horas) if (m && typeof m === "object") cmds.push(db.prepare("INSERT INTO saude_horas (pessoa, chave, horas, dia_total) VALUES (?, ?, ?, ?) ON CONFLICT (pessoa, chave) DO UPDATE SET horas = excluded.horas, dia_total = excluded.dia_total").bind(pessoa, String(id).slice(0, 120), JSON.stringify(m.h || {}), Number(m.dia) || 0));
  for (let i = 0; i < cmds.length; i += 90) await db.batch(cmds.slice(i, i + 90));
  return { diaria: diaria.length, horas: horas.length };
}

// Treinos, ECG, avisos do relógio, eventos e frequência cardíaca por hora na nuvem: porta de studio_saude.processar_hae
// (mesmas regras, conferidas por teste contra o resultado do Python). Funções puras devolvem linhas; `ingerir` grava no D1.
import { arredondar } from "./saude_diaria.js";

const FUSO_MIN = -180;   // horário de parede do local (Brasil, sem horário de verão)
const MAX_SERIE_FC = 600, MAX_ROTA = 400;
const p2 = (n) => String(n).padStart(2, "0");

export function num(v) {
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
export function dt(s) {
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
export function tipoPt(nome) {
  const base = txt(nome).trim().replace(/^HKWorkoutActivityType/, "");
  const chave = base.toLowerCase().replace(/[^a-z]/g, "");
  if (chave in TIPOS) return TIPOS[chave];
  return base.replace(/(?<=[a-z])(?=[A-Z])/g, " ").trim() || "Treino";
}
export function classificacaoPt(s) {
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
export function treinoDeHae(w, rota = true) {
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
export function picosR(x, fs) {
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
export function analisarOnda(x, fs, fcRelogio = null) {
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
export async function empacotarOnda(x) {
  const buf = new Int16Array(x.length);
  x.forEach((v, i) => { buf[i] = Math.max(-32768, Math.min(32767, Math.round(v))); });
  const cs = new Blob([buf.buffer]).stream().pipeThrough(new CompressionStream("deflate"));
  return new Uint8Array(await new Response(cs).arrayBuffer());
}
export function ecgDeHae(e) {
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
export function eventosDeHae(d) {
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
export function fcPorHora(d) {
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
export function upsert(db, tabela, pessoa, l, carimbo) {
  const cols = ["pessoa", ...COL[tabela], "atualizado"], chave = ["pessoa", ...CHAVE[tabela]];
  const sql = `INSERT INTO ${tabela} (${cols.join(", ")}) VALUES (${cols.map(() => "?").join(", ")}) ON CONFLICT (${chave.join(", ")}) DO UPDATE SET ${cols.filter((c) => !chave.includes(c)).map((c) => `${c} = excluded.${c}`).join(", ")}`;
  return db.prepare(sql).bind(pessoa, ...COL[tabela].map((c) => (l[c] === undefined ? null : l[c])), carimbo);
}

// Processa o corpo do app (formato do Health Auto Export). Devolve o resumo, como processar_hae.
export async function ingerir(db, pessoa, payload, agora = new Date(), opcoes = {}) {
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
export async function migrar(db, pessoa, corpo, agora = new Date()) {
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

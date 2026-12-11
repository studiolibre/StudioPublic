// Séries para gráficos e resumo da última noite, por regra: porta de studio_graficos.py e studio_sono.py (mesmo texto, mesmas contas).
// Roda no aparelho (SQLite) e na nuvem (D1); conferido por teste contra o Python.
import { Leitor, fmtV, fmt, dur } from "./saude_relatorios.js";
import { somaDias } from "./saude_registros.js";

export const METRICAS = { sono_total: "Sono", fc_repouso: "Pulso em repouso", hrv: "Variabilidade (HRV)", resp: "Respiração no sono", spo2: "Oxigênio no sangue",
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

export async function serieGrafico(db, pessoa, metrica, dias = 30, agora = new Date()) {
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

export async function ultimaNoite(db, pessoa, agora = new Date()) {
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

// Empacota os módulos JS da saúde (cloudflare/continuity/saude_*.js) num único script comum, sem import/export,
// para rodar no JavaScriptCore do iPhone (e no Android), com o mesmo código do Worker.
// Saída (a mesma nos dois apps): iosapp/StudioLibre e androidapp/app/src/main/assets, SaudeLocal.js e SaudeLocal.sql. Use --conferir para só acusar defasagem.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dirJs = path.join(raiz, "cloudflare/continuity");
const saidas = [path.join(raiz, "iosapp/StudioLibre"), path.join(raiz, "androidapp/app/src/main/assets")];
const MODULOS = ["saude_diaria", "saude_relatorios", "saude_hae", "saude_anomalias", "saude_registros", "saude_catalogo", "saude_documentos", "saude_leitor", "saude_clinico", "saude_graficos", "saude_acompanhamento"];

function converter(nome) {
  let src = fs.readFileSync(path.join(dirJs, nome + ".js"), "utf8");
  const exportados = [];
  src = src.replace(/^import\s*\{([^}]*)\}\s*from\s*"\.\/(\w+)\.js";?\s*$/gm, (_, nomes, mod) => `const {${nomes.split(",").map((n) => n.trim().replace(/\s+as\s+/, ": ")).filter(Boolean).join(", ")}} = __mod.${mod};`);
  src = src.replace(/^export\s+((?:async\s+)?(?:function\*?|class|const|let|var))\s+(\w+)/gm, (_, tipo, n) => { exportados.push(n); return `${tipo} ${n}`; });
  if (/^export\s/m.test(src) || /^import\s/m.test(src)) throw new Error(`${nome}: import/export fora do padrão`);
  if (nome === "saude_hae") {   // a compressão do ECG é nativa no aparelho
    const alvo = /const cs = new Blob\(\[buf\.buffer\]\)[^\n]*\n\s*return new Uint8Array\(await new Response\(cs\)\.arrayBuffer\(\)\);/;
    if (!alvo.test(src)) throw new Error("saude_hae: trecho de compressão não encontrado");
    src = src.replace(alvo, "return __zlib(buf);");
  }
  return `__mod.${nome} = (() => {\n${src}\nreturn { ${exportados.join(", ")} };\n})();\n`;
}

const PROLOGO = `// Gerado por scripts/empacotar_saude_js.mjs: não edite. Mesmo código do Worker de continuidade.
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
`;

const EPILOGO = `
const __r = __mod.saude_relatorios, __d = __mod.saude_diaria, __h = __mod.saude_hae, __a = __mod.saude_anomalias, __g = __mod.saude_registros, __ac = __mod.saude_acompanhamento, __lt = __mod.saude_leitor;
const __agora = (iso) => (iso ? new Date(iso) : new Date());
const __acoes = {
  relatorio: (p, chave, dias, iso) => __r.responder(__db, p, chave, dias, __agora(iso)),
  resumo: (p, iso) => __a.montarResumo(new __r.Leitor(__db, p, __agora(iso))),
  semana: async (p, iso) => {   // versão do aparelho: a semana em sono, atividade, oxigênio e recuperação (o estado atual fica em Hoje), sem o texto dos documentos
    const L = new __r.Leitor(__db, p, __agora(iso));
    const partes = [await __r.relatorioSono(L, 7), await __r.relatorioAtividade(L, 7), await __r.relatorioOxigenio(L, 7), await __r.relatorioRecuperacao(L, 30)];
    return partes.map((t) => (t || "").trim()).filter(Boolean).join("\\n\\n");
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
`;

const js = PROLOGO + MODULOS.map(converter).join("\n") + EPILOGO;
const sql = ["0001_saude.sql", "0002_saude_hae.sql", "0004_saude_registros.sql", "0005_saude_documentos.sql"].map((m) => fs.readFileSync(path.join(dirJs, "migrations", m), "utf8")).join("\n");
const alvos = saidas.flatMap((d) => [[path.join(d, "SaudeLocal.js"), js], [path.join(d, "SaudeLocal.sql"), sql]]);
if (process.argv.includes("--conferir")) {
  const velhos = alvos.filter(([f, c]) => !fs.existsSync(f) || fs.readFileSync(f, "utf8") !== c);
  if (velhos.length) { console.error("Defasado: rode node scripts/empacotar_saude_js.mjs\n" + velhos.map(([f]) => " " + path.relative(raiz, f)).join("\n")); process.exit(1); }
  console.log("Empacotamento em dia."); process.exit(0);
}
for (const [f, c] of alvos) { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, c); }
console.log("Gerado:", alvos.map(([f]) => path.relative(raiz, f)).join(", "));

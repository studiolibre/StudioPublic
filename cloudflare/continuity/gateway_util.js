// Peças comuns do gateway (será do Core): segredos, comparação segura, respostas JSON, objeto durável (Durable Object) e estado da continuidade.

export const FALHAS_DO_MAC = new Set([502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 530]);   // o que a Cloudflare devolve com o túnel fora
export const ESPERA_MAC_MS = 4000;          // quanto esperar o Mac antes de considerar que caiu

export function seg(env, nome) { return env["STUDIO_" + nome] || ""; }
export const tokenDeApp = (request) => /^Bearer\s+sa_[A-Za-z0-9_-]{20,}$/.test(request.headers.get("Authorization") || "");

export const sha256hex = async (t) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, "0")).join("");
export function iguais(a, b) {   // comparação sem atalho pelo primeiro byte diferente
  a = String(a); b = String(b);
  let d = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) d |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return d === 0;
}
export const json = (corpo, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Studio-Modo": "continuidade" } });

export const donosDoAccess = (env) => String(seg(env, "CFACCESS_EMAILS")).split(",").map((e) => e.trim().toLowerCase()).filter(Boolean);

export const dono = (env) => env.CONTAINER.get(env.CONTAINER.idFromName("principal"));
export async function estadoNuvem(env) {
  try { return await dono(env).estadoNuvem(); } catch (e) { return {}; }
}

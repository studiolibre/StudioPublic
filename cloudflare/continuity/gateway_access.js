// Confere a identidade do Cloudflare Access (token Cf-Access-Jwt-Assertion): peça comum do gateway (será do Core).
import { seg } from "./gateway_util.js";

export const CERTS = { quando: 0, chaves: null };
export function reiniciarAccess() { CERTS.quando = 0; CERTS.chaves = null; }

export function b64u(s) { s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) s += "="; return Uint8Array.from(atob(s), (c) => c.charCodeAt(0)); }

// Confere o token de identidade do Cloudflare Access (cabeçalho Cf-Access-Jwt-Assertion): assinatura RS256, validade e AUD. Sem configuração, recusa.
// Corpo (claims) do token do Access se a assinatura, a validade e o AUD conferem; senão null.
export async function payloadAccess(request, env, buscar = fetch) {
  const jwt = request.headers.get("Cf-Access-Jwt-Assertion") || "";
  const auds = String(seg(env, "CFACCESS_AUD")).split(",").map((a) => a.trim()).filter(Boolean);
  let equipe = String(seg(env, "CFACCESS_EQUIPE")).trim().toLowerCase();   // o mesmo nome do resto do Heimdall: a parte antes de .cloudflareaccess.com
  if (!jwt || !auds.length || !/^[a-z0-9][a-z0-9-]{0,62}(\.cloudflareaccess\.com)?$/.test(equipe)) return null;
  if (!equipe.includes(".")) equipe += ".cloudflareaccess.com";
  const partes = jwt.split(".");
  if (partes.length !== 3) return null;
  try {
    const cab = JSON.parse(new TextDecoder().decode(b64u(partes[0])));
    const corpo = JSON.parse(new TextDecoder().decode(b64u(partes[1])));
    if (cab.alg !== "RS256") return null;
    if (Date.now() - CERTS.quando > 3600000 || !CERTS.chaves) {
      const r = await buscar(`https://${equipe}/cdn-cgi/access/certs`);
      CERTS.chaves = (await r.json()).keys || [];
      CERTS.quando = Date.now();
    }
    const jwk = CERTS.chaves.find((k) => k.kid === cab.kid);
    if (!jwk) return null;
    const chave = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", chave, b64u(partes[2]), new TextEncoder().encode(partes[0] + "." + partes[1]));
    if (!ok) return null;
    const aud = Array.isArray(corpo.aud) ? corpo.aud : [corpo.aud];
    return aud.some((a) => auds.includes(a)) && typeof corpo.exp === "number" && corpo.exp * 1000 > Date.now() ? corpo : null;
  } catch (e) { return null; }
}

export async function verificarAccess(request, env, buscar = fetch) { return !!(await payloadAccess(request, env, buscar)); }

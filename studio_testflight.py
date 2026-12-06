#!/usr/bin/env python3
"""TestFlight pelo App Store Connect (API): inclui e retira o convidado do grupo de testadores externos do app do produto, para ele receber o convite
da Apple por e-mail sem ninguém mexer no painel da Apple. Usa a chave de API do próprio Mac (STUDIO_ASC_KEY_ID, STUDIO_ASC_ISSUER_ID e
STUDIO_ASC_KEY_PATH, as mesmas do envio do app). Testador externo só recebe o convite depois que um build está no grupo e passou pela revisão beta da
Apple: o módulo põe o build mais recente no grupo e pede a revisão, e diz na resposta o que ainda falta."""
import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import studio_config as config

BASE = "https://api.appstoreconnect.apple.com"
GRUPO = "Convidados"
APPS = {"saude": "io.studiolibre.studio"}   # produto -> identificador do app; um app por produto, na medida em que os apps existirem
EMAIL_OK = lambda s: bool(s) and "@" in s and "." in s.rsplit("@", 1)[-1]  # noqa: E731


class ErroApple(Exception):
    pass


def _env() -> dict:
    return {**{d["nome"]: d["valor"] for d in config.ler()}, **{k: v for k, v in os.environ.items() if k.startswith("STUDIO_ASC_")}}


def configurado() -> str:
    """"" se as três variáveis e o arquivo da chave existem; senão, o que falta."""
    e = _env()
    falta = [k for k in ("STUDIO_ASC_KEY_ID", "STUDIO_ASC_ISSUER_ID", "STUDIO_ASC_KEY_PATH") if not e.get(k)]
    if falta:
        return "faltam " + ", ".join(falta)
    if not Path(os.path.expandvars(e["STUDIO_ASC_KEY_PATH"]).replace("$HOME", str(Path.home()))).expanduser().is_file():
        return "o arquivo da chave do App Store Connect não foi encontrado"
    return ""


def _b64(b: bytes) -> bytes:
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def _token() -> str:
    """JWT ES256 de 15 minutos, como o App Store Connect exige."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    e = _env()
    caminho = Path(e["STUDIO_ASC_KEY_PATH"].replace("$HOME", str(Path.home()))).expanduser()
    chave = serialization.load_pem_private_key(caminho.read_bytes(), password=None)
    cab = _b64(json.dumps({"alg": "ES256", "kid": e["STUDIO_ASC_KEY_ID"], "typ": "JWT"}).encode())
    agora = int(time.time())
    corpo = _b64(json.dumps({"iss": e["STUDIO_ASC_ISSUER_ID"], "iat": agora, "exp": agora + 900, "aud": "appstoreconnect-v1"}).encode())
    r, s = decode_dss_signature(chave.sign(cab + b"." + corpo, ec.ECDSA(hashes.SHA256())))
    return (cab + b"." + corpo + b"." + _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))).decode()


def _api(metodo: str, caminho: str, corpo=None):
    req = urllib.request.Request(BASE + caminho, data=json.dumps(corpo).encode() if corpo is not None else None, method=metodo,
                                 headers={"Authorization": "Bearer " + _token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            bruto = r.read().decode("utf-8", "replace")
            return json.loads(bruto) if bruto else {}
    except urllib.error.HTTPError as ex:
        try:
            det = (json.loads(ex.read().decode("utf-8", "replace")).get("errors") or [{}])[0]
            msg = det.get("detail") or det.get("title") or ""
        except Exception:  # noqa: BLE001
            msg = ""
        raise ErroApple(f"a Apple recusou ({ex.code}){': ' + msg[:200] if msg else ''}")
    except (urllib.error.URLError, OSError) as ex:
        raise ErroApple(f"não consegui falar com a Apple ({type(ex).__name__})")


def _app(bundle: str) -> str:
    r = _api("GET", f"/v1/apps?filter[bundleId]={bundle}&limit=1").get("data") or []
    if not r:
        raise ErroApple(f"o app {bundle} não existe no App Store Connect")
    return r[0]["id"]


def _grupo(app_id: str) -> str:
    """O grupo externo Convidados do app; cria se não existir."""
    for g in _api("GET", f"/v1/apps/{app_id}/betaGroups?limit=200").get("data") or []:
        if g["attributes"].get("name") == GRUPO and not g["attributes"].get("isInternalGroup"):
            return g["id"]
    g = _api("POST", "/v1/betaGroups", {"data": {"type": "betaGroups", "attributes": {"name": GRUPO, "publicLinkEnabled": False, "feedbackEnabled": True},
                                                 "relationships": {"app": {"data": {"type": "apps", "id": app_id}}}}})
    return g["data"]["id"]


def _ultimo_build(app_id: str) -> str:
    r = _api("GET", f"/v1/builds?filter[app]={app_id}&filter[processingState]=VALID&sort=-uploadedDate&limit=1").get("data") or []
    return r[0]["id"] if r else ""


def adicionar(email: str, nome: str, produtos: list) -> list:
    """Põe o convidado no grupo Convidados de cada app dos produtos liberados. Devolve uma linha por produto. Nunca levanta erro."""
    falta = configurado()
    if falta:
        return [f"TestFlight não alterado: {falta}."]
    primeiro, _, resto = (nome or "").strip().partition(" ")
    linhas = []
    for chave in sorted(p for p in produtos if p in APPS):
        try:
            app_id = _app(APPS[chave])
            grupo = _grupo(app_id)
            build = _ultimo_build(app_id)
            if build:
                try:   # build já no grupo não é erro
                    _api("POST", f"/v1/betaGroups/{grupo}/relationships/builds", {"data": [{"type": "builds", "id": build}]})
                except ErroApple:
                    pass
                try:
                    _api("POST", "/v1/betaAppReviewSubmissions", {"data": {"type": "betaAppReviewSubmissions", "relationships": {"build": {"data": {"type": "builds", "id": build}}}}})
                except ErroApple:
                    pass   # revisão já pedida ou já aprovada
            achado = _api("GET", f"/v1/betaTesters?filter[email]={urllib.request.quote(email)}&limit=1").get("data") or []
            if achado:
                tid = achado[0]["id"]
                _api("POST", f"/v1/betaGroups/{grupo}/relationships/betaTesters", {"data": [{"type": "betaTesters", "id": tid}]})
            else:
                _api("POST", "/v1/betaTesters", {"data": {"type": "betaTesters", "attributes": {"email": email, "firstName": primeiro or "Convidado", "lastName": resto or "StudioLibre"},
                                                          "relationships": {"betaGroups": {"data": [{"type": "betaGroups", "id": grupo}]}}}})
            linhas.append(f"TestFlight ({chave}): {email} incluído no grupo {GRUPO}." + ("" if build else " Ainda não há build processado; o convite da Apple sai quando houver um build aprovado no grupo."))
        except (ErroApple, KeyError, IndexError, OSError) as ex:
            linhas.append(f"TestFlight ({chave}): NÃO deu: {ex}")
    return linhas or ["TestFlight: nenhum dos produtos liberados tem app para iPhone ainda."]


def retirar(email: str) -> list:
    """Tira o e-mail dos testadores do App Store Connect (e, com isso, de todos os grupos). Nunca levanta erro."""
    if configurado():
        return []
    try:
        achado = _api("GET", f"/v1/betaTesters?filter[email]={urllib.request.quote(email)}&limit=1").get("data") or []
        if not achado:
            return []
        _api("DELETE", f"/v1/betaTesters/{achado[0]['id']}")
        return [f"TestFlight: {email} removido dos testadores."]
    except (ErroApple, KeyError, OSError) as ex:
        return [f"TestFlight: NÃO deu para remover {email}: {ex}"]

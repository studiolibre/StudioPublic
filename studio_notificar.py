#!/usr/bin/env python3
"""Central de notificações: o aplicativo do iPhone vem primeiro; o Bark é só a reserva da conta principal.

Quem tem o app instalado e com notificações permitidas registra o aparelho (rota /api/app/v1/aparelho). O aviso vai então pelo serviço de
notificações da Apple (APNs), sem passar por Bark. Sem aparelho registrado, a conta principal continua recebendo pelo Bark; convidado sem o
app não recebe notificação (vê os avisos no painel). A notificação traz a informação (título e início do aviso), e o campo `destino` diz a tela do app que o toque abre.

Configuração (interruptor STUDIO_APNS=1; sem ele nada muda): STUDIO_APNS_KEY_FILE (chave .p8 do serviço de notificações), STUDIO_APNS_KEY_ID,
STUDIO_APNS_TEAM_ID e, se for outro, STUDIO_APNS_TOPIC (padrão: o identificador do app).
O envio usa o curl com HTTP/2 e a assinatura ES256 da biblioteca cryptography, sem dependências a mais.
"""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import studio_bark as bark
import studio_banco as banco
import studio_pessoas as pessoas

TOPICO_PADRAO = "io.studiolibre.studio"
# Um aparelho se registra por aplicativo; cada aplicativo tem o próprio identificador (tópico do APNs). A chave do serviço de notificações é uma só para a equipe.
TOPICOS_APP = {"health": "io.studiolibre.studio", "controls": "io.studiolibre.controls", "jackbridge": "io.studiolibre.jackbridge"}
APP_PADRAO = "health"
_trava = threading.Lock()
_jwt_cache = {"valor": "", "em": 0.0}
NIVEL = {"passive": "passive", "active": "active", "timeSensitive": "time-sensitive", "critical": "time-sensitive"}


def _arquivo() -> Path:
    return Path(banco._RAIZ) / "aparelhos.json"


def _ler() -> dict:
    try:
        d = json.loads(_arquivo().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar(dado: dict) -> None:
    a = _arquivo()
    a.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.with_suffix(".tmp")
    tmp.write_text(json.dumps(dado, ensure_ascii=False), encoding="utf-8")
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    tmp.replace(a)


def registrar(pessoa: str, token: str, ambiente: str = "producao", app: str = APP_PADRAO) -> bool:
    """Guarda o aparelho da pessoa (token de notificação, no máximo 5 por pessoa e aplicativo). Um token pertence a uma pessoa e a um aplicativo só."""
    if app not in TOPICOS_APP:
        return False
    token = (token or "").strip().lower()
    if not pessoas.valido(pessoa) or not (32 <= len(token) <= 200) or any(c not in "0123456789abcdef" for c in token):
        return False
    amb = "teste" if ambiente == "teste" else "producao"
    with _trava:
        d = _ler()
        for p in list(d):   # o aparelho trocou de conta: sai da anterior
            d[p] = [x for x in d[p] if x.get("token") != token]
            if not d[p]:
                del d[p]
        d.setdefault(pessoa, []).append({"token": token, "ambiente": amb, "app": app, "em": int(time.time())})
        do_app = [x for x in d[pessoa] if x.get("app", APP_PADRAO) == app][-5:]
        d[pessoa] = [x for x in d[pessoa] if x.get("app", APP_PADRAO) != app] + do_app
        _gravar(d)
    _copiar_para_o_vigia(pessoa)
    return True


def _copiar_para_o_vigia(pessoa: str) -> None:
    """O vigia da Cloudflare avisa o dono pelo app Controls mesmo com o Mac fora do ar: guarda uma cópia dos tokens do dono."""
    if pessoa != pessoas.DONO:
        return
    try:
        import studio_vigia_nuvem
        studio_vigia_nuvem.sincronizar_em_segundo_plano()
    except Exception:  # noqa: BLE001
        pass


def remover(pessoa: str, token: str) -> None:
    token = (token or "").strip().lower()
    with _trava:
        d = _ler()
        if pessoa in d:
            d[pessoa] = [x for x in d[pessoa] if x.get("token") != token]
            if not d[pessoa]:
                del d[pessoa]
            _gravar(d)
    _copiar_para_o_vigia(pessoa)


def aparelhos(pessoa: str, app: str = None) -> list:
    """Aparelhos da pessoa; com `app`, só os daquele aplicativo (registro antigo, sem o campo, é do Health)."""
    todos = list(_ler().get(pessoa, []))
    return todos if app is None else [x for x in todos if x.get("app", APP_PADRAO) == app]


def tem_app(pessoa: str, app: str = None) -> bool:
    return bool(aparelhos(pessoa, app))


def configurado() -> bool:
    return (os.environ.get("STUDIO_APNS", "0") == "1" and bool(os.environ.get("STUDIO_APNS_KEY_ID")) and bool(os.environ.get("STUDIO_APNS_TEAM_ID"))
            and Path(os.environ.get("STUDIO_APNS_KEY_FILE", "")).expanduser().is_file())


def _b64(b: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _jwt() -> str:
    """Token de autenticação do APNs (ES256), válido por até 60 minutos; renovado a cada 40."""
    if _jwt_cache["valor"] and time.time() - _jwt_cache["em"] < 2400:
        return _jwt_cache["valor"]
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    chave = serialization.load_pem_private_key(Path(os.environ["STUDIO_APNS_KEY_FILE"]).expanduser().read_bytes(), password=None)
    cab = _b64(json.dumps({"alg": "ES256", "kid": os.environ["STUDIO_APNS_KEY_ID"]}).encode())
    corpo = _b64(json.dumps({"iss": os.environ["STUDIO_APNS_TEAM_ID"], "iat": int(time.time())}).encode())
    r, s = decode_dss_signature(chave.sign(f"{cab}.{corpo}".encode(), ec.ECDSA(hashes.SHA256())))
    valor = f"{cab}.{corpo}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    _jwt_cache.update({"valor": valor, "em": time.time()})
    return valor


def _corpo_apns(payload: dict) -> dict:
    aps = {"alert": {"title": str(payload.get("title", "StudioLibre"))[:120], "body": str(payload.get("body", ""))[:240]}, "sound": "default",
           "interruption-level": NIVEL.get(str(payload.get("level", "active")), "active")}
    if payload.get("group"):
        aps["thread-id"] = str(payload["group"])[:40]
    corpo = {"aps": aps}
    if payload.get("url"):
        corpo["url"] = str(payload["url"])
    if payload.get("destino"):
        corpo["destino"] = str(payload["destino"])[:20]
    return corpo


def _topico(aparelho: dict) -> str:
    if os.environ.get("STUDIO_APNS_TOPIC") and aparelho.get("app", APP_PADRAO) == APP_PADRAO:
        return os.environ["STUDIO_APNS_TOPIC"]
    return TOPICOS_APP.get(aparelho.get("app", APP_PADRAO), TOPICO_PADRAO)


def _enviar_apns(aparelho: dict, payload: dict) -> int:
    """Devolve o código HTTP do APNs (200 entregue; 410 ou 400 de token inválido); 0 se não foi possível falar com ele."""
    host = "api.sandbox.push.apple.com" if aparelho.get("ambiente") == "teste" else "api.push.apple.com"
    try:
        r = subprocess.run(
            ["curl", "-sS", "--http2", "--max-time", "20", "-o", "/dev/null", "-w", "%{http_code}", "-X", "POST",
             "-H", "authorization: bearer " + _jwt(), "-H", "apns-topic: " + _topico(aparelho),
             "-H", "apns-push-type: alert", "-H", "content-type: application/json", "--data-binary", json.dumps(_corpo_apns(payload), ensure_ascii=False),
             f"https://{host}/3/device/{aparelho['token']}"],
            capture_output=True, text=True, timeout=30)
        return int(r.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError, KeyError):
        return 0


def enviar(payload: dict, pessoa: str = None, app: str = APP_PADRAO) -> bool:
    """Avisa a pessoa (a da requisição em curso, se não for dita) pelo aplicativo `app` (Health, se não for dito). Pelo app, se ela tiver; senão, só a conta principal, pelo Bark.
    Devolve True se algum canal confirmou. Nunca levanta erro."""
    try:
        pessoa = pessoa or pessoas.atual()
        entregue = False
        try:
            import studio_app_conta
            studio_app_conta.registrar_aviso(pessoa, app, payload)   # a lista Notificações do app mostra cada aviso enviado
        except Exception:  # noqa: BLE001
            pass
        if configurado():
            for ap in aparelhos(pessoa, app):
                codigo = _enviar_apns(ap, payload)
                if codigo == 200:
                    entregue = True
                elif codigo in (400, 410):   # aparelho que saiu ou token inválido
                    remover(pessoa, ap["token"])
        if entregue:
            return True
        if pessoa == pessoas.DONO:   # a conta principal tem o Bark como reserva quando o app não entregou
            if payload.get("group") == "saude" and os.environ.get("STUDIO_BARK_SAUDE", "0") != "1":
                return False   # os avisos do Health vão só pelo app (decisão do usuário em 11/12/2026); STUDIO_BARK_SAUDE=1 devolve a reserva
            return bark.enviar_bark(payload)
        return False
    except Exception:  # noqa: BLE001
        return False

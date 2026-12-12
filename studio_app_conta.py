#!/usr/bin/env python3
"""Menu Conta dos apps do iPhone e do Android: histórico de notificações e Ajuda (perguntas frequentes e mensagem ao suporte).

As notificações enviadas a uma pessoa por um app ficam registradas (as últimas LIMITE_AVISOS), para a lista Notificações do app mostrar cada aviso e,
ao tocar, abrir de novo a tela de destino. O registro é por pessoa e por app. A Ajuda reaproveita as perguntas frequentes e o formulário com protocolo
do Account (studio_ajuda).
"""
import json
import os
import re
import threading
import time
from pathlib import Path

import studio_banco as banco

LIMITE_AVISOS = 100
APPS = ("health", "controls", "jackbridge")
SERVICO_DO_APP = {"health": "saude", "controls": "controls", "jackbridge": "account"}   # chave do serviço em studio_ajuda.SERVICOS
_trava = threading.Lock()


def _pasta() -> Path:
    return Path(banco._RAIZ) / "avisos_app"


def _arquivo(pessoa: str, app: str) -> Path:
    seguro = re.sub(r"[^a-z0-9-]", "", (pessoa or "dono").lower()) or "dono"
    return _pasta() / f"{seguro}-{app}.json"


def registrar_aviso(pessoa: str, app: str, payload: dict) -> None:
    """Guarda o aviso enviado (título, texto, destino, quando). Nunca levanta erro: o registro é um extra do envio."""
    try:
        if app not in APPS:
            return
        item = {"id": int(time.time() * 1000), "quando": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "titulo": str(payload.get("title", "StudioLibre"))[:120],
                "texto": str(payload.get("body", ""))[:240], "destino": str(payload.get("destino", ""))[:20], "url": str(payload.get("url", ""))[:300]}
        arq = _arquivo(pessoa, app)
        with _trava:
            _pasta().mkdir(parents=True, exist_ok=True)
            try:
                lista = json.loads(arq.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                lista = []
            lista = ([item] + [x for x in lista if isinstance(x, dict)])[:LIMITE_AVISOS]
            tmp = arq.with_suffix(".tmp")
            tmp.write_text(json.dumps(lista, ensure_ascii=False), encoding="utf-8")
            os.chmod(tmp, 0o600)
            tmp.replace(arq)
    except Exception:  # noqa: BLE001
        pass


def listar_avisos(pessoa: str, app: str) -> list:
    """Avisos da pessoa neste app, do mais recente ao mais antigo."""
    try:
        d = json.loads(_arquivo(pessoa, app).read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict)]
    except (OSError, ValueError):
        return []


def ajuda(app: str) -> dict:
    """Perguntas frequentes do produto (e as gerais) e as opções do formulário de mensagem."""
    import studio_ajuda as aj
    chave = SERVICO_DO_APP.get(app, "account")
    itens = [{"pergunta": q, "resposta": a} for k in (chave, "geral") for q, a in (aj.FAQ.get(k) or [])]
    return {"perguntas": itens, "assuntos": [{"valor": k, "rotulo": v} for k, v in aj.ASSUNTOS.items()], "servico": chave}


def enviar_mensagem(reg: dict, app: str, assunto: str, mensagem: str) -> dict:
    """Envia a mensagem ao suporte pelo mesmo caminho do formulário do Account. Levanta studio_ajuda.ErroSuporte se algo estiver errado."""
    import studio_ajuda as aj
    import studio_registry
    app_api = studio_registry.modulo("app_api")
    nome = app_api.nome_da_conta(reg)[0]
    r, enviado = aj.enviar({"email": reg.get("email", "") or "local", "nome": nome}, assunto, SERVICO_DO_APP.get(app, "account"), mensagem)
    return {"protocolo": r["protocolo"], "enviado": bool(enviado), "texto": aj.mensagem_de_confirmacao(r, enviado)}

#!/usr/bin/env python3
"""Copia para o vigia da Cloudflare o token do aparelho do dono no app Controls.

O vigia da Cloudflare confere os serviços de fora de casa e avisa pelo app Controls (notificação da Apple) mesmo com o Mac fora do ar.
Como o Mac não responde nessa hora, o vigia precisa ter o token do aparelho guardado do lado dele: este módulo o envia sempre que o aparelho
se registra, sai ou muda, e ao iniciar o painel de controle.

Configuração (interruptor STUDIO_VIGIA_NUVEM=1; sem ele nada muda): STUDIO_VIGIA_URL (endereço do Worker, sem barra no fim) e STUDIO_VIGIA_SEGREDO
(senha da rota PUT /aparelhos do Worker). Só o dono tem aviso de queda de serviço, então só os aparelhos dele são copiados.
Nunca levanta erro: a cópia é feita em segundo plano e uma falha não atrapalha o registro do aparelho.
"""
import json
import os
import sys
import threading
import urllib.request

TEMPO_ESPERA_S = 15


def configurado() -> bool:
    return (os.environ.get("STUDIO_VIGIA_NUVEM", "0") == "1" and os.environ.get("STUDIO_VIGIA_URL", "").startswith("https://")
            and bool(os.environ.get("STUDIO_VIGIA_SEGREDO")))


def aparelhos_do_dono() -> list:
    """Aparelhos do dono no app Controls, no formato que o Worker guarda."""
    import studio_notificar as notificar
    import studio_pessoas as pessoas
    return [{"token": x["token"], "ambiente": x.get("ambiente", "producao")} for x in notificar.aparelhos(pessoas.DONO, "controls")]


def sincronizar() -> bool:
    """Envia a lista atual ao Worker. Devolve True se ele confirmou. Nunca levanta erro."""
    if not configurado():
        return False
    try:
        pedido = urllib.request.Request(
            os.environ["STUDIO_VIGIA_URL"].rstrip("/") + "/aparelhos", method="PUT",
            data=json.dumps(aparelhos_do_dono()).encode(),
            headers={"authorization": "Bearer " + os.environ["STUDIO_VIGIA_SEGREDO"], "content-type": "application/json", "user-agent": "studiolibre-servidor"})
        with urllib.request.urlopen(pedido, timeout=TEMPO_ESPERA_S) as r:
            return r.status == 200
    except Exception as ex:  # noqa: BLE001
        sys.stderr.write(f"vigia na nuvem: {type(ex).__name__}\n")
        return False


def sincronizar_em_segundo_plano() -> None:
    if configurado():
        threading.Thread(target=sincronizar, daemon=True, name="vigia-nuvem").start()

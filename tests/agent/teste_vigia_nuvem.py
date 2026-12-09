#!/usr/bin/env python3
"""Confere a cópia do token do aparelho do dono (app Controls) para o vigia da Cloudflare.

    python3 tests/agent/teste_vigia_nuvem.py
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import json
import os
import tempfile
import threading
import urllib.request

import studio_banco as banco
import studio_notificar as notificar
import studio_pessoas as pessoas
import studio_vigia_nuvem as vigia

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({extra})"))
    if not ok:
        falhas += 1


banco._RAIZ = tempfile.mkdtemp(prefix="vigia-nuvem-")
TOKEN_A, TOKEN_B, TOKEN_S = "a" * 64, "b" * 64, "c" * 64
pedidos = []
resposta = {"status": 200, "erro": None}


class Resp:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def falso_urlopen(pedido, timeout=None):
    if resposta["erro"]:
        raise resposta["erro"]
    pedidos.append(pedido)
    return Resp(resposta["status"])


urllib.request.urlopen = falso_urlopen
for k in ("STUDIO_VIGIA_NUVEM", "STUDIO_VIGIA_URL", "STUDIO_VIGIA_SEGREDO"):
    os.environ.pop(k, None)


def esperar_fios():
    for t in threading.enumerate():
        if t.name == "vigia-nuvem":
            t.join(5)


# 1. Desligado por padrão: nada é enviado e o registro funciona
confere("sem configuração, a cópia não está ativa", not vigia.configurado())
confere("o registro do aparelho continua funcionando", notificar.registrar(pessoas.DONO, TOKEN_A, "producao", "controls"))
esperar_fios()
confere("desligado, nenhum pedido sai", pedidos == [])
confere("sincronizar desligado devolve falso", vigia.sincronizar() is False)

# 2. Ligado: só https e com segredo
os.environ.update({"STUDIO_VIGIA_NUVEM": "1", "STUDIO_VIGIA_URL": "http://x.example", "STUDIO_VIGIA_SEGREDO": "segredo"})
confere("endereço sem https não vale", not vigia.configurado())
os.environ["STUDIO_VIGIA_URL"] = "https://vigia.example/"
confere("com interruptor, https e segredo, fica ativo", vigia.configurado())

# 3. Registrar o aparelho do dono no Controls copia a lista
confere("registrar o segundo aparelho", notificar.registrar(pessoas.DONO, TOKEN_B, "teste", "controls"))
esperar_fios()
confere("um pedido PUT foi enviado", len(pedidos) == 1 and pedidos[0].get_method() == "PUT")
p = pedidos[-1]
confere("o endereço é o do Worker, sem barra duplicada", p.full_url == "https://vigia.example/aparelhos", p.full_url)
confere("leva a senha no cabeçalho", p.get_header("Authorization") == "Bearer segredo")
lista = json.loads(p.data)
confere("a lista tem os dois aparelhos do Controls com o ambiente", {(x["token"], x["ambiente"]) for x in lista} == {(TOKEN_A, "producao"), (TOKEN_B, "teste")}, str(lista))
confere("só token e ambiente saem (nada mais do aparelho)", all(set(x) == {"token", "ambiente"} for x in lista))

# 4. Outros aplicativos e outras pessoas não são copiados
pedidos.clear()
notificar.registrar(pessoas.DONO, TOKEN_S, "producao", "health")
esperar_fios()
lista = json.loads(pedidos[-1].data)
confere("aparelho do Health do dono não entra na cópia do Controls", all(x["token"] != TOKEN_S for x in lista))
pedidos.clear()
convidado = "p0123456789ab"
if pessoas.valido(convidado):
    notificar.registrar(convidado, "d" * 64, "producao", "controls")
    esperar_fios()
    confere("aparelho de convidado não dispara cópia (aviso de queda é só do dono)", pedidos == [])
else:
    confere("identificador de convidado de prova é válido", False, convidado)

# 5. Remover o aparelho atualiza a cópia
pedidos.clear()
notificar.remover(pessoas.DONO, TOKEN_B)
esperar_fios()
confere("remover envia a lista nova", len(pedidos) == 1 and [x["token"] for x in json.loads(pedidos[-1].data)] == [TOKEN_A])

# 6. Falhas não levantam erro
resposta["erro"] = OSError("sem rede")
confere("sem rede, sincronizar devolve falso sem erro", vigia.sincronizar() is False)
confere("sem rede, registrar continua devolvendo verdadeiro", notificar.registrar(pessoas.DONO, TOKEN_B, "teste", "controls") is True)
esperar_fios()
resposta["erro"] = None
resposta["status"] = 401
confere("senha recusada devolve falso", vigia.sincronizar() is False)

print("Tudo certo." if not falhas else f"{falhas} falha(s)")
raise SystemExit(1 if falhas else 0)

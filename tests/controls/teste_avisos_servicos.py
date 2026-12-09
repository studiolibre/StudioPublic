#!/usr/bin/env python3
"""Testa a escolha de quais serviços avisam quando saem do ar e a separação entre produto e serviço.

    python3 tests/controls/teste_avisos_servicos.py
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import json
import tempfile
from pathlib import Path

import studio_avisos_servicos as avs
import studio_servicos as servicos

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({extra})"))
    if not ok:
        falhas += 1


avs.ARQUIVO = Path(tempfile.mkdtemp(prefix="avisos-servicos-")) / "escolha.json"
ids = {s["id"] for s in servicos.catalogo()}
confere("todo id da lista de produtos e de dependências existe no catálogo", set(avs.PRODUTOS) | set(avs.DEPENDENCIAS) <= ids, sorted((set(avs.PRODUTOS) | set(avs.DEPENDENCIAS)) - ids))
confere("os produtos são Finance, Games, Health, Board, Learn, Miner, News e Trading", sorted(servicos.por_id(i)["nome"] for i in avs.PRODUTOS) == ["Board", "Finance", "Games", "Health", "Learn", "Miner", "News", "Trading"])
confere("grupo: produto e serviço", avs.grupo("finance") == "produto" and avs.grupo("account") == "servico" and avs.grupo("docling") == "servico")
confere("padrão: produtos, Account e dependências avisam", all(avs.avisar(i) for i in ("finance", "saude", "account", "litellm", "ollama", "qdrant", "n8n", "agente")))
confere("padrão: Docling, AWS Emulator, Lab, Chat e o resto não avisam", not any(avs.avisar(i) for i in ("docling", "aws", "lab", "webui", "dozzle", "kuma", "mcp", "mcp_public", "mcp_dados", "terminal", "searxng")))
avs.definir("docling", True)
confere("a escolha liga um serviço que não avisava", avs.avisar("docling"))
avs.definir("finance", False)
confere("a escolha desliga um produto", not avs.avisar("finance"))
confere("a escolha fica gravada em arquivo", json.loads(avs.ARQUIVO.read_text(encoding="utf-8")) == {"docling": True, "finance": False})
confere("as outras escolhas não mudam", avs.avisar("saude") and not avs.avisar("aws"))
avs.ARQUIVO.write_text("lixo", encoding="utf-8")
confere("arquivo corrompido volta ao padrão sem erro", avs.avisar("finance") and not avs.avisar("docling"))

print("Tudo certo." if not falhas else f"{falhas} falha(s)")
raise SystemExit(1 if falhas else 0)

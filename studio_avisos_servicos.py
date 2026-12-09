#!/usr/bin/env python3
"""Quais serviços do painel geram aviso de queda para o dono, e o que é produto ou serviço.

Produto é o que o usuário final usa (Finance, Games, Health, Board, Learn, Miner, News, Trading); serviço é o resto do catálogo (Account, modelos, MCP,
n8n, Docling, AWS Emulator, Lab, Chat...). O dono escolhe, serviço por serviço, se quer ser avisado quando sair do ar (app Controls e painel); a escolha
fica em .studio_avisos_servicos.json. Sem escolha, vale o padrão: produtos, Account e o que os produtos usam por baixo (modelos, busca de documentos,
automações do Health e agente do Mac). Docling, AWS Emulator, Lab, Chat e o resto não avisam, até o dono ligar.
"""
import json
import os
import threading
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent / ".studio_avisos_servicos.json"
PRODUTOS = ("finance", "jogos", "saude", "memory", "learn", "miner", "news", "trading")   # ids de studio_servicos.catalogo
DEPENDENCIAS = ("account", "litellm", "ollama", "qdrant", "n8n", "agente")   # servicos que os produtos usam por baixo
PADRAO = set(PRODUTOS) | set(DEPENDENCIAS)
_trava = threading.Lock()


def grupo(sid: str) -> str:
    """"produto" ou "servico", como o painel e o app separam a lista."""
    return "produto" if sid in PRODUTOS else "servico"


def _ler() -> dict:
    try:
        d = json.loads(ARQUIVO.read_text(encoding="utf-8"))
        return {str(k): bool(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def avisar(sid: str) -> bool:
    """True se a queda deste serviço gera aviso."""
    escolhas = _ler()
    return escolhas[sid] if sid in escolhas else sid in PADRAO


def definir(sid: str, valor: bool) -> None:
    with _trava:
        d = _ler()
        d[sid] = bool(valor)
        tmp = ARQUIVO.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(tmp, ARQUIVO)

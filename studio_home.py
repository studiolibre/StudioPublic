#!/usr/bin/env python3
"""Pasta de dados do StudioLibre (STUDIO_HOME): onde ficam o .env e os dados (db, finance, health, brain, knowledge, logs, data).

O código pode estar em qualquer pasta; os dados nunca são deduzidos do lugar do arquivo de código.
Ordem de busca:
  1. STUDIO_HOME (se definida, precisa ser uma pasta que existe; vale sem procurar o resto);
  2. ~/StudioPublic, se tiver .env;
  3. ~/StudioLibre/data, se tiver .env.
Sem nenhuma das três, falha com mensagem clara (nunca cria pasta nem move dado).

Uso:
    import studio_home
    studio_home.home()           # pasta de dados
    studio_home.env_file()       # <home>/.env
    studio_home.data_dir("db")   # <home>/db (também serve para arquivo, como .studio_desligados.json)

A pasta de dados nunca entra no caminho de importação do Python.
"""
import os
from pathlib import Path


class HomeNaoEncontrada(RuntimeError):
    """Nenhuma pasta de dados do StudioLibre foi encontrada."""


def _candidatas() -> list:
    base = Path.home()
    return [base / "StudioPublic", base / "StudioLibre" / "data"]


def home() -> Path:
    """Pasta de dados: STUDIO_HOME ou a primeira candidata que tem .env."""
    explicita = (os.environ.get("STUDIO_HOME") or "").strip()
    if explicita:
        p = Path(explicita).expanduser()
        if not p.is_dir():
            raise HomeNaoEncontrada(f"STUDIO_HOME aponta para uma pasta que não existe: {p}")
        return p.absolute()
    for c in _candidatas():
        if (c / ".env").is_file():
            return c.absolute()
    raise HomeNaoEncontrada(
        "Pasta de dados do StudioLibre não encontrada. Defina STUDIO_HOME com a pasta que tem o .env "
        "ou crie o .env em ~/StudioPublic ou em ~/StudioLibre/data."
    )


def env_file() -> Path:
    """Caminho do .env (o arquivo pode não existir ainda; quem lê já trata)."""
    return home() / ".env"


def data_dir(nome: str) -> Path:
    """Pasta ou arquivo de dados dentro da pasta de dados (não cria nada)."""
    return home() / nome

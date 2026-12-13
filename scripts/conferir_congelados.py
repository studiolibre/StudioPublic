#!/usr/bin/env python3
"""Falha se um caminho já migrado para repositório próprio foi alterado aqui depois da marca da última sincronização.

Lê congelados.txt (uma linha por caminho: <caminho> <marca>). Precisa do repositório git de verdade (na cópia isolada dos testes não há .git: então
não confere e sai com 0). Uma alteração feita de propósito, o commit da própria sincronização final, passa se a mensagem do commit começar
por "Sincronização final".
"""
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def git(*args):
    return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True)


def main() -> int:
    if git("rev-parse", "--git-dir").returncode != 0:
        print("Sem repositório git aqui: caminhos congelados não conferidos.")
        return 0
    falhas = []
    for linha in (RAIZ / "congelados.txt").read_text(encoding="utf-8").splitlines():
        if not linha.strip() or linha.startswith("#"):
            continue
        caminho, marca = linha.split()[:2]
        if git("rev-parse", "--verify", "--quiet", marca).returncode != 0:
            falhas.append(f"{caminho}: marca {marca} não existe neste clone (git fetch --tags)")
            continue
        for sha in git("log", "--format=%H", f"{marca}..HEAD", "--", caminho).stdout.split():
            assunto = git("log", "-1", "--format=%s", sha).stdout.strip()
            if not assunto.startswith("Sincronização final"):
                falhas.append(f"{caminho}: commit {sha[:7]} depois da marca {marca}: {assunto}")
    for f in falhas:
        print("CONGELADO ALTERADO:", f)
    if not falhas:
        print("Caminhos congelados sem alteração.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())

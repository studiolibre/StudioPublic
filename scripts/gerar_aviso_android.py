#!/usr/bin/env python3
"""Gera o arquivo de dados que acompanha cada compilação beta do Android (android-beta.json): versão, número da compilação e o histórico de novidades.
O servidor lê esse arquivo para avisar por e-mail os convidados de cada compilação nova.

Uso (no fluxo de build, a partir da raiz do repositório de trabalho):  python3 publico/scripts/gerar_aviso_android.py <versão> <compilação>
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def dados(versao: str, compilacao: int, entradas: list) -> dict:
    return {"versao": versao, "compilacao": int(compilacao), "gerado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "entradas": sorted(entradas, key=lambda e: e["id"])}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("uso: gerar_aviso_android.py <versão> <compilação>")
    arq = Path(__file__).resolve().parents[1] / "androidapp" / "Novidades.json"
    print(json.dumps(dados(sys.argv[1], int(sys.argv[2]), json.loads(arq.read_text(encoding="utf-8"))), ensure_ascii=False, indent=2))

#!/usr/bin/env python3
"""Gera cloudflare/fixtures_saude_leitor.json: textos de documentos (os dos testes de exames) lidos pelas regras do Python, sem modelo e com a data parada em 09/12/2026,
para o teste da porta em JS (cloudflare/teste_saude_leitor.mjs). Uso: python3 scripts/gerar_fixtures_saude_leitor.py"""
import ast
import json
import os
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["STUDIO_EXAMES_LLM"] = "0"
import studio_exames as ex  # noqa: E402

ex.USAR_MODELO = False


class Data(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 9)


ex.date = Data


def textos():
    vistos, saida = set(), []
    for arq in sorted((RAIZ / "tests" / "health").glob("teste_exames*.py")):
        for no in ast.walk(ast.parse(arq.read_text(encoding="utf-8"))):
            if isinstance(no, ast.Constant) and isinstance(no.value, str) and (len(no.value) > 80 or "\n" in no.value) and no.value not in vistos:
                vistos.add(no.value)
                saida.append(no.value)
    return saida


def main():
    casos = []
    for t in textos():
        for ocr in (False, True):
            try:
                r = ex.extrair(t, ocr=ocr)
            except Exception as e:  # texto que não é de documento
                continue
            casos.append({"texto": t, "ocr": ocr, "esperado": r})
    destino = RAIZ / "cloudflare" / "fixtures_saude_leitor.json"
    destino.write_text(json.dumps({"hoje": "2026-12-09", "casos": casos}, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    print(f"{len(casos)} casos gravados em {destino.name}")


main()

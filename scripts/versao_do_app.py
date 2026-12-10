#!/usr/bin/env python3
"""Calcula a versão de um app do iPhone a partir do histórico dele (iosapp/<pasta>/Novidades.json).

Regra (versionamento semântico, MAJOR.MINOR.PATCH), aplicada às entradas em ordem de id; cada entrada tem um `tipo`:
- "grande": muda o uso de forma que exige da pessoa refazer algo ou aprender de novo (entrada nova, perda de recurso, migração de dados,
  identidade visual refeita, versão que deixa de falar com o servidor antigo): MAJOR sobe, MINOR e PATCH voltam a zero.
- "recurso": função, tela ou aviso novo que a pessoa percebe: MINOR sobe, PATCH volta a zero.
- "correcao": correção, ajuste de texto ou de desempenho, sem função nova: PATCH sobe.
- Campo opcional `versao_base` (ex.: "2.16.0") numa entrada: a contagem recomeça dessa versão antes de aplicar o tipo da entrada;
  serve só para a versão não cair abaixo da última já enviada ao TestFlight (a 1ª casa nunca muda por esse campo).
Uso: python3 scripts/versao_do_app.py <StudioLibre|Controls|Jackbridge|Android>   (imprime a versão, por exemplo 1.2.0)
"""
import json
import sys
from pathlib import Path

TIPOS = ("grande", "recurso", "correcao")


def versao(entradas: list) -> str:
    maior, menor, ajuste = 1, 0, 0
    for e in sorted(entradas, key=lambda x: x["id"]):
        base = e.get("versao_base")
        if base:  # piso: a contagem recomeça desta versão (usado só para impedir que a versão caia abaixo da já enviada)
            maior, menor, ajuste = (int(x) for x in base.split("."))
        t = e.get("tipo")
        if t not in TIPOS:
            raise ValueError(f"entrada {e.get('id')}: tipo deve ser um de {TIPOS}")
        if t == "grande":
            maior, menor, ajuste = maior + 1, 0, 0
        elif t == "recurso":
            menor, ajuste = menor + 1, 0
        else:
            ajuste += 1
    return f"{maior}.{menor}.{ajuste}"


def arquivo(pasta: str) -> Path:
    raiz = Path(__file__).resolve().parents[1]
    return raiz / "androidapp" / "Novidades.json" if pasta == "Android" else raiz / "iosapp" / pasta / "Novidades.json"


def do_app(pasta: str) -> str:
    arq = arquivo(pasta)
    return versao(json.loads(arq.read_text(encoding="utf-8")))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("uso: versao_do_app.py <StudioLibre|Controls|Jackbridge|Android>")
    print(do_app(sys.argv[1]))

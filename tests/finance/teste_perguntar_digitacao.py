#!/usr/bin/env python3
"""Testa que o Perguntar entende pergunta digitada com erros: o modelo escolhe os termos entre os que existem nos dados e a falha do modelo não atrapalha."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "CLAUDE.md").exists())
_sys.path.insert(0, str(RAIZ))
import studio_perguntar as p  # noqa: E402

falhas = 0


def confere(nome, ok, detalhe=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome)
    if not ok:
        falhas += 1
        print("     " + str(detalhe)[:500])


original = p.chamar_leve
p.chamar_leve = lambda s, u, max_tokens=200: 'Claro: {"pergunta": "Quanto gastei no Uber?", "termos": ["uber", "inventado"]}'
q, t = p.entender("Quantos gasti nos Urbi tudo", ["uber", "mercado", "padaria"])
confere("a pergunta volta corrigida e só ficam termos que existem nos dados", q == "Quanto gastei no Uber?" and t == ["uber"], (q, t))
p.chamar_leve = lambda s, u, max_tokens=200: "não sei"
q, t = p.entender("Quantos gasti nos Urbi tudo", ["uber"])
confere("resposta inválida do modelo mantém a pergunta original", q == "Quantos gasti nos Urbi tudo" and t == [], (q, t))


def falha(*a, **k):
    raise RuntimeError("fora do ar")


p.chamar_leve = falha
q, t = p.entender("Quanto gastei?", ["uber"])
confere("modelo fora do ar não derruba a pergunta", q == "Quanto gastei?" and t == [], (q, t))
p.chamar_leve = original
confere("o prompt manda entender erros de digitação", "erros de digitação" in p.SISTEMA_PADRAO)
confere("data no formato dd/mm/aaaa", p.data_br("2026-11-29 21:15:10") == "29/11/2026 21:15" and p.data_br("29/11/2026 20:00") == "29/11/2026 20:00" and p.data_br("") == "", p.data_br("2026-11-29 21:15:10"))
print("\nFALHAS:", falhas)
_sys.exit(1 if falhas else 0)

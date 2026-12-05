#!/usr/bin/env python3
"""Registro de humor (studio_humor) e a sugestão de bem-estar que cruza humor e sono."""
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
os.environ["STUDIO_DB_DIR"] = tempfile.mkdtemp()
import studio_banco as banco  # noqa: E402
banco.DB_DIR = Path(os.environ["STUDIO_DB_DIR"])
import studio_humor as humor  # noqa: E402
import studio_habitos as habitos  # noqa: E402
import studio_clinico as clinico  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("OK   " if ok else "FALHA"), nome, "" if ok else extra)
    falhas += 0 if ok else 1


def erra(*a):
    try:
        humor.registrar(*a)
    except humor.ErroHumor:
        return True
    return False


banco.iniciar()
hoje = date(2026, 12, 20)
confere("sem registro a nota do dia é 0 e a semana tem 7 dias sem registro", humor.do_dia(hoje=hoje) == 0 and len(humor.semana(hoje)) == 7 and humor.semana(hoje)[-1]["rotulo"] == "sem registro")
r = humor.registrar(4, "", hoje)
confere("registra o humor de hoje e devolve o rótulo", r["nivel"] == 4 and r["rotulo"] == "Bom" and humor.do_dia(hoje=hoje) == 4, r)
humor.registrar(2, "", hoje)
confere("registrar de novo no mesmo dia substitui", humor.do_dia(hoje=hoje) == 2)
confere("recusa nota fora de 1 a 5, texto, dia futuro e dia antigo", erra(0, "", hoje) and erra(6, "", hoje) and erra("x", "", hoje) and erra(3, "2026-12-21", hoje) and erra(3, "2026-12-01", hoje))
for i in range(1, 6):
    humor.registrar(2, (hoje - timedelta(days=i)).isoformat(), hoje)
cands = habitos.sugestoes({"habitos_recusados": []}, hoje, clinico._cand)
h = [c for c in cands if c["chave"].startswith("habito|humor|")]
confere("humor baixo na semana gera a sugestão de bem-estar com a média real e sem diagnóstico", len(h) == 1 and "2,0 de 5" in h[0]["motivo"] and clinico._seguro(h[0]["titulo"] + h[0]["motivo"]), h)
for i in range(0, 6):
    humor.registrar(4, (hoje - timedelta(days=i)).isoformat(), hoje)
cands = habitos.sugestoes({"habitos_recusados": []}, hoje, clinico._cand)
confere("com humor bom a sugestão deixa de existir", not [c for c in cands if c["chave"].startswith("habito|humor|")])
print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
raise SystemExit(1 if falhas else 0)

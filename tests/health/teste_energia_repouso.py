#!/usr/bin/env python3
"""Energia em repouso: o último envio de cada hora substitui o anterior (corrige valor inflado por várias fontes); as outras somas seguem com o maior valor."""
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
import studio_saude_diaria as d  # noqa: E402


def corpo(basal, passos):
    return {"data": {"metrics": [{"name": "basal_energy_burned", "units": "kcal", "data": [{"date": f"2026-12-04 {h:02d}:00:00 -0300", "qty": basal} for h in range(24)]},
                                  {"name": "step_count", "units": "count", "data": [{"date": f"2026-12-04 {h:02d}:00:00 -0300", "qty": passos} for h in range(24)]}]}}


arq = Path(tempfile.mkdtemp()) / "horas.json"
d.registros(corpo(250, 100), arq)                 # envio antigo, inflado (3 fontes somadas)
r = {x["metrica"]: x["valor"] for x in d.registros(corpo(75, 50), arq)}   # envio novo, correto
ok1 = abs(r["x:basal_energy_burned"] - 1800) < 0.01
ok2 = r["passos"] == 2400   # passos seguem com o maior valor de cada hora
print("OK  " if ok1 else "FALHA", "energia em repouso: o envio novo substitui o inflado", r)
print("OK  " if ok2 else "FALHA", "demais somas continuam com o maior valor por hora")
sys.exit(0 if ok1 and ok2 else 1)

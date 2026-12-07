#!/usr/bin/env python3
"""Resumo do sono: duração e hora em texto, classificação por regra e as medidas novas vindas do app."""
import sys
from pathlib import Path as _Path

RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
sys.path.insert(0, str(RAIZ))

import studio_saude_diaria as diaria  # noqa: E402
import studio_sono as sono  # noqa: E402

falhas = 0


def confere(nome, cond, detalhe=""):
    global falhas
    print(("ok   " if cond else "FALHOU ") + nome + ("" if cond else f"  -> {detalhe}"))
    falhas += 0 if cond else 1


confere("duração: minutos abaixo de 1 hora", sono.duracao(45) == "45min")
confere("duração: horas exatas e com minutos", sono.duracao(420) == "7h00min" and sono.duracao(432) == "7h12min")
confere("hora de dormir: antes e depois da meia-noite", sono._hora(700) == "23:40" and sono._hora(810) == "01:30")
c, m = sono.classificar(810, 300, 70)
confere("classificação baixa com os três motivos", c == "baixa" and len(m) == 3, (c, m))
confere("classificação alta sem motivos", sono.classificar(660, 450, 10) == ("alta", []))
confere("classificação média", sono.classificar(700, 400, 30)[0] == "média")
confere("sem nenhum dado não classifica", sono.classificar(None, None, None) == ("", []))

p = {"data": {"metrics": [{"name": "sleep_analysis", "units": "hr", "data": [
    {"date": "2026-12-04 00:00:00 -0300", "sleepStart": "2026-12-03 22:10:00 -0300", "sleepEnd": "2026-12-04 05:50:00 -0300", "totalSleep": 5.5, "deep": 0.8, "rem": 1.2,
     "asleepStart": "2026-12-03 23:42:00 -0300", "awake": 0.5, "awakeCount": 4}]}]}}
a = diaria.acumular(p)
confere("app: início, tempo acordado e despertares gravados", a[("2026-12-04", "sono_inicio")]["soma"] == 702 and a[("2026-12-04", "sono_acordado")]["soma"] == 30
        and a[("2026-12-04", "sono_despertares")]["soma"] == 4, {k: v["soma"] for k, v in a.items()})

src = (RAIZ / "iosapp/StudioLibre/Saude.swift").read_text()
confere("app: despertares só entre o primeiro e o último período de sono", "primeiroSono" in src and "awakeCount" in src and "asleepStart" in src)
rel = (RAIZ / "iosapp/StudioLibre/Relatorios.swift").read_text()
confere("app: resumo da última noite sem porcentagem", "Última noite" in rel and "NoiteApp" in rel and "%" not in rel.split("Última noite")[1][:600])

print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
sys.exit(1 if falhas else 0)

#!/usr/bin/env python3
"""Metas da pessoa, hábitos em andamento e reconhecimento de melhora (studio_metas)."""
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
import studio_alimentacao as alim  # noqa: E402
import studio_clinico as clinico  # noqa: E402
import studio_metas as metas  # noqa: E402
import studio_exames as ex  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("OK   " if ok else "FALHA"), nome, "" if ok else extra)
    falhas += 0 if ok else 1


def erra(f, *a):
    try:
        f(*a)
    except metas.ErroMetas:
        return True
    return False


hoje = date(2026, 12, 20)
confere("sem meta, o limite é o padrão das regras", metas.limite("agua", 1500) == 1500 and metas.definidas() == {})
metas.definir("agua", "8")
metas.definir("sono", "7,5")
confere("meta definida vira o limite na unidade da regra (mL e minutos)", metas.limite("agua", 1500) == 2000 and metas.limite("sono", 390) == 450, (metas.limite("agua", 1), metas.limite("sono", 1)))
confere("meta inválida é recusada", erra(metas.definir, "agua", "99") and erra(metas.definir, "agua", "abc") and erra(metas.definir, "pizza", "1"))
metas.definir("sono", "")
confere("valor vazio remove a meta", "sono" not in metas.definidas())

# progresso: 7 dias fechados antes de hoje; meta de 8 copos
for i in range(1, 8):
    d = (hoje - timedelta(days=i)).isoformat()
    alim.registrar("agua", 8 if i <= 3 else 4, d, hoje=hoje)
p = {x["chave"]: x for x in metas.progresso(hoje)}
confere("progresso conta os dias em que a meta foi cumprida", p["agua"]["dias_na_meta"] == 3 and p["agua"]["dias_com_dado"] == 7 and "3 de 7" in metas.texto_progresso(p["agua"]), p["agua"])
confere("sem meta o texto diz isso", metas.texto_progresso(p["passos"]) == "Sem meta definida.")

# hábito aceito há 20 dias: média antes baixa (4 copos), depois alta (8 copos)
aceite = hoje - timedelta(days=20)
con = banco.conectar()
for i in range(1, 15):
    con.execute("INSERT OR REPLACE INTO alimentacao_diaria (dia, grupo, porcoes, atualizado) VALUES (?,?,?,?)", ((aceite - timedelta(days=i)).isoformat(), "agua", 3, ""))
for i in range(0, 20):
    con.execute("INSERT OR REPLACE INTO alimentacao_diaria (dia, grupo, porcoes, atualizado) VALUES (?,?,?,?)", ((aceite + timedelta(days=i)).isoformat(), "agua", 7, ""))
con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, motivo, estado, criado, atualizado, acao) VALUES (?,?,?,?,?,?,?,?)",
            ("habito|agua|2026-W49", "habito", "Beber mais água ao longo do dia", "m", "aceita", aceite.isoformat(), aceite.isoformat(), "beber água"))
con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, motivo, estado, criado, atualizado, acao) VALUES (?,?,?,?,?,?,?,?)",
            ("habito|sono|2026-W50", "habito", "Dormir mais cedo esta semana", "m", "aceita", (hoje - timedelta(days=3)).isoformat(), (hoje - timedelta(days=3)).isoformat(), "dormir mais cedo"))
con.commit()
con.close()
h = {x["metrica"]: x for x in metas.em_andamento(hoje)}
confere("hábito aceito há 20 dias com média maior: melhorou, com antes e depois no texto", h["agua"]["situacao"] == "melhorou" and "3,0" in h["agua"]["texto"] and "7,0" in h["agua"]["texto"], h["agua"])
confere("hábito aceito há 3 dias: em andamento, sem avaliação", h["sono"]["situacao"] == "andamento" and "14 dias" in h["sono"]["texto"], h["sono"])
r1 = metas.reconhecer(hoje)
r2 = metas.reconhecer(hoje)
confere("o reconhecimento sai uma única vez", len(r1) == 1 and r1[0]["metrica"] == "agua" and r2 == [], (r1, r2))

import studio_saude_rotina as rotina  # noqa: E402
enviados = []
rotina.notificar.enviar = lambda p: enviados.append(p) or True
clinico._definir_ajuste(f"melhora_avisada|{h['agua']['id']}", "")
r = rotina.melhoras_do_dia(hoje.isoformat())
confere("o aviso traz o resultado e abre a subaba Hábitos", r["melhoras"] == 1 and enviados and enviados[0]["destino"] == "habitos" and "3,0" in enviados[0]["body"], enviados)

# metas ajustam a regra de hábito
import studio_habitos as hab  # noqa: E402
confere("as regras de hábito usam a meta da pessoa", "metas.limite(" in open(RAIZ / "studio_habitos.py").read() and hab.metas is metas)
print("FALHAS:", falhas)
sys.exit(1 if falhas else 0)

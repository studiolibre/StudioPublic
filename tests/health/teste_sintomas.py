#!/usr/bin/env python3
"""Registro de sintomas (studio_sintomas) e a sugestão de conversar com o médico quando o mesmo sintoma se repete."""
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
import studio_sintomas as sint  # noqa: E402
import studio_habitos as habitos  # noqa: E402
import studio_clinico as clinico  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("OK   " if ok else "FALHA"), nome, "" if ok else extra)
    falhas += 0 if ok else 1


def erra(*a):
    try:
        sint.registrar(*a)
    except sint.ErroSintomas:
        return True
    return False


banco.iniciar()
hoje = date(2026, 12, 20)
r = sint.registrar("dor de cabeça", 2, "", hoje)
confere("registra usando o nome padrão da lista", r["sintoma"] == "Dor de cabeça" and r["rotulo"] == "Moderada" and not r["alerta"], r)
sint.registrar("Dor de cabeça", 3, "", hoje)
confere("mesmo sintoma no mesmo dia atualiza a intensidade", len(sint.semana(hoje)) == 1 and sint.semana(hoje)[0]["intensidade"] == 3)
r = sint.registrar("coceira no braço", 1, "", hoje)
confere("sintoma fora da lista é aceito", r["sintoma"] == "Coceira no braço")
confere("recusa vazio, marcação, intensidade e datas inválidas", erra("", 2, "", hoje) and erra("<b>", 2, "", hoje) and erra("Tosse", 9, "", hoje) and erra("Tosse", 2, "2026-12-21", hoje) and erra("Tosse", 2, "2026-12-01", hoje))
r = sint.registrar("Dor no peito", 3, "", hoje)
confere("dor no peito forte devolve o aviso de urgência", "192" in r["alerta"], r)
sint.remover(sint.semana(hoje)[0]["id"])
confere("remove um registro", len(sint.semana(hoje)) == 2)
for i in range(1, 6):
    sint.registrar("Tosse", 1, (hoje - timedelta(days=i)).isoformat(), hoje)
c = [x for x in habitos.sugestoes({"habitos_recusados": []}, hoje, clinico._cand) if x["chave"].startswith("habito|sintoma|")]
confere("sintoma repetido em 4 ou mais dias vira consulta com 'Para quê', sem doença nem remédio", len(c) == 1 and c[0]["tipo"] == "consulta" and "Para quê" in c[0]["motivo"] and clinico._seguro(c[0]["titulo"] + c[0]["motivo"]), c)
confere("sintoma de poucos dias não gera sugestão", not any("coceira" in x["chave"] for x in habitos.sugestoes({"habitos_recusados": []}, hoje, clinico._cand)))
rs = sint.resumo_para_modelo(hoje)
confere("resumo para o modelo traz dias e maior intensidade", any(x["sintoma"] == "Tosse" and x["dias_com_registro_em_14"] == 5 for x in rs), rs)
print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
raise SystemExit(1 if falhas else 0)

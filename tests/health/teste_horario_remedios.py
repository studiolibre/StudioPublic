#!/usr/bin/env python3
"""Tomei dose a dose (remédio de 6 em 6 ou de 8 em 8 horas), dias sugeridos pela receita e as sugestões de horário do remédio:
A) humor bom só à tarde e à noite com antidepressivo tomado tarde, B) sono curto com remédio para dormir tomado tarde, C) direção recusada não volta.
Dados FICTÍCIOS."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="studio-horario-"))
os.environ.update({"STUDIO_DB_DIR": str(TMP / "banco"), "STUDIO_EXAMES_DIR": str(TMP / "health"), "STUDIO_EXAMES_LLM": "0"})
import studio_banco as banco  # noqa: E402
banco.DB_DIR = Path(os.environ["STUDIO_DB_DIR"])
banco.iniciar()
import studio_clinico as cl  # noqa: E402
import studio_exames as ex  # noqa: E402
import studio_remedios as rem  # noqa: E402
import studio_lembretes as lem  # noqa: E402

falhas = 0


def confere(nome, cond, detalhe=""):
    global falhas
    print(("ok   " if cond else "FALHOU ") + nome + ("" if cond else f"  -> {detalhe}"))
    falhas += 0 if cond else 1


HOJE = date(2026, 12, 4)
a = rem.adicionar("Sertralina")["chave"]
z = rem.adicionar("Zolpidem")["chave"]
x = rem.adicionar("Antibiótico X")["chave"]


def dose(chave, dia, hora):
    ex._escrever(lambda con: con.execute("INSERT INTO remedios_doses (dia, chave, nome, hora, criado) VALUES (?,?,?,?,'x')", (dia.isoformat(), chave, chave, hora)))
    ex._escrever(lambda con: con.execute("INSERT OR IGNORE INTO remedios_tomados (dia, chave, nome, atualizado) VALUES (?,?,?,'x')", (dia.isoformat(), chave, chave)))


# Tomei dose a dose
for h in ("06:00", "14:00", "22:00"):
    r = rem.marcar(x, True, "", HOJE, datetime(2026, 12, 4, int(h[:2]), 0))
confere("cada Tomei de hoje registra uma dose com a hora", r["doses"] == 3 and [d["hora"] for d in rem.doses_do_dia(hoje=HOJE)] == ["06:00", "14:00", "22:00"])
op = [o for o in rem.opcoes(HOJE) if o["chave"] == x][0]
confere("a lista de remédios traz a contagem do dia e a última hora", op["tomado"] and op["doses"] == 3 and op["ultima_dose"] == "22:00")
rem.marcar(x, False, "", HOJE)
confere("desmarcar desfaz só a última dose", [o for o in rem.opcoes(HOJE) if o["chave"] == x][0]["doses"] == 2)
rem.marcar(x, False, "", HOJE); rem.marcar(x, False, "", HOJE)
confere("sem doses restantes o dia fica desmarcado", not [o for o in rem.opcoes(HOJE) if o["chave"] == x][0]["tomado"])
confere("dia anterior marca o dia com uma dose só", rem.marcar(x, True, "2026-12-03", HOJE)["doses"] in (0, 1) and len([d for d in rem.doses_do_dia("2026-12-03")]) == 1)
rem.marcar(x, True, "2026-12-03", HOJE)
confere("dia anterior não acumula doses", len(rem.doses_do_dia("2026-12-03")) == 1)
# lembretes por dose: três horários, a 2ª dose cobre o 2º horário
lem.definir("remedio", x, True, ["06:00", "14:00", "22:00"], "0123456")
rem.marcar(x, True, "", HOJE, datetime(2026, 12, 4, 6, 5)); rem.marcar(x, True, "", HOJE, datetime(2026, 12, 4, 14, 5))
resto = [p["hora"] for p in lem.proximos(datetime(2026, 12, 4, 5, 0), 1) if p["alvo"] == x]
confere("duas doses registradas cobrem os dois primeiros horários do dia", resto == ["22:00"], str(resto))
confere("humor aceita no máximo 3 horários", lem.TIPOS["humor"]["maximo"] == 3)
# dias sugeridos pela receita
confere("posologia com dias explícitos vira sugestão de dias", lem.dias_da_posologia("1 comprimido de segunda a sexta") == "01234" and lem.dias_da_posologia("aos sábados e domingos") == "56")
confere("posologia sem dia da semana não sugere nada", lem.dias_da_posologia("1 comprimido de 8 em 8 horas") == "")

# Regra A
def leituras(manha, tarde, noite, dias=10):
    for i in range(dias):
        d = HOJE - timedelta(days=i + 1)
        for nivel, h in ((manha, 8), (tarde, 15), (noite, 20)):
            ex._escrever(lambda con, d=d, nivel=nivel, h=h: con.execute("INSERT INTO humor_leituras (dia, nivel, criado) VALUES (?,?,?)", (d.isoformat(), nivel, f"{d.isoformat()}T{h:02d}:00:00")))


def horario():
    return {c["chave"]: c for c in cl._regras(cl._fatos(HOJE), HOJE) if "|horario-" in c["chave"]}


leituras(2, 4, 5)
confere("sem horas de dose registradas não há sugestão (só dado real)", not horario())
for i in range(5):
    dose(a, HOJE - timedelta(days=i + 1), "11:30")
s = horario()
chave_a = next((k for k in s if "horario-humor|" in k), "")
confere("A: humor baixo de manhã e bom à tarde e à noite, com antidepressivo tomado tarde, sugere conversar com o médico, usando o nome do remédio",
        chave_a and "Sertralina" in s[chave_a]["titulo"] and "médico" in s[chave_a]["titulo"] and "por conta própria" in s[chave_a]["motivo"].lower(), str(s))
confere("A: sem dose nem remédio de outra classe a sugestão não nasce para ele", not any("Antibiótico" in c["titulo"] for c in s.values()))
# B
ex._escrever(lambda con: [con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, atualizado) VALUES (?,?,?,'x')", ((HOJE - timedelta(days=i + 1)).isoformat(), "sono_total", 330)) for i in range(35)])
for i in range(5):
    dose(z, HOJE - timedelta(days=i + 1), "23:40")
s = horario()
confere("B: sono curto com remédio para dormir tomado tarde sugere conversar com o médico", any("horario-sono|" in k and "Zolpidem" in c["titulo"] for k, c in s.items()), str(s))
# C
cl._rodar_sugestoes(HOJE) if hasattr(cl, "_rodar_sugestoes") else None
ex._escrever(lambda con: con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, estado, atualizado, criado) VALUES (?,?,?,?,?,?)",
                                     (f"habito|horario-humor|{a}|2026-W40", "consulta", "t", "recusada", "2026-10-01T10:00:00", "2026-10-01T10:00:00")))
s = horario()
confere("C: direção já recusada (mesmo meses antes) não volta, e a outra direção segue", not any("horario-humor|" in k for k in s) and any("horario-sono|" in k for k in s), str(s))
ex._escrever(lambda con: con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, estado, atualizado, criado) VALUES (?,?,?,?,?,?)",
                                     (f"habito|horario-sono|{z}|2026-W47", "consulta", "t", "aberta", "2026-11-25T10:00:00", "2026-11-25T10:00:00")))
confere("C: direção ainda em aberto há menos de 56 dias não é repetida", not any("horario-sono|" in k for k in horario()))
# texto sem a palavra dose e contexto único para a IA
op = [o for o in rem.opcoes(HOJE) if o["chave"] == x][0]
confere("texto da tomada em horas, sem a palavra dose", rem.texto_horas(["06:00", "14:30"]) == "tomado às 06h e 14h30" and "dose" not in op["tomado_texto"], op["tomado_texto"])
import studio_contexto_saude as ctx  # noqa: E402
c = ctx.dados(HOJE)
confere("contexto único traz remédios com hora, humor por período, sono e histórico de sugestões",
        any(r["remedio"] == "Sertralina" and r["tomado_nos_ultimos_14_dias"] for r in c["remedios"]) and c["humor"]["media_por_periodo_do_dia_em_14_dias"]["tarde"]["registros"] >= 3
        and "sono" in c and any(h["situacao"] == "recusada pela pessoa" for h in c["historico_de_sugestoes"]), str(c)[:300])
ex._escrever(lambda con: con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, estado, atualizado, criado) VALUES (?,?,?,?,?,?)",
                                     ("habito|x|1", "consulta", "Conversar com o médico sobre o horário de Sertralina", "recusada", "2026-09-01T10:00:00", "2026-09-01T10:00:00")))
confere("IA: título parecido com o recusado é barrado", not ctx.filtrar_sugestao({"titulo": "Perguntar ao médico sobre mudar o horário da Sertralina"}))
confere("IA: assunto diferente passa", ctx.filtrar_sugestao({"titulo": "Caminhada de 20 minutos pela manhã"}))
import studio_conclusoes as conc  # noqa: E402
confere("IA: o contexto sozinho já basta para a camada de conclusões rodar", conc._tem_contexto(HOJE))
import json as _json  # noqa: E402
txt = cl._fatos_para_modelo(cl._fatos(HOJE), [])
confere("a revisão por IA recebe o contexto da pessoa com o histórico", "contexto_da_pessoa" in txt and "historico_de_sugestoes" in txt)
confere("o pedido da camada de conclusões leva o CONTEXTO e permite citá-lo como base", "CONTEXTO" in conc._dados_do_modelo({"exames": [], "series": [], "perfil": [], "documentos": {}}, [])[0] and "ctx:humor" in conc._dados_do_modelo({"exames": [], "series": [], "perfil": [], "documentos": {}}, [])[1])
import studio_painel_saude as _ps  # noqa: E402
confere("o Perguntar recebe os registros e o histórico de sugestões", "historico_de_sugestoes" in _ps.contexto_saude() and "recusado" in _ps.SISTEMA_SAUDE)
print("falhas:", falhas)
_sys.exit(1 if falhas else 0)

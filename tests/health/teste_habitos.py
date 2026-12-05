#!/usr/bin/env python3
"""Sugestões periódicas de hábitos (sono, caminhada, exercício, recuperação, hidratação) e os avisos por notificação: só com dado real, uma por semana,
pausa depois de recusar, lembrete na semana útil, notificação com conteúdo e limitada, avisos de documentos e de ausência. Dados FICTÍCIOS."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="studio-habitos-"))
os.environ.update({"STUDIO_DB_DIR": str(TMP / "banco"), "STUDIO_EXAMES_DIR": str(TMP / "health"), "STUDIO_EXAMES_LLM": "0"})
import studio_clinico as cl  # noqa: E402
import studio_exames as ex  # noqa: E402
import studio_saude_rotina as rot  # noqa: E402

falhas = 0


def confere(nome, cond, detalhe=""):
    global falhas
    print(("ok   " if cond else "FALHOU ") + nome + ("" if cond else f"  -> {detalhe}"))
    falhas += 0 if cond else 1


HOJE = date(2026, 12, 4)   # sexta-feira


def dado(metrica, valores):
    """valores: do dia mais antigo ao mais recente, terminando em ontem."""
    for i, v in enumerate(valores):
        dia = (HOJE - timedelta(days=len(valores) - i)).isoformat()
        ex._escrever(lambda con, dia=dia, v=v: con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, atualizado) VALUES (?,?,?,'x')", (dia, metrica, v)))


def estender(metrica, de, ate, valor):
    d = de
    while d <= ate:
        ex._escrever(lambda con, d=d: con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, atualizado) VALUES (?,?,?,'x')", (d.isoformat(), metrica, valor)))
        d += timedelta(days=1)


def chaves():
    return {c["chave"]: c for c in cl._regras(cl._fatos(HOJE), HOJE)}


confere("sem dado nenhum: nenhuma sugestão de hábito", not [k for k in chaves() if k.startswith("habito|")])

dado("sono_total", [450] * 21 + [330, 340, 335, 320, 345, 330, 340])   # normal de 7h30, última semana em 5h35
dado("passos", [9000] * 21 + [2500, 3000, 2800, 3200, 2600, 2900, 3100])
dado("x:time_in_daylight", [60] * 21 + [10, 15, 12, 8, 14, 9, 11])
c = chaves()
sono, cam = c.get("habito|sono|2026-W49"), c.get("habito|caminhada|2026-W49")
confere("sono curto na semana gera 'dormir mais cedo' com o dado real", sono and sono["tipo"] == "habito" and "5h" in sono["motivo"] and "7h30" in sono["motivo"] and sono["acao"] == "dormir mais cedo", sono)
confere("poucos passos gera caminhada, citando a luz do dia baixa", cam and "2.871" in cam["motivo"] and "luz natural" in cam["motivo"], cam)
confere("o texto não é diagnóstico nem fala de remédio", all(cl._seguro(x["titulo"] + " " + x["motivo"]) for x in (sono, cam)))

# semana normal: não sugere
ex._escrever(lambda con: con.execute("DELETE FROM saude_diaria"))
dado("sono_total", [450] * 28)
dado("passos", [9000] * 28)
confere("dados normais: nenhuma sugestão de hábito", not [k for k in chaves() if k.startswith("habito|")])
# poucos dias com dado: não sugere
ex._escrever(lambda con: con.execute("DELETE FROM saude_diaria"))
dado("sono_total", [330, 340])
confere("menos de 4 dias com dado: não sugere", not [k for k in chaves() if k.startswith("habito|")])

# guardar, aceitar com lembrete na semana útil, pausa depois de recusar
ex._escrever(lambda con: con.execute("DELETE FROM saude_diaria"))
dado("sono_total", [450] * 21 + [330, 340, 335, 320, 345, 330, 340])
dado("passos", [9000] * 21 + [2500, 3000, 2800, 3200, 2600, 2900, 3100])
r = cl.atualizar(HOJE, com_modelo=False)
confere("atualizar guarda as sugestões de hábito", r["novas"] == 2 and all(s["tipo"] == "habito" for s in cl.listar(hoje=HOJE)), r)
confere("atualizar de novo na mesma semana não duplica", cl.atualizar(HOJE, com_modelo=False)["novas"] == 0)
sid = next(s["id"] for s in cl.listar(hoje=HOJE) if s["chave"].startswith("habito|sono"))
p = cl.preparar_aceite(sid, HOJE)
confere("aceitar vira lembrete às 21h, sem pedir data, só com a ação no título", p["destino"] == "lembrete" and p["hora"] == "21:00" and p["titulo"] == "Studio Health: dormir mais cedo"
        and "5h" not in p["titulo"], p)
sab = date(2026, 12, 5)
confere("lembrete de sábado ou domingo vai para a segunda; feriado também", cl.proximo_dia_util(sab) == date(2026, 12, 7) and cl.proximo_dia_util(date(2026, 12, 25)) == date(2026, 12, 28)
        and cl.proximo_dia_util(date(2026, 12, 4)) == date(2026, 12, 4))
cam_id = next(s["id"] for s in cl.listar(hoje=HOJE) if s["chave"].startswith("habito|caminhada"))
cl.recusar(cam_id)
proxima = date(2026, 12, 11)   # semana seguinte
f = cl._fatos(proxima)
estender("passos", date(2026, 12, 4), date(2026, 12, 10), 2800)
estender("sono_total", date(2026, 12, 4), date(2026, 12, 10), 335)
chv = {c["chave"] for c in cl._regras(f, proxima)}
confere("hábito recusado não volta por 28 dias", not any(k.startswith("habito|caminhada") for k in chv), chv)
confere("o hábito não recusado volta na semana seguinte com chave nova", any(k.startswith("habito|sono|2026-W50") for k in chv), chv)
cl.atualizar(proxima, com_modelo=False)
confere("a sugestão da semana anterior que não vale mais sai da lista sem contar como recusa", sid not in [s["id"] for s in cl.listar(hoje=proxima)])

# legado: pergunta antiga some da lista
ex._escrever(lambda con: con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, motivo, quando, origem, estado) VALUES ('antiga|1','pergunta','Antiga','m','','modelo','aberta')"))
cl.atualizar(proxima, com_modelo=False)
confere("pergunta de antes é encerrada", all(s["tipo"] != "pergunta" for s in cl.listar(hoje=proxima)))

# rotina diária: notifica uma vez, com intervalo mínimo e sem conteúdo
ex._escrever(lambda con: (con.execute("DELETE FROM sugestoes_saude"), con.execute("DELETE FROM perfil_ajustes")))
enviadas = []
rot.notificar.enviar = lambda payload, pessoa=None: (enviadas.append(payload) or True)
r1 = rot.sugestoes_do_dia(HOJE.isoformat())
confere("a rotina procura e avisa pelo app quando há sugestão nova", r1["feito"] and r1["novas"] == 2 and r1["avisou"] and len(enviadas) == 1, r1)
confere("o aviso traz as sugestões e o toque abre Sugestões", "2 sugestões" in enviadas[0]["title"] and "Dormir mais cedo" in enviadas[0]["body"] and enviadas[0]["destino"] == "sugestoes", enviadas[0])
confere("na mesma data não procura de novo", rot.sugestoes_do_dia(HOJE.isoformat())["feito"] is False)
ex._escrever(lambda con: con.execute("DELETE FROM sugestoes_saude"))
r2 = rot.sugestoes_do_dia((HOJE + timedelta(days=1)).isoformat())
confere("dentro de 3 dias não avisa de novo, mesmo com sugestão nova", r2["feito"] and not r2["avisou"] and len(enviadas) == 1, r2)
ex._escrever(lambda con: con.execute("DELETE FROM sugestoes_saude"))
estender("sono_total", date(2026, 12, 11), date(2026, 12, 14), 335)
r3 = rot.sugestoes_do_dia((HOJE + timedelta(days=10)).isoformat())
confere("depois do intervalo volta a avisar", r3["avisou"] and len(enviadas) == 2, r3)
import studio_clinico as _cl  # noqa: E402
_at, _li = _cl.atualizar, _cl.listar
_cl.atualizar = lambda *a, **k: {"novas": 1}
_cl.listar = lambda *a, **k: [{"id": 77, "titulo": "Consulta de retorno", "motivo": "Retorno indicado no documento."}]
_cl._definir_ajuste("sugestoes_procuradas", ""); _cl._definir_ajuste("sugestoes_avisada", "")
rot.sugestoes_do_dia((HOJE + timedelta(days=30)).isoformat())
confere("com uma só sugestão o toque abre a própria sugestão", enviadas[-1]["destino"] == "sugestao:77", enviadas[-1])
_cl.atualizar, _cl.listar = _at, _li
confere("antes das 8h a rotina não roda", rot.rodar_sugestoes(datetime(2026, 12, 20, 6, 0)) == {})

# novos sinais: exercício, recuperação (pulso e variabilidade) e hidratação
ex._escrever(lambda con: (con.execute("DELETE FROM sugestoes_saude"), con.execute("DELETE FROM saude_diaria")))
dado("x:apple_exercise_time", [5, 8, 6, 4, 7, 5, 6])
dado("fc_repouso", [55] * 21 + [61, 62, 60, 61, 63, 60, 62])
c = chaves()
confere("pouco exercício gera atividade física", c.get("habito|exercicio|2026-W49", {}).get("acao") == "fazer atividade física", list(c))
confere("pulso em repouso acima do normal gera dia de descanso", "habito|recuperacao|2026-W49" in c and "61" in c["habito|recuperacao|2026-W49"]["motivo"], c.get("habito|recuperacao|2026-W49"))
ex._escrever(lambda con: con.execute("DELETE FROM saude_diaria"))
dado("x:apple_exercise_time", [60, 70, 65, 55, 60, 62, 58])
dado("hrv", [60] * 21 + [40, 42, 41, 39, 43, 40, 41])
c = chaves()
confere("muito exercício gera reforço de hidratação", c.get("habito|hidratacao|2026-W49", {}).get("acao") == "beber água", list(c))
confere("variabilidade baixa também gera descanso", "habito|recuperacao|2026-W49" in c, list(c))
confere("o texto não é diagnóstico", all(cl._seguro(x["titulo"] + " " + x["motivo"]) for k, x in c.items() if k.startswith("habito|")))

# avisos de presença: documentos aguardando conferência e ausência
ex._escrever(lambda con: (con.execute("DELETE FROM perfil_ajustes"), con.execute("DELETE FROM sugestoes_saude")))
enviadas.clear()
agora = datetime(2026, 12, 4, 10, 0)
confere("sem documento e sem registro de acesso, nada a avisar", rot.presenca_do_dia(agora) == {} and not enviadas)
ex._escrever(lambda con: con.execute("INSERT INTO documentos_saude (hash, tipo, arquivo, estado, criado, atualizado) VALUES ('h1','receita','a.pdf','pendente','2026-12-02T09:00:00','2026-12-02T09:00:00')"))
r = rot.presenca_do_dia(agora)
confere("documento aguardando conferência avisa, e o toque abre Documentos", r.get("documentos") == 1 and enviadas[-1]["destino"] == "documentos" and "conferência" in enviadas[-1]["title"], (r, enviadas))
confere("não repete o aviso de documentos dentro de 2 dias", rot.presenca_do_dia(agora + timedelta(hours=5)) == {} and len(enviadas) == 1)
confere("fora do horário diurno nada é enviado", rot.presenca_do_dia(datetime(2026, 12, 9, 22, 0)) == {})
cl.registrar_acesso(datetime(2026, 12, 4, 9, 0))
cl.registrar_acesso(datetime(2026, 12, 4, 9, 5))
confere("o acesso é gravado no máximo a cada 10 minutos", cl._ajuste("app_ultimo_acesso") == "2026-12-04T09:00:00")
confere("recém-aberto: sem aviso de ausência", "ausencia" not in rot.presenca_do_dia(datetime(2026, 12, 6, 10, 0)))
r = rot.presenca_do_dia(datetime(2026, 12, 8, 10, 0))
confere("3 dias sem abrir avisa, com o que espera a pessoa, e leva ao Resumo", r.get("ausencia") == 4 and enviadas[-1]["destino"] == "resumo" and "documento" in enviadas[-1]["body"] and "4 dias" in enviadas[-1]["title"], (r, enviadas[-1]))
confere("a ausência não é avisada de novo dentro de 4 dias", "ausencia" not in rot.presenca_do_dia(datetime(2026, 12, 10, 10, 0)))
confere("depois do intervalo volta a avisar", rot.presenca_do_dia(datetime(2026, 12, 12, 10, 0)).get("ausencia") == 8)

# ----- água e alimentação: do app Saúde ou do registro da própria pessoa
import studio_alimentacao as alim
confere("sem registro de água nem de alimentação: nenhuma sugestão desses hábitos", not any(k.startswith(("habito|agua|", "habito|alimentacao|")) for k in chaves()))
dado("x:dietary_water", [900, 1100, 800, 1000, 1200, 900, 1000])
a1 = chaves().get("habito|agua|2026-W49")
confere("água do app Saúde abaixo de 1,5 L gera 'beber mais água' com a média real", a1 and "1,0 L" in a1["motivo"] and a1["acao"] == "beber água", a1)
for i in range(1, 8):
    alim.registrar("agua", 8, (HOJE - timedelta(days=i)).isoformat(), HOJE)    # 2 L por dia anotados à mão: o maior valor vale
confere("o registro da pessoa com água suficiente tira a sugestão", "habito|agua|2026-W49" not in chaves())
for i in range(1, 7):
    alim.registrar("frutas", 1, (HOJE - timedelta(days=i)).isoformat(), HOJE)
    alim.registrar("legumes", 1, (HOJE - timedelta(days=i)).isoformat(), HOJE)
c1 = chaves().get("habito|alimentacao|2026-W49")
confere("poucas frutas e legumes anotados geram o hábito, com a média real e sem diagnóstico", c1 and "2,0 porções" in c1["motivo"] and cl._seguro(c1["titulo"] + c1["motivo"]), c1)
for i in range(1, 7):
    alim.registrar("legumes", 4, (HOJE - timedelta(days=i)).isoformat(), HOJE)
confere("com frutas e legumes suficientes a sugestão deixa de existir", "habito|alimentacao|2026-W49" not in chaves())
for i in range(1, 6):
    alim.registrar("integrais", 1, (HOJE - timedelta(days=i)).isoformat(), HOJE)
f1 = chaves().get("habito|fibras|2026-W49")
confere("poucos alimentos integrais anotados geram o hábito de fibras, com a média real", f1 and "1,0 porções" in f1["motivo"] and cl._seguro(f1["titulo"] + f1["motivo"]), f1)
for i in range(1, 6):
    alim.registrar("integrais", 3, (HOJE - timedelta(days=i)).isoformat(), HOJE)
confere("com integrais suficientes a sugestão de fibras deixa de existir", "habito|fibras|2026-W49" not in chaves())
for ruim, msg in (("frutas", "grupo"), ("outro", "inválido")):
    try:
        alim.registrar(ruim, 99, "", HOJE)
        ok = False
    except alim.ErroAlimentacao:
        ok = True
    confere(f"registro inválido é recusado ({ruim})", ok)
try:
    alim.registrar("agua", 3, "2026-11-01", HOJE)
    ok = False
except alim.ErroAlimentacao:
    ok = True
confere("dia muito antigo ou futuro é recusado", ok)
confere("a semana traz sete dias", len(alim.semana(HOJE)) == 7)

print("TUDO OK" if not falhas else f"{falhas} falha(s).")
raise SystemExit(1 if falhas else 0)

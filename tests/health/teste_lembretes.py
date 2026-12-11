#!/usr/bin/env python3
"""Lembretes do Studio Health (studio_lembretes): configuração por tipo, notificações dos próximos dias com contagem n/N só no humor,
remédio tomado e leitura já feita sem aviso, humor com várias leituras por dia e a página de Ajustes."""
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
os.environ["STUDIO_DB_DIR"] = tempfile.mkdtemp()
import studio_banco as banco  # noqa: E402
banco.DB_DIR = Path(os.environ["STUDIO_DB_DIR"])
import studio_lembretes as lem  # noqa: E402
import studio_remedios as rem  # noqa: E402
import studio_humor as humor  # noqa: E402
import studio_painel_saude as painel  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("OK   " if ok else "FALHA"), nome, "" if ok else extra)
    falhas += 0 if ok else 1


def erra(f, *a, **k):
    try:
        f(*a, **k)
    except lem.ErroLembretes:
        return True
    return False


banco.iniciar()
r = rem.adicionar("Vitamina D")
chave = r["chave"]
confere("lista tem humor e o remédio, ambos desligados", {(i["tipo"], i["ativo"]) for i in lem.listar()} == {("humor", False), ("remedio", False), ("agua", False), ("frutas", False), ("legumes", False)})
confere("ciclo e pré-natal só aparecem para quem tem no perfil, e a recusa vale para os demais", erra(lem.definir, "ciclo", "", True, ["09:00"]) and erra(lem.definir, "prenatal", "", True, ["09:00"]))
confere("recusa tipo, horário, remédio e ligar sem horário", erra(lem.definir, "naoexiste") and erra(lem.definir, "humor", "", True, ["25:00"]) and erra(lem.definir, "remedio", "naoexiste", True, ["08:00"]) and erra(lem.definir, "humor", "", True, []))
confere("limite de horários por dia", erra(lem.definir, "humor", "", True, ["06:00", "07:00", "08:00", "09:00", "10:00", "11:00"]))
lem.definir("humor", "", True, ["20:00", "08:00", "14:00"], "0123456")
lem.definir("remedio", chave, True, ["08:30"], "0123456", mostrar_nome=True)
manha = datetime(2026, 12, 21, 7, 0)   # segunda-feira
p = lem.proximos(manha, dias=1)
humores = [x for x in p if x["tipo"] == "humor"]
confere("humor: três avisos com contagem 1/3, 2/3 e 3/3 em ordem de horário", [x["hora"] for x in humores] == ["08:00", "14:00", "20:00"] and [x["corpo"].endswith(f"Registro {n}/3.") for n, x in enumerate(humores, start=1)] == [True] * 3)
rm = [x for x in p if x["tipo"] == "remedio"][0]
confere("remédio: nome e hora no texto, sem contagem", "Vitamina D" in rm["corpo"] and "8h30" in rm["corpo"] and "/" not in rm["corpo"].replace("Lembrete", ""))
lem.definir("remedio", chave, True, ["08:30"], "0123456", mostrar_nome=False)
confere("nome do remédio some quando a pessoa pede", "Vitamina D" not in [x for x in lem.proximos(manha, 1) if x["tipo"] == "remedio"][0]["corpo"])
lem.definir("humor", "", True, ["09:00"], "0123456")
confere("com um só horário não há contagem", "/" not in [x for x in lem.proximos(manha, 1) if x["tipo"] == "humor"][0]["corpo"])
lem.definir("humor", "", True, ["08:00", "14:00", "20:00"], "0123456")
rem.marcar(chave, True, "2026-12-21", date(2026, 12, 21))
confere("remédio já tomado hoje não gera aviso hoje, mas amanhã sim", not [x for x in lem.proximos(manha, 1) if x["tipo"] == "remedio"] and [x for x in lem.proximos(manha, 2) if x["tipo"] == "remedio"])
humor.registrar(4, "2026-12-21", hoje=date(2026, 12, 21), acrescentar=True)
confere("uma leitura feita pula o 1/3 de hoje", [x["n"] for x in lem.proximos(manha, 1) if x["tipo"] == "humor"] == [2, 3])
humor.registrar(2, "2026-12-21", hoje=date(2026, 12, 21), acrescentar=True)
humor.registrar(5, "2026-12-21", hoje=date(2026, 12, 21), acrescentar=True)
confere("a nota do dia é a média das leituras", humor.do_dia("2026-12-21") == 4 and humor.leituras_do_dia("2026-12-21") == 3)
humor.registrar(3, "2026-12-21", hoje=date(2026, 12, 21))
confere("registro sem acrescentar substitui o dia inteiro", humor.do_dia("2026-12-21") == 3 and humor.leituras_do_dia("2026-12-21") == 1)
lem.definir("humor", "", True, ["08:00"], "01")   # só segunda e terça
confere("dias da semana: quarta fica de fora", not [x for x in lem.proximos(datetime(2026, 12, 23, 6, 0), 1) if x["tipo"] == "humor"])
confere("passou do horário, o aviso de hoje não é gerado", not [x for x in lem.proximos(datetime(2026, 12, 21, 23, 0), 1) if x["tipo"] == "humor"])
html = painel.pg_lembretes({"_csrf": ["x"]})[1]
confere("página de Ajustes: grupo por lembrete, horários com campo de hora, dias e opção de nome", "<legend>Vitamina D</legend>" in html and 'type="time"' in html and "Mostrar o nome do remédio" in html and "Segunda" in html)
volta, aviso = painel.acao_clinica("/lembretes/salvar", {"tipo": "humor", "alvo": "", "maximo": "3", "ativo": "1", "h1": "07:30", "h2": "21:00", "d0": "1", "d3": "1"}, True)
salvo = [i for i in lem.listar() if i["tipo"] == "humor"][0]
confere("formulário da web salva horários e dias", volta == "/lembretes" and aviso[0] == "ok" and salvo["horarios"] == ["07:30", "21:00"] and salvo["dias"] == "03" and salvo["ativo"])
volta, aviso = painel.acao_clinica("/lembretes/salvar", {"tipo": "humor", "alvo": "", "maximo": "3", "ativo": "1"}, True)
confere("formulário sem horário volta com aviso de erro, sem página de erro", aviso[0] == "erro")
print("falhas:", falhas)
sys.exit(1 if falhas else 0)

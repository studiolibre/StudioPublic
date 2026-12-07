#!/usr/bin/env python3
"""Perfil de saúde (studio_perfil): regras por sexo, ficha do aparelho, ciclo menstrual e sugestões que nascem do perfil."""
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
import studio_perfil as pf  # noqa: E402
import studio_clinico as clinico  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("OK   " if ok else "FALHA"), nome, "" if ok else extra)
    falhas += 0 if ok else 1


def erra(f, *a):
    try:
        f(*a)
    except pf.ErroPerfil:
        return True
    return False


banco.iniciar()
hoje = date(2026, 12, 20)
p = pf.ler()
confere("começa sem sexo, sem ciclo e sem a caixa de gestação", p["sexo"] == "nao_informado" and not pf.ciclo_ativo(p) and pf.opcoes(p)["mostrar_caixa_ciclo"])
confere("sem ciclo ativo não aceita fluxo", erra(pf.registrar_fluxo, "", 2, hoje))
pf.definir("ciclo", "1")
confere("'prefiro não informar' com a caixa marcada liga o ciclo e a gestação", pf.ciclo_ativo())
pf.definir("sexo", "masculino")
p = pf.ler()
confere("masculino: sem caixa, sem ciclo, sem gestação, sem climatério", not pf.ciclo_ativo(p) and not pf.opcoes(p)["mostrar_caixa_ciclo"] and p["gestacao"] == "nao" and "climaterio" not in [f["valor"] for f in pf.opcoes(p)["fases"]] and "andropausa" in [f["valor"] for f in pf.opcoes(p)["fases"]])
confere("masculino recusa climatério e ciclo", erra(pf.definir, "fase", "menopausa") and erra(pf.definir, "ciclo", "1"))
pf.definir("sexo", "feminino")
p = pf.ler()
confere("feminino: ciclo automático, sem caixa, com gestação e sem andropausa", pf.ciclo_ativo(p) and not pf.opcoes(p)["mostrar_caixa_ciclo"] and "andropausa" not in [f["valor"] for f in pf.opcoes(p)["fases"]])
fm = lambda sx: [f["valor"] for f in pf.opcoes({**pf.ler(), "sexo": sx})["fases"]]
confere("fases por sexo: compartilhadas para todos, específicas só do sexo", {"nenhuma", "adulto_jovem", "meia_idade", "terceira_idade", "planejando", "terapia_hormonal", "paternidade_recente", "andropausa"} <= set(fm("masculino")) and not {"climaterio", "menopausa", "pos_menopausa", "pos_parto", "gestante", "amamentando"} & set(fm("masculino")) and {"gestante", "amamentando", "pos_parto", "climaterio", "menopausa", "pos_menopausa", "planejando", "terapia_hormonal", "adulto_jovem"} <= set(fm("feminino")) and not {"andropausa", "paternidade_recente"} & set(fm("feminino")) and set(fm("nao_informado")) == {f[0] for f in pf.FASES})
confere("fase pós-menopausa e pós-parto aceitas no feminino e recusadas no masculino", not erra(pf.definir, "fase", "pos_menopausa") and not erra(pf.definir, "fase", "pos_parto"))
pf.definir("fase", "nenhuma")
confere("atividade sexual tem variações e recusa valor fora da lista", not erra(pf.definir, "atividade", "fixa") and not erra(pf.definir, "atividade", "varias") and erra(pf.definir, "atividade", "talvez") and not erra(pf.definir, "atividade", "assexual") and erra(pf.definir, "atividade", "sim"))
pf.definir("atividade", "nao_informado")
pf.definir("nome", "  Maria   da Silva ")
confere("nome do perfil é gravado sem espaços repetidos e não vai ao modelo", pf.ler()["nome"] == "Maria da Silva" and "nome" not in pf.resumo_para_modelo())
pf.definir("nome", "")
confere("valores inválidos são recusados", erra(pf.definir, "sexo", "x") and erra(pf.definir, "nascimento", "2090-01-01") and erra(pf.definir, "campo", "x"))
# ficha do aparelho: preenche o que está vazio; o que a pessoa digitou vale mais
pf.definir("nascimento", "1980-05-10")
r = pf.aplicar_aparelho({"sexo": "masculino", "nascimento": "1990-01-01", "sangue": "O+"})
confere("a ficha do aparelho não troca o que a pessoa preencheu, mas completa o resto", r["sexo"] == "feminino" and r["nascimento"] == "1980-05-10" and r["sangue"] == "O+" and r["aplicados"] == ["sangue"], r)
confere("idade vem do nascimento", pf.idade(hoje=hoje) == 46)
# ciclo: duas menstruações por mês
for ini in ("2026-08-01", "2026-08-25", "2026-09-30", "2026-11-05"):
    d0 = date.fromisoformat(ini)
    for k in range(4):
        pf.registrar_fluxo((d0 + timedelta(days=k)).isoformat(), 2, hoje)
c = pf.ciclos(hoje)
confere("ciclos: inícios, durações e média", c["inicios"] == ["2026-08-01", "2026-08-25", "2026-09-30", "2026-11-05"] and c["duracoes"] == [24, 36, 36] and c["media"] == 32, c)
confere("previsão do próximo início usa a média", c["proximo_previsto"] == "2026-12-07", c)
f = {"consultas": [], "hoje": hoje.isoformat()}
cs = {x["chave"]: x for x in pf.sugestoes(f, hoje, clinico._cand)}
confere("ciclo muito variável sugere conversar com o ginecologista, com 'Para quê' e sem diagnóstico", any(k.startswith("perfil|ciclo|") for k in cs) and "Para quê" in cs[next(k for k in cs if k.startswith("perfil|ciclo|"))]["motivo"], list(cs))
confere("mulher com 40 anos ou mais e sem consulta no ano recebe a consulta de rotina", "perfil|ginecologia" in cs)
f2 = {"consultas": [{"especialidade": "Ginecologia", "dia": "2026-11-20"}], "hoje": hoje.isoformat()}
confere("consulta recente de ginecologia some com as duas sugestões", not pf.sugestoes(f2, hoje, clinico._cand))
pf.definir("fase", "gestante")
cs = {x["chave"] for x in pf.sugestoes(f, hoje, clinico._cand)}
confere("gestante sem consulta recente: pré-natal, e sem sugestão de ciclo", any(k.startswith("perfil|prenatal|") for k in cs) and not any(k.startswith("perfil|ciclo|") for k in cs), cs)
pf.definir("atividade", "fixa")
rm = pf.resumo_para_modelo(hoje)
confere("resumo do modelo traz o perfil sem data de nascimento", rm["idade"] == 46 and rm["atividade_sexual"] == "Com parceria fixa" and rm["fase_hormonal"] == "Gestante" and "nascimento" not in rm and all(clinico._seguro(str(v)) for v in rm.values()), rm)
pf.remover_fluxo("2026-11-05")
confere("remover um dia de fluxo", "2026-11-05" not in [d["dia"] for d in pf.dias_de_fluxo()])
# tratamento por gênero e sexo biológico (análises e Perguntar)
pf.definir("sexo", "feminino")
pf.definir("genero", "nao_informado")
confere("sem gênero informado não há instrução de tratamento", pf.tratamento() == "")
pf.definir("genero", "mulher")
t = pf.tratamento()
confere("mulher com sexo feminino: feminino e sexo biológico para o corpo", "feminino" in t and "Não comente" not in t, t)
pf.definir("genero", "homem")
t = pf.tratamento()
confere("homem com sexo feminino: trata no masculino, mas ciclo e gestação seguem o sexo biológico, sem comentar a diferença", "masculino" in t.split(".")[0] and "sexo biológico informado é feminino" in t and "ciclo" in t and "Não comente" in t, t)
pf.definir("genero", "nao_binario")
confere("não binário: linguagem neutra", "neutra" in pf.tratamento())
pf.definir("sexo", "nao_informado")
confere("sem sexo biológico não presume ciclo pela identidade", "não presuma" in pf.tratamento())
import studio_analista_saude as _an  # noqa: E402
confere("o analista recebe o tratamento", "neutra" in _an._tratamento_da_pessoa())
print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
raise SystemExit(1 if falhas else 0)

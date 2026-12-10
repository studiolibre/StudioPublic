#!/usr/bin/env python3
"""Remédio tomado (studio_remedios): opções vindas das receitas, cadastro manual sem receita, marcação por dia, regra de esquecimento e contexto do modelo."""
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
import studio_remedios as rem  # noqa: E402
import studio_habitos as habitos  # noqa: E402
import studio_clinico as clinico  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("OK   " if ok else "FALHA"), nome, "" if ok else extra)
    falhas += 0 if ok else 1


def erra(f, *a):
    try:
        f(*a)
    except rem.ErroRemedios:
        return True
    return False


banco.iniciar()
hoje = date(2026, 12, 20)
con = banco.conectar()
con.execute("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, duracao, prescritor, validade, quantidade) VALUES (1,'2026-11-10','Losartana (losartana potássica)','50 mg','1 comprimido de 12 em 12 horas','','Dr. Exemplo','','30')")
con.execute("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, duracao, prescritor, validade, quantidade) VALUES (2,'2026-12-01','Dipirona','1 g','1 comprimido se dor','','Dr. Exemplo','','10')")
con.execute("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, duracao, prescritor, validade, quantidade) VALUES (3,'2024-01-01','Remedio Antigo','1 mg','1 por dia','','Dr. Exemplo','','10')")
con.commit()
con.close()
o = rem.opcoes(hoje)
confere("opções vêm das receitas dos últimos 12 meses, sem as antigas", {x["nome"] for x in o} == {"Losartana (losartana potássica)", "Dipirona"} and all(x["origem"] == "receita" for x in o), o)
confere("cada opção mostra a data da receita", any(x["detalhe"] == "receita de 10/11/2026" for x in o))
r = rem.adicionar("Creatina")
confere("cadastro manual sem receita entra nas opções na hora", any(x["nome"] == "Creatina" and x["origem"] == "manual" for x in rem.opcoes(hoje)) and r["chave"] == "creatina")
confere("recusa vazio, duplicado e nome com marcação", erra(rem.adicionar, "") and erra(rem.adicionar, "creatina") and erra(rem.adicionar, "<b>x</b>") and erra(rem.adicionar, "Losartana"))
rem.marcar("creatina", True, "", hoje)
confere("marcar hoje aparece como tomado", [x for x in rem.opcoes(hoje) if x["chave"] == "creatina"][0]["tomado"])
rem.marcar("creatina", False, "", hoje)
confere("desmarcar remove o registro", not [x for x in rem.opcoes(hoje) if x["chave"] == "creatina"][0]["tomado"])
confere("recusa dia futuro, dia antigo e remédio fora da lista", erra(rem.marcar, "creatina", True, "2026-12-21", hoje) and erra(rem.marcar, "creatina", True, "2026-12-01", hoje) and erra(rem.marcar, "inexistente", True, "", hoje))
# regra de esquecimento: losartana (uso contínuo) tomada em 1 de 6 dias com registro; dipirona (se dor) nunca gera
for i in range(1, 7):
    d = (hoje - timedelta(days=i)).isoformat()
    rem.marcar("creatina", True, d, hoje)
rem.marcar("losartana", True, (hoje - timedelta(days=1)).isoformat(), hoje)
cands = habitos.sugestoes({"habitos_recusados": []}, hoje, clinico._cand)
h = [c for c in cands if c["chave"].startswith("habito|remedio|")]
confere("remédio contínuo pouco marcado gera conferência com 'Para quê', sem dose nem diagnóstico", len(h) == 1 and "losartana" in h[0]["chave"] and "Para quê" in h[0]["motivo"] and clinico._seguro(h[0]["titulo"] + h[0]["motivo"]), h)
confere("remédio 'se dor' nunca gera sugestão de esquecimento", not any("dipirona" in c["chave"] for c in cands))
for i in range(1, 7):
    rem.marcar("losartana", True, (hoje - timedelta(days=i)).isoformat(), hoje)
cands = habitos.sugestoes({"habitos_recusados": []}, hoje, clinico._cand)
confere("com tomadas em dia a sugestão deixa de existir", not [c for c in cands if c["chave"].startswith("habito|remedio|")])
rs = rem.resumo_para_modelo(hoje)
confere("o resumo para o modelo traz nome, origem e dias com tomada, sem dose", any(x["remedio"] == "Creatina" and x["origem"] == "manual" and x["dias_com_tomada_em_14"] == 6 for x in rs) and all(set(x) == {"remedio", "origem", "dias_com_tomada_em_14"} for x in rs), rs)
mid = [x for x in rem.opcoes(hoje) if x["chave"] == "creatina"][0]["id"]
rem.remover(mid)
confere("remover o manual tira da lista e apaga as tomadas; receita não se remove aqui", not any(x["chave"] == "creatina" for x in rem.opcoes(hoje)) and erra(rem.remover, 999) and not rem.tomadas_por_dia("2026-01-01").get("creatina"))

# cruzamento com o que veio do app Saúde: receita sem registro, coletado sem receita e dose prevista sem registro por extenso
con = banco.conectar()
for i, (tit, txt, dia) in enumerate([("Losartana", "Tomado count", "2026-12-18"), ("Losartana", "Ignorado count", "2026-12-17"), ("Sertralina", "Não Interagido count", "2026-12-19")]):
    con.execute("INSERT INTO saude_eventos (id, tipo, dia, inicio, titulo, valor, texto, extra, atualizado) VALUES (?, 'medicamento', ?, ?, ?, NULL, ?, '{}', '')", (f"M{i}", dia, dia + "T08:00:00-03:00", tit, txt))
con.commit()
con.close()
rel = rem.relatorio_medicamentos(30, hoje)
confere("cruzamento: receita com doses do app Saúde mostra tomadas e ignoradas", "Losartana" in rel and "1 tomada(s), 1 ignorada(s)" in rel, rel)
confere("cruzamento: remédio coletado sem receita é dito, e dose sem registro vem por extenso", "Sertralina" in rel and "sem receita no Prontuário" in rel and "sem registro" in rel and "não" not in rel.lower().replace("não há", ""), rel)
confere("cruzamento: receita sem dose registrada diz isso", "Dipirona: receita de 01/12/2026" in rel and "nenhuma dose registrada no período" in rel, rel)
# junção por princípio ativo: nome comercial com parêntese da receita e nome genérico coletado viram um item só
con = banco.conectar()
con.close()
rem.adicionar("Inalação", "procedimento", "", "2 vezes ao dia")
rem.adicionar("Vitamina D", "suplemento", "2000 UI", "1 vez ao dia")
li = rem.lista_completa(30, hoje)
confere("itens manuais guardam tipo, dose e frequência", any(x["nome"] == "Inalação" and x["tipo"] == "procedimento" and "2 vezes ao dia" in x["detalhe"] for x in li) and any(x["nome"] == "Vitamina D" and "2000 UI" in x["detalhe"] for x in li), li)
confere("cada item aparece uma vez só na lista completa", len({x["chave"] for x in li}) == len(li), [x["chave"] for x in li])
confere("tipo inválido e símbolos são recusados", erra(rem.adicionar, "Chá", "xarope") and erra(rem.adicionar, "A<b>", "medicamento"))
print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
raise SystemExit(1 if falhas else 0)

#!/usr/bin/env python3
"""Conclusões do Studio Health: exame fora da faixa vira sugestão de hábito ou consulta (regras de conduta), a evolução entra no texto, séries do aparelho viram
achados e a camada de IA só aceita sugestão ligada a achado real, sem texto proibido, e só roda quando os achados mudam. Dados FICTÍCIOS."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "CLAUDE.md").exists())
_sys.path.insert(0, str(RAIZ))
import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="studio-conclusoes-"))
os.environ.update({"STUDIO_DB_DIR": str(TMP / "banco"), "STUDIO_EXAMES_DIR": str(TMP / "health"), "STUDIO_EXAMES_LLM": "1", "STUDIO_NUVEM": "0"})
import studio_clinico as cl  # noqa: E402
import studio_conclusoes as co  # noqa: E402
import studio_exames as ex  # noqa: E402

falhas = 0


def confere(nome, cond, detalhe=""):
    global falhas
    print(("ok   " if cond else "FALHOU ") + nome + ("" if cond else f"  -> {detalhe}"))
    falhas += 0 if cond else 1


HOJE = date(2026, 12, 5)


import itertools
_ordem = itertools.count(1)


def resultado(chave, nome, dia, valor, lo, hi, un, sinal):
    ex._escrever(lambda con: con.execute(
        "INSERT INTO exames_resultados (documento_id, dia, chave, nome, nome_original, grupo, valor, valor_texto, comparador, unidade, ref_texto, ref_min, ref_max, sinal, catalogado, fonte, ordem) "
        "VALUES (1,?,?,?,?, 'x',?,?, '',?,?,?,?,?,1,'regra',?)", (dia, chave, nome, nome, valor, str(valor), un, f"{lo} a {hi}", lo, hi, sinal, next(_ordem))))


def regras():
    return {c["chave"]: c for c in cl._regras(cl._fatos(HOJE), HOJE)}


confere("sem exames, nenhuma conclusão", not [k for k in regras() if k.startswith("conclusao")])

resultado("ferritina", "Ferritina", "2026-06-10", 20, 30, 300, "ng/mL", "abaixo")
resultado("ferritina", "Ferritina", "2026-11-20", 14, 30, 300, "ng/mL", "abaixo")
resultado("hemoglobina", "Hemoglobina", "2026-11-20", 14.5, 12, 16, "g/dL", "dentro")
resultado("colesterol_ldl", "Colesterol LDL", "2026-11-20", 150, 0, 130, "mg/dL", "acima")
resultado("glicose", "Glicose", "2026-11-20", 62, 70, 99, "mg/dL", "abaixo")
resultado("tsh", "TSH", "2026-11-20", 6.5, 0.4, 4.5, "mIU/L", "acima")
c = regras()
fer = c.get("conclusao|ferritina|2026-11-20")
confere("ferritina baixa vira hábito com alimentos ricos em ferro e vitamina C", fer and fer["tipo"] == "habito" and "ferro" in fer["motivo"] and "vitamina C" in fer["motivo"] and fer["acao"] == "incluir alimentos ricos em ferro", fer)
confere("o texto cita o valor, a referência e que piorou em relação ao anterior", fer and "14 ng/mL" in fer["motivo"] and "30 a 300" in fer["motivo"] and "piorou" in fer["motivo"] and "20" in fer["motivo"], fer)
confere("ferritina que piorou também sugere levar o resultado ao médico", "conclusao-consulta|ferritina|2026-11-20" in c and c["conclusao-consulta|ferritina|2026-11-20"]["tipo"] == "consulta")
confere("exame dentro da faixa não gera nada", not [k for k in c if "hemoglobina" in k])
ldl = c.get("conclusao|colesterol_ldl|2026-11-20")
confere("LDL alto vira hábito de fibras e menos gordura saturada", ldl and "fibras" in ldl["motivo"] and ldl["acao"] == "incluir mais fibras na alimentação", ldl)
confere("glicose baixa só leva ao médico (sem conduta de alimentação)", "conclusao-consulta|glicose|2026-11-20" in c and "conclusao|glicose|2026-11-20" not in c)
confere("TSH alterado leva ao médico", "conclusao-consulta|tsh|2026-11-20" in c)
confere("nenhum texto é diagnóstico, dose nem mexe em remédio", all(cl._seguro(x["titulo"] + " " + x["motivo"]) for k, x in c.items() if k.startswith("conclusao")), [k for k, x in c.items() if k.startswith("conclusao") and not cl._seguro(x["titulo"] + " " + x["motivo"])])

# resultado novo dentro da faixa: a conclusão antiga sai da lista
cl.atualizar(HOJE, com_modelo=False)
confere("as conclusões entram na lista de sugestões abertas", any(s["chave"] == "conclusao|ferritina|2026-11-20" for s in cl.listar(hoje=HOJE)))
resultado("ferritina", "Ferritina", "2026-12-04", 45, 30, 300, "ng/mL", "dentro")
cl.atualizar(HOJE, com_modelo=False)
confere("ferritina de volta à faixa: a sugestão deixa de valer", not any("ferritina" in s["chave"] for s in cl.listar(hoje=HOJE)))

# séries do aparelho viram achados
def dado(metrica, valores):
    for i, v in enumerate(valores):
        dia = (HOJE - timedelta(days=len(valores) - i)).isoformat()
        ex._escrever(lambda con, dia=dia, v=v: con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, atualizado) VALUES (?,?,?,'x')", (dia, metrica, v)))
dado("fc_repouso", [55] * 28 + [63] * 7)
s = co.series_com_variacao(HOJE)
confere("variação de 10% ou mais da média da semana vira achado", s and s[0]["metrica"] == "fc_repouso" and s[0]["variacao_pct"] >= 10, s)

# camada do modelo
pedidos = []
def modelo_falso(prompt, max_tokens=1400):
    pedidos.append(prompt)
    return json.dumps({"sugestoes": [
        {"tipo": "habito", "titulo": "Incluir mais fibras no almoço", "motivo": "O LDL está acima da faixa. Mais fibras ajudam.", "acao": "Incluir mais fibras", "base": ["a1"]},
        {"tipo": "habito", "titulo": "Aumentar a dose do remédio", "motivo": "Aumentar a dose resolve.", "acao": "tomar", "base": ["a1"]},
        {"tipo": "habito", "titulo": "Sem origem", "motivo": "Sem achado de origem.", "acao": "caminhar", "base": ["a99"]},
        {"tipo": "consulta", "titulo": "Levar a variação do pulso ao médico", "motivo": "O pulso em repouso subiu em relação ao seu normal.", "acao": "", "base": ["a3"]},
    ]}, ensure_ascii=False)
ex._modelo = modelo_falso
r = co.com_modelo(HOJE)
chaves = {x["chave"]: x for x in cl.listar(todas=True, hoje=HOJE)}
confere("o modelo recebe os achados numerados", pedidos and '"id": "a1"' in pedidos[0] and "Colesterol LDL" in pedidos[0], pedidos[:1])
confere("sugestão válida do modelo é guardada, com ação em minúsculas", any(k.startswith("modelo|conclusao|incluir-mais-fibras") and x["acao"] == "incluir mais fibras" for k, x in chaves.items()), list(chaves))
confere("sugestão com dose é descartada", not any("dose" in x["titulo"].lower() for x in chaves.values()))
confere("sugestão sem achado de origem é descartada", not any("Sem origem" in x["titulo"] for x in chaves.values()))
confere("consulta ligada a achado de série é aceita", any(x["titulo"].startswith("Levar a variação do pulso") for x in chaves.values()), r)
n = len(pedidos)
r2 = co.com_modelo(HOJE)
confere("com os mesmos achados o modelo não é chamado de novo", len(pedidos) == n and r2["novas"] == 0, r2)
ex._modelo = lambda *a, **k: ""
resultado("ferro_serico", "Ferro sérico", "2026-12-05", 30, 60, 160, "ug/dL", "abaixo")
r3 = co.com_modelo(HOJE)
confere("sem resposta do modelo não grava a assinatura (tenta de novo depois)", r3["motivo"] == "sem resposta do modelo" and cl._ajuste("conclusoes_assinatura") != co._assinatura(co.achados(HOJE)))
# --- documentos: receitas, encaminhamentos, laudos, consultas, pedidos e atestados --------
ex._escrever(lambda con: con.execute("INSERT INTO documentos_saude (hash, tipo, arquivo, estado, criado, atualizado) VALUES ('h9','laudo','l.pdf','pendente','2026-11-10T09:00:00','2026-11-10T09:00:00')"))
did = ex._ler("SELECT id FROM documentos_saude WHERE hash='h9'")[0]["id"]
ex._escrever(lambda con: con.execute("INSERT INTO laudos (documento_id, dia, modalidade, titulo, conclusao) VALUES (?, '2026-11-10', 'ultrassonografia', 'Ultrassonografia de abdome total', 'Esteatose hepática leve.')", (did,)))
ex._escrever(lambda con: con.execute("INSERT INTO receitas (documento_id, dia, medicamento, posologia, duracao, validade) VALUES (?, '2026-11-10', 'Losartana', '1 comprimido por dia', 'uso contínuo', '2027-02-10')", (did,)))
ex._escrever(lambda con: con.execute("INSERT INTO encaminhamentos (documento_id, dia, especialidade, motivo) VALUES (?, '2026-11-10', 'Cardiologia', 'avaliação')", (did,)))
ex._escrever(lambda con: con.execute("INSERT INTO pedidos_exame (documento_id, dia, exame) VALUES (?, '2026-11-10', 'Hemograma completo')", (did,)))
ex._escrever(lambda con: con.execute("INSERT INTO atestados (documento_id, dia, dias, cid_texto) VALUES (?, '2026-11-12', 2, 'Lombalgia')", (did,)))
docs = co.documentos_recentes(HOJE)
confere("os documentos recentes entram nos achados", all(docs[k] for k in ("receitas", "encaminhamentos", "laudos", "pedidos_de_exame", "atestados")), docs)
confere("o laudo traz a conclusão enxuta", docs["laudos"][0]["conclusao"].startswith("Esteatose"), docs["laudos"])
sug = {x["titulo"]: x for x in cl.listar(todas=True, hoje=HOJE)}
cl.guardar(co.laudos_sem_consulta(HOJE, cl._cand))
confere("laudo sem consulta depois dele sugere levar ao médico", any("Ultrassonografia de abdome" in t and x["tipo"] == "consulta" for t, x in {x["titulo"]: x for x in cl.listar(todas=True, hoje=HOJE)}.items()))
ex._escrever(lambda con: con.execute("INSERT INTO consultas (documento_id, dia, especialidade) VALUES (0, '2026-11-20', 'Clínica geral')"))
confere("com consulta depois do laudo, a sugestão não nasce", not co.laudos_sem_consulta(HOJE, cl._cand))
pedidos.clear()
ex._modelo = lambda prompt, max_tokens=1400: (pedidos.append(prompt) or json.dumps({"sugestoes": [
    {"tipo": "consulta", "titulo": "Conversar com o médico sobre o laudo do abdome", "motivo": "O laudo cita esteatose leve e há remédio de uso contínuo.", "acao": "", "base": ["a6"]}]}, ensure_ascii=False))
r4 = co.com_modelo(HOJE, forcar=True)
confere("o modelo recebe o histórico de documentos", pedidos and "HISTORICO" in pedidos[0] and "Losartana" in pedidos[0] and "Esteatose" in pedidos[0], pedidos[:1])
confere("sugestão baseada em documento é guardada", r4["novas"] == 1, r4)
ex._modelo = lambda *a, **k: ""

os.environ["STUDIO_EXAMES_LLM_DESLIGADO"] = "1"
ex.USAR_MODELO = False
confere("modelo desligado: nada é pedido", co.com_modelo(HOJE, forcar=True)["motivo"] == "modelo desligado")

print("TUDO OK" if not falhas else f"{falhas} falha(s).")
raise SystemExit(1 if falhas else 0)

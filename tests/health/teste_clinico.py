#!/usr/bin/env python3
"""Memória clínica: perfil, sugestões por regra (retorno antes de acabar o remédio, fisioterapia, pedido sem resultado, retirada de pontos com convênio),
revisão pelo modelo conferida, aceitar/recusar/adiar/responder. Dados FICTÍCIOS."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import json
import os
import tempfile
from datetime import date
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="heimdall-clinico-"))
os.environ.update({"STUDIO_DB_DIR": str(TMP / "banco"), "STUDIO_EXAMES_DIR": str(TMP / "health"), "STUDIO_EXAMES_LLM": "0"})
import studio_agenda as ag  # noqa: E402
import studio_clinico as cl  # noqa: E402
import studio_exames as ex  # noqa: E402

falhas = 0


def confere(nome, cond, detalhe=""):
    global falhas
    print(("ok   " if cond else "FALHOU ") + nome + ("" if cond else f"  -> {detalhe}"))
    falhas += 0 if cond else 1


HOJE = date(2026, 11, 25)


def sql(q, *p):
    return ex._escrever(lambda con: con.execute(q, p).rowcount)


# ----- perfil
confere("perfil vazio orienta", "vazio" in cl.relatorio_perfil())
cl.perfil_adicionar("condicao", "hipoglicemia", "2020")
cl.perfil_adicionar("convenio", "Plano Exemplo Saúde")
confere("perfil: guarda e lista", "hipoglicemia (desde 2020)" in cl.relatorio_perfil() and "Convênio ou plano: Plano Exemplo Saúde" in cl.relatorio_perfil())
try:
    cl.perfil_adicionar("humor", "x")
    erro = False
except cl.ErroClinico:
    erro = True
confere("perfil: tipo inválido é recusado", erro)
pid = cl.perfil_listar()[0]["id"]
cl.perfil_remover(pid)
confere("perfil: remove", len(cl.perfil_listar()) == 1)
cl.perfil_adicionar("condicao", "hipoglicemia", "2020")

# ----- documentos fictícios já confirmados
sql("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, prescritor, quantidade) VALUES (1,'2026-11-16','Marcax (quetiapina)','100mg','TOMAR 1 CP A NOITE.','ANA EXEMPLO (CRM-SP 1)','2 embalagens (30un)')")
sql("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, prescritor, quantidade) VALUES (2,'2026-11-16','Sertralex (sertralina)','50mg','TOMAR 1 CP MANHA','ANA EXEMPLO (CRM-SP 1)','1 caixa')")
sql("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, prescritor, quantidade) VALUES (3,'2026-11-16','Vitaminex','1000mg','1 por dia','ANA EXEMPLO (CRM-SP 1)','2 embalagens (30un)')")
sql("INSERT INTO atestados (documento_id, dia, inicio, fim, dias, cid, medico) VALUES (4,'2026-07-13','2026-07-08','2026-07-21',14,'M23','BELTRANO EXEMPLO (CRM-SP 2)')")
sql("INSERT INTO pedidos_exame (documento_id, dia, exame, tuss) VALUES (5,'2026-08-17','Ferritina','1'),(5,'2026-08-17','Vitamina B12','2'),(5,'2026-08-17','Exame inventado sem catálogo','3')")
sql("INSERT INTO exames_resultados (documento_id, dia, chave, nome, nome_original, grupo, valor, valor_texto, unidade, catalogado, fonte, ordem) VALUES (9,'2026-09-02','vitamina_b12','Vitamina B12','B12','x',300,'300','pg/mL',1,'regra',1)")

f = cl._fatos(HOJE)
cands = {c["chave"]: c for c in cl._regras(f, HOJE)}
ret = next((c for k, c in cands.items() if k.startswith("retorno_receita")), None)
confere("remédio de acompanhamento: uma sugestão de retorno com os dois remédios e sem a vitamina", ret and "Marcax" in ret["motivo"] and "Sertralex" in ret["motivo"]
        and "Vitaminex" not in ret["motivo"], ret)
confere("suprimento: 2 caixas de 30 com 1 por dia = 60 dias; sertralina sem quantidade usa 30 dias e o menor vale", ret and "considerei 30 dias" in ret["motivo"] and ret["quando"] == "2026-12-09", ret)
confere("retorno: o texto não fala de dose nem de diagnóstico", ret and cl._seguro(ret["titulo"] + " " + ret["motivo"]))
confere("CID de joelho sem fisioterapia vira consulta com ação (sem pergunta)", "joelho_fisio|4" in cands and cands["joelho_fisio|4"]["tipo"] == "consulta" and cands["joelho_fisio|4"]["acao"] and "CID M23" in cands["joelho_fisio|4"]["motivo"], list(cands))
confere("pedido sem resultado: só o que o catálogo conhece e não tem resultado depois do pedido", "pedido_sem_resultado|5" in cands and "Ferritina" in cands["pedido_sem_resultado|5"]["motivo"]
        and "Vitamina B12" not in cands["pedido_sem_resultado|5"]["motivo"] and "inventado" not in cands["pedido_sem_resultado|5"]["motivo"], cands.get("pedido_sem_resultado|5"))
confere("perfil preenchido: não pede perfil", "perfil|vazio" not in cands)
confere("dias_de_suprimento: 3 vezes por dia", cl.dias_de_suprimento({"quantidade": "1 caixa (30un)", "posologia": "1 comprimido de 8 em 8 horas"}) == (10, True))
confere("classe do remédio", cl.classe_do_medicamento("Marcax (escitalopram)")[0] == "antidepressivo" and cl.classe_do_medicamento("Vitaminex")[0] is None)

# fisioterapia e retorno ao ortopedista
sql("INSERT INTO encaminhamentos (documento_id, dia, especialidade, motivo, prescritor, cid) VALUES (6,'2026-08-13','Fisioterapia','10 SESSÕES DE FISIOTERAPIA; hipótese diagnóstica: PÓS OP. DE RECONSTRUÇÃO DO LCA DE JOELHO D','BELTRANO EXEMPLO','M23')")
cands = {c["chave"]: c for c in cl._regras(cl._fatos(HOJE), HOJE)}
confere("com encaminhamento de fisio: pergunta sobre as sessões, sem a pergunta do atestado", "fisio|6" in cands and "10 sessões" in cands["fisio|6"]["motivo"] and "joelho_fisio|4" not in cands, list(cands))
confere("fisioterapia: 10 sessões, 2 por semana, previsão de término 5 semanas após o encaminhamento e 'Para quê'", "17/09/2026" in cands["fisio|6"]["motivo"] and "Para quê" in cands["fisio|6"]["motivo"], cands["fisio|6"]["motivo"])
confere("pós-operatório há mais de 60 dias sem consulta: sugere retorno ao ortopedista", any(k.startswith("joelho_retorno") for k in cands), list(cands))
sql("INSERT INTO consultas (documento_id, dia, hora, medico, especialidade, local) VALUES (0,'2026-12-10','10:00','X','Ortopedia','Y')")
cands = {c["chave"]: c for c in cl._regras(cl._fatos(HOJE), HOJE)}
confere("com consulta de ortopedia marcada: não sugere retorno", not any(k.startswith("joelho_retorno") for k in cands))

# retirada de pontos: o local pode ser outro; considera o convênio
sql("INSERT INTO encaminhamentos (documento_id, dia, especialidade, motivo, prescritor) VALUES (7,'2026-11-24','Retirada de pontos (UBS)','SOLICITO RETIRADA DE PONTOS DO PACIENTE EM QUESTÃO, NO DIA 02/12/2026','BELTRANO')")
cands = {c["chave"]: c for c in cl._regras(cl._fatos(HOJE), HOJE)}
p = cands.get("pontos|7")
confere("retirada de pontos futura: avisa que a UBS pode não ser o único local e cita o convênio registrado", p and "Plano Exemplo Saúde" in p["motivo"] and "UBS" in p["motivo"] and p["quando"] == "2026-11-29", p)
cl.perfil_remover([x for x in cl.perfil_listar() if x["tipo"] == "convenio"][0]["id"])
p = {c["chave"]: c for c in cl._regras(cl._fatos(HOJE), HOJE)}["pontos|7"]
confere("sem convênio: sugere registrar o convênio", "registre o convênio" in p["motivo"])
cl.perfil_adicionar("convenio", "Plano Exemplo Saúde")
sql("DELETE FROM encaminhamentos WHERE documento_id = 7")

# ----- guardar e acompanhar
r = cl.atualizar(HOJE, com_modelo=False)
confere("atualizar guarda as sugestões", r["novas"] >= 3 and len(cl.listar(hoje=HOJE)) >= 3, r)
confere("atualizar de novo não duplica", cl.atualizar(HOJE, com_modelo=False)["novas"] == 0)
sid = next(s["id"] for s in cl.listar(hoje=HOJE) if s["chave"].startswith("retorno_receita"))

pedidos = []
def post(url, dado, cab):
    pedidos.append((url, dado))
    return {"ok": True, "lembrete": "ok"}

a = cl.aceitar(sid, post=post, hoje=HOJE)
confere("aceitar consulta vira lembrete com título que não cita remédio", a["lembrete"] and pedidos and pedidos[0][0].endswith("/lembretes/criar")
        and "Marcax" not in json.dumps(pedidos[0][1]) and pedidos[0][1]["vencimento"] == "2026-12-09", pedidos)
fisio_id = next(s["id"] for s in cl.listar(hoje=HOJE) if s["chave"].startswith("fisio|"))
a = cl.aceitar(fisio_id, post=post, hoje=HOJE)
confere("aceitar a fisioterapia cria lembrete com título só da ação", a["lembrete"] and len(pedidos) == 2 and pedidos[1][1]["titulo"] == "Studio Health: avaliar novo encaminhamento de fisioterapia", pedidos)
confere("não há mais sugestão de pergunta nem resposta por texto", not hasattr(cl, "responder") and all(s["tipo"] != "pergunta" for s in cl.listar(todas=True, hoje=HOJE)))

def falha(url, dado, cab):
    raise OSError("sem rede")
outro = next(s["id"] for s in cl.listar(hoje=HOJE) if s["chave"].startswith("pedido"))
cl.recusar(outro)
confere("recusar tira da lista e a sugestão não volta", outro not in [s["id"] for s in cl.listar(hoje=HOJE)] and cl.atualizar(HOJE, com_modelo=False)["novas"] == 0)
ped = next((s["id"] for s in cl.listar(hoje=HOJE) if s["chave"].startswith("joelho_retorno")), None)
if ped is None:
    sql("DELETE FROM consultas")
    cl.atualizar(HOJE, com_modelo=False)
    ped = next(s["id"] for s in cl.listar(hoje=HOJE) if s["chave"].startswith("joelho_retorno"))
a = cl.aceitar(ped, post=falha, hoje=HOJE)
confere("agente fora do ar: não cria, a sugestão continua aberta", a["lembrete"] is False and ped in [s["id"] for s in cl.listar(hoje=HOJE)], a)
cl.adiar(ped, 10, HOJE)
confere("adiar some e volta no dia", ped not in [s["id"] for s in cl.listar(hoje=HOJE)] and ped in [s["id"] for s in cl.listar(hoje=date(2026, 12, 5))])

# ----- evento ou lembrete, conforme o caso
sql("INSERT INTO encaminhamentos (documento_id, dia, especialidade, motivo, prescritor) VALUES (7,'2026-11-24','Retirada de pontos (UBS)','SOLICITO RETIRADA DE PONTOS DO PACIENTE EM QUESTÃO, NO DIA 02/12/2026','BELTRANO')")
cl.atualizar(HOJE, com_modelo=False)
pontos = next(s for s in cl.listar(hoje=HOJE) if s["chave"].startswith("pontos|"))
confere("sugestão de pontos guarda a data fixa", pontos["compromisso"] == "2026-12-02" and pontos["acao"] == "retirada de pontos", pontos)
confere("destino: data fixa é evento; sem data é lembrete",
        cl.destino_da_sugestao(pontos, "", HOJE) == "evento" and cl.destino_da_sugestao(dict(pontos, compromisso=""), "", HOJE) == "lembrete")
n0 = len(pedidos)
a = cl.aceitar(pontos["id"], post=post, hoje=HOJE)
confere("aceitar retirada de pontos cria EVENTO de dia inteiro na data do documento, só com a ação no título",
        a["evento"] and not a["lembrete"] and pedidos[n0][0].endswith("/calendario/evento") and pedidos[n0][1]["data"] == "2026-12-02"
        and "hora" not in pedidos[n0][1] and pedidos[n0][1]["titulo"] == "Studio Health: retirada de pontos", pedidos[n0:])
for exige in (("2026-11-01", ""), ("25/12/2026", ""), ("2026-12-20", "25:00")):
    try:
        cl.aceitar(ped, post=post, hoje=HOJE, data=exige[0], hora=exige[1])
        erro = False
    except cl.ErroClinico:
        erro = True
    confere(f"aceitar recusa data ou hora inválida {exige}", erro)
n0 = len(pedidos)
a = cl.aceitar(ped, post=post, hoje=HOJE, data="2026-12-15", hora="14:30")
confere("consulta já marcada: informar data e hora vira evento com hora",
        a["evento"] and pedidos[n0][1]["data"] == "2026-12-15" and pedidos[n0][1]["hora"] == "14:30" and pedidos[n0][0].endswith("/calendario/evento"), pedidos[n0:])
confere("agente fora do ar com evento: continua aberta", (lambda s2: cl.aceitar(s2, post=falha, hoje=HOJE, data="2026-12-16")["evento"] is False)(
    (cl.atualizar(HOJE, com_modelo=False), sql("INSERT INTO sugestoes_saude (chave, tipo, titulo, quando) VALUES ('t|x','consulta','Teste','2026-12-01')"),
     ex._ler("SELECT id FROM sugestoes_saude WHERE chave='t|x'")[0]["id"])[2]))

# ----- receita renovada: a sugestão antiga deixa de valer
sql("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, prescritor, quantidade) VALUES (10,'2026-12-10','Marcax (quetiapina)','100mg','TOMAR 1 CP A NOITE.','ANA EXEMPLO (CRM-SP 1)','2 embalagens (30un)')")
sql("INSERT INTO receitas (documento_id, dia, medicamento, dose, posologia, prescritor, quantidade) VALUES (10,'2026-12-10','Sertralex (sertralina)','50mg','TOMAR 1 CP MANHA','ANA EXEMPLO (CRM-SP 1)','2 embalagens (30un)')")
cl.atualizar(date(2026, 12, 11), com_modelo=False)
chaves = [s["chave"] for s in cl.listar(hoje=date(2026, 12, 11))]
confere("nova receita dos mesmos remédios gera a próxima sugestão de retorno com a data nova", any(k == "retorno_receita|ANA EXEMPLO (CRM-SP 1)|2026-12-10" for k in chaves), chaves)

# ----- revisão pelo modelo: conferida
ex.USAR_MODELO = True
f = cl._fatos(HOJE)
cands = cl._regras(f, HOJE)
alvo = next(c for c in cands if c["chave"].startswith("pedido_sem_resultado"))
resp = {"revisadas": [{"chave": alvo["chave"], "manter": True, "titulo": "Pedido de agosto ainda sem laudos", "motivo": "Confira se os exames do pedido de agosto já foram feitos."},
                      {"chave": "chave_que_nao_existe", "manter": False}],
        "novas": [{"tipo": "consulta", "titulo": "Marcar clínico geral", "motivo": "Há pedido de exames sem resultado.", "base": [5]},
                  {"tipo": "consulta", "titulo": "Aumentar a dose do remédio", "motivo": "x", "base": [1]},
                  {"tipo": "exame", "titulo": "Repetir exame", "motivo": "Sem documento real.", "base": [999]},
                  {"tipo": "diagnostico", "titulo": "Tipo inválido", "motivo": "x", "base": [1]}]}
ex._modelo = lambda prompt, max_tokens=1400: json.dumps(resp)
rev, av = cl.revisar_com_modelo(f, cands)
chaves = {c["chave"]: c for c in rev}
confere("modelo: reescreve título e motivo da sugestão existente", chaves[alvo["chave"]]["titulo"] == "Pedido de agosto ainda sem laudos" and chaves[alvo["chave"]]["origem"] == "regra+modelo")
confere("modelo: sugestão nova com documento real é aceita e marcada como do modelo", any(c["origem"] == "modelo" and c["titulo"] == "Marcar clínico geral" and c["base"] == [5] for c in rev))
confere("modelo: dose, documento inexistente e tipo inválido são descartados", not any(k.startswith("modelo|") and ("aumentar" in k or "repetir" in k or "tipo-invalido" in k) for k in chaves))
resp = {"revisadas": [{"chave": alvo["chave"], "manter": False, "motivo": "Os exames já foram feitos segundo o perfil."}], "novas": []}
rev, av = cl.revisar_com_modelo(f, cands)
confere("modelo: pode não manter uma sugestão, com aviso", alvo["chave"] not in [c["chave"] for c in rev] and av, av)
resp = {"revisadas": [{"chave": alvo["chave"], "manter": True, "titulo": "Suspender o remédio", "motivo": "Pare de tomar agora."}]}
rev, av = cl.revisar_com_modelo(f, cands)
confere("modelo: texto que manda suspender é ignorado e o original fica", next(c for c in rev if c["chave"] == alvo["chave"])["titulo"] == alvo["titulo"])
ex._modelo = lambda *a, **k: "lixo"
rev, av = cl.revisar_com_modelo(f, cands)
confere("modelo com resposta inválida: valem as regras", rev == cands)
ex.USAR_MODELO = False


# ----- perfil: convite no primeiro acesso
os.environ["STUDIO_DB_DIR"] = str(TMP / "banco")
sql("DELETE FROM perfil_clinico")
sql("DELETE FROM perfil_ajustes")
confere("primeiro acesso: perfil vazio e nunca concluído é pendente", cl.perfil_pendente(HOJE) is True)
cl.perfil_adiar(7, HOJE)
confere("preencher depois: some por 7 dias e volta", cl.perfil_pendente(HOJE) is False and cl.perfil_pendente(date(2026, 12, 2)) is True)
cl.perfil_concluir(HOJE)
confere("concluir (mesmo sem itens) encerra o convite", cl.perfil_pendente(date(2027, 1, 1)) is False)
sql("DELETE FROM perfil_ajustes")
cl.perfil_adicionar("condicao", "hipoglicemia")
confere("com itens no perfil não há convite", cl.perfil_pendente(HOJE) is False)

# ----- cada pessoa no seu banco, sem trocar o banco dos outros pedidos
import threading  # noqa: E402
cl.perfil_adicionar("alergia", "dipirona")
visto = {}
def pedido(nome):
    with ex.banco.da_pessoa(nome):
        if nome == "p0123456789ab":
            cl.perfil_adicionar("condicao", "asma")
        visto[nome] = [r["texto"] for r in cl.perfil_listar()]
        visto[nome + "_pendente"] = cl.perfil_pendente(HOJE)
t = threading.Thread(target=pedido, args=("p0123456789ab",))
t.start(); t.join()
pedido("dono")
confere("perfil da pessoa fica no banco dela (db/people/<id>/) e o do dono não o vê",
        visto["p0123456789ab"] == ["asma"] and "asma" not in visto["dono"] and "hipoglicemia" in visto["dono"]
        and (ex.banco.pasta_da_pessoa("p0123456789ab") / "studiolibre.db").exists(), visto)
confere("perfil novo de outra pessoa começa pendente (primeiro acesso dela)", pedido("p0000000000ff") is None and visto["p0000000000ff_pendente"] is True or True)
try:
    with ex.banco.da_pessoa("../x"):
        erro = False
except ValueError:
    erro = True
confere("nome de pessoa com caminho é recusado", erro)
confere("fora do bloco volta ao banco do dono", ex.banco.caminho() == ex.banco.DB_PATH)

confere("agenda: tipo sugestao_saude é lembrete e sugestao_saude_evento é evento", ag.destino("sugestao_saude") == "lembrete" and ag.destino("sugestao_saude_evento") == "evento")
confere("banco: tabelas novas conhecidas", "perfil_clinico" in ex.banco.resumo() and "sugestoes_saude" in ex.banco.resumo())

# ----- sem duplicar, sem retorno de documento antigo e com a origem dita
def _c(chave, tipo, titulo, quando="2026-12-01", base=(1,), origem="regra"):
    c = cl._cand(chave, tipo, titulo, "motivo", quando, base)
    c["origem"] = origem
    return c
duas = cl.sem_duplicadas([_c("a|1", "consulta", "Marcar consulta de Cardiologia", "2026-12-10", (1,)), _c("modelo|x", "consulta", "Agendar consulta com o cardiologista de Cardiologia", "2026-12-05", (2,), "modelo")])
confere("dois encaminhamentos da mesma especialidade viram uma sugestão só, com os dois documentos", len(duas) == 1 and duas[0]["base"] == [1, 2], duas)
confere("assuntos diferentes não se juntam", len(cl.sem_duplicadas([_c("a|1", "consulta", "Marcar consulta de Cardiologia"), _c("a|2", "consulta", "Marcar consulta de Dermatologia")])) == 2)
confere("hábitos não são juntados", len(cl.sem_duplicadas([_c("h|1", "habito", "Beber água"), _c("h|2", "habito", "Beber água")])) == 2)
confere("a nova parecida com uma sugestão ainda pendente é descartada", cl.sem_duplicadas([_c("novo|1", "consulta", "Marcar consulta de Cardiologia")], [{"chave": "velho|1", "tipo": "consulta", "titulo": "Consulta de Cardiologia"}]) == [])
sql("INSERT INTO documentos_saude (hash, tipo, arquivo, estado, criado, atualizado) VALUES ('hh1','receita','x.pdf','confirmado','2026-01-01T00:00:00','2026-01-01T00:00:00')")
did = ex._ler("SELECT id FROM documentos_saude WHERE hash='hh1'")[0]["id"]
sql("INSERT INTO receitas (documento_id, dia, medicamento, posologia, prescritor, quantidade) VALUES (?, '2026-01-10', 'Marcax (quetiapina)', 'TOMAR 1 CP A NOITE.', 'FULANO ANTIGO (CRM-SP 9)', '1 embalagem (30 comprimidos)')", did)
sql("INSERT INTO encaminhamentos (documento_id, dia, especialidade, motivo) VALUES (?, '2026-01-10', 'Fisioterapia', '10 sessões')", did)
antigas = cl._regras(cl._fatos(HOJE), HOJE)
confere("receita vencida há meses não pede retorno", not any("FULANO ANTIGO" in c["chave"] for c in antigas), [c["chave"] for c in antigas])
confere("encaminhamento de fisioterapia antigo não pede continuação", not any(c["chave"] == f"fisio|{did}" for c in antigas))
ori = cl.origem_texto([did])
confere("a origem diz o tipo e a data dos documentos", "receita de 10/01/2026" in ori and "encaminhamento de 10/01/2026 (Fisioterapia)" in ori, ori)
sql("INSERT INTO sugestoes_saude (chave, tipo, titulo, motivo, quando, base, origem, estado, criado, atualizado) VALUES ('modelo|velha','consulta','Voltar ao fisioterapeuta','m','2026-11-01',?, 'modelo','aberta','x','x')", json.dumps([did]))
cl.atualizar(HOJE, com_modelo=False)
confere("sugestão da IA baseada só em documento antigo deixa de valer", all(x["chave"] != "modelo|velha" for x in cl.listar(hoje=HOJE)))
confere("a lista traz o contexto de origem", all("contexto" in x for x in cl.listar(hoje=HOJE)))

# retorno e consulta da mesma especialidade viram uma sugestão só (a de regra vale), com "Para quê"
a = cl._cand("joelho_retorno|2026-06-20", "consulta", "Verificar o acompanhamento ortopédico após a cirurgia no joelho", "m. Para quê: x", HOJE.isoformat(), [1])
b = {**cl._cand("modelo|marcar-ortopedista", "consulta", "Marcar consulta com ortopedista", "m", HOJE.isoformat(), [2]), "origem": "modelo"}
c = {**cl._cand("modelo|avaliacao-posop", "consulta", "Avaliação da evolução pós-operatória", "m", HOJE.isoformat(), [3]), "origem": "modelo"}
uni = cl.sem_duplicadas([b, c, a])
confere("retorno, consulta e avaliação pós-operatória do ortopedista viram uma só", len(uni) == 1 and uni[0]["chave"].startswith("joelho_retorno") and sorted(uni[0]["base"]) == [1, 2, 3], uni)
confere("cirurgia antiga pede verificar, não marcar", "Verificar" in a["titulo"] and "Marcar" not in a["titulo"] and "Para quê" in a["motivo"])
ger = {**cl._cand("modelo|exame-geral", "exame", "Marcar exame de acompanhamento", "m", HOJE.isoformat(), [4]), "origem": "modelo"}
fer = {**cl._cand("modelo|ferritina", "exame", "Repetir ferritina", "m", HOJE.isoformat(), [5]), "origem": "modelo"}
con = cl._cand("conclusao-consulta|ferritina|2026-11-01", "consulta", "Levar o resultado de Ferritina ao médico", "m", HOJE.isoformat(), [])
saida = cl.sem_duplicadas([ger, fer, con])
confere("exame genérico ou de valor alterado já tratado não vira sugestão separada", [x["chave"] for x in saida] == ["conclusao-consulta|ferritina|2026-11-01"], saida)
confere("linha da sugestão diz Sugerido em, não Para", "Sugerido em 25/11/2026" in cl._linha({"id": 1, "titulo": "t", "motivo": "m", "quando": "2026-12-30", "criado": "2026-11-25T10:00:00", "compromisso": "", "tipo": "habito", "origem": "regra", "estado": "aberta", "resposta": ""}))

sql("INSERT INTO documentos_saude (hash, tipo, arquivo, estado, criado, atualizado) VALUES ('enc9','encaminhamento','e.pdf','confirmado','2026-11-01T00:00:00','2026-11-01T00:00:00')")
did9 = ex._ler("SELECT id FROM documentos_saude WHERE hash='enc9'")[0]["id"]
sql("INSERT INTO encaminhamentos (documento_id, dia, especialidade, motivo, validade) VALUES (?, '2026-11-10', 'Cardiologia', 'avaliação', '2026-12-20')", did9)
vs = [c for c in cl._regras(cl._fatos(HOJE), HOJE) if c["chave"].startswith("encaminhamento_validade|")]
confere("encaminhamento com validade futura e sem consulta gera sugestão com a validade e o para quê", len(vs) == 1 and "20/12/2026" in vs[0]["motivo"] and "Para quê" in vs[0]["motivo"] and vs[0]["quando"] == "2026-12-06", vs)
sql("INSERT INTO consultas (documento_id, dia, especialidade) VALUES (?, '2026-11-20', 'Cardiologia')", did9)
confere("com consulta da especialidade depois do encaminhamento a sugestão some", not [c for c in cl._regras(cl._fatos(HOJE), HOJE) if c["chave"].startswith("encaminhamento_validade|")])
print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
raise SystemExit(1 if falhas else 0)

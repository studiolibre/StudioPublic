#!/usr/bin/env python3
"""Gera cloudflare/fixtures_saude_documentos.json: conferência dos documentos e prontuário de exames executados nos módulos Python, com a resposta de cada passo,
para o teste da porta em JS (cloudflare/teste_saude_documentos.mjs). Uso: python3 scripts/gerar_fixtures_saude_documentos.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["TZ"] = "America/Sao_Paulo"
os.environ["STUDIO_DB_DIR"] = tempfile.mkdtemp(prefix="fixdocs_")
import studio_banco as banco  # noqa: E402
import studio_saude as s  # noqa: E402
import studio_clinico as clinico  # noqa: E402
import studio_exames as exames  # noqa: E402

clinico.atualizar = lambda *a, **k: {"novas": 0}       # as sugestões clínicas dos documentos são a fase seguinte
exames.sincronizar_agenda = lambda *a, **k: {}
s._garantir_banco()
exames._ler("SELECT 1")
con = banco.conectar()
M = exames._montar


def ins(tabela, linha):
    existentes = {r[1] for r in con.execute(f"PRAGMA table_info({tabela})")}
    linha = {c: v for c, v in linha.items() if c in existentes}
    cols = list(linha)
    con.execute(f"INSERT OR REPLACE INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [linha[c] for c in cols])


def doc(i, tipo, estado, dia, ext, emissor="", arquivo=None):
    ins("documentos_saude", {"id": i, "hash": f"h{i}", "tipo": tipo, "arquivo": arquivo or f"doc{i}.pdf", "dia": dia, "emissor": emissor, "solicitante": "", "origem": "iphone", "estado": estado,
                             "extraido": json.dumps(ext, ensure_ascii=False), "avisos": json.dumps(ext.get("avisos", []), ensure_ascii=False), "criado": "2026-12-01T10:00:00", "atualizado": "2026-12-01T10:00:00", "confirmado_em": ""})


def r(nome, valor, un, ref, cmp="", fonte="regra", **kw):
    lin, motivo = M(nome, valor, cmp, un, ref, fonte, **kw)
    assert lin, motivo
    return lin


hist = r("Hemoglobina", "13,0", "g/dL", "13,5 a 17,5")
hist["historico"] = [{"dia": "2026-03-10", "valor": 12.1, "valor_texto": "12,1"}]
resultados = [hist, r("Colesterol total", "210", "mg/dL", "Inferior a 190"), r("HDL", "45", "mg/dL", "Superior a 40"), r("Colesterol não HDL", "165", "mg/dL", "Inferior a 160"),
              r("LDL", "130", "mg/dL", "Inferior a 130"), r("Triglicerídeos", "120", "mg/dL", "Inferior a 150"), r("Glicemia de jejum", "92", "mg/dL", "70 a 99"),
              r("Vitamina D", "31", "ng/mL", ""), r("Neutrófilos", "58", "%", "40 a 70"), r("Neutrófilos", "3.900", "/µL", "1.800 a 7.700"), r("Marcador Xyz", "7,5", "U", "até 5"),
              r("TSH", "2,1", "mUI/L", "0,4 a 4,0", cmp="<")]
doc(1, "exame", "pendente", "2026-12-05", {"tipo": "exame", "dia": "2026-12-05", "resultados": resultados, "descartados": [{"texto": "Linha xyz", "motivo": "valor ilegível"}], "ocr": True, "avisos": ["Texto lido de imagem."]}, "Laboratório Alfa")
doc(2, "receita", "pendente", "2026-12-06", {"tipo": "receita", "dia": "2026-12-06", "receitas": [
    {"medicamento": "Donaren (cloridrato de trazodona)", "dose": "50 mg", "posologia": "1 comprimido à noite.", "duracao": "", "prescritor": "Dra. Ana (CRM 123)", "validade": "2027-01-06", "quantidade": "30 comprimidos"},
    {"medicamento": "Vitamina D3", "dose": "7000 UI", "posologia": "1 cápsula por semana", "quantidade": ""}]}, "Dra. Ana (CRM 123)")
doc(3, "consulta", "pendente", "2026-12-07", {"tipo": "consulta", "dia": "2026-12-07", "consultas": [{"dia": "2026-12-28", "hora": "14:30", "medico": "Dr. Beto", "especialidade": "Cardiologia", "local": "Clínica Central"}]}, "Clínica Central")
doc(4, "encaminhamento", "pendente", "2026-12-07", {"tipo": "encaminhamento", "dia": "2026-12-07", "encaminhamentos": [{"especialidade": "Dermatologia", "motivo": "Avaliar manchas", "cid": "L81", "prescritor": "Dr. Beto", "validade": ""},
                                                                                                                   {"especialidade": "Oftalmologia", "motivo": "", "cid": ""}]}, "Dr. Beto (CRM 99)")
doc(5, "atestado", "pendente", "2026-12-08", {"tipo": "atestado", "dia": "2026-12-08", "atestados": [{"inicio": "2026-12-08", "fim": "2026-12-10", "dias": 3, "cid": "J11", "cid_texto": "Gripe", "medico": "Dr. Beto"}]}, "Dr. Beto")
doc(6, "laudo", "pendente", "2026-12-08", {"tipo": "laudo", "dia": "2026-12-08", "laudos": [{"modalidade": "Ultrassonografia", "titulo": "US de abdome", "conclusao": "Sem alterações.", "achados": "", "medico": "Dra. Cris"},
                                                                                        {"modalidade": "Raio-X", "titulo": "", "conclusao": "", "achados": "Campos pulmonares limpos " * 40, "medico": ""}]}, "Imagem Plus")
doc(7, "pedido", "pendente", "2026-12-08", {"tipo": "pedido", "dia": "2026-12-08", "pedidos": [{"exame": "Hemograma completo", "tuss": "40304361", "medico": "Dr. Beto"}, {"exame": "TSH", "tuss": "", "medico": ""}]}, "Dr. Beto")
doc(8, "exame", "confirmado", "2026-06-10", {}, "Laboratório Alfa")
for (dia, hb, ct, hd) in (("2026-06-10", "12,8", "198", "50"), ("2026-09-15", "13,6", "205", "47")):
    for nome, v, un, ref in (("Hemoglobina", hb, "g/dL", "13,5 a 17,5"), ("Colesterol total", ct, "mg/dL", "Inferior a 190"), ("HDL", hd, "mg/dL", "Superior a 40"), ("Hormônio Zeta", "4,4", "U", "")):
        x = r(nome, v, un, ref)
        ins("exames_resultados", {"documento_id": 8, "dia": dia, "chave": x["chave"], "nome": x["nome"], "nome_original": x["nome_original"], "grupo": x["grupo"], "valor": x["valor"], "valor_texto": x["valor_texto"],
                                   "comparador": x["comparador"], "unidade": x["unidade"], "ref_texto": x["ref_texto"], "ref_min": x["ref_min"], "ref_max": x["ref_max"], "sinal": x["sinal"],
                                   "catalogado": x["catalogado"], "fonte": "regra", "ordem": 1})
doc(9, "receita", "descartado", "2026-11-01", {"tipo": "receita", "dia": "2026-11-01", "receitas": [{"medicamento": "Xarope", "dose": "", "posologia": "5 ml", "quantidade": ""}]}, "Dr. Beto")
doc(10, "outro", "descartado", "", {})
con.commit()
TABELAS = ["documentos_saude", "exames_resultados", "receitas", "consultas", "encaminhamentos", "atestados", "laudos", "pedidos_exame"]
seed = {t: [dict(x) for x in con.execute(f"SELECT * FROM {t}")] for t in TABELAS}


def rota(caminho, corpo=None):
    if caminho == "categorias":
        return {"ok": True, "categorias": exames.categorias_exames()}
    if corpo is None:
        return {"ok": True, "aguardando": [], "documentos": [
            {"id": d["id"], "tipo": exames._TIPO_PT.get(d["tipo"], d["tipo"]), "dia": d["dia"] or "", "arquivo": d["arquivo"] or "", "detalhe": exames.detalhe_documento(d["id"]), "resumo": exames.resumo_documento(d["id"], para_app=True),
             "itens": exames.itens_do_documento(d["id"])} for d in exames.pendentes()],
            "descartados": [{"id": d["id"], "tipo": exames._TIPO_PT.get(d["tipo"], d["tipo"]), "dia": d["dia"] or "", "arquivo": d["arquivo"] or "", "detalhe": exames.detalhe_documento(d["id"])} for d in exames.descartados()],
            "confirmados": [{"id": d["id"], "tipo": exames._TIPO_PT.get(d["tipo"], d["tipo"]), "dia": d["dia"] or "", "arquivo": d["arquivo"] or "", "detalhe": exames.detalhe_documento(d["id"])} for d in exames.confirmados()]}
    try:
        doc_id = int(corpo.get("id"))
        sem = [int(x) for x in (corpo.get("sem") or [])][:200]
        dia = str(corpo.get("dia") or "")[:10]
        item = int(corpo.get("item") or 0)
        campos = corpo.get("campos") if isinstance(corpo.get("campos"), dict) else {}
    except (ValueError, TypeError):
        raise ValueError("pedido inválido")
    acao = str(corpo.get("acao", ""))
    try:
        if acao == "editar":
            exames.editar_item(doc_id, item, campos)
            return {"ok": True}
        if acao == "confirmar":
            if exames._doc(doc_id)["estado"] == "confirmado":
                return {"ok": True, "guardados": 0, "sugestoes": 0, "repetido": True}
            x = exames.confirmar(doc_id, dia, sem)
            return {"ok": True, "guardados": x["guardados"], "sugestoes": x["sugestoes"]}
        if acao == "descartar":
            if exames._doc(doc_id)["estado"] != "descartado":
                exames.descartar(doc_id)
            return {"ok": True}
        if acao == "reabrir":
            exames.reabrir(doc_id)
            return {"ok": True}
    except exames.ErroExames as ex:
        m = str(ex)
        raise ValueError("Falta a data do documento. Informe a data e tente de novo." if "Falta a data" in m else m[:200])
    raise ValueError("ação desconhecida")


passos = []


def passo(caminho, corpo=None):
    p = {"caminho": caminho, "corpo": corpo}
    try:
        p["esperado"] = json.loads(json.dumps(rota(caminho, corpo), default=str))
    except Exception as e:  # noqa: BLE001
        p["erro"] = str(e)
    passos.append(p)


post = lambda i, acao, **k: passo("conferir", {"id": i, "acao": acao, **k})  # noqa: E731
passo("conferir")
passo("categorias")
post(1, "editar", item=2, campos={"valor_texto": "185", "ref_texto": "Inferior a 190"})
post(1, "editar", item=1, campos={"valor_texto": "abc"})
post(1, "editar", item=1, campos={"valor_texto": "99999"})
post(1, "editar", item=99, campos={"valor_texto": "1"})
post(1, "editar", item=1, campos={"nome": ""})
post(2, "editar", item=1, campos={"dose": "75 mg", "validade": "2027-02-30"})
post(2, "editar", item=1, campos={"dose": "75 mg", "validade": "2027-02-01", "quantidade": "60 comprimidos"})
post(3, "editar", item=1, campos={"hora": "25:61"})
post(3, "editar", item=1, campos={"hora": "09:15", "dia": "2026-12-30", "local": "  Hospital   Norte "})
post(5, "editar", item=1, campos={"dias": "0"})
post(5, "editar", item=1, campos={"inicio": "2026-12-08", "fim": "2026-12-07", "dias": ""})
post(5, "editar", item=1, campos={"fim": "2026-12-12", "dias": "5"})
post(6, "editar", item=1, campos={"conclusao": "Exame normal."})
post(7, "editar", item=2, campos={"exame": ""})
post(7, "editar", item=2, campos={"exame": "Glicemia", "tuss": "40302040"})
passo("conferir")
post(1, "confirmar", sem=[3, 9])
post(1, "confirmar", sem=[3, 9])
post(2, "confirmar", dia="2026-12-06")
post(3, "confirmar")
post(4, "confirmar", dia="2026/12/07")
post(4, "confirmar", sem=[2])
post(5, "confirmar")
post(6, "confirmar")
post(7, "confirmar")
post(8, "descartar")
post(404, "confirmar")
post(9, "reabrir")
post(9, "reabrir")
post(10, "reabrir")
post(9, "descartar")
post(9, "descartar")
post(9, "voar")
passo("conferir", {"acao": "editar"})
passo("conferir")
passo("categorias")
(RAIZ / "cloudflare" / "fixtures_saude_documentos.json").write_text(json.dumps({"seed": seed, "passos": passos}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{len(passos)} passos; {sum(1 for p in passos if 'erro' in p)} com erro esperado")

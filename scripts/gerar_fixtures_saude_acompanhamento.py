#!/usr/bin/env python3
"""Gera cloudflare/fixtures_saude_acompanhamento.json: hábitos, sugestões e agenda executados nos módulos Python (relógio parado, com dois dias), com a resposta de
cada passo, para o teste da porta em JS (cloudflare/teste_saude_acompanhamento.mjs). Uso: python3 scripts/gerar_fixtures_saude_acompanhamento.py"""
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["TZ"] = "America/Sao_Paulo"
os.environ["STUDIO_DB_DIR"] = tempfile.mkdtemp(prefix="fixacomp_")
import studio_banco as banco  # noqa: E402
import studio_saude as s  # noqa: E402
import studio_remedios, studio_humor, studio_sintomas, studio_alimentacao, studio_metas, studio_lembretes, studio_perfil  # noqa: E401,E402
import studio_clinico as clinico  # noqa: E402
import studio_exames as exames  # noqa: E402
import studio_habitos as habitos  # noqa: E402
import studio_conclusoes as conclusoes_  # noqa: E402

ATUAL = [date(2026, 12, 9)]


class DataFixa(date):
    @classmethod
    def today(cls):
        return cls(*ATUAL[0].timetuple()[:3])


class HoraFixa(datetime):
    @classmethod
    def now(cls, tz=None):
        a = ATUAL[0]
        return cls(a.year, a.month, a.day, 14, 30, 0)

    @classmethod
    def today(cls):
        return cls.now()


for mod in (studio_remedios, studio_humor, studio_sintomas, studio_alimentacao, studio_metas, studio_lembretes, studio_perfil, clinico, exames, habitos):
    if hasattr(mod, "date"):
        mod.date = DataFixa
    if hasattr(mod, "datetime"):
        mod.datetime = HoraFixa


s._garantir_banco()
exames._ler("SELECT 1")   # cria as tabelas dos documentos
con = banco.conectar()
HOJE = ATUAL[0]
d = lambda n: (HOJE - timedelta(days=n)).isoformat()  # noqa: E731


def ins(tabela, linha):
    existentes = {r[1] for r in con.execute(f"PRAGMA table_info({tabela})")}
    linha = {c: v for c, v in linha.items() if c in existentes}
    cols = list(linha)
    con.execute(f"INSERT OR REPLACE INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [linha[c] for c in cols])


for n in range(1, 36):
    base = n > 7
    ins("saude_diaria", {"dia": d(n), "metrica": "passos", "valor": 6200 if base else 3100 + (n * 211) % 500, "unidade": "count", "atualizado": ""})
    ins("saude_diaria", {"dia": d(n), "metrica": "sono_total", "valor": 440 if base else 365 + (n * 7) % 20, "unidade": "min", "atualizado": ""})
    ins("saude_diaria", {"dia": d(n), "metrica": "fc_repouso", "valor": 62 if base else 69 + n % 3, "unidade": "bpm", "atualizado": ""})
    ins("saude_diaria", {"dia": d(n), "metrica": "x:apple_exercise_time", "valor": 8 + n % 4, "unidade": "min", "atualizado": ""})
    if n % 2:
        ins("saude_diaria", {"dia": d(n), "metrica": "x:dietary_water", "valor": 1000 + (n * 50) % 250, "unidade": "mL", "atualizado": ""})
con.execute("DELETE FROM humor_diario")
for n, nivel in zip(range(1, 9), (2, 3, 2, 2, 3, 2, 2, 2)):   # média de 2,25 nos 7 dias fechados (empate de arredondamento)
    ins("humor_diario", {"dia": d(n), "nivel": nivel, "atualizado": ""})
for n, (nivel, h) in enumerate(((2, "08"), (2, "09"), (1, "08"), (4, "14"), (4, "15"), (5, "16"))):
    ins("humor_leituras", {"dia": d(1 + n), "nivel": nivel, "criado": f"{d(1 + n)}T{h}:10:00"})
for n in range(1, 7):
    for g, v in (("frutas", 1), ("legumes", 1), ("integrais", 1), ("agua", 3)):
        ins("alimentacao_diaria", {"dia": d(n), "grupo": g, "porcoes": v, "atualizado": ""})
for n in range(1, 6):
    ins("sintomas_registro", {"dia": d(n), "chave": "dor-de-cabeca", "sintoma": "Dor de cabeça", "intensidade": 2 + (n % 2), "criado": ""})
for n in range(1, 5):
    ins("sintomas_registro", {"dia": d(n), "chave": "falta-de-ar", "sintoma": "Falta de ar", "intensidade": 3, "criado": ""})
ins("receitas", {"documento_id": 1, "dia": d(19), "medicamento": "Sertralina", "dose": "50 mg", "posologia": "1 comprimido por dia", "validade": d(-30), "quantidade": ""})
ins("receitas", {"documento_id": 1, "dia": d(18), "medicamento": "Losartana Potássica (Cozaar)", "dose": "50 mg", "posologia": "1 comprimido por dia", "validade": d(-30), "quantidade": ""})
ins("receitas", {"documento_id": 1, "dia": d(17), "medicamento": "Dipirona", "dose": "", "posologia": "se dor", "validade": d(-30), "quantidade": ""})
ins("receitas", {"documento_id": 2, "dia": d(40), "medicamento": "Vitamina D3", "dose": "", "posologia": "1 por semana", "validade": d(-3), "quantidade": ""})
for n in range(1, 7):
    ins("remedios_tomados", {"dia": d(n), "chave": "losartana-potassica", "criado": "", "atualizado": ""})
ins("remedios_tomados", {"dia": d(2), "chave": "sertralina", "criado": "", "atualizado": ""})
for n in (1, 3, 5, 7):
    ins("remedios_doses", {"dia": d(n), "chave": "sertralina", "hora": "12:30"})
ins("documentos_saude", {"id": 1, "hash": "h1", "tipo": "receita", "arquivo": "r.pdf", "dia": d(19), "emissor": "", "solicitante": "", "origem": "", "estado": "confirmado", "extraido": "{}", "avisos": "[]", "criado": "x", "atualizado": "x"})
ins("documentos_saude", {"id": 2, "hash": "h2", "tipo": "receita", "arquivo": "r2.pdf", "dia": d(40), "emissor": "", "solicitante": "", "origem": "", "estado": "confirmado", "extraido": "{}", "avisos": "[]", "criado": "x", "atualizado": "x"})
ins("consultas", {"documento_id": 3, "dia": (HOJE + timedelta(days=12)).isoformat(), "hora": "09:30", "medico": "Dra. Ana", "especialidade": "Cardiologia", "local": "Clínica Central"})
ins("consultas", {"documento_id": 3, "dia": d(4), "hora": "10:00", "medico": "Dr. Passado", "especialidade": "Ortopedia", "local": ""})
ins("encaminhamentos", {"documento_id": 3, "dia": d(10), "especialidade": "Cardiologia", "motivo": "", "solicitante": ""})
for chave, tipo, titulo, motivo, quando, estado, base, origem, comp in (
        ("modelo|t-cons", "consulta", "Retorno em cardiologia", "Documento de origem.", d(-5), "aberta", "[1]", "modelo", (HOJE + timedelta(days=20)).isoformat()),
        ("modelo|t-exame", "exame", "Repetir ferritina", "Resultado alterado.", d(-2), "aberta", "[2]", "modelo", ""),
        ("modelo|t-adiada", "exame", "Hemograma de rotina", "Acompanhamento.", d(1), "adiada", "[]", "modelo", ""),
        ("habito|fibras|2026-W47", "habito", "Incluir mais alimentos integrais e fibras", "x", d(11), "recusada", "[]", "regra", "")):
    ins("sugestoes_saude", {"chave": chave, "tipo": tipo, "titulo": titulo, "motivo": motivo, "quando": quando, "base": base, "origem": origem, "estado": estado, "resposta": "", "criado": d(9) + "T10:00:00", "atualizado": d(9) + "T10:00:00", "compromisso": comp, "acao": ""})
# Documentos que geram sugestões clínicas: joelho (atestado, cirurgia, fisioterapia), pedido sem resultado, retirada de pontos e encaminhamento com validade.
ins("atestados", {"documento_id": 4, "dia": d(30), "inicio": d(30), "fim": d(20), "dias": 11, "cid": "M23.2", "cid_texto": "", "medico": "Dr. Joelho", "observacao": ""})
ins("perfil_clinico", {"id": 1, "tipo": "cirurgia", "texto": "Reconstrução do LCA do joelho direito", "desde": "2026-03", "criado": "x"})
ins("encaminhamentos", {"documento_id": 5, "dia": d(25), "especialidade": "Fisioterapia", "motivo": "12 sessões de fisioterapia", "solicitante": "", "validade": ""})
ins("encaminhamentos", {"documento_id": 6, "dia": d(3), "especialidade": "Retirada de pontos", "motivo": "Retirada de pontos em 15/12/2026 na UBS", "solicitante": "", "validade": ""})
ins("encaminhamentos", {"documento_id": 7, "dia": d(5), "especialidade": "Dermatologia", "motivo": "Manchas", "solicitante": "", "validade": (HOJE + timedelta(days=20)).isoformat()})
ins("pedidos_exame", {"documento_id": 8, "dia": d(30), "exame": "Hemograma", "tuss": "40304361", "medico": "Dr. X"})
ins("pedidos_exame", {"documento_id": 8, "dia": d(30), "exame": "Ferritina", "tuss": "40301630", "medico": "Dr. X"})
ins("pedidos_exame", {"documento_id": 8, "dia": d(30), "exame": "Glicose", "tuss": "40302040", "medico": "Dr. X"})
for dia_, v_ in ((d(200), 8.0), (d(40), 12.5)):
    ins("exames_resultados", {"documento_id": 9, "dia": dia_, "chave": "ferritina", "nome": "Ferritina", "valor": v_, "valor_texto": str(v_), "unidade": "ng/mL", "ref_texto": "15 a 150", "ref_min": 15, "ref_max": 150, "sinal": "abaixo", "ordem": 1})
ins("exames_resultados", {"documento_id": 9, "dia": d(30), "chave": "colesterol_ldl", "nome": "Colesterol LDL", "valor": 160, "valor_texto": "160", "unidade": "mg/dL", "ref_texto": "inferior a 130", "ref_min": None, "ref_max": 130, "sinal": "acima", "ordem": 2})
ins("exames_resultados", {"documento_id": 9, "dia": d(30), "chave": "tsh", "nome": "TSH", "valor": 6.789, "valor_texto": "6,789", "unidade": "mUI/L", "ref_texto": "0,4 a 4,0", "ref_min": 0.4, "ref_max": 4.0, "sinal": "acima", "ordem": 3})
ins("laudos", {"documento_id": 9, "dia": d(50), "modalidade": "ultrassonografia", "titulo": "USG de abdome total", "conclusao": "x", "achados": "", "medico": ""})
ins("exames_resultados", {"documento_id": 9, "dia": d(10), "chave": "glicose", "nome": "Glicose", "valor": 90, "valor_texto": "90", "unidade": "mg/dL", "ref_texto": "70 a 99", "ordem": 0})
for i in (4, 5, 6, 7, 8, 9):
    ins("documentos_saude", {"id": i, "hash": f"h{i}", "tipo": "outro", "arquivo": f"d{i}.pdf", "dia": d(10), "emissor": "", "solicitante": "", "origem": "", "estado": "confirmado", "extraido": "{}", "avisos": "[]", "criado": "x", "atualizado": "x"})
# Receitas válidas de médicos diferentes: interação (anticoagulante com anti-inflamatório) e o mesmo princípio ativo em duas receitas.
for doc_, dia_, med_, pres_, val_ in ((6, d(12), "Xarelto (rivaroxabana) 20mg", "Dra. Ana Lima", 60), (7, d(6), "Ibuprofeno 600mg", "Dr. Bruno Reis", 30),
                                      (8, d(20), "Losartana potássica 50mg", "Dr. Bruno Reis", 90), (9, d(4), "Cozaar (losartana) 50mg", "Dra. Ana Lima", 90)):
    ins("receitas", {"documento_id": doc_, "dia": dia_, "medicamento": med_, "dose": "", "posologia": "1 comprimido ao dia", "duracao": "", "prescritor": pres_, "validade": (HOJE + timedelta(days=val_)).isoformat(), "quantidade": ""})
ins("perfil_ajustes", {"chave": "p_sexo", "valor": "feminino"})
ins("perfil_ajustes", {"chave": "p_nascimento", "valor": "1978-05-10"})
for dia in ("2026-08-01", "2026-08-02", "2026-09-05", "2026-09-06", "2026-10-02", "2026-10-03", "2026-11-12", "2026-11-13"):   # ciclos de 35, 27 e 41 dias: irregular
    ins("ciclo_menstrual", {"dia": dia, "fluxo": 2, "atualizado": ""})
con.commit()
TABELAS = ["saude_diaria", "humor_diario", "humor_leituras", "alimentacao_diaria", "sintomas_registro", "receitas", "remedios_tomados", "remedios_doses", "documentos_saude", "consultas", "encaminhamentos", "sugestoes_saude", "atestados", "perfil_clinico", "pedidos_exame", "exames_resultados", "laudos", "perfil_ajustes", "ciclo_menstrual"]
seed = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t}")] for t in TABELAS}

atualizado_em = set()


def rota(caminho, corpo=None):
    hoje = ATUAL[0].isoformat()
    c = corpo or {}
    if caminho == "habitos":
        return {"ok": True, "metas": [{k: v for k, v in p.items() if k in ("chave", "rotulo", "unidade", "minimo", "maximo", "passo", "sugerida", "meta", "dias_com_dado", "dias_na_meta")}
                                      | {"progresso": studio_metas.texto_progresso(p)} for p in studio_metas.progresso()],
                "andamento": [{"id": h["id"], "titulo": h["titulo"], "situacao": h["situacao"], "texto": h["texto"]} for h in studio_metas.em_andamento()]}
    if caminho == "agenda":
        if corpo is None:
            return {"ok": True, "modo": "aparelho", "itens": exames.agenda_do_aparelho()}
        if c.get("acao") != "concluir":
            raise ValueError("ação desconhecida")
        return {"ok": True, **exames.agenda_marcar_aparelho(str(c.get("chave", ""))[:200])}
    if corpo is None:
        if hoje not in atualizado_em:   # o aparelho procura as sugestões de hábito uma vez por dia
            clinico.atualizar(com_modelo=False)
            atualizado_em.add(hoje)
        return {"ok": True, "modo": "aparelho", "sugestoes": [
            {"id": x["id"], "tipo": x["tipo"], "titulo": x["titulo"], "motivo": x["motivo"], "quando": x["quando"] or "", "sugerido": (x.get("criado") or "")[:10], "compromisso": x["compromisso"] or "",
             "contexto": x.get("contexto", ""), "destino": clinico.destino_da_sugestao(x), "pede_data": x["tipo"] in ("consulta", "exame") and not x["compromisso"]} for x in clinico.listar()]}
    sid = int(c.get("id"))
    acao, data, hora = str(c.get("acao", "")), str(c.get("data") or "")[:10], str(c.get("hora") or "")[:5]
    if acao == "aceitar":
        p = clinico.preparar_aceite(sid, data=data, hora=hora)
        return {"ok": True, "modo": "aparelho", "texto": p["feito"], "criar": {"destino": p["destino"], "titulo": p["titulo"], "dia": p["dia"], "hora": p["hora"], "notas": p["notas"],
                                                                                "duracao_min": p["dado"].get("duracao_min", 60), "alertas_min_antes": p["dado"].get("alertas_min_antes", [])}}
    if acao == "concluir":
        return {"ok": True, **clinico.concluir_no_aparelho(sid)}
    if acao == "recusar":
        return {"ok": True, **clinico.recusar(sid)}
    if acao == "adiar":
        return {"ok": True, **clinico.adiar(sid, 14)}
    raise ValueError("ação desconhecida")


def ids():
    return {r["chave"]: r["id"] for r in exames._ler("SELECT id, chave FROM sugestoes_saude")}


passos = []


def passo(dia, caminho, corpo=None, por_chave=None):
    """`por_chave`: o id da sugestão é procurado pela chave (ou pelo prefixo da chave) na hora de rodar, e vai no corpo."""
    ATUAL[0] = date.fromisoformat(dia)
    if por_chave:
        tabela = ids()
        achada = next((i for k, i in tabela.items() if k.startswith(por_chave)), None)
        corpo = {**(corpo or {}), "id": achada if achada is not None else 99999}
    p = {"dia": dia, "caminho": caminho, "corpo": corpo, "por_chave": por_chave}
    try:
        p["esperado"] = json.loads(json.dumps(rota(caminho, corpo), default=str))
    except Exception as e:  # noqa: BLE001
        p["erro"] = str(e)
    passos.append(p)


D1, D2 = "2026-12-09", "2026-12-24"
passo(D1, "sugestoes")
passo(D1, "agenda")
passo(D1, "habitos")
passo(D1, "sugestoes", {"acao": "aceitar"}, "habito|sono|")
passo(D1, "sugestoes", {"acao": "concluir"}, "habito|sono|")
passo(D1, "sugestoes", {"acao": "aceitar"}, "habito|caminhada|")
passo(D1, "sugestoes", {"acao": "concluir"}, "habito|caminhada|")
passo(D1, "sugestoes", {"acao": "aceitar", "data": "2026-12-30", "hora": "14:30"}, "modelo|t-exame")
passo(D1, "sugestoes", {"acao": "aceitar", "data": "2020-01-01"}, "modelo|t-exame")
passo(D1, "sugestoes", {"acao": "aceitar", "hora": "25:99"}, "modelo|t-exame")
passo(D1, "sugestoes", {"acao": "aceitar"}, "modelo|t-cons")
passo(D1, "sugestoes", {"acao": "adiar"}, "modelo|t-cons")
passo(D1, "sugestoes", {"acao": "recusar"}, "habito|agua|")
passo(D1, "sugestoes", {"acao": "recusar"}, "habito|agua|")
passo(D1, "sugestoes", {"acao": "voar"}, "habito|humor|")
passo(D1, "sugestoes", {"acao": "recusar"}, "inexistente|")
passo(D1, "sugestoes")
passo(D1, "habitos")
con2 = banco.conectar()
passo(D1, "agenda", {"acao": "concluir", "chave": "consulta|1|" + (HOJE + timedelta(days=12)).isoformat()})
passo(D1, "agenda", {"acao": "concluir", "chave": "consulta|99|2030-01-01"})
passo(D1, "agenda", {"acao": "voar"})
passo(D1, "agenda")
# quinze dias depois: o hábito aceito é avaliado e a lista é refeita
for n in range(1, 16):   # dias de dados novos para o intervalo depois do aceite
    dia = (date(2026, 12, 9) + timedelta(days=n)).isoformat()
    for m, v in (("passos", 9000), ("sono_total", 470)):
        con2.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, unidade, atualizado) VALUES (?,?,?,?,?)", (dia, m, v, "x", ""))
con2.commit()
con2.close()
passo(D2, "habitos")
passo(D2, "sugestoes")
passo(D2, "agenda")
passo(D2, "sugestoes", {"acao": "adiar"}, "habito|humor|")

(RAIZ / "cloudflare" / "fixtures_saude_acompanhamento.json").write_text(json.dumps({"seed": seed, "passos": passos, "interacoes": {"grupos": conclusoes_.GRUPOS_INTERACAO, "regras": [list(x) for x in conclusoes_.INTERACOES], "marcas": conclusoes_.MARCAS_INTERACAO}}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{len(passos)} passos; {sum(1 for p in passos if 'erro' in p)} com erro esperado")

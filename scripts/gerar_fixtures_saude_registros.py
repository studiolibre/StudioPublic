#!/usr/bin/env python3
"""Gera cloudflare/fixtures_saude_registros.json: uma sequência de operações dos registros da pessoa (remédios, humor, sintomas, alimentação, ciclo, metas,
lembretes, perfil) executada nos módulos Python, com a resposta de cada passo, para o teste da porta em JS (cloudflare/teste_saude_registros.mjs).
Uso: python3 scripts/gerar_fixtures_saude_registros.py"""
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["TZ"] = "America/Sao_Paulo"
os.environ["STUDIO_DB_DIR"] = tempfile.mkdtemp(prefix="fixreg_")
import studio_banco as banco  # noqa: E402
import studio_saude as s  # noqa: E402
import studio_remedios as remedios  # noqa: E402
import studio_humor as humor  # noqa: E402
import studio_sintomas as sintomas  # noqa: E402
import studio_alimentacao as alimentacao  # noqa: E402
import studio_metas as metas  # noqa: E402
import studio_lembretes as lembretes  # noqa: E402
import studio_perfil as perfil  # noqa: E402
import studio_clinico as clinico  # noqa: E402

HOJE = date(2026, 12, 9)
AGORA = datetime(2026, 12, 9, 14, 30, 0)


class DataFixa(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 9)


class HoraFixa(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 9, 14, 30, 0)

    @classmethod
    def today(cls):
        return cls(2026, 12, 9, 14, 30, 0)


for mod in (remedios, humor, sintomas, alimentacao, metas, lembretes, perfil):   # o relógio de todos os módulos fica parado em 09/12/2026 14h30
    if hasattr(mod, "date"):
        mod.date = DataFixa
    if hasattr(mod, "datetime"):
        mod.datetime = HoraFixa

s._garantir_banco()
con = banco.conectar()


def ins(tabela, linha):
    cols = list(linha)
    con.execute(f"INSERT OR REPLACE INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [linha[c] for c in cols])


d = lambda n: (HOJE - timedelta(days=n)).isoformat()  # noqa: E731
for n in range(1, 30):
    ins("saude_diaria", {"dia": d(n), "metrica": "passos", "valor": 4000 + (n * 733) % 7000, "unidade": "count", "atualizado": ""})
    ins("saude_diaria", {"dia": d(n), "metrica": "sono_total", "valor": 150 if n % 9 == 0 else 380 + (n * 17) % 120, "unidade": "min", "atualizado": ""})
    if n % 2:
        ins("saude_diaria", {"dia": d(n), "metrica": "x:dietary_water", "valor": 1200 + (n * 90) % 900, "unidade": "mL", "atualizado": ""})
ins("receitas", {"documento_id": 1, "dia": d(20), "medicamento": "Losartana Potássica (Cozaar)", "dose": "50 mg", "posologia": "1 comprimido de segunda a sexta", "validade": d(-10), "quantidade": ""})
ins("receitas", {"documento_id": 1, "dia": d(20), "medicamento": "Vitamina D3", "dose": "", "posologia": "aos sábados e domingos", "validade": d(40), "quantidade": ""})
ins("receitas", {"documento_id": 2, "dia": d(500), "medicamento": "Antigo", "dose": "", "posologia": "", "validade": "", "quantidade": ""})
for i, (t, tx) in enumerate((("Losartana", "tomadas 1"), ("Losartana", "ignoradas"), ("Omeprazol", "tomadas"), ("Omeprazol", "Interagido, sem registro"))):
    ins("saude_eventos", {"id": f"med{i}", "tipo": "medicamento", "dia": d(3 + i), "inicio": d(3 + i) + "T08:00:00", "titulo": t, "valor": None, "texto": tx, "extra": "{}", "atualizado": ""})
con.commit()
seed = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t}")] for t in ["saude_diaria", "receitas", "saude_eventos"]}


def rota(caminho, corpo=None):
    """Os mesmos caminhos de /api/app/v1 do servidor (studio_painel_saude), com o relógio parado."""
    c = corpo or {}
    dia10 = str(c.get("dia") or "")[:10]
    if corpo is not None:
        if caminho == "humor":
            return {"ok": True, **humor.registrar(c.get("nivel"), dia10, acrescentar=lembretes.humor_por_periodos())}
        if caminho == "metas":
            return {"ok": True, **metas.definir(str(c.get("metrica", "")), c.get("valor"))}
        if caminho == "lembretes":
            return {"ok": True, **lembretes.definir(str(c.get("tipo", "")), str(c.get("alvo", "")), c.get("ativo"), c.get("horarios") or [], c.get("dias", "0123456"), c.get("mostrar_nome", True))}
        if caminho == "perfil":
            if isinstance(c.get("aparelho"), dict):
                return {"ok": True, "aplicados": perfil.aplicar_aparelho(c["aparelho"])["aplicados"]}
            if c.get("acao") == "adicionar_item":
                clinico.perfil_adicionar(str(c.get("tipo", "")), str(c.get("texto", "")), str(c.get("desde", "")).strip())
                return {"ok": True}
            if c.get("acao") == "remover_item":
                clinico.perfil_remover(int(c.get("id") or 0))
                return {"ok": True}
            perfil.definir(str(c.get("campo", "")), c.get("valor"))
            return {"ok": True}
        if caminho == "ciclo":
            if str(c.get("acao", "registrar")) == "remover":
                perfil.remover_fluxo(str(c.get("dia", "")))
                return {"ok": True}
            return {"ok": True, **perfil.registrar_fluxo(dia10, c.get("fluxo", 2))}
        if caminho == "sintomas":
            if str(c.get("acao", "registrar")) == "remover":
                sintomas.remover(c.get("id"))
                return {"ok": True}
            return {"ok": True, **sintomas.registrar(str(c.get("sintoma", "")), c.get("intensidade", 2), dia10)}
        if caminho == "remedios":
            a = str(c.get("acao", "marcar"))
            if a == "adicionar":
                return {"ok": True, **remedios.adicionar(str(c.get("nome", "")), str(c.get("tipo", "medicamento")), str(c.get("dose", "")), str(c.get("frequencia", "")))}
            if a == "remover":
                remedios.remover(c.get("id"))
                return {"ok": True}
            return {"ok": True, **remedios.marcar(str(c.get("chave", "")), c.get("tomado"), dia10)}
        if caminho == "alimentacao":
            return {"ok": True, **alimentacao.registrar(str(c.get("grupo", "")), c.get("porcoes"), dia10)}
    hoje = HOJE.isoformat()
    if caminho == "habitos":
        return {"ok": True, "metas": [{k: v for k, v in p.items() if k in ("chave", "rotulo", "unidade", "minimo", "maximo", "passo", "sugerida", "meta", "dias_com_dado", "dias_na_meta")}
                                      | {"progresso": metas.texto_progresso(p)} for p in metas.progresso()], "andamento": []}
    if caminho == "humor":
        return {"ok": True, "dia": hoje, "nivel": humor.do_dia(), "niveis": [{"nivel": n, "rotulo": r} for n, r in humor.NIVEIS], "semana": humor.semana()}
    if caminho == "perfil":
        pp = perfil.ler()
        return {"ok": True, "perfil": {k: pp[k] for k in perfil.CAMPOS}, "idade": perfil.idade(pp), "ciclo_ativo": perfil.ciclo_ativo(pp), "opcoes": perfil.opcoes(pp),
                "itens": [{"id": r["id"], "tipo": r["tipo"], "texto": r["texto"], "desde": r["desde"]} for r in clinico.perfil_listar()],
                "tipos": [{"valor": k, "rotulo": v.capitalize()} for k, v in clinico.PERFIL_TIPOS.items()]}
    if caminho == "ciclo":
        return {"ok": True, "ativo": perfil.ciclo_ativo(), "fluxos": [{"nivel": n, "rotulo": r} for n, r in perfil.FLUXOS], "resumo": perfil.ciclos(HOJE),
                "dias": perfil.dias_de_fluxo((HOJE - timedelta(days=90)).isoformat())}
    if caminho == "sintomas":
        return {"ok": True, "dia": hoje, "catalogo": list(sintomas.CATALOGO), "intensidades": [{"nivel": n, "rotulo": r} for n, r in sintomas.INTENSIDADES], "semana": sintomas.semana()}
    if caminho == "lembretes":
        return {"ok": True, "lembretes": lembretes.listar(), "proximos": lembretes.proximos(AGORA), "dias": list(lembretes.DIAS_SEMANA)}
    if caminho == "remedios":
        return {"ok": True, "dia": hoje, "remedios": [{k: o.get(k, "") for k in ("chave", "nome", "origem", "detalhe", "id", "tomado", "tipo", "doses", "tomado_texto", "resumo")} for o in remedios.lista_completa(hoje=HOJE)]}
    if caminho == "alimentacao":
        return {"ok": True, "dia": hoje, "grupos": [{"chave": g, "rotulo": r, "porcoes": n} for (g, r), n in zip(alimentacao.GRUPOS, alimentacao.do_dia(hoje).values())], "semana": alimentacao.semana()}
    raise KeyError(caminho)


LER = ["humor", "sintomas", "alimentacao", "remedios", "habitos", "perfil", "ciclo", "lembretes"]
ops = [
    ("perfil", {"campo": "sexo", "valor": "feminino"}), ("perfil", {"campo": "nascimento", "valor": "1990-12-10"}), ("perfil", {"campo": "nome", "valor": "  Ana   Souza "}),
    ("perfil", {"campo": "fase", "valor": "paternidade_recente"}), ("perfil", {"campo": "fase", "valor": "gestante"}), ("perfil", {"campo": "sangue", "valor": "X+"}),
    ("perfil", {"aparelho": {"sexo": "masculino", "sangue": "O+", "nascimento": "1985-02-03"}}),
    ("perfil", {"acao": "adicionar_item", "tipo": "alergia", "texto": "Dipirona", "desde": "2015"}), ("perfil", {"acao": "adicionar_item", "tipo": "Condição", "texto": "Asma"}),
    ("perfil", {"acao": "adicionar_item", "tipo": "xyz", "texto": "Asma"}), ("perfil", {"acao": "adicionar_item", "tipo": "convenio", "texto": "A", "desde": ""}),
    ("perfil", {"acao": "remover_item", "id": 99}),
    ("humor", {"nivel": 4}), ("humor", {"nivel": 9}), ("humor", {"nivel": 2, "dia": d(2)}), ("humor", {"nivel": 3, "dia": d(30)}), ("humor", {"nivel": 3, "dia": d(-1)}),
    ("sintomas", {"sintoma": "dor no peito", "intensidade": 3}), ("sintomas", {"sintoma": "  coceira   no olho ", "intensidade": 1, "dia": d(1)}), ("sintomas", {"sintoma": "", "intensidade": 1}),
    ("sintomas", {"sintoma": "Tosse", "intensidade": 7}), ("sintomas", {"sintoma": "Tosse", "intensidade": 2}), ("sintomas", {"sintoma": "Tosse", "intensidade": 3}),
    ("alimentacao", {"grupo": "frutas", "porcoes": 3}), ("alimentacao", {"grupo": "agua", "porcoes": 6}), ("alimentacao", {"grupo": "agua", "porcoes": 99}), ("alimentacao", {"grupo": "x", "porcoes": 1}),
    ("alimentacao", {"grupo": "legumes", "porcoes": 2, "dia": d(1)}), ("alimentacao", {"grupo": "frutas", "porcoes": 4, "dia": d(1)}),
    ("remedios", {"acao": "adicionar", "nome": "Ômega 3", "tipo": "suplemento", "dose": "1 cápsula", "frequencia": "ao dia"}), ("remedios", {"acao": "adicionar", "nome": "Ômega 3"}),
    ("remedios", {"acao": "adicionar", "nome": "Fisioterapia", "tipo": "procedimento"}), ("remedios", {"acao": "adicionar", "nome": "Coisa", "tipo": "outro"}),
    ("remedios", {"chave": "losartana-potassica", "tomado": True}), ("remedios", {"chave": "losartana-potassica", "tomado": True}), ("remedios", {"chave": "vitamina-d3", "tomado": True, "dia": d(1)}),
    ("remedios", {"chave": "nada", "tomado": True}), ("remedios", {"chave": "omega-3", "tomado": True}), ("remedios", {"chave": "omega-3", "tomado": False}),
    ("remedios", {"acao": "remover", "id": 2}), ("remedios", {"acao": "remover", "id": 77}),
    ("ciclo", {"acao": "registrar", "dia": d(40), "fluxo": 2}), ("ciclo", {"acao": "registrar", "dia": d(39), "fluxo": 3}), ("ciclo", {"acao": "registrar", "dia": d(12), "fluxo": 1}),
    ("ciclo", {"acao": "registrar", "dia": d(11), "fluxo": 2}), ("ciclo", {"acao": "registrar", "dia": d(70), "fluxo": 2}), ("ciclo", {"acao": "registrar", "dia": d(400), "fluxo": 2}),
    ("ciclo", {"acao": "registrar", "dia": d(1), "fluxo": 5}), ("ciclo", {"acao": "remover", "dia": d(39)}),
    ("metas", {"metrica": "agua", "valor": 8}), ("metas", {"metrica": "sono", "valor": "7,5"}), ("metas", {"metrica": "passos", "valor": 99999}), ("metas", {"metrica": "x", "valor": 1}),
    ("metas", {"metrica": "passos", "valor": "abc"}), ("metas", {"metrica": "frutas_legumes", "valor": 5}), ("metas", {"metrica": "frutas_legumes", "valor": None}),
    ("lembretes", {"tipo": "humor", "ativo": True, "horarios": ["09:00", "21:00", "09:00"], "dias": "0123456"}),
    ("lembretes", {"tipo": "remedio", "alvo": "losartana-potassica", "ativo": True, "horarios": ["08:00", "20:30"], "dias": "01234", "mostrar_nome": False}),
    ("lembretes", {"tipo": "remedio", "alvo": "vitamina-d3", "ativo": True, "horarios": ["25:00"]}), ("lembretes", {"tipo": "remedio", "alvo": "vitamina-d3", "ativo": True, "horarios": []}),
    ("lembretes", {"tipo": "remedio", "alvo": "nada", "ativo": False}), ("lembretes", {"tipo": "outro"}),
    ("lembretes", {"tipo": "remedio", "alvo": "vitamina-d3", "ativo": True, "horarios": ["10:00", "16:00", "18:00", "19:00", "20:00", "21:00", "22:00"]}),
    ("humor", {"nivel": 5}), ("humor", {"nivel": 1}),
]
passos = []
for rot in LER:
    passos.append({"caminho": rot, "corpo": None, "esperado": rota(rot)})
for caminho, corpo in ops:
    try:
        r = rota(caminho, corpo)
        passo = {"caminho": caminho, "corpo": corpo, "esperado": r}
    except (clinico.ErroClinico, remedios.ErroRemedios, humor.ErroHumor, sintomas.ErroSintomas, alimentacao.ErroAlimentacao, perfil.ErroPerfil, metas.ErroMetas, lembretes.ErroLembretes) as ex:
        passo = {"caminho": caminho, "corpo": corpo, "erro": str(ex)}
    passos.append(passo)
    if caminho in ("remedios", "lembretes", "humor", "perfil", "ciclo"):   # a leitura logo depois de cada gravação importante
        passos.append({"caminho": caminho, "corpo": None, "esperado": rota(caminho)})
for rot in LER:
    passos.append({"caminho": rot, "corpo": None, "esperado": rota(rot)})
for dia_cmd in (d(3),):   # a posologia em texto livre
    pass
posologias = ["segunda a sexta", "aos sábados e domingos", "dias úteis", "fins de semana", "terça e quinta", "de sexta a segunda", "2ª a 6ª", "tomar 1 por dia", ""]
saida = {"seed": seed, "passos": passos, "posologias": [[t, lembretes.dias_da_posologia(t)] for t in posologias]}
(RAIZ / "cloudflare" / "fixtures_saude_registros.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("ok", len(passos), "passos,", sum(1 for p in passos if "erro" in p), "erros esperados")

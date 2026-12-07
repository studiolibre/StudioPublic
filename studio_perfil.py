#!/usr/bin/env python3
"""Perfil de saúde da pessoa: sexo, nascimento, tipo sanguíneo, atividade sexual, fase hormonal, gestação e ciclo menstrual.

Parte vem da ficha de saúde do iPhone (sexo biológico, nascimento e tipo sanguíneo, que o app lê do aparelho): o que a pessoa preenche aqui vale mais
que o que veio do aparelho. As condições, cirurgias e alergias continuam em `studio_clinico` (perfil_clinico). Tudo isso entra no contexto das sugestões e
das conclusões, sem nunca virar diagnóstico. Dados por pessoa (cada pessoa tem o próprio banco).

Regras de exibição (decisão do usuário em 05/12/2026): feminino registra o ciclo sozinho; masculino não tem ciclo nem gestação; "prefiro não informar" mostra
a caixa "Registrar ciclo menstrual", que liga a subaba Ciclo e as perguntas de gestação.
"""
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402

SEXOS = (("feminino", "Feminino"), ("masculino", "Masculino"), ("nao_informado", "Prefiro não dizer"))     # sexo biológico: define as funções do corpo (ciclo, gestação)
GENEROS = (("mulher", "Mulher"), ("homem", "Homem"), ("nao_binario", "Não binário"), ("nao_informado", "Prefiro não dizer"))   # identidade de gênero: só informa como a pessoa se vê
ATIVIDADE = (("nao_informado", "Prefiro não informar"), ("assexual", "Assexual"), ("nao", "Sem atividade sexual no momento"),
             ("fixa", "Com parceria fixa"), ("varias", "Com mais de uma parceria"))
FASES = (("nenhuma", "Nenhuma"), ("adulto_jovem", "Adulto jovem"), ("meia_idade", "Meia-idade"), ("terceira_idade", "Terceira idade"),
         ("planejando", "Planejando ter filhos"), ("terapia_hormonal", "Em terapia hormonal"),
         ("gestante", "Gestante"), ("pos_parto", "Pós-parto"), ("amamentando", "Amamentando"),
         ("climaterio", "Climatério"), ("menopausa", "Menopausa"), ("pos_menopausa", "Pós-menopausa"),
         ("paternidade_recente", "Paternidade recente"), ("andropausa", "Andropausa"))
# Fases que só se aplicam a um sexo; as demais valem para todos. "Prefiro não informar" vê todas.
FASES_DO_SEXO = {"gestante": "feminino", "pos_parto": "feminino", "amamentando": "feminino", "climaterio": "feminino", "menopausa": "feminino",
                 "pos_menopausa": "feminino", "paternidade_recente": "masculino", "andropausa": "masculino"}
SANGUE = ("", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
FLUXOS = ((1, "Leve"), (2, "Moderado"), (3, "Intenso"))
CAMPOS = ("nome", "sexo", "genero", "ciclo", "nascimento", "sangue", "atividade", "fase")
PADRAO = {"nome": "", "sexo": "nao_informado", "genero": "nao_informado", "ciclo": "0", "nascimento": "", "sangue": "", "atividade": "nao_informado", "fase": "nenhuma"}


def fase_serve(fase: str, sexo: str) -> bool:
    """A fase se aplica ao sexo informado? Sem sexo informado, todas se aplicam."""
    exclusiva = FASES_DO_SEXO.get(fase)
    return exclusiva is None or sexo in (exclusiva, "nao_informado")
DIAS_EDITAVEIS = 365      # o ciclo aceita histórico: a pessoa pode informar as últimas menstruações de uma vez


class ErroPerfil(Exception):
    pass


def _ler(sql: str, p: tuple = ()) -> list:
    con = banco.conectar()
    try:
        return [dict(r) for r in con.execute(sql, p).fetchall()]
    finally:
        con.close()


def _gravar(chave: str, valor: str, origem: str = "usuario") -> None:
    con = banco.conectar()
    try:
        con.execute("INSERT INTO perfil_ajustes (chave, valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", ("p_" + chave, valor))
        con.execute("INSERT INTO perfil_ajustes (chave, valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", ("po_" + chave, origem))
        con.commit()
    finally:
        con.close()


def ler() -> dict:
    """Os campos do perfil já coerentes entre si (masculino nunca tem ciclo nem fases femininas; gestação e amamentação são fases da vida)."""
    bruto = {r["chave"]: r["valor"] for r in _ler("SELECT chave, valor FROM perfil_ajustes WHERE chave LIKE 'p\\_%' ESCAPE '\\' OR chave LIKE 'po\\_%' ESCAPE '\\'")}
    p = {c: bruto.get("p_" + c, PADRAO[c]) or PADRAO[c] for c in CAMPOS}
    p["nome"] = bruto.get("p_nome", "")
    p["nascimento"] = bruto.get("p_nascimento", "")
    p["sangue"] = bruto.get("p_sangue", "")
    antigo = bruto.get("p_gestacao", "")
    if p["fase"] == "nenhuma" and antigo in ("gestante", "amamentando"):
        p["fase"] = antigo      # o campo Gestação deixou de existir: virou fase da vida
    if p["atividade"] not in [x[0] for x in ATIVIDADE]:
        p["atividade"] = "nao_informado"
    if p["sexo"] == "masculino":
        p["ciclo"] = "0"
    elif p["sexo"] == "feminino":
        p["ciclo"] = "1"
    if not fase_serve(p["fase"], p["sexo"]):
        p["fase"] = "nenhuma"
    if p["genero"] not in [x[0] for x in GENEROS]:
        p["genero"] = "nao_informado"
    p["gestacao"] = p["fase"] if p["fase"] in ("gestante", "amamentando") else "nao"
    p["origem"] = {c: bruto.get("po_" + c, "") for c in CAMPOS}
    return p


def tratamento(p: dict = None) -> str:
    """Instrução de tratamento para as análises e para o Perguntar (vazia quando a pessoa não informou o gênero).
    A linguagem segue a identidade de gênero; o sexo biológico continua valendo só para o corpo (faixas de referência, ciclo, gestação, fases da vida)."""
    p = p or ler()
    g, s = p.get("genero", "nao_informado"), p.get("sexo", "nao_informado")
    linguagem = {"mulher": "Trate a pessoa no feminino (a paciente, ela).", "homem": "Trate a pessoa no masculino (o paciente, ele).",
                 "nao_binario": "Use linguagem neutra, sem flexão de gênero (evite o/a, ele/ela, adjetivos que marquem gênero; prefira 'a pessoa')."}.get(g, "")
    if not linguagem:
        return ""
    corpo = {"feminino": "feminino", "masculino": "masculino"}.get(s)
    base = {"mulher": "feminino", "homem": "masculino"}.get(g)
    if corpo and corpo != base:
        nota = (f" O sexo biológico informado é {corpo}: use-o, e só ele, para faixas de referência, ciclo, gestação, fases da vida e outras funções do corpo. "
                "Não comente a diferença entre sexo biológico e identidade de gênero, não pergunte sobre isso e não sugira mudar nenhum dos dois.")
    elif corpo:
        nota = f" O sexo biológico informado é {corpo}; use-o para faixas de referência, ciclo, gestação e fases da vida."
    else:
        nota = " O sexo biológico não foi informado: não presuma funções do corpo (ciclo, gestação) pela identidade de gênero."
    return linguagem + nota


def ciclo_ativo(p: dict = None) -> bool:
    p = p or ler()
    return p["sexo"] == "feminino" or (p["sexo"] == "nao_informado" and p["ciclo"] == "1")


def idade(p: dict = None, hoje: date = None) -> int:
    p = p or ler()
    try:
        n = date.fromisoformat(p["nascimento"])
    except (TypeError, ValueError):
        return 0
    hoje = hoje or date.today()
    return hoje.year - n.year - ((hoje.month, hoje.day) < (n.month, n.day))


def opcoes(p: dict = None) -> dict:
    """O que a tela deve oferecer para o sexo escolhido: caixa do ciclo só para 'prefiro não informar'; fases e gestação conforme o caso."""
    p = p or ler()
    s = p["sexo"]
    fases = [f for f in FASES if fase_serve(f[0], s)]
    return {"mostrar_caixa_ciclo": s == "nao_informado", "fases": [{"valor": v, "rotulo": r} for v, r in fases],
            "sexos": [{"valor": v, "rotulo": r} for v, r in SEXOS], "generos": [{"valor": v, "rotulo": r} for v, r in GENEROS], "atividade": [{"valor": v, "rotulo": r} for v, r in ATIVIDADE],
            "sangue": [s_ for s_ in SANGUE if s_]}


def definir(campo: str, valor, origem: str = "usuario") -> dict:
    if campo not in CAMPOS:
        raise ErroPerfil("Campo desconhecido.")
    v = str(valor if valor is not None else "").strip()
    validos = {"sexo": [x[0] for x in SEXOS], "genero": [x[0] for x in GENEROS], "atividade": [x[0] for x in ATIVIDADE], "fase": [x[0] for x in FASES],
               "sangue": list(SANGUE), "ciclo": ["0", "1"]}
    if campo == "ciclo":
        v = "1" if v in ("1", "true", "True", "on", "sim") else "0"
    if campo in validos and v not in validos[campo]:
        raise ErroPerfil("Escolha uma das opções da lista.")
    if campo == "nome":
        v = " ".join(v.split())[:80]
    if campo == "nascimento":
        try:
            n = date.fromisoformat(v) if v else None
        except ValueError:
            raise ErroPerfil("A data de nascimento é AAAA-MM-DD.") from None
        if n and not (date(1900, 1, 1) <= n <= date.today()):
            raise ErroPerfil("Data de nascimento inválida.")
    atual = ler()
    if campo == "fase" and not fase_serve(v, atual["sexo"]):
        raise ErroPerfil("Essa opção não se aplica ao sexo informado.")
    if campo == "ciclo" and v == "1" and atual["sexo"] == "masculino":
        raise ErroPerfil("O registro de ciclo não se aplica ao sexo informado.")
    _gravar(campo, v, origem)
    return ler()


def aplicar_aparelho(dados: dict) -> dict:
    """Ficha de saúde do iPhone: sexo, nascimento e tipo sanguíneo entram só onde a pessoa ainda não preencheu (o que ela digitou vale mais)."""
    p = ler()
    feito = []
    for campo in ("sexo", "nascimento", "sangue"):
        v = str((dados or {}).get(campo) or "").strip()
        if not v or p["origem"].get(campo) == "usuario":
            continue
        try:
            definir(campo, v, "aparelho")
            feito.append(campo)
        except ErroPerfil:
            continue
    return {"aplicados": feito, **ler()}


# ---------------------------------------------------------------------------------------- ciclo menstrual
def registrar_fluxo(dia: str = "", fluxo=2, hoje: date = None) -> dict:
    hoje = hoje or date.today()
    if not ciclo_ativo():
        raise ErroPerfil("O ciclo menstrual não está ativo no perfil.")
    try:
        n = int(fluxo)
    except (TypeError, ValueError):
        raise ErroPerfil("Escolha o fluxo: leve, moderado ou intenso.") from None
    if n not in dict(FLUXOS):
        raise ErroPerfil("Escolha o fluxo: leve, moderado ou intenso.")
    try:
        d = date.fromisoformat(dia) if dia else hoje
    except ValueError:
        raise ErroPerfil("Data inválida.") from None
    if d > hoje or (hoje - d).days > DIAS_EDITAVEIS:
        raise ErroPerfil(f"Só dá para registrar o dia de hoje e os {DIAS_EDITAVEIS} dias anteriores.")
    con = banco.conectar()
    try:
        con.execute("INSERT INTO ciclo_menstrual (dia, fluxo, atualizado) VALUES (?,?,?) ON CONFLICT(dia) DO UPDATE SET fluxo=excluded.fluxo, atualizado=excluded.atualizado",
                    (d.isoformat(), n, datetime.now().isoformat(timespec="seconds")))
        con.commit()
    finally:
        con.close()
    return {"dia": d.isoformat(), "fluxo": n, "rotulo": dict(FLUXOS)[n]}


def remover_fluxo(dia: str) -> None:
    con = banco.conectar()
    try:
        con.execute("DELETE FROM ciclo_menstrual WHERE dia = ?", (str(dia)[:10],))
        con.commit()
    finally:
        con.close()


def dias_de_fluxo(de: str = "") -> list:
    return _ler("SELECT dia, fluxo FROM ciclo_menstrual WHERE dia >= ? ORDER BY dia", (de or "0000",))


def ciclos(hoje: date = None) -> dict:
    """Início de cada menstruação (primeiro dia de uma sequência de dias de fluxo; 3 dias ou mais sem fluxo separam as menstruações), duração dos ciclos
    entre inícios, a média e a previsão do próximo início (média dos últimos ciclos). Sem dado suficiente, a previsão fica vazia."""
    hoje = hoje or date.today()
    inicios, anterior = [], None
    for r in dias_de_fluxo():
        d = date.fromisoformat(r["dia"])
        if anterior is None or (d - anterior).days > 3:
            inicios.append(d)
        anterior = d
    duracoes = [(b - a).days for a, b in zip(inicios, inicios[1:])]
    ult = duracoes[-6:]
    media = round(sum(ult) / len(ult)) if ult else 0
    prox = (inicios[-1] + timedelta(days=media)).isoformat() if inicios and media else ""
    return {"inicios": [d.isoformat() for d in inicios], "duracoes": duracoes, "media": media, "ultimo_inicio": inicios[-1].isoformat() if inicios else "",
            "proximo_previsto": prox, "dias_desde_o_ultimo": (hoje - inicios[-1]).days if inicios else 0}


# ---------------------------------------------------------------------------------------- sugestões e contexto do modelo
def _consulta_recente(f: dict, padrao: str, dias: int, hoje: date) -> bool:
    for c in f.get("consultas", []):
        if re.search(padrao, (c.get("especialidade") or ""), re.I):
            try:
                if (hoje - date.fromisoformat(c["dia"])).days <= dias:
                    return True
            except (TypeError, ValueError):
                continue
    return False


def sugestoes(f: dict, hoje: date, cand) -> list:
    """Candidatas que nascem do perfil (mesmo formato de studio_clinico._cand): acompanhamento da gestação, regularidade do ciclo e consulta de rotina
    por sexo e fase da vida. Nunca diagnostica nem orienta remédio."""
    p, saida = ler(), []
    ano = hoje.isocalendar()
    sem = f"{ano[0]}-{ano[1]:02d}"
    gineco = r"ginecolog|obstetr"
    if p["gestacao"] == "gestante" and not _consulta_recente(f, gineco, 60, hoje):
        saida.append(cand(f"perfil|prenatal|{sem}", "consulta", "Manter o acompanhamento pré-natal em dia",
                          "Você informou que está gestante e não há consulta de obstetrícia ou ginecologia registrada nos últimos 60 dias. "
                          "Para quê: as consultas regulares permitem acompanhar a gestação e tirar dúvidas.", hoje.isoformat(), [], acao="marcar consulta de pré-natal"))
    if ciclo_ativo(p) and p["gestacao"] == "nao" and p["fase"] not in ("menopausa", "pos_menopausa", "pos_parto", "amamentando"):
        c = ciclos(hoje)
        irregular = len(c["duracoes"]) >= 3 and (min(c["duracoes"][-6:]) < 21 or max(c["duracoes"][-6:]) > 38 or max(c["duracoes"][-6:]) - min(c["duracoes"][-6:]) > 9)
        atrasado = len(c["duracoes"]) >= 2 and c["dias_desde_o_ultimo"] > max(45, c["media"] + 14)
        if (irregular or atrasado) and not _consulta_recente(f, gineco, 90, hoje):
            motivo = (f"Os últimos ciclos registrados tiveram de {min(c['duracoes'][-6:])} a {max(c['duracoes'][-6:])} dias, uma variação maior que a usual."
                      if irregular else f"Já se passaram {c['dias_desde_o_ultimo']} dias desde o início da última menstruação registrada, mais que o seu intervalo habitual de {c['media']} dias.")
            saida.append(cand(f"perfil|ciclo|{sem}", "consulta", "Conversar com o ginecologista sobre o ciclo menstrual", motivo +
                              " Para quê: levar o registro dos ciclos ajuda o médico a entender o padrão e a combinar o acompanhamento.", hoje.isoformat(), [], acao="conversar com o ginecologista sobre o ciclo"))
    a = idade(p, hoje)
    if p["sexo"] == "feminino" and (p["fase"] in ("climaterio", "menopausa", "pos_menopausa", "pos_parto") or a >= 40) and not _consulta_recente(f, gineco, 365, hoje):
        rotulo_fase = dict(FASES)[p["fase"]].lower()
        saida.append(cand("perfil|ginecologia", "consulta", "Marcar a consulta ginecológica de acompanhamento",
                          "Não há consulta de ginecologia registrada no último ano" + (f" e você informou a fase {rotulo_fase}." if p["fase"] != "nenhuma" else ".") +
                          " Para quê: o acompanhamento regular nesta fase da vida ajuda a cuidar de sintomas e de exames de rotina.", hoje.isoformat(), [], acao="marcar consulta ginecológica"))
    if p["sexo"] == "masculino" and (p["fase"] == "andropausa" or a >= 45) and not _consulta_recente(f, r"urolog|endocrin|clinic", 365, hoje):
        saida.append(cand("perfil|urologia", "consulta", "Marcar a consulta de acompanhamento da saúde do homem",
                          "Não há consulta de urologia, endocrinologia ou clínica geral registrada no último ano" + (" e você informou andropausa." if p["fase"] == "andropausa" else ".") +
                          " Para quê: a consulta regular permite conversar sobre sintomas e sobre os exames de rotina indicados para a sua idade.", hoje.isoformat(), [], acao="marcar consulta de rotina"))
    return saida


def resumo_para_modelo(hoje: date = None) -> dict:
    """O perfil enxuto para o modelo (sem data de nascimento: só a idade)."""
    hoje = hoje or date.today()
    p = ler()
    r = {"sexo": dict(SEXOS)[p["sexo"]], "idade": idade(p, hoje) or None, "tipo_sanguineo": p["sangue"] or None, "atividade_sexual": dict(ATIVIDADE)[p["atividade"]],
         "fase_hormonal": dict(FASES)[p["fase"]]}
    if ciclo_ativo(p):
        c = ciclos(hoje)
        r["ciclo"] = {"ciclos_registrados": len(c["duracoes"]), "media_dias": c["media"] or None, "dias_desde_o_ultimo_inicio": c["dias_desde_o_ultimo"] if c["ultimo_inicio"] else None}
    return {k: v for k, v in r.items() if v not in (None, "")}

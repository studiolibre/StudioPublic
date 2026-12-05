#!/usr/bin/env python3
"""Memória clínica do Studio Health: perfil de saúde e sugestões de acompanhamento.

O perfil guarda o que o usuário informa (condições, cirurgias, alergias, convênio, médicos). As sugestões nascem dos documentos já confirmados
(receitas, encaminhamentos, atestados, laudos, pedidos de exame): retorno ao médico perto do fim do suprimento de um remédio, consulta sobre
fisioterapia depois de um atestado com CID de joelho, pedidos de exame sem resultado. São SUGESTÕES para conversar com o médico, nunca diagnóstico
nem orientação sobre dose. Nada vai para o Lembretes sem o usuário aceitar.

Duas camadas: regras (sempre) e um modelo (nuvem, com o local de reserva) que revisa o texto das sugestões levando em conta o perfil (por exemplo,
o encaminhamento cita a UBS, mas com convênio a retirada de pontos pode ser feita na rede credenciada) e pode acrescentar até 3 sugestões, cada uma
com os documentos de que veio. O que o modelo devolve é conferido: documento tem que existir, e texto que fale de dose, suspensão ou diagnóstico é descartado.

Uso:
    python3 studio_clinico.py --sugestoes [--todas]     lista as sugestões abertas (ou todas)
    python3 studio_clinico.py --atualizar               procura sugestões novas nos documentos confirmados
    python3 studio_clinico.py --aceitar ID              vira lembrete (consulta ou exame) 
    python3 studio_clinico.py --recusar ID              não mostra mais
    python3 studio_clinico.py --adiar ID --dias 14      volta a aparecer depois
    python3 studio_clinico.py --perfil                  mostra o perfil
    python3 studio_clinico.py --perfil-add TIPO --texto "..." [--desde AAAA-MM-DD]
    python3 studio_clinico.py --perfil-rm ID
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import studio_agenda as agenda  # noqa: E402
import studio_exames as ex  # noqa: E402
import studio_feriados as feriados  # noqa: E402
import studio_habitos as habitos  # noqa: E402

PERFIL_TIPOS = {"condicao": "condição ou doença", "cirurgia": "cirurgia ou procedimento", "alergia": "alergia", "convenio": "convênio ou plano",
                "medico": "médico ou serviço de confiança", "outro": "outra informação"}
TIPOS_SUGESTAO = ("consulta", "exame", "habito")
TIPOS_DO_MODELO = ("consulta", "exame")
ANTECEDENCIA_RETORNO = 7          # dias antes do fim previsto do remédio
IDADE_MAXIMA_DIAS = 180           # documento mais antigo que isso não sustenta mais uma sugestão de consulta, retorno ou exame
RETORNO_VENCIDO_DIAS = 60         # receita vencida há mais que isso: já não há retorno a marcar (foi renovada, parada ou trocada)
SEM_QUANTIDADE_DIAS = 30          # receita de controle especial vale 30 dias quando a quantidade não permite calcular


class ErroClinico(Exception):
    pass


def _norm(t: str) -> str:
    return ex._norm(t)


# --------------------------------------------------------------------------------------------
# Perfil
# --------------------------------------------------------------------------------------------
def perfil_listar() -> list:
    return ex._ler("SELECT * FROM perfil_clinico ORDER BY tipo, id")


def perfil_adicionar(tipo: str, texto: str, desde: str = "") -> dict:
    tipo = _norm(tipo).replace(" ", "_")
    if tipo not in PERFIL_TIPOS:
        raise ErroClinico("Tipo inválido. Use: " + ", ".join(PERFIL_TIPOS) + ".")
    texto = ex._limpo(texto, 200)
    if len(texto) < 2:
        raise ErroClinico("Escreva a informação (por exemplo: asma, uma alergia ou o nome do convênio).")
    if desde and not re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?", desde):
        raise ErroClinico("A data de início é AAAA ou AAAA-MM-DD.")
    ex._escrever(lambda con: con.execute("INSERT OR IGNORE INTO perfil_clinico (tipo, texto, desde, fonte, criado) VALUES (?,?,?,?,?)",
                                         (tipo, texto, desde, "usuario", ex._agora())))
    return {"tipo": tipo, "texto": texto, "desde": desde}


def perfil_remover(pid: int) -> dict:
    n = ex._escrever(lambda con: con.execute("DELETE FROM perfil_clinico WHERE id = ?", (int(pid),)).rowcount)
    if not n:
        raise ErroClinico(f"Não há item {pid} no perfil.")
    return {"removido": int(pid)}


def _ajuste(chave: str) -> str:
    r = ex._ler("SELECT valor FROM perfil_ajustes WHERE chave = ?", (chave,))
    return r[0]["valor"] if r else ""


def _definir_ajuste(chave: str, valor: str) -> None:
    ex._escrever(lambda con: con.execute("INSERT INTO perfil_ajustes (chave, valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", (chave, valor)))


def registrar_acesso(agora: datetime = None) -> None:
    """Guarda quando a pessoa abriu o app pela última vez (no máximo uma gravação a cada 10 minutos). Serve aos avisos de ausência."""
    agora = agora or datetime.now()
    ultimo = _ajuste("app_ultimo_acesso")
    try:
        if ultimo and (agora - datetime.fromisoformat(ultimo)).total_seconds() < 600:
            return
    except ValueError:
        pass
    _definir_ajuste("app_ultimo_acesso", agora.isoformat(timespec="seconds"))


def perfil_pendente(hoje: date = None) -> bool:
    """True no primeiro acesso: o perfil está vazio, a pessoa nunca o concluiu e não o adiou. A tela de Perfil é oferecida logo na entrada."""
    hoje = hoje or date.today()
    if perfil_listar() or _ajuste("perfil_concluido"):
        return False
    return _ajuste("perfil_adiado") <= hoje.isoformat()


def perfil_concluir(hoje: date = None) -> dict:
    """A pessoa terminou de informar (ou não tem nada a informar): o convite deixa de aparecer. O Perfil de saúde continua disponível em Ajustes."""
    _definir_ajuste("perfil_concluido", (hoje or date.today()).isoformat())
    return {"concluido": True}


def perfil_adiar(dias: int = 7, hoje: date = None) -> dict:
    volta = ((hoje or date.today()) + timedelta(days=max(1, min(int(dias), 90)))).isoformat()
    _definir_ajuste("perfil_adiado", volta)
    return {"volta_em": volta}


def relatorio_perfil() -> str:
    rows = perfil_listar()
    if not rows:
        return ("O perfil de saúde está vazio. Registre o que quiser (nada é obrigatório): "
                "studio health --labs profile add condition|surgery|allergy|insurance|doctor|other TEXTO")
    linhas = ["Perfil de saúde:"]
    for r in rows:
        linhas.append(f"{r['id']}. {PERFIL_TIPOS.get(r['tipo'], r['tipo']).capitalize()}: {r['texto']}" + (f" (desde {r['desde']})" if r["desde"] else "") + ".")
    return "\n".join(linhas)


# --------------------------------------------------------------------------------------------
# Fatos e regras
# --------------------------------------------------------------------------------------------
CLASSES = (
    ("antidepressivo", ("escitalopram", "citalopram", "sertralina", "fluoxetina", "paroxetina", "fluvoxamina", "venlafaxina", "desvenlafaxina", "duloxetina",
                        "bupropiona", "mirtazapina", "amitriptilina", "nortriptilina", "clomipramina", "trazodona", "vortioxetina")),
    ("antipsicótico", ("quetiapina", "olanzapina", "risperidona", "aripiprazol", "haloperidol", "clozapina", "ziprasidona", "lurasidona", "amissulprida")),
    ("ansiolítico ou calmante", ("clonazepam", "alprazolam", "diazepam", "lorazepam", "bromazepam", "buspirona")),
    ("estabilizador de humor ou anticonvulsivante", ("litio", "lamotrigina", "valproato", "acido valproico", "carbamazepina", "oxcarbazepina", "topiramato")),
    ("para atenção e hiperatividade", ("metilfenidato", "lisdexanfetamina", "atomoxetina")),
    ("para dormir", ("zolpidem", "zopiclona", "melatonina")),
)

_BANIDO = re.compile(r"(?i)\b(dose|doses|aument\w*|reduz\w*|diminu\w*|suspend\w*|interromp\w*|pare\s+de|parar\s+de|deixe\s+de|diagn[oó]stic\w*|voc[eê]\s+tem\s+\w+ose|tratamento\s+correto)\b")


def classe_do_medicamento(nome: str):
    n = _norm(nome)
    for classe, nomes in CLASSES:
        for p in nomes:
            if re.search(r"(?<![a-z])" + p, n):
                return classe, p
    return None, None


def _por_dia(posologia: str) -> float:
    p = _norm(posologia)
    n = 1
    m = re.search(r"(\d+)\s*(?:cp|comprimid|capsul|caps\b)", p)
    if m:
        n = int(m.group(1))
    if re.search(r"12\s*(?:em|/)\s*12|2\s*x\b|2\s+vezes|duas\s+vezes", p):
        return n * 2
    if re.search(r"8\s*(?:em|/)\s*8|3\s*x\b|3\s+vezes|tres\s+vezes", p):
        return n * 3
    if re.search(r"6\s*(?:em|/)\s*6|4\s*x\b|4\s+vezes", p):
        return n * 4
    if "manha" in p and "noite" in p:
        return n * 2
    return n


def dias_de_suprimento(r: dict):
    """(dias, calculado): dias que a receita cobre, pela quantidade e pela posologia; (30, False) quando não dá para calcular."""
    q = r.get("quantidade") or ""
    m = re.search(r"(\d+)\s*(?:embalagens?|caixas?|frascos?)", q)
    u = re.search(r"\((\d+)\s*(?:un|comprimidos?|c[aá]psulas?)", q)
    if m and u:
        return max(1, int(int(m.group(1)) * int(u.group(1)) / _por_dia(r.get("posologia") or ""))), True
    return SEM_QUANTIDADE_DIAS, False


def _fatos(hoje: date) -> dict:
    return {
        "hoje": hoje.isoformat(),
        "receitas": ex._ler("SELECT * FROM receitas ORDER BY dia, id"),
        "encaminhamentos": ex._ler("SELECT * FROM encaminhamentos ORDER BY dia, id"),
        "atestados": ex._ler("SELECT * FROM atestados ORDER BY dia, id"),
        "laudos": ex._ler("SELECT id, documento_id, dia, modalidade, titulo FROM laudos ORDER BY dia, id"),
        "pedidos": ex._ler("SELECT * FROM pedidos_exame ORDER BY dia, id"),
        "consultas": ex._ler("SELECT * FROM consultas ORDER BY dia, id"),
        "resultados": ex._ler("SELECT chave, MAX(dia) AS dia FROM exames_resultados GROUP BY chave"),
        "perfil": perfil_listar(),
        "horarios_historico": ex._ler("SELECT chave, estado, atualizado FROM sugestoes_saude WHERE chave LIKE 'habito|horario-%'"),
        "habitos_recusados": ex._ler("SELECT chave, atualizado FROM sugestoes_saude WHERE chave LIKE 'habito|%' AND estado = 'recusada' AND resposta = ''"),
    }


def _limpo(t, tam: int = 600) -> str:
    """Texto de sugestão: letras, números e pontuação comum (com ? e !), sem símbolos nem quebras; o que vem do modelo passa por aqui também."""
    t = re.sub(r"[^\w\s().,;:%/+\-?!ºª°']", " ", str(t or ""), flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()[:tam]


def _antigo(dia: str, hoje: date, limite: int = IDADE_MAXIMA_DIAS) -> bool:
    """True quando a data (AAAA-MM-DD) é de mais de `limite` dias atrás; data ausente ou ilegível não conta como antiga."""
    try:
        return (hoje - date.fromisoformat(dia)).days > limite
    except (TypeError, ValueError):
        return False


_PALAVRAS_VAZIAS = {"de", "da", "do", "das", "dos", "com", "para", "em", "o", "a", "os", "as", "e", "ao", "um", "uma", "que", "ja", "ainda", "novo", "nova",
                    "marcar", "fazer", "pedir", "levar", "conversar", "perguntar", "avaliar", "agendar", "consulta", "retorno", "exame", "exames", "medico", "pedidos", "pedido"}


def _tokens(titulo: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", _norm(titulo)) if len(w) > 2 and w not in _PALAVRAS_VAZIAS}


_ESPECIALIDADES = ("ortoped", "cardio", "endocrin", "dermat", "neuro", "gineco", "urolog", "oftalmo", "otorrino", "psiquiat", "gastro", "reumat", "pneumo", "nefro", "fisiat", "nutri")
_POSOP = re.compile(r"(?i)p[oó]s[\s\-]*op|cirurg|evolu[cç][aã]o")


def _assunto(titulo: str) -> set:
    """Especialidade citada no título (ortopedia, cardiologia...) e, à parte, o assunto pós-operatório."""
    n = _norm(titulo)
    tags = {e for e in _ESPECIALIDADES if e in n}
    if _POSOP.search(titulo or ""):
        tags.add("posop")
    return tags


def _mesma_especialidade(a: dict, b: dict) -> bool:
    """Retorno e consulta da mesma especialidade são a mesma sugestão; o pós-operatório conta como ortopedia."""
    ta, tb = _assunto(a["titulo"]), _assunto(b["titulo"])
    if (ta & tb) - {"posop"}:
        return True
    return bool(("posop" in ta and "ortoped" in tb) or ("posop" in tb and "ortoped" in ta) or ("posop" in ta and "posop" in tb))


def parecidas(a: dict, b: dict) -> bool:
    """Duas sugestões do mesmo tipo tratam do mesmo assunto: mesma especialidade, mesma chave ou títulos com quase as mesmas palavras de conteúdo (Cardiologia, Ferritina...)."""
    if a["tipo"] != b["tipo"] or a["tipo"] == "habito":
        return False
    if a["tipo"] == "consulta" and _mesma_especialidade(a, b):
        return True
    ta, tb = _tokens(a["titulo"]), _tokens(b["titulo"])
    if not ta or not tb:
        return _norm(a["titulo"]) == _norm(b["titulo"])
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.8


_EXAME_GENERICO = {"acompanhamento", "controle", "periodico", "rotina", "geral", "laboratorial", "laboratorio", "repetir", "repeticao"}


def _sem_exame_sobreposto(cands: list) -> list:
    """Sugestão de exame do modelo sem exame definido, ou que repete um exame já tratado por uma conclusão de valor alterado, sai: o acompanhamento do valor já cobre."""
    cobertos = set()
    for c in cands:
        if c["chave"].startswith(("conclusao|", "conclusao-consulta|")):
            cobertos |= _tokens(c["titulo"]) - {"levar", "resultado", "laudo"}
    saida = []
    for c in cands:
        if c["tipo"] == "exame" and c["origem"] == "modelo":
            t = _tokens(c["titulo"]) - _EXAME_GENERICO
            if not t or (t & cobertos):
                continue
        saida.append(c)
    return saida


def sem_duplicadas(cands: list, existentes: list = ()) -> list:
    """Junta candidatas do mesmo assunto numa só (a de data mais próxima, com os documentos de todas) e descarta a nova que repete uma sugestão já existente."""
    saida = []
    cands = _sem_exame_sobreposto(cands)
    for c in cands:
        igual = next((o for o in saida if parecidas(o, c) and o["chave"] != c["chave"]), None)
        if igual is None:
            saida.append(c)
            continue
        base = sorted(set(igual["base"]) | set(c["base"]))
        manter, outro = (igual, c) if (igual["quando"] or "9") <= (c["quando"] or "9") else (c, igual)
        if igual["origem"].startswith("regra") and not c["origem"].startswith("regra"):
            manter, outro = igual, c
        elif c["origem"].startswith("regra") and not igual["origem"].startswith("regra"):
            manter, outro = c, igual
        manter["base"] = base
        saida = [manter if o is igual else o for o in saida]
    chaves = {c["chave"] for c in existentes}
    return [c for c in saida if c["chave"] in chaves or not any(parecidas(c, o) for o in existentes)]


def origem_texto(base) -> str:
    """De que documentos a sugestão nasceu, em uma linha (tipo e data, com o medicamento, a especialidade ou o exame quando há)."""
    ids = [int(b) for b in (base or []) if str(b).isdigit()]
    if not ids:
        return ""
    marcas = ",".join("?" * len(ids))
    partes = []
    for tabela, rotulo, campo in (("receitas", "receita", "medicamento"), ("encaminhamentos", "encaminhamento", "especialidade"), ("laudos", "laudo", "titulo"),
                                  ("pedidos_exame", "pedido de exame", "exame"), ("atestados", "atestado", "''"), ("consultas", "consulta", "especialidade")):
        grupos = {}
        for r in ex._ler(f"SELECT dia, {campo} AS x FROM {tabela} WHERE documento_id IN ({marcas}) ORDER BY dia", ids):
            grupos.setdefault(r["dia"], []).append(r["x"])
        for dia, xs in grupos.items():
            xs = [x for x in dict.fromkeys(xs) if x][:3]
            partes.append((dia or "", f"{rotulo}{' de ' + ex._br(dia) if dia else ''}" + (f" ({', '.join(xs)})" if xs else "")))
    if not partes:
        return ""
    return "; ".join(t for _, t in sorted(partes)[:4])


def _cand(chave, tipo, titulo, motivo, quando="", base=(), compromisso="", acao=""):
    return {"chave": chave, "tipo": tipo, "titulo": _limpo(titulo, 160), "motivo": _limpo(motivo, 600), "quando": quando,
            "base": sorted({int(b) for b in base if b}), "origem": "regra", "compromisso": compromisso, "acao": acao}


def _regras(f: dict, hoje: date) -> list:
    cands = []
    br = ex._br
    # 1. remédio de acompanhamento médico: retorno e renovação antes de acabar
    grupos = {}
    for r in f["receitas"]:
        classe, p = classe_do_medicamento(r["medicamento"])
        if classe:
            grupos.setdefault((r["prescritor"], r["dia"]), []).append((r, classe, p))
    for (prescritor, dia), itens in grupos.items():
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia or ""):
            continue
        # só vale se nenhuma receita mais nova repete o mesmo medicamento
        abertos = [(r, c, p) for r, c, p in itens
                   if not any(o["dia"] > dia and classe_do_medicamento(o["medicamento"])[1] == p for o in f["receitas"])]
        if not abertos:
            continue
        calc = [(dias_de_suprimento(r), r, c, p) for r, c, p in abertos]
        (dias, calculado), r0, c0, p0 = min(calc, key=lambda x: x[0][0])
        fim = date.fromisoformat(dia) + timedelta(days=dias)
        if fim < hoje - timedelta(days=RETORNO_VENCIDO_DIAS):
            continue   # receita vencida há meses: já não há retorno a marcar
        quando = max(fim - timedelta(days=ANTECEDENCIA_RETORNO), hoje)
        lista = "; ".join(f"{r['medicamento']} {r['dose']} ({c})".replace("  ", " ") for r, c, _ in abertos)
        quem = prescritor.split("(")[0].strip().title() or "quem prescreveu"
        base_txt = (f"A receita de {br(dia)} ({lista}) cobre cerca de {dias} dia(s), pela quantidade e pela posologia, até {br(fim.isoformat())}."
                    if calculado else
                    f"A receita de {br(dia)} ({lista}) não informa a quantidade de forma que dê para calcular; considerei {dias} dias, até {br(fim.isoformat())}.")
        if fim <= hoje:
            base_txt += " Esse prazo já passou; se já renovou, recuse."
        cands.append(_cand(f"retorno_receita|{prescritor}|{dia}", "consulta",
                           f"Marcar retorno com {quem} e pedir a renovação da receita", base_txt + " Para quê: conversar com o médico sobre a renovação e o acompanhamento, sem ficar sem o remédio.",
                           quando.isoformat(), [r["documento_id"] for r, _, _ in abertos]))
    # 2. joelho e ortopedia: atestado com CID de joelho, fisioterapia, retorno
    fisio = [e for e in f["encaminhamentos"] if e["especialidade"] == "Fisioterapia"]
    joelho_cid = [a for a in f["atestados"] if re.match(r"(?i)M23", a.get("cid") or "")]
    posop = [e for e in f["encaminhamentos"] if re.search(r"(?i)p[oó]s[\s\-]*op|cirurg|reconstru", e.get("motivo") or "")] \
        + [x for x in f["perfil"] if x["tipo"] == "cirurgia" and re.search(r"(?i)joelho|lca|menisc", x["texto"])]
    if joelho_cid and not fisio and not _antigo(joelho_cid[-1]["dia"], hoje):
        a = joelho_cid[-1]
        cands.append(_cand(f"joelho_fisio|{a['documento_id']}", "consulta", "Perguntar ao médico sobre fisioterapia para o joelho",
                           f"O atestado de {br(a['dia'])} tem CID {a['cid']} (joelho) e ainda não há encaminhamento de fisioterapia registrado. "
                           "Para quê: se houve algum procedimento no joelho, perguntar ao médico se a fisioterapia ajuda na recuperação.",
                           hoje.isoformat(), [a["documento_id"]], acao="perguntar ao médico sobre fisioterapia"))
    for e in [x for x in fisio[-1:] if not _antigo(x["dia"], hoje)]:
        sessoes = re.search(r"(\d+)\s*sess", _norm(e["motivo"]))
        dia_ok = re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["dia"] or "")
        if sessoes and dia_ok and int(sessoes.group(1)) > 0:
            # Estimativa de término: duas sessões por semana, a contar da data do encaminhamento (a pessoa confere com o fisioterapeuta).
            total = int(sessoes.group(1))
            fim = date.fromisoformat(e["dia"]) + timedelta(weeks=-(-total // 2))
            quando = max(fim, hoje)
            situacao = (f"a previsão de término foi em {br(fim.isoformat())}" if fim < hoje else f"a previsão de término é {br(fim.isoformat())}")
            texto = (f"O último encaminhamento de fisioterapia é de {br(e['dia'])}, com {total} sessões. Com duas sessões por semana, {situacao}. "
                     "Para quê: perguntar ao médico se há necessidade de novas sessões depois do fim do ciclo.")
        else:
            quando = max(date.fromisoformat(e["dia"]) + timedelta(days=30), hoje) if dia_ok else hoje
            texto = (f"O último encaminhamento de fisioterapia é de {br(e['dia'])} ({e['motivo']}). Se as sessões terminaram, "
                     "Para quê: pedir ao médico um novo encaminhamento, se ainda houver necessidade.")
        cands.append(_cand(f"fisio|{e['documento_id']}", "consulta", "Avaliar a continuação da fisioterapia", texto, quando.isoformat(), [e["documento_id"]], acao="avaliar novo encaminhamento de fisioterapia"))
    if posop and (joelho_cid or fisio):
        ultimos = [x["dia"] for x in joelho_cid + fisio + f["laudos"] if x.get("dia")]
        ultimo = max(ultimos) if ultimos else ""
        futura = any(c["dia"] >= hoje.isoformat() and re.search(r"(?i)ortop", c.get("especialidade") or "") for c in f["consultas"])
        if ultimo and not futura and 60 < (hoje - date.fromisoformat(ultimo)).days <= 365:
            meses = (hoje - date.fromisoformat(ultimo)).days // 30
            cands.append(_cand("joelho_retorno|" + ultimo, "consulta", "Verificar o acompanhamento ortopédico após a cirurgia no joelho",
                               f"Os documentos indicam pós-operatório do joelho e o último é de {br(ultimo)}, há cerca de {meses} mês(es), sem consulta de ortopedia marcada. "
                               "Para quê: conferir se o retorno com o ortopedista já aconteceu ou está acontecendo, se a evolução está satisfatória e se há novos procedimentos previstos, e para quando.",
                               hoje.isoformat(), [x["documento_id"] for x in joelho_cid + fisio][-3:], acao="verificar o acompanhamento da cirurgia"))
    # 3. pedido de exame sem resultado
    por_dia = {}
    for p in f["pedidos"]:
        por_dia.setdefault((p["documento_id"], p["dia"]), []).append(p)
    ult = {r["chave"]: r["dia"] for r in f["resultados"]}
    pend = []   # (dia, documento, exames sem resultado), só de pedidos recentes
    for (doc, dia), ps in por_dia.items():
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia or "") or (hoje - date.fromisoformat(dia)).days < 14 or _antigo(dia, hoje):
            continue
        sem = [p["exame"] for p in ps if (k := ex.achar_analito(p["exame"])) and ult.get(k, "") < dia]
        if sem:
            pend.append((dia, doc, sem))
    if pend:
        pend.sort()
        dia, doc, _ = pend[-1]
        todos = list(dict.fromkeys(x for _, _, xs in pend for x in xs))
        lista = ", ".join(todos[:8]) + (f" e mais {len(todos) - 8}" if len(todos) > 8 else "")
        datas = " e ".join(br(d) for d in sorted({d for d, _, _ in pend}))
        cands.append(_cand(f"pedido_sem_resultado|{doc}", "exame", "Fazer os exames pedidos que ainda não têm resultado",
                           f"Pedido de {datas} sem resultado registrado depois: {lista}. Para quê: ter o resultado para o médico avaliar. Se já fez, adicione o laudo em Documentos; se não, faça os exames.",
                           hoje.isoformat(), [d for _, d, _ in pend], acao="fazer os exames pedidos"))
    # 4. encaminhamento com data futura e local sugerido (UBS): o local pode ser outro
    convenio = [x["texto"] for x in f["perfil"] if x["tipo"] == "convenio"]
    for e in f["encaminhamentos"]:
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", e.get("motivo") or "")
        if not (m and re.search(r"(?i)retirada de pontos", e["especialidade"])):
            continue
        try:
            alvo = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        if alvo < hoje:
            continue
        extra = (f" Você registrou o convênio {', '.join(convenio)}: pergunte se a rede credenciada atende esse procedimento." if convenio
                 else " Se você tem convênio, também pode ser feito em clínica ou hospital particular; registre o convênio no perfil para eu considerar isso.")
        cands.append(_cand(f"pontos|{e['documento_id']}", "consulta", f"Retirada de pontos em {br(alvo.isoformat())}",
                           f"O encaminhamento pede a retirada de pontos em {br(alvo.isoformat())} e cita a UBS, mas o local pode ser outro serviço." + extra,
                           max(alvo - timedelta(days=3), hoje).isoformat(), [e["documento_id"]],
                           compromisso=alvo.isoformat(), acao="retirada de pontos"))
    # 4b. encaminhamento com validade: a consulta ou o exame pedido precisa ser feito antes de vencer
    for e in f["encaminhamentos"]:
        esp = (e.get("especialidade") or "").strip()
        if not esp or re.search(r"(?i)fisioterap|retirada de pontos", esp) or _antigo(e["dia"], hoje):
            continue
        val = e.get("validade") or ""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", val) or val < hoje.isoformat():
            continue
        if any(c.get("dia", "") >= e["dia"] and _norm(esp)[:6] in _norm(c.get("especialidade") or "") for c in f["consultas"]):
            continue   # já houve consulta da especialidade depois do encaminhamento
        faltam = (date.fromisoformat(val) - hoje).days
        cands.append(_cand(f"encaminhamento_validade|{e['documento_id']}|{_norm(esp)[:20]}", "consulta", f"Usar o encaminhamento de {esp} antes de vencer",
                           f"O encaminhamento de {br(e['dia'])} para {esp} vale até {br(val)} (faltam {faltam} dia(s)) e não há consulta dessa especialidade registrada depois dele. "
                           "Para quê: marcar a consulta dentro da validade, sem precisar pedir um novo encaminhamento.",
                           max(date.fromisoformat(val) - timedelta(days=14), hoje).isoformat(), [e["documento_id"]], acao=f"marcar consulta de {esp}"))
    # 5. hábitos periódicos a partir dos dados de saúde (sono, passos, luz do dia)
    cands += habitos.sugestoes(f, hoje, _cand)
    import studio_perfil as perfil_saude
    cands += perfil_saude.sugestoes(f, hoje, _cand)   # gestação, ciclo menstrual e consulta de rotina por sexo e fase da vida
    import studio_conclusoes as conclusoes
    cands += conclusoes.condutas(conclusoes.exames_fora_da_faixa(hoje), hoje, _cand)   # do exame fora da faixa à ação (alimentação, hábito, consulta)
    return cands


# --------------------------------------------------------------------------------------------
# Revisão pelo modelo (nuvem, com reserva local)
# --------------------------------------------------------------------------------------------
PROMPT_REVISAO = (ex._ANTI_INJECAO +
                  "Você revisa sugestões de acompanhamento de saúde para o próprio paciente, a partir de FATOS já confirmados por ele. "
                  "Regras: não dê diagnóstico, não fale de dose, não mande suspender, reduzir ou aumentar remédio; só sugira perguntar, marcar, levar ao médico ou conferir. "
                  "Para cada sugestão candidata, diga se mantém e, se quiser, reescreva título e motivo (curtos, em português) levando em conta detalhes sutis: o convênio do perfil, "
                  "o local citado num documento (por exemplo UBS) que pode ser outro serviço, datas que já passaram, coisas que parecem já feitas. "
                  "Documento com mais de 6 meses não sustenta retorno nem consulta: não mantenha nem proponha. Não repita assunto que já está nas candidatas (por exemplo dois encaminhamentos da mesma especialidade viram uma só). "
                  "O motivo diz por que a sugestão existe, citando o documento e a data, e termina com 'Para quê:' e a finalidade objetiva. "
                  "Consulta e retorno da mesma especialidade são uma sugestão só. Cirurgia com mais de 3 meses não é para marcar: peça para verificar se o acompanhamento já ocorreu, como está a evolução e se há novos procedimentos previstos. "
                  "Sugestão de exame cita o exame e não repete exame cujo valor alterado já tem sugestão. "
                  "Use o contexto_da_pessoa (remédios tomados com a hora, lembretes, humor por período do dia, sono, sintomas, metas e historico_de_sugestoes) para raciocinar por condição: "
                  "cruze os dados e só proponha o que eles sustentam. Nunca proponha de novo o que consta como recusado pela pessoa, nem o mesmo assunto de uma sugestão aceita ou aberta recentemente. "
                  "Você pode propor até 3 sugestões NOVAS, só com base nos fatos, cada uma com os ids dos documentos (campo documento_id dos fatos) de que veio.\n"
                  'Formato: {"revisadas": [{"chave": "...", "manter": true, "titulo": "...", "motivo": "..."}], '
                  '"novas": [{"tipo": "consulta|exame", "titulo": "...", "motivo": "...", "base": [12]}]}\n\nFATOS E CANDIDATAS:\n')


def _fatos_para_modelo(f: dict, cands: list) -> str:
    def enxuto(rows, campos):
        return [{k: r.get(k) for k in campos if r.get(k) not in (None, "")} for r in rows]
    dados = {
        "hoje": f["hoje"],
        "perfil": enxuto(f["perfil"], ("tipo", "texto", "desde")),
        "receitas": enxuto(f["receitas"], ("documento_id", "dia", "medicamento", "dose", "posologia", "quantidade", "prescritor")),
        "encaminhamentos": enxuto(f["encaminhamentos"], ("documento_id", "dia", "especialidade", "motivo", "cid")),
        "atestados": enxuto(f["atestados"], ("documento_id", "dia", "inicio", "fim", "dias", "cid")),
        "laudos": enxuto(f["laudos"], ("documento_id", "dia", "titulo")),
        "pedidos_de_exame": enxuto(f["pedidos"], ("documento_id", "dia", "exame")),
        "consultas": enxuto(f["consultas"], ("dia", "especialidade", "medico")),
        "candidatas": [{k: c[k] for k in ("chave", "tipo", "titulo", "motivo", "quando")} for c in cands],
    }
    try:
        import studio_perfil as _per
        dados["perfil_pessoal"] = _per.resumo_para_modelo(date.fromisoformat(f["hoje"]))
    except Exception:
        pass
    try:
        import studio_remedios as _rem
        reg = _rem.resumo_para_modelo(date.fromisoformat(f["hoje"]))
        if any(r["dias_com_tomada_em_14"] for r in reg) or any(r["origem"] == "manual" for r in reg):
            dados["remedios_registrados_pela_pessoa"] = reg
    except Exception:
        pass
    try:
        import studio_sintomas as _sin
        sx = _sin.resumo_para_modelo(date.fromisoformat(f["hoje"]))
        if sx:
            dados["sintomas_recentes_registrados"] = sx
    except Exception:
        pass
    try:
        import studio_contexto_saude as _ctx
        dados["contexto_da_pessoa"] = _ctx.dados(date.fromisoformat(f["hoje"]))
    except Exception:
        pass
    return json.dumps(dados, ensure_ascii=False)[:18000]


def _seguro(texto: str) -> bool:
    return not _BANIDO.search(texto or "")


def _ctx_filtro(c: dict) -> bool:
    try:
        import studio_contexto_saude as _ctx
        return _ctx.filtrar_sugestao(c)
    except Exception:
        return True


def revisar_com_modelo(f: dict, cands: list) -> tuple:
    """(candidatas revisadas, avisos). Sem modelo, ou com resposta inválida, devolve as candidatas como estão."""
    if not ex.USAR_MODELO or not (cands or f["receitas"] or f["encaminhamentos"] or f["atestados"]):
        return cands, []
    r = ex._json_do_modelo(ex._modelo(PROMPT_REVISAO + _fatos_para_modelo(f, cands), 1500))
    if not isinstance(r, dict):
        return cands, []
    avisos, por_chave = [], {c["chave"]: c for c in cands}
    saida = list(cands)
    for it in (r.get("revisadas") or [])[:30]:
        if not isinstance(it, dict) or it.get("chave") not in por_chave:
            continue
        c = por_chave[it["chave"]]
        titulo, motivo = _limpo(it.get("titulo", ""), 160), _limpo(it.get("motivo", ""), 600)
        if titulo and _seguro(titulo):
            c["titulo"] = titulo
        if motivo and _seguro(motivo):
            c["motivo"] = motivo
            c["origem"] = "regra+modelo"
        if it.get("manter") is False:
            saida.remove(c)
            avisos.append(f"A revisão não manteve a sugestão '{c['titulo']}': {motivo or 'sem motivo informado'}.")
    datas = _datas_de_documentos(f)
    docs = {i for i, d in datas.items() if not _antigo(d, date.fromisoformat(f["hoje"]))}
    for it in (r.get("novas") or [])[:3]:
        if not isinstance(it, dict) or it.get("tipo") not in TIPOS_DO_MODELO:
            continue
        titulo, motivo = _limpo(it.get("titulo", ""), 160), _limpo(it.get("motivo", ""), 600)
        base = [int(b) for b in (it.get("base") or []) if str(b).isdigit() and int(b) in docs]
        if not (titulo and motivo and base and _seguro(titulo) and _seguro(motivo)):
            continue
        chave = "modelo|" + re.sub(r"[^a-z0-9]+", "-", _norm(titulo))[:60]
        if "para quê" not in motivo.lower():
            motivo = _limpo(motivo.rstrip(". ") + ". Para quê: levar o assunto ao médico ou acompanhar o resultado.", 600)
        c = _cand(chave, it["tipo"], titulo, motivo, f["hoje"], base)
        c["origem"] = "modelo"
        if not _ctx_filtro(c):
            continue
        saida.append(c)
    return saida, avisos


# --------------------------------------------------------------------------------------------
# Sugestões: gerar, listar, aceitar, recusar, adiar
# --------------------------------------------------------------------------------------------
def atualizar(hoje: date = None, com_modelo: bool = True) -> dict:
    """Procura sugestões nos documentos confirmados e guarda as novas. Uma chave já vista (mesmo recusada) não volta. Devolve {novas, avisos}."""
    hoje = hoje or date.today()
    f = _fatos(hoje)
    cands = _regras(f, hoje)
    avisos = []
    if com_modelo:
        try:
            cands, avisos = revisar_com_modelo(f, cands)
        except Exception:  # noqa: BLE001 - a revisão é um extra: sem ela as regras valem
            pass
    linhas = ex._ler("SELECT chave, tipo, titulo, estado, atualizado, base, origem FROM sugestoes_saude")
    existentes = {r["chave"] for r in linhas}
    vivas0 = {c["chave"] for c in cands}
    recentes = [r for r in linhas if r["estado"] in ("aberta", "adiada")
                and not (r["estado"] == "aberta" and r["origem"].startswith("regra") and r["chave"] not in vivas0)]   # só a ainda pendente bloqueia a nova parecida
    cands = sem_duplicadas(cands, recentes)
    novas = [c for c in cands if c["chave"] not in existentes]
    datas = _datas_de_documentos(f)
    agora = ex._agora()

    def grava(con):
        for r in linhas:     # sugestão da IA que nasceu de documentos que hoje já são antigos deixa de valer
            ids = json.loads(r["base"] or "[]")
            if r["estado"] == "aberta" and r["origem"] == "modelo" and ids and all(_antigo(datas.get(i, ""), hoje) for i in ids):
                con.execute("UPDATE sugestoes_saude SET estado='recusada', resposta='Os documentos de origem já são antigos.', atualizado=? WHERE chave=?", (agora, r["chave"]))
        for c in cands:      # sugestão de regra ainda aberta acompanha os documentos novos (por exemplo, mais uma receita do mesmo dia)
            if c["chave"] in existentes and c["origem"] == "regra":
                con.execute("UPDATE sugestoes_saude SET tipo=?, titulo=?, motivo=?, quando=?, base=?, compromisso=?, acao=?, atualizado=? WHERE chave=? AND estado='aberta' AND origem='regra'",
                            (c["tipo"], c["titulo"], c["motivo"], c["quando"], json.dumps(c["base"]), c.get("compromisso", ""), c.get("acao", ""), agora, c["chave"]))
        for c in novas:
            con.execute("INSERT OR IGNORE INTO sugestoes_saude (chave, tipo, titulo, motivo, quando, base, origem, estado, criado, atualizado, compromisso, acao) VALUES (?,?,?,?,?,?,?,'aberta',?,?,?,?)",
                        (c["chave"], c["tipo"], c["titulo"], c["motivo"], c["quando"], json.dumps(c["base"]), c["origem"], agora, agora, c.get("compromisso", ""), c.get("acao", "")))
        # o tipo antigo "pergunta" (resposta por texto) deixou de existir: o que não virou sugestão de ação sai da lista
        con.execute("UPDATE sugestoes_saude SET estado='recusada', resposta='Substituída por sugestões que levam a uma ação.', atualizado=? WHERE tipo='pergunta' AND estado IN ('aberta','adiada')", (agora,))
        # a sugestão aberta que as regras não geram mais (receita renovada, pergunta já respondida por novos documentos) sai da lista
        vivas = {c["chave"] for c in cands}
        for r in con.execute("SELECT id, chave FROM sugestoes_saude WHERE estado = 'aberta' AND origem LIKE 'regra%'").fetchall():
            if r["chave"] not in vivas and not r["chave"].startswith("modelo|"):
                con.execute("UPDATE sugestoes_saude SET estado='recusada', resposta='Não se aplica mais (os documentos mudaram).', atualizado=? WHERE id=?", (agora, r["id"]))
    ex._escrever(grava)
    return {"novas": len(novas), "avisos": avisos}


def _datas_de_documentos(f: dict) -> dict:
    return {x["documento_id"]: x.get("dia") or "" for k in ("receitas", "encaminhamentos", "atestados", "laudos", "pedidos") for x in f[k]}


def guardar(cands: list) -> int:
    """Guarda as candidatas cuja chave ainda não existe e que não repetem uma sugestão parecida já existente. Devolve quantas são novas."""
    linhas = ex._ler("SELECT chave, tipo, titulo, estado, atualizado FROM sugestoes_saude")
    existentes = {r["chave"] for r in linhas}
    recentes = [r for r in linhas if r["estado"] in ("aberta", "adiada")]
    novas = [c for c in sem_duplicadas(cands, recentes) if c["chave"] not in existentes]
    agora = ex._agora()

    def grava(con):
        for c in novas:
            con.execute("INSERT OR IGNORE INTO sugestoes_saude (chave, tipo, titulo, motivo, quando, base, origem, estado, criado, atualizado, compromisso, acao) VALUES (?,?,?,?,?,?,?,'aberta',?,?,?,?)",
                        (c["chave"], c["tipo"], c["titulo"], c["motivo"], c["quando"], json.dumps(c["base"]), c["origem"], agora, agora, c.get("compromisso", ""), c.get("acao", "")))
    if novas:
        ex._escrever(grava)
    return len(novas)


def _reabrir_adiadas(hoje: date) -> None:
    ex._escrever(lambda con: con.execute("UPDATE sugestoes_saude SET estado='aberta', atualizado=? WHERE estado='adiada' AND quando != '' AND quando <= ?", (ex._agora(), hoje.isoformat())))


def listar(todas: bool = False, hoje: date = None) -> list:
    _reabrir_adiadas(hoje or date.today())
    linhas = ex._ler("SELECT * FROM sugestoes_saude ORDER BY id DESC") if todas else ex._ler("SELECT * FROM sugestoes_saude WHERE estado = 'aberta' ORDER BY quando, id")
    for r in linhas:
        try:
            r["contexto"] = origem_texto(json.loads(r.get("base") or "[]"))
        except (ValueError, TypeError):
            r["contexto"] = ""
    return linhas


def _sug(sid: int) -> dict:
    r = ex._ler("SELECT * FROM sugestoes_saude WHERE id = ?", (int(sid),))
    if not r:
        raise ErroClinico(f"Não há sugestão {sid}.")
    return r[0]


def _linha(s: dict) -> str:
    quando = f" Sugerido em {ex._br((s.get('criado') or '')[:10])}." if (s.get("criado") or "")[:10] else ""
    if s.get("compromisso"):
        quando += f" Compromisso em {ex._br(s['compromisso'])}: ao aceitar, vira evento no Calendário."
    elif s["tipo"] in ("consulta", "exame"):
        quando += " Ao aceitar, vira lembrete; se você já marcou, informe a data e vira evento no Calendário."
    tag = " (proposta pela IA)" if s["origem"] == "modelo" else ""
    estado = "" if s["estado"] == "aberta" else f" [{s['estado']}]"
    return f"{s['id']}. {s['titulo']}{tag}{estado}. {s['motivo']}{quando}" + (f" Sua resposta: {s['resposta']}" if s["resposta"] and s["estado"] == "respondida" else "")


def relatorio_sugestoes(todas: bool = False) -> str:
    rows = listar(todas)
    if not rows:
        return "Nenhuma sugestão aberta. Para procurar de novo: studio health --labs suggestions refresh"
    cab = f"{len(rows)} sugestão(ões)" + ("" if todas else " aberta(s)") + ". São sugestões para conversar com o médico, não diagnóstico."
    ajuda = ("Para cada uma: studio health --labs suggestions accept ID (vira lembrete), dismiss ID (não mostrar mais), snooze ID DIAS.")
    return "\n".join([cab] + [_linha(r) for r in rows] + ([ajuda] if not todas else []))


def _titulo_agenda(s: dict) -> str:
    """O título que vai à agenda (e à nuvem da Apple) diz só a ação; remédio, CID e motivo ficam no StudioLibre."""
    if s.get("acao"):
        return "Studio Health: " + s["acao"]
    return "Studio Health: marcar consulta" if s["tipo"] == "consulta" else "Studio Health: fazer exame"


def destino_da_sugestao(s: dict, data: str = "", hoje: date = None) -> str:
    """Evento ou lembrete, conforme o caso: com data fixa (a do próprio documento ou a que o usuário informa, por exemplo da consulta já marcada) é evento
    no Calendário; sem data fixa é lembrete (algo a fazer, que se marca como feito)."""
    hoje = hoje or date.today()
    fixa = data or s.get("compromisso") or ""
    return "evento" if fixa and fixa >= hoje.isoformat() else "lembrete"


HORA_DO_LEMBRETE = {"dormir mais cedo": 21, "beber água": 10, "incluir frutas e legumes": 11}


def proximo_dia_util(d: date) -> date:
    """O lembrete cai na semana útil: se o dia é sábado, domingo ou feriado nacional, vai para o próximo dia útil."""
    for _ in range(10):
        if d.weekday() < 5 and d not in feriados.nacionais(d.year):
            return d
        d += timedelta(days=1)
    return d


def preparar_aceite(sid: int, hoje: date = None, data: str = "", hora: str = "") -> dict:
    """Valida o aceite e devolve o que iria à agenda, sem gravar nada: {destino, dia, hora, titulo, notas, dado, feito}. `dado` é o corpo do agente do Mac."""
    s = _sug(sid)
    if s["estado"] not in ("aberta", "adiada"):
        raise ErroClinico(f"A sugestão {sid} está {s['estado']}.")
    hoje = hoje or date.today()
    if data and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
        raise ErroClinico("A data é AAAA-MM-DD.")
    if data and data < hoje.isoformat():
        raise ErroClinico("A data informada já passou.")
    if hora and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", hora):
        raise ErroClinico("A hora é HH:MM, por exemplo 14:30.")
    dest = destino_da_sugestao(s, data, hoje)
    titulo = _titulo_agenda(s)
    notas = "Criado pelo StudioLibre a partir de uma sugestão que você aceitou."
    if dest == "evento":
        dia = data or s["compromisso"]
        dado = {"titulo": titulo, "data": dia, "duracao_min": 60, "alertas_min_antes": [60, 1440], "notas": notas}
        if hora:
            dado["hora"] = hora
        feito = f"Evento criado no Calendário para {ex._br(dia)}" + (f" às {hora}" if hora else " (dia inteiro)") + "."
    else:
        dia = proximo_dia_util(date.fromisoformat(s["quando"]) if s["quando"] and s["quando"] >= hoje.isoformat() else hoje).isoformat()
        dado = {"titulo": titulo, "vencimento": dia, "hora": HORA_DO_LEMBRETE.get(s.get("acao", ""), 9), "notas": notas}
        feito = f"Lembrete criado para {ex._br(dia)}."
        hora = hora or f"{dado['hora']:02d}:00"
    return {"destino": dest, "dia": dia, "hora": hora, "titulo": titulo, "notas": notas, "dado": dado, "feito": feito, "tipo": s["tipo"]}


def aceitar(sid: int, post=None, hoje: date = None, data: str = "", hora: str = "") -> dict:
    """Aceita a sugestão. `data` (AAAA-MM-DD) e `hora` (HH:MM) opcionais: quem já marcou a consulta informa quando, e ela vira evento no Calendário."""
    s = _sug(sid)
    if s["estado"] not in ("aberta", "adiada"):
        raise ErroClinico(f"A sugestão {sid} está {s['estado']}.")
    agora = ex._agora()
    p = preparar_aceite(sid, hoje, data, hora)
    dest, dia = p["destino"], p["dia"]
    ok, msg = agenda.enviar("sugestao_saude_evento" if dest == "evento" else "sugestao_saude", p["dado"], post)
    if ok:
        ex._escrever(lambda con: con.execute("UPDATE sugestoes_saude SET estado='aceita', atualizado=? WHERE id=?", (agora, s["id"])))
    return {"id": s["id"], "evento": ok and dest == "evento", "lembrete": ok and dest == "lembrete", "destino": dest, "dia": dia,
            "texto": p["feito"] if ok else f"Não criei o {dest} ({msg}). A sugestão continua aberta."}


def concluir_no_aparelho(sid: int) -> dict:
    """O app criou o evento ou o lembrete no aparelho da pessoa: marca a sugestão como aceita."""
    s = _sug(sid)
    if s["estado"] == "aceita":
        return {"id": s["id"], "estado": "aceita"}
    if s["estado"] not in ("aberta", "adiada"):
        raise ErroClinico(f"A sugestão {sid} está {s['estado']}.")
    ex._escrever(lambda con: con.execute("UPDATE sugestoes_saude SET estado='aceita', atualizado=? WHERE id=?", (ex._agora(), s["id"])))
    return {"id": s["id"], "estado": "aceita"}


def recusar(sid: int) -> dict:
    s = _sug(sid)
    if s["estado"] not in ("aberta", "adiada"):
        raise ErroClinico(f"A sugestão {sid} está {s['estado']}.")
    ex._escrever(lambda con: con.execute("UPDATE sugestoes_saude SET estado='recusada', atualizado=? WHERE id=?", (ex._agora(), s["id"])))
    return {"id": s["id"], "estado": "recusada"}


def adiar(sid: int, dias: int = 14, hoje: date = None) -> dict:
    s = _sug(sid)
    if s["estado"] not in ("aberta", "adiada"):
        raise ErroClinico(f"A sugestão {sid} está {s['estado']}.")
    if not 1 <= int(dias) <= 365:
        raise ErroClinico("Adie por 1 a 365 dias.")
    volta = ((hoje or date.today()) + timedelta(days=int(dias))).isoformat()
    ex._escrever(lambda con: con.execute("UPDATE sugestoes_saude SET estado='adiada', quando=?, atualizado=? WHERE id=?", (volta, ex._agora(), s["id"])))
    return {"id": s["id"], "volta_em": volta}


def resumo_para_chat() -> str:
    return relatorio_perfil() + "\n\n" + relatorio_sugestoes()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sugestoes", action="store_true")
    ap.add_argument("--todas", action="store_true")
    ap.add_argument("--atualizar", action="store_true")
    ap.add_argument("--aceitar", type=int)
    ap.add_argument("--recusar", type=int)
    ap.add_argument("--adiar", type=int)
    ap.add_argument("--dias", type=int, default=14)
    ap.add_argument("--perfil", action="store_true")
    ap.add_argument("--perfil-add", dest="perfil_add")
    ap.add_argument("--perfil-rm", dest="perfil_rm", type=int)
    ap.add_argument("--desde", default="")
    ap.add_argument("--data", default="", help="com --aceitar: AAAA-MM-DD da consulta ou compromisso já marcado (vira evento no Calendário)")
    ap.add_argument("--hora", default="", help="com --aceitar --data: HH:MM")
    ap.add_argument("--pessoa", default="", help="banco de outra pessoa (db/people/<nome>); sem ele vale o seu")
    ap.add_argument("--perfil-concluir", dest="perfil_concluir", action="store_true")
    a = ap.parse_args()
    import studio_banco as banco
    try:
        with banco.pessoa(a.pessoa):
            _executar(a)
    except (ErroClinico, ex.ErroExames, ValueError) as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def _executar(a) -> None:
    if a.atualizar:
        r = atualizar()
        print(f"{r['novas']} sugestão(ões) nova(s).")
        for x in r["avisos"]:
            print("Atenção: " + x)
        print(relatorio_sugestoes())
    elif a.aceitar:
        print(aceitar(a.aceitar, data=a.data, hora=a.hora)["texto"])
    elif a.recusar:
        recusar(a.recusar)
        print("Sugestão recusada; ela não volta a aparecer.")
    elif a.adiar:
        print(f"Adiada; volta em {ex._br(adiar(a.adiar, a.dias)['volta_em'])}.")
    elif a.perfil_add:
        r = perfil_adicionar(a.perfil_add, a.texto, a.desde)
        print(f"Registrado: {PERFIL_TIPOS[r['tipo']]}: {r['texto']}.")
    elif a.perfil_rm:
        perfil_remover(a.perfil_rm)
        print("Removido do perfil.")
    elif a.perfil_concluir:
        perfil_concluir()
        print("Perfil marcado como concluído.")
    elif a.perfil:
        print(relatorio_perfil())
    else:
        print(relatorio_sugestoes(a.todas))


if __name__ == "__main__":
    main()

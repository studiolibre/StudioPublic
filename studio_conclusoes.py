#!/usr/bin/env python3
"""Conclusões do Studio Health: do achado à ação.

Olha todos os dados da pessoa (resultados de exames fora da faixa e a evolução deles, séries diárias do aparelho e o perfil) e transforma cada
achado em sugestões que ajudam a acompanhar e melhorar o quadro: hábito (alimentação, atividade, sol, sono), consulta e exame. Duas camadas:

1. Regras de conduta geral (`CONDUTAS`), sem modelo: por exemplo, ferritina abaixo da faixa leva a alimentos ricos em ferro com fonte de vitamina C.
   Valem para a pessoa mesmo com o modelo desligado.
2. Modelo de IA (nuvem leve, com reserva local) para o que as regras não cobrem: recebe os achados numerados e propõe até 4 sugestões, cada uma
   ligada a achados reais (`base`). A resposta é validada: sem achado de origem, texto proibido (diagnóstico, dose, mexer em remédio) ou ação
   vazia, a sugestão é descartada. O modelo só roda quando os achados mudaram desde a última vez, para não gastar a nuvem.

Nunca é diagnóstico nem orientação sobre remédio: são sugestões com aceite; aceitar vira lembrete (hábito) ou evento (consulta, exame).
"""
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

MESES_VALIDOS = 18        # resultado de exame mais antigo que isso não gera conclusão
SERIE_JANELA, SERIE_BASE, SERIE_MINIMO = 7, 28, 4
SERIE_VARIACAO = 0.10     # a série entra nos achados quando a média da semana difere 10% ou mais do normal da pessoa
MAX_MODELO = 4


def _clinico():
    import studio_clinico as cl
    return cl


# (expressão do nome ou da chave do exame, sinal, título, motivo (use {nome}, {valor}, {ref}), ação do lembrete)
# O texto nunca dá dose, nem manda mexer em remédio, nem diagnostica (o teste confere com _seguro).
CONDUTAS = [
    (r"ferritina|ferro", "abaixo", "Incluir alimentos ricos em ferro no dia a dia",
     "{nome} está abaixo da faixa ({valor}; referência {ref}). Feijão, lentilha, folhas verdes escuras e carnes ajudam a elevar o ferro, e uma fonte de vitamina C "
     "na mesma refeição (laranja, acerola, limão) melhora o aproveitamento. Evite café e chá logo depois das refeições principais. Confira o efeito no próximo exame.",
     "incluir alimentos ricos em ferro"),
    (r"hemoglobina(?!.*glic)|hematocrito", "abaixo", "Incluir alimentos ricos em ferro e conversar com o médico",
     "{nome} está abaixo da faixa ({valor}; referência {ref}). Alimentos ricos em ferro (feijão, lentilha, folhas verdes escuras, carnes) com uma fonte de vitamina C "
     "ajudam; vale levar o resultado ao médico para investigar a causa.", "incluir alimentos ricos em ferro"),
    (r"vitamina_?d|25.?oh", "abaixo", "Tomar sol da manhã e conversar sobre vitamina D",
     "{nome} está abaixo da faixa ({valor}; referência {ref}). Alguns minutos de sol da manhã, com braços e pernas expostos, ajudam o corpo a produzir vitamina D; "
     "converse com o médico sobre a suplementação e confira o efeito no próximo exame.", "tomar sol da manhã"),
    (r"b12|cobalamina", "abaixo", "Incluir alimentos ricos em vitamina B12",
     "{nome} está abaixo da faixa ({valor}; referência {ref}). Ovos, laticínios, peixes e carnes são as principais fontes; converse com o médico sobre a causa e o acompanhamento.",
     "incluir alimentos ricos em vitamina B12"),
    (r"hemoglobina_?glicada|hba1c|glicada", "acima", "Cuidar da alimentação e do movimento depois das refeições",
     "{nome} está acima da faixa ({valor}; referência {ref}). Menos açúcar e farináceos refinados, mais fibras (legumes, folhas, feijão, aveia) e uma caminhada curta depois das "
     "refeições ajudam o controle. Confira o efeito no próximo exame.", "caminhar depois das refeições"),
    (r"glicose|glicemia", "acima", "Cuidar da alimentação e do movimento depois das refeições",
     "{nome} está acima da faixa ({valor}; referência {ref}). Menos açúcar e farináceos refinados, mais fibras e uma caminhada curta depois das refeições ajudam o controle. "
     "Vale conversar com o médico sobre esse resultado.", "caminhar depois das refeições"),
    (r"colesterol_?ldl|^ldl", "acima", "Incluir mais fibras e menos gordura saturada",
     "{nome} está acima da faixa ({valor}; referência {ref}). Mais fibras (aveia, feijão, frutas, legumes e castanhas) ajudam; frituras, embutidos e gordura de carne pedem moderação. "
     "Atividade física regular também ajuda. Confira o efeito no próximo exame.", "incluir mais fibras na alimentação"),
    (r"colesterol_?total", "acima", "Incluir mais fibras e menos gordura saturada",
     "{nome} está acima da faixa ({valor}; referência {ref}). Mais fibras (aveia, feijão, frutas, legumes e castanhas) ajudam; frituras e embutidos pedem moderação.",
     "incluir mais fibras na alimentação"),
    (r"triglic", "acima", "Moderar açúcar e álcool e se movimentar mais",
     "{nome} está acima da faixa ({valor}; referência {ref}). Menos doces, refrigerantes e bebida alcoólica, mais atividade física e mais fibras ajudam. Confira o efeito no próximo exame.",
     "moderar açúcar e álcool"),
    (r"hdl", "abaixo", "Praticar atividade física regular e incluir gorduras boas",
     "{nome} está abaixo da faixa ({valor}; referência {ref}). Atividade física regular e gorduras boas (azeite, castanhas, peixes) ajudam. Confira o efeito no próximo exame.",
     "fazer atividade física"),
    (r"acido_?urico", "acima", "Beber mais água e moderar álcool e carnes vermelhas",
     "{nome} está acima da faixa ({valor}; referência {ref}). Beber água ao longo do dia e moderar bebida alcoólica, carnes vermelhas e embutidos ajuda; converse com o médico.",
     "beber água"),
]
# exames em que o valor baixo ou alto pede conversa com o médico, sem conduta de hábito
SO_CONSULTA = [(r"glicose|glicemia", "abaixo"), (r"tsh|t4|creatinina|ureia|tgo|tgp|\bast\b|\balt\b|gama|psa|plaquetas|leucocitos", "*")]


def _num(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return str(v)
    return str(int(v)) if v == int(v) else f"{v:.2f}".rstrip("0").replace(".", ",")


def _distancia(r: dict) -> float:
    """Quanto o valor está longe da faixa, em fração da própria faixa (0 dentro)."""
    v, lo, hi = r.get("valor"), r.get("ref_min"), r.get("ref_max")
    try:
        if r.get("sinal") == "abaixo" and lo:
            return (lo - v) / abs(lo)
        if r.get("sinal") == "acima" and hi:
            return (v - hi) / abs(hi)
    except TypeError:
        pass
    return 0.0


def exames_fora_da_faixa(hoje: date) -> list:
    """Último resultado de cada exame, quando fora da faixa, com o anterior para comparar. Do mais distante da faixa ao mais próximo."""
    import studio_exames as ex
    corte = (hoje - timedelta(days=30 * MESES_VALIDOS)).isoformat()
    todas = ex._ler("SELECT chave, nome, dia, valor, unidade, ref_texto, ref_min, ref_max, sinal FROM exames_resultados "
                    "WHERE dia >= ? AND sinal IN ('abaixo','acima','dentro') AND valor IS NOT NULL ORDER BY dia, id", (corte,))
    por = {}
    for r in todas:
        por.setdefault(r["chave"], []).append(r)
    saida = []
    for chave, rs in por.items():
        ult = rs[-1]
        if ult["sinal"] == "dentro":
            continue
        ant = rs[-2] if len(rs) > 1 else None
        a = {**ult, "distancia": _distancia(ult), "anterior": None, "tendencia": ""}
        if ant:
            a["anterior"] = {"dia": ant["dia"], "valor": ant["valor"], "sinal": ant["sinal"]}
            d0, d1 = _distancia(ant), a["distancia"]
            a["tendencia"] = "piorou" if d1 > d0 + 0.02 else "melhorou" if d1 < d0 - 0.02 else "estável"
            a["persistente"] = ant["sinal"] == ult["sinal"]
        saida.append(a)
    return sorted(saida, key=lambda a: -a["distancia"])


def _media(serie: dict, ini: date, fim: date):
    v = [x for d, x in serie.items() if ini.isoformat() <= d <= fim.isoformat()]
    return (sum(v) / len(v), len(v)) if v else (None, 0)


def series_com_variacao(hoje: date) -> list:
    """Métricas diárias do aparelho cuja média da última semana difere do normal da pessoa (4 semanas anteriores)."""
    import studio_saude as hs
    fim = hoje - timedelta(days=1)
    ini = fim - timedelta(days=SERIE_JANELA - 1)
    b_fim, b_ini = ini - timedelta(days=1), ini - timedelta(days=SERIE_BASE)
    saida = []
    for chave, (nome, un, _casas) in hs._NOMES.items():
        s = hs._serie(chave, b_ini.isoformat())
        m, n = _media(s, ini, fim)
        b, nb = _media(s, b_ini, b_fim)
        if m is None or not b or n < SERIE_MINIMO or nb < SERIE_MINIMO:
            continue
        var = (m - b) / abs(b)
        if abs(var) >= SERIE_VARIACAO:
            saida.append({"metrica": chave, "nome": nome, "unidade": un, "semana": round(m, 1), "normal": round(b, 1), "variacao_pct": round(var * 100)})
    return saida


def documentos_recentes(hoje: date) -> dict:
    """Receitas, encaminhamentos, laudos, consultas, pedidos de exame e atestados dos últimos MESES_VALIDOS meses, enxutos, para o modelo cruzar com o resto."""
    import studio_exames as ex
    corte = (hoje - timedelta(days=30 * MESES_VALIDOS)).isoformat()

    def q(sql):
        return [{k: v for k, v in r.items() if v not in (None, "")} for r in ex._ler(sql, (corte,))]
    return {
        "receitas": q("SELECT dia, medicamento, posologia, duracao, validade FROM receitas WHERE dia >= ? ORDER BY dia DESC LIMIT 15"),
        "encaminhamentos": q("SELECT dia, especialidade, motivo, validade FROM encaminhamentos WHERE dia >= ? ORDER BY dia DESC LIMIT 10"),
        "laudos": [{**r, "conclusao": (r.get("conclusao") or r.get("achados") or "")[:300]} for r in q("SELECT dia, modalidade, titulo, conclusao, achados FROM laudos WHERE dia >= ? ORDER BY dia DESC LIMIT 8")],
        "consultas": q("SELECT dia, especialidade FROM consultas WHERE dia >= ? ORDER BY dia DESC LIMIT 15"),
        "pedidos_de_exame": q("SELECT dia, exame FROM pedidos_exame WHERE dia >= ? ORDER BY dia DESC LIMIT 15"),
        "atestados": q("SELECT dia, dias, cid_texto FROM atestados WHERE dia >= ? ORDER BY dia DESC LIMIT 5"),
    }


def laudos_sem_consulta(hoje: date, cand) -> list:
    """Laudo recente sem consulta depois dele: sugere levar o resultado ao médico."""
    import studio_exames as ex
    saida = []
    corte = (hoje - timedelta(days=120)).isoformat()
    for l in ex._ler("SELECT id, documento_id, dia, titulo FROM laudos WHERE dia >= ? AND dia != '' ORDER BY dia", (corte,)):
        if not ex._ler("SELECT 1 FROM consultas WHERE dia >= ? LIMIT 1", (l["dia"],)):
            saida.append(cand(f"conclusao-laudo|{l['id']}", "consulta", f"Levar o laudo {l['titulo'][:80]} ao médico",
                              f"O laudo de {l['dia'][8:]}/{l['dia'][5:7]}/{l['dia'][:4]} ainda não tem uma consulta registrada depois dele. Levar o resultado ao médico "
                              "ajuda a entender o que ele significa e combinar o acompanhamento.", hoje.isoformat(), [l["documento_id"]], acao="levar o laudo ao médico"))
    return saida


# ----------------------------------------------------------------------------------------
# Interações entre remédios das receitas (decisão do usuário em 11/12/2026)
# ----------------------------------------------------------------------------------------
# Tabela curada de interações graves e conhecidas, por princípio ativo e classe. Só olha receitas ainda válidas. Nunca manda parar nem trocar remédio:
# a sugestão leva a pessoa a perguntar ao médico que prescreveu ou a um farmacêutico. Tem o espelho em saude_acompanhamento.js (conferido por fixture).
GRUPOS_INTERACAO = {
    "aine": ["ibuprofeno", "naproxeno", "diclofenaco", "cetoprofeno", "nimesulida", "meloxicam", "piroxicam", "etoricoxibe", "celecoxibe", "cetorolaco", "advil", "alivium", "voltaren", "cataflam", "flanax", "mobic", "arcoxia"],
    "anticoagulante": ["varfarina", "marevan", "rivaroxabana", "xarelto", "apixabana", "eliquis", "dabigatrana", "pradaxa", "edoxabana"],
    "antiagregante": ["clopidogrel", "plavix", "acido acetilsalicilico", "aas", "aspirina", "prasugrel", "ticagrelor"],
    "ieca": ["enalapril", "captopril", "lisinopril", "ramipril", "perindopril"],
    "bra": ["losartana", "valsartana", "candesartana", "olmesartana", "telmisartana", "irbesartana"],
    "poupador_potassio": ["espironolactona", "amilorida", "cloreto de potassio"],
    "diuretico": ["hidroclorotiazida", "clortalidona", "furosemida", "indapamida"],
    "serotoninergico": ["fluoxetina", "sertralina", "paroxetina", "citalopram", "escitalopram", "venlafaxina", "desvenlafaxina", "duloxetina", "trazodona", "tramadol", "linezolida", "sumatriptano", "rizatriptana"],
    "imao": ["selegilina", "moclobemida", "tranilcipromina", "rasagilina"],
    "sedativo": ["clonazepam", "alprazolam", "diazepam", "lorazepam", "bromazepam", "midazolam", "zolpidem", "rivotril", "lexotan"],
    "opioide": ["tramadol", "codeina", "morfina", "oxicodona", "metadona", "fentanil", "tapentadol"],
    "nitrato": ["isossorbida", "nitroglicerina", "propatilnitrato"],
    "pde5": ["sildenafila", "tadalafila", "vardenafila", "viagra", "cialis"],
    "estatina_cyp": ["sinvastatina", "lovastatina"],
    "inibidor_cyp": ["claritromicina", "eritromicina", "itraconazol", "cetoconazol"],
    "metotrexato": ["metotrexato", "metotrexate"],
    "sulfa_trimetoprima": ["sulfametoxazol", "trimetoprima", "bactrim"],
    "antibiotico_varfarina": ["metronidazol", "ciprofloxacino", "fluconazol", "claritromicina", "sulfametoxazol"],
    "litio": ["litio", "carbolitium"],
    "amiodarona": ["amiodarona", "ancoron"],
    "digoxina": ["digoxina", "digitalis"],
    "varfarina": ["varfarina", "marevan"],
}
# (identificador, grupo A, grupo B, por quê). Quando A e B são o mesmo grupo, a regra vale para remédios de princípios ativos diferentes.
INTERACOES = [
    ("anticoag-aine", "anticoagulante", "aine", "Anti-inflamatórios aumentam o risco de sangramento quando usados com anticoagulantes."),
    ("anticoag-antiagreg", "anticoagulante", "antiagregante", "Os dois diminuem a coagulação do sangue e somam o risco de sangramento. Às vezes a combinação é proposital e acompanhada, mas quem prescreveu cada um precisa saber."),
    ("antiagreg-aine", "antiagregante", "aine", "Anti-inflamatórios aumentam o risco de sangramento no estômago e podem atrapalhar o efeito protetor do antiagregante."),
    ("aine-ieca", "aine", "ieca", "Anti-inflamatórios podem diminuir o efeito do remédio para pressão e sobrecarregar os rins."),
    ("aine-bra", "aine", "bra", "Anti-inflamatórios podem diminuir o efeito do remédio para pressão e sobrecarregar os rins."),
    ("aine-diuretico", "aine", "diuretico", "Anti-inflamatórios podem diminuir o efeito do diurético e sobrecarregar os rins."),
    ("aine-aine", "aine", "aine", "Dois anti-inflamatórios juntos aumentam o risco de problemas no estômago e nos rins, sem aumentar o benefício."),
    ("ieca-bra", "ieca", "bra", "Usar os dois tipos de remédio para pressão juntos pode causar queda de pressão e problemas nos rins."),
    ("pressao-potassio", "ieca", "poupador_potassio", "A combinação pode elevar o potássio no sangue, o que afeta o ritmo do coração."),
    ("bra-potassio", "bra", "poupador_potassio", "A combinação pode elevar o potássio no sangue, o que afeta o ritmo do coração."),
    ("serotonina", "serotoninergico", "serotoninergico", "Juntos, esses remédios podem acumular serotonina no organismo e causar agitação, tremores, febre e alterações no coração."),
    ("serotonina-imao", "serotoninergico", "imao", "Esta combinação pode acumular serotonina no organismo de forma perigosa."),
    ("sedativo-opioide", "sedativo", "opioide", "Juntos, aumentam a sonolência e podem prejudicar a respiração."),
    ("sedativo-sedativo", "sedativo", "sedativo", "Dois remédios que dão sono, juntos, aumentam a sonolência, o risco de queda e de confusão."),
    ("nitrato-pde5", "nitrato", "pde5", "A combinação pode causar uma queda grave da pressão."),
    ("estatina-cyp", "estatina_cyp", "inibidor_cyp", "O antibiótico ou antifúngico aumenta a quantidade da estatina no sangue e o risco de dano nos músculos."),
    ("metotrexato-aine", "metotrexato", "aine", "Anti-inflamatórios podem aumentar a toxicidade do metotrexato."),
    ("metotrexato-sulfa", "metotrexato", "sulfa_trimetoprima", "A combinação pode aumentar a toxicidade do metotrexato no sangue."),
    ("varfarina-antibiotico", "varfarina", "antibiotico_varfarina", "Esse remédio pode aumentar o efeito da varfarina e o risco de sangramento."),
    ("litio-aine", "litio", "aine", "Anti-inflamatórios podem elevar o lítio no sangue além do seguro."),
    ("litio-ieca", "litio", "ieca", "Esse remédio de pressão pode elevar o lítio no sangue além do seguro."),
    ("litio-bra", "litio", "bra", "Esse remédio de pressão pode elevar o lítio no sangue além do seguro."),
    ("litio-diuretico", "litio", "diuretico", "Diuréticos podem elevar o lítio no sangue além do seguro."),
    ("amiodarona-digoxina", "amiodarona", "digoxina", "A amiodarona aumenta a quantidade de digoxina no sangue."),
    ("amiodarona-varfarina", "amiodarona", "varfarina", "A amiodarona aumenta o efeito da varfarina e o risco de sangramento."),
]
DUPLICIDADE = "Os dois contêm o mesmo princípio ativo, o que pode levar a tomar o remédio em dobro sem perceber."


def _norm_remedio(t) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(t or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9%/\s]", " ", s)).strip()


MARCAS_INTERACAO = {"marevan": "varfarina", "xarelto": "rivaroxabana", "eliquis": "apixabana", "pradaxa": "dabigatrana", "plavix": "clopidogrel", "aspirina": "acido acetilsalicilico",
                    "aas": "acido acetilsalicilico", "rivotril": "clonazepam", "lexotan": "bromazepam", "advil": "ibuprofeno", "alivium": "ibuprofeno", "voltaren": "diclofenaco",
                    "cataflam": "diclofenaco", "flanax": "naproxeno", "mobic": "meloxicam", "arcoxia": "etoricoxibe", "bactrim": "sulfametoxazol", "viagra": "sildenafila",
                    "cialis": "tadalafila", "ancoron": "amiodarona", "carbolitium": "litio"}
_CONHECIDOS = sorted({k for nomes in GRUPOS_INTERACAO.values() for k in nomes} | set(MARCAS_INTERACAO), key=lambda k: -len(k))


def _ingrediente(texto: str) -> str:
    """Princípio ativo conhecido citado no texto (a marca vira o princípio), ou vazio."""
    n = f" {_norm_remedio(texto)} "
    for k in _CONHECIDOS:
        if f" {k} " in n:
            return MARCAS_INTERACAO.get(k, k)
    return ""


def _nome_curto(medicamento: str) -> str:
    """Nome para o texto: o trecho que cita o princípio ativo (fora ou dentro do parêntese), sem a dose."""
    m = re.search(r"^(.*?)\(([^)]*)\)(.*)$", medicamento or "")
    fora, dentro = ((m.group(1) + " " + m.group(3)).strip(), m.group(2).strip()) if m else ((medicamento or "").strip(), "")
    n = dentro if (dentro and not _ingrediente(fora) and _ingrediente(dentro)) else (fora or dentro)
    n = re.sub(r"\s+\d[\d.,]*\s*(mg|mcg|g|ml|ui|%).*$", "", n, flags=re.I).strip()
    return n[:40] or (medicamento or "")[:40]


def _chave_ativo(medicamento: str) -> str:
    conhecido = _ingrediente(medicamento)
    if conhecido:
        return conhecido
    palavras = [w for w in _norm_remedio(_nome_curto(medicamento)).split() if len(w) >= 4 and not w[0].isdigit()]
    return palavras[0] if palavras else ""


def _grupos_do_remedio(medicamento: str) -> set:
    n = f" {_norm_remedio(medicamento)} "
    return {g for g, nomes in GRUPOS_INTERACAO.items() if any(f" {k} " in n for k in nomes)}


def interacoes(hoje: date, cand) -> list:
    """Interações graves entre remédios de receitas válidas, e o mesmo princípio ativo prescrito por médicos diferentes. Sugestão de conversar, nunca de parar."""
    import studio_exames as ex
    receitas = ex._ler("SELECT id, documento_id, dia, medicamento, prescritor, validade FROM receitas WHERE (validade != '' AND validade >= ?) OR (validade = '' AND dia >= ?) ORDER BY dia, id",
                       (hoje.isoformat(), (hoje - timedelta(days=90)).isoformat()))
    por_ativo = {}
    for r in receitas:   # a receita mais nova de cada princípio ativo por médico (renovação do mesmo médico não duplica)
        chave = _chave_ativo(r["medicamento"])
        if chave:
            por_ativo[(chave, _norm_remedio(r.get("prescritor")))] = {**r, "chave": chave, "grupos": _grupos_do_remedio(r["medicamento"]), "nome": _nome_curto(r["medicamento"])}
    itens = sorted(por_ativo.values(), key=lambda x: (x["dia"], x["id"]))
    saida, vistos = [], set()

    def br(d):
        return f"{d[8:]}/{d[5:7]}/{d[:4]}" if re.match(r"^\d{4}-\d{2}-\d{2}$", d or "") else (d or "")

    def emitir(regra, a, b, porque):
        if a["chave"] == b["chave"] and regra != "duplicidade":
            return
        ka, kb = sorted((a["chave"], b["chave"]))
        chave = f"conclusao-interacao|{regra}|{ka}|{kb}"
        if chave in vistos:
            return
        vistos.add(chave)
        pa, pb = (a.get("prescritor") or "").strip(), (b.get("prescritor") or "").strip()
        if pa and pb and _norm_remedio(pa) != _norm_remedio(pb):
            quem = f"{pa} prescreveu {a['nome']} (receita de {br(a['dia'])}) e {pb} prescreveu {b['nome']} (receita de {br(b['dia'])})."
            pergunta = f"Vale perguntar a um dos médicos ({pa} ou {pb}) ou a um farmacêutico se a combinação é adequada no seu caso."
        else:
            quem = f"{a['nome']} e {b['nome']} constam nas suas receitas válidas."
            pergunta = "Vale perguntar ao médico que prescreveu ou a um farmacêutico se a combinação é adequada no seu caso."
        titulo = f"Conversar sobre {a['nome']} em duas receitas" if regra == "duplicidade" else f"Conversar sobre a combinação de {a['nome']} e {b['nome']}"
        saida.append(cand(chave, "consulta", titulo,
                          f"{quem} {porque} {pergunta} Não pare nem troque nenhum remédio por conta própria.", hoje.isoformat(),
                          [a["documento_id"], b["documento_id"]], acao="conversar com o médico ou o farmacêutico sobre a combinação"))

    for i, a in enumerate(itens):
        for b in itens[i + 1:]:
            pa, pb = (a.get("prescritor") or "").strip(), (b.get("prescritor") or "").strip()
            if a["chave"] == b["chave"]:
                if pa and pb and _norm_remedio(pa) != _norm_remedio(pb):
                    emitir("duplicidade", a, b, DUPLICIDADE)
                continue
            for regra, ga, gb, porque in INTERACOES:
                if (ga in a["grupos"] and gb in b["grupos"]) or (gb in a["grupos"] and ga in b["grupos"]):
                    emitir(regra, a, b, porque)
    return saida


def condutas(exames: list, hoje: date, cand) -> list:
    """Sugestões das regras de conduta geral para os exames fora da faixa. `cand` é o construtor de candidatas (studio_clinico._cand)."""
    saida = []
    for a in exames:
        nome_n = re.sub(r"\s+", "_", f"{a['chave']} {a['nome']}".lower())
        valor = f"{_num(a['valor'])} {a.get('unidade') or ''}".strip()
        ref = a.get("ref_texto") or "sem referência informada"
        feita = False
        for padrao, sinal, titulo, motivo, acao in CONDUTAS:
            if sinal == a["sinal"] and re.search(padrao, nome_n):
                extra = ""
                if a.get("tendencia") == "melhorou" and a.get("anterior"):
                    extra = f" Em relação ao exame anterior ({_num(a['anterior']['valor'])}), melhorou: vale manter o que tem feito."
                elif a.get("tendencia") == "piorou" and a.get("anterior"):
                    extra = f" Em relação ao exame anterior ({_num(a['anterior']['valor'])}), piorou."
                saida.append(cand(f"conclusao|{a['chave']}|{a['dia']}", "habito", titulo,
                                  motivo.format(nome=a["nome"], valor=valor, ref=ref) + extra, hoje.isoformat(), [], acao=acao))
                feita = True
                break
        so_consulta = any(sinal in ("*", a["sinal"]) and re.search(p, nome_n) for p, sinal in SO_CONSULTA)
        if (not feita and (so_consulta or a.get("tendencia") == "piorou" or a.get("persistente"))) or (feita and a.get("tendencia") == "piorou"):
            ant = f" O exame anterior foi {_num(a['anterior']['valor'])}." if a.get("anterior") else ""
            saida.append(cand(f"conclusao-consulta|{a['chave']}|{a['dia']}", "consulta", f"Levar o resultado de {a['nome']} ao médico",
                              f"{a['nome']} está {'abaixo' if a['sinal'] == 'abaixo' else 'acima'} da faixa ({valor}; referência {ref}).{ant} "
                              "Vale conversar com o médico para entender o resultado e combinar o acompanhamento.", hoje.isoformat(), [],
                              acao="conversar com o médico sobre o exame"))
    saida += laudos_sem_consulta(hoje, cand)
    saida += interacoes(hoje, cand)
    return saida


# ----------------------------------------------------------------------------------------
# Camada do modelo
# ----------------------------------------------------------------------------------------
PROMPT = ("Você ajuda uma pessoa a acompanhar e melhorar a própria saúde, a partir de ACHADOS reais dos dados dela (exames fora da faixa e sua evolução, "
          "mudanças nas medidas do aparelho) e do HISTORICO de documentos (receitas, encaminhamentos, laudos, consultas, pedidos de exame, atestados). "
          "Cruze também o CONTEXTO (remédios tomados com a hora e horários de lembrete, humor por período do dia, sono, sintomas, metas e historico_de_sugestoes) e raciocine por condição, "
          "por exemplo: se um dado de um período do dia ou de um horário só melhora quando outro muda, sugira conversar com o médico sobre isso, citando o remédio pelo nome; cite em base os ids ctx:... usados. "
          "Nunca sugira de novo o que no historico_de_sugestoes consta como recusada pela pessoa, nem o mesmo assunto de uma aceita ou aberta recente. "
          "Cruze tudo: remédio de uso contínuo sem consulta ou exame de acompanhamento recentes, encaminhamento sem consulta, pedido de exame sem resultado, laudo com "
          "achado que pede conversa com o médico, exame que melhora ou piora com o que a pessoa vem fazendo, medidas do aparelho que mudam junto com um exame. Proponha até 4 sugestões úteis e oportunas, cada uma ligada a achados: hábito (alimentação, movimento, sol, sono, "
          "hidratação, rotina), consulta ou exame. Regras: nada de diagnóstico; nada de dose; nunca mande começar, suspender, aumentar ou diminuir remédio ou suplemento "
          "(pode sugerir conversar com o médico); não repita o que já está em JA_SUGERIDO; português simples; sem números inventados: cite só os dos achados. "
          "Cada sugestão: tipo (habito, consulta ou exame), titulo curto, motivo em até 3 frases explicando o achado (por quê) e terminando com 'Para quê:' e a finalidade da ação; consulta e retorno da mesma especialidade são uma sugestão só; cirurgia com mais de 3 meses pede verificação do acompanhamento, não marcação; exame não repete valor alterado que já tem sugestão; acao (2 a 5 palavras, "
          "no infinitivo, para o lembrete), e base (lista dos ids dos achados).\n"
          'Formato: {"sugestoes": [{"tipo": "habito", "titulo": "...", "motivo": "...", "acao": "...", "base": ["a1"]}]}\n\nDADOS:\n')


def _dados_do_modelo(achados: dict, ja: list) -> tuple:
    itens, ids = [], {}
    for i, a in enumerate(achados["exames"], 1):
        ids[f"a{len(ids) + 1}"] = a
        itens.append({"id": f"a{len(ids)}", "exame": a["nome"], "valor": a["valor"], "unidade": a.get("unidade"), "referencia": a.get("ref_texto"),
                      "situacao": a["sinal"], "data": a["dia"], "anterior": a.get("anterior"), "tendencia": a.get("tendencia")})
    for s in achados["series"]:
        ids[f"a{len(ids) + 1}"] = s
        itens.append({"id": f"a{len(ids)}", "medida": s["nome"], "unidade": s["unidade"], "media_da_semana": s["semana"], "normal_da_pessoa": s["normal"],
                      "variacao_pct": s["variacao_pct"]})
    for tipo, linhas in achados.get("documentos", {}).items():
        for r in linhas:
            ids[f"a{len(ids) + 1}"] = r
    dados = {"perfil": achados["perfil"], "achados": itens, "HISTORICO": {k: v for k, v in achados.get("documentos", {}).items() if v}, "JA_SUGERIDO": ja}
    try:
        import studio_contexto_saude as ctx
        c = ctx.dados()
        dados["CONTEXTO"] = c
        for k, v in c.items():       # cada bloco do contexto pode ser citado como base (ctx:humor, ctx:remedios...)
            if k not in ("hoje", "historico_de_sugestoes"):
                ids[f"ctx:{k}"] = v
    except Exception:  # noqa: BLE001
        pass
    return json.dumps(dados, ensure_ascii=False)[:13000], ids


def achados(hoje: date) -> dict:
    cl = _clinico()
    perfil = [{"tipo": p["tipo"], "texto": p["texto"]} for p in cl.perfil_listar()]
    return {"exames": exames_fora_da_faixa(hoje), "series": series_com_variacao(hoje), "perfil": perfil, "documentos": documentos_recentes(hoje)}


def _assinatura(a: dict) -> str:
    base = json.dumps([[x["chave"], x["dia"], x["sinal"]] for x in a["exames"]] + [[s["metrica"], s["variacao_pct"] // 5] for s in a["series"]]
                      + [[k, len(v), (v[0].get("dia", "") if v else "")] for k, v in sorted(a["documentos"].items())], sort_keys=True)
    return hashlib.sha1(base.encode()).hexdigest()[:16]


def _tem_contexto(hoje: date) -> bool:
    """Há registros da pessoa (remédio tomado com hora, humor, sono) que a IA pode cruzar mesmo sem achado de exame, série ou documento."""
    try:
        import studio_contexto_saude as c
        d = c.dados(hoje)
        humor = (d.get("humor") or {}).get("media_por_periodo_do_dia_em_14_dias", {})
        return bool(any(r["tomado_nos_ultimos_14_dias"] for r in d.get("remedios", [])) or any(v["registros"] for v in humor.values()) or d.get("sono"))
    except Exception:  # noqa: BLE001
        return False


def com_modelo(hoje: date = None, forcar: bool = False) -> dict:
    """Pede ao modelo sugestões para os achados que as regras não cobrem. Só roda quando os achados mudaram. Devolve {novas, motivo}."""
    import studio_exames as ex
    cl = _clinico()
    hoje = hoje or date.today()
    if not ex.USAR_MODELO:
        return {"novas": 0, "motivo": "modelo desligado"}
    a = achados(hoje)
    if not a["exames"] and not a["series"] and not any(a["documentos"].values()) and not _tem_contexto(hoje):
        return {"novas": 0, "motivo": "sem achados"}
    sig = _assinatura(a)
    try:   # o contexto (humor por período, horários dos remédios, sugestões recusadas) também faz a IA rodar de novo quando muda
        import studio_contexto_saude as _c
        cx = _c.dados(hoje)
        resumo = [cx.get("humor", {}), [(r["remedio"], sorted(r["tomado_nos_ultimos_14_dias"].values())[:3]) for r in cx.get("remedios", [])],
                  cx.get("sono", {}).get("media_ultimos_7_dias"), len([h for h in cx.get("historico_de_sugestoes", []) if h["situacao"] != "aberta"])]
        sig = hashlib.sha1((sig + json.dumps(resumo, sort_keys=True, default=str)).encode()).hexdigest()[:16]
    except Exception:  # noqa: BLE001
        pass
    if not forcar and cl._ajuste("conclusoes_assinatura") == sig:
        return {"novas": 0, "motivo": "achados iguais aos da última vez"}
    ja = [{"titulo": s["titulo"]} for s in cl.listar(todas=True, hoje=hoje)][:40]
    texto, ids = _dados_do_modelo(a, ja)
    r = ex._json_do_modelo(ex._modelo(PROMPT + texto, 1500))
    if not isinstance(r, dict):
        return {"novas": 0, "motivo": "sem resposta do modelo"}   # a assinatura não é gravada: tenta de novo na próxima rodada
    cands = []
    for it in (r.get("sugestoes") or [])[:MAX_MODELO]:
        if not isinstance(it, dict) or it.get("tipo") not in cl.TIPOS_SUGESTAO:
            continue
        titulo, motivo, acao = cl._limpo(it.get("titulo", ""), 160), cl._limpo(it.get("motivo", ""), 600), cl._limpo(it.get("acao", ""), 60)
        base = [b for b in (it.get("base") or []) if b in ids]
        if not (titulo and motivo and base and cl._seguro(titulo) and cl._seguro(motivo) and cl._seguro(acao)):
            continue
        if it["tipo"] == "habito" and not acao:
            continue
        if not cl._ctx_filtro({"titulo": titulo, "motivo": motivo}):
            continue
        if "para quê" not in motivo.lower():
            motivo = cl._limpo(motivo.rstrip(". ") + ". Para quê: acompanhar este resultado e agir com apoio do médico quando for o caso.", 600)
        chave = "modelo|conclusao|" + re.sub(r"[^a-z0-9]+", "-", cl._norm(titulo))[:60]
        c = cl._cand(chave, it["tipo"], titulo, motivo, hoje.isoformat(), [], acao=acao.lower() if it["tipo"] == "habito" else "")
        c["origem"] = "modelo"
        cands.append(c)
    novas = cl.guardar(cands)
    cl._definir_ajuste("conclusoes_assinatura", sig)
    return {"novas": novas, "motivo": "ok"}

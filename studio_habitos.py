#!/usr/bin/env python3
"""Sugestões periódicas de hábitos, a partir dos dados de saúde da própria pessoa (sono, passos, luz do dia, exercício, pulso e variabilidade).

Cada sugestão nasce de um sinal real nos dados dos últimos 7 dias, comparado com o normal da pessoa nas 4 semanas anteriores; sem dado suficiente
não há sugestão. Nunca é diagnóstico nem orientação sobre remédio. A chave leva a semana ISO: no máximo uma sugestão por hábito por semana, e um
hábito que a pessoa recusou não volta por 28 dias. Aceitar vira lembrete na semana útil, só depois do aceite (ver studio_clinico.preparar_aceite).
"""
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402
import studio_metas as metas  # noqa: E402

JANELA = 7              # dias olhados para o sinal
BASE_DIAS = 28          # dias anteriores que formam o normal da pessoa
MINIMO_DIAS = 4         # dias com dado na janela para valer
PAUSA_RECUSA = 28       # dias sem repetir um hábito recusado
SONO_BAIXO_MIN = 6 * 60 + 30   # média abaixo de 6h30 por noite
PASSOS_BAIXO = 4000            # média abaixo de 4.000 passos por dia
LUZ_BAIXA_MIN = 30             # média abaixo de 30 minutos de luz do dia
EXERCICIO_BAIXO_MIN = 15       # média abaixo de 15 minutos de exercício por dia
FC_SOBE_BPM = 4                # pulso em repouso pelo menos 4 bpm acima do normal da pessoa
HRV_CAI_PCT = 0.20             # variabilidade pelo menos 20% abaixo do normal da pessoa
AGUA_BAIXA_ML = 1500           # média abaixo de 1,5 L de água por dia (registro da pessoa ou app Saúde)
FRUTAS_LEGUMES_BAIXO = 3       # média abaixo de 3 porções de frutas e legumes por dia (a orientação geral é de pelo menos 5)
INTEGRAIS_BAIXO = 2            # média abaixo de 2 porções de alimentos integrais por dia
HUMOR_BAIXO = 2.5              # média de humor (1 a 5) igual ou abaixo de 2,5
TREINO_ALTO_MIN = 45           # média de exercício que pede reforço de hidratação


def _serie(metrica: str, de: str) -> dict:
    import studio_saude as hs
    return hs._serie(metrica, de)


def _media(serie: dict, ini: date, fim: date):
    v = [x for d, x in serie.items() if ini.isoformat() <= d <= fim.isoformat()]
    return (sum(v) / len(v), len(v)) if v else (None, 0)


def _horas(min_: float) -> str:
    m = int(round(min_))
    return f"{m // 60}h{m % 60:02d}min"


def _semana(hoje: date) -> str:
    ano, sem, _ = hoje.isocalendar()
    return f"{ano}-W{sem:02d}"


def _em_pausa(f: dict, habito: str, hoje: date) -> bool:
    corte = (hoje - timedelta(days=PAUSA_RECUSA)).isoformat()
    return any(r["chave"].startswith(f"habito|{habito}|") and (r.get("atualizado") or "")[:10] >= corte for r in f.get("habitos_recusados", []))


def m_sono_baixo(sono: dict, ini: date, fim: date) -> bool:
    m, n = _media(sono, ini, fim)
    return m is not None and n >= MINIMO_DIAS and m < metas.limite("sono", SONO_BAIXO_MIN)


def sugestoes(f: dict, hoje: date, cand) -> list:
    """Candidatas de hábito (mesmo formato de studio_clinico._cand). `cand` é o construtor delas."""
    fim = hoje - timedelta(days=1)                 # o dia de hoje ainda está incompleto
    ini = fim - timedelta(days=JANELA - 1)
    base_fim, base_ini = ini - timedelta(days=1), ini - timedelta(days=BASE_DIAS)
    de = base_ini.isoformat()
    semana, saida = _semana(hoje), []

    sono = _serie("sono_total", de)
    m, n = _media(sono, ini, fim)
    if m is not None and n >= MINIMO_DIAS and m < metas.limite("sono", SONO_BAIXO_MIN) and not _em_pausa(f, "sono", hoje):
        b, nb = _media(sono, base_ini, base_fim)
        ref = f" Nas 4 semanas anteriores a média era {_horas(b)}." if b and nb >= MINIMO_DIAS else ""
        saida.append(cand(f"habito|sono|{semana}", "habito", "Dormir mais cedo esta semana",
                          f"Nos últimos {n} dias com registro você dormiu em média {_horas(m)} por noite.{ref} "
                          "Antecipar a hora de deitar ajuda a recuperar o descanso. Ao aceitar, o lembrete avisa às 21h.",
                          hoje.isoformat(), [], acao="dormir mais cedo"))

    passos = _serie("passos", de)
    m, n = _media(passos, ini, fim)
    if m is not None and n >= MINIMO_DIAS and m < metas.limite("passos", PASSOS_BAIXO) and not _em_pausa(f, "caminhada", hoje):
        luz, nl = _media(_serie("x:time_in_daylight", de), ini, fim)
        extra = " De preferência de dia: a luz natural também ajuda o sono." if luz is not None and nl >= MINIMO_DIAS and luz < LUZ_BAIXA_MIN else ""
        b, nb = _media(passos, base_ini, base_fim)
        ref = f" Nas 4 semanas anteriores a média era {int(round(b)):,}".replace(",", ".") + " passos." if b and nb >= MINIMO_DIAS and b > m * 1.15 else ""
        saida.append(cand(f"habito|caminhada|{semana}", "habito", "Fazer uma caminhada de 20 minutos",
                          f"Nos últimos {n} dias com registro a média foi de {int(round(m)):,} passos por dia.".replace(",", ".") + ref +
                          " Uma caminhada curta e regular já faz diferença." + extra,
                          hoje.isoformat(), [], acao="caminhar 20 minutos"))

    import studio_alimentacao as alim
    agua, na = _media(alim.agua_ml(de), ini, fim)
    agua_baixa = agua is not None and na >= MINIMO_DIAS and agua < metas.limite("agua", AGUA_BAIXA_ML)
    if agua_baixa and not _em_pausa(f, "agua", hoje):
        saida.append(cand(f"habito|agua|{semana}", "habito", "Beber mais água ao longo do dia",
                          f"Nos últimos {na} dias com registro você bebeu em média {agua / 1000:.1f} L de água por dia".replace(".", ",") +
                          ". Distribuir copos de água ao longo do dia ajuda a manter a hidratação. Ao aceitar, o lembrete avisa às 10h.",
                          hoje.isoformat(), [], acao="beber água"))
    fr, lg = alim.serie("frutas", de), alim.serie("legumes", de)
    dias_reg = [d for d in sorted(set(fr) | set(lg)) if ini.isoformat() <= d <= fim.isoformat()]
    if len(dias_reg) >= MINIMO_DIAS and not _em_pausa(f, "alimentacao", hoje):
        media_fl = sum(fr.get(d, 0) + lg.get(d, 0) for d in dias_reg) / len(dias_reg)
        if media_fl < metas.limite("frutas_legumes", FRUTAS_LEGUMES_BAIXO):
            saida.append(cand(f"habito|alimentacao|{semana}", "habito", "Incluir mais frutas e legumes nas refeições",
                              f"Nos últimos {len(dias_reg)} dias com registro você anotou em média {media_fl:.1f} porções de frutas e legumes por dia".replace(".", ",") +
                              ". A orientação geral é de pelo menos cinco por dia; um legume no almoço e no jantar e uma fruta no lanche já aproximam disso.",
                              hoje.isoformat(), [], acao="incluir frutas e legumes"))

    integ = alim.serie("integrais", de)
    dias_int = [d for d in sorted(integ) if ini.isoformat() <= d <= fim.isoformat()]
    if len(dias_int) >= MINIMO_DIAS and not _em_pausa(f, "fibras", hoje):
        media_int = sum(integ[d] for d in dias_int) / len(dias_int)
        if media_int < metas.limite("integrais", INTEGRAIS_BAIXO):
            saida.append(cand(f"habito|fibras|{semana}", "habito", "Incluir mais alimentos integrais e fibras",
                              f"Nos últimos {len(dias_int)} dias com registro você anotou em média {media_int:.1f} porções de alimentos integrais por dia".replace(".", ",") +
                              ". Pão, arroz e massas integrais, aveia e leguminosas são fontes de fibras, que ajudam a digestão e o controle do açúcar e do colesterol no sangue.",
                              hoje.isoformat(), [], acao="incluir alimentos integrais"))

    import studio_humor as humor
    hm, nh_ = _media(humor.serie(de), ini, fim)
    if hm is not None and nh_ >= MINIMO_DIAS and hm <= HUMOR_BAIXO and not _em_pausa(f, "humor", hoje):
        cruz = ""
        if m_sono_baixo(sono, ini, fim):
            cruz = " No mesmo período o sono também ficou curto, e dormir pouco costuma pesar no humor."
        saida.append(cand(f"habito|humor|{semana}", "habito", "Reservar um tempo para o bem-estar esta semana",
                          f"Nos últimos {nh_} dias com registro o seu humor ficou em média {hm:.1f} de 5".replace(".", ",") + "." + cruz +
                          " Uma pausa no dia, um passeio ou uma conversa com alguém de confiança ajudam; se esse humor continuar, vale conversar com um profissional de saúde.",
                          hoje.isoformat(), [], acao="reservar um tempo para o bem-estar"))

    saida.extend(_regra_remedios(f, hoje, ini, fim, semana, cand))
    saida.extend(_regra_sintomas(f, hoje, ini, fim, semana, cand))
    saida.extend(_regra_horario_remedios(f, hoje, ini, fim, semana, cand))

    exer, ne = _media(_serie("x:apple_exercise_time", de), ini, fim)
    if exer is not None and ne >= MINIMO_DIAS and exer < EXERCICIO_BAIXO_MIN and not _em_pausa(f, "exercicio", hoje):
        saida.append(cand(f"habito|exercicio|{semana}", "habito", "Fazer uma atividade física moderada",
                          f"Nos últimos {ne} dias com registro a média foi de {int(round(exer))} minutos de exercício por dia. "
                          "Combinar um horário fixo na semana ajuda a manter a rotina.", hoje.isoformat(), [], acao="fazer atividade física"))
    if exer is not None and ne >= MINIMO_DIAS and exer >= TREINO_ALTO_MIN and not agua_baixa and not _em_pausa(f, "hidratacao", hoje):
        saida.append(cand(f"habito|hidratacao|{semana}", "habito", "Reforçar a hidratação nos dias de treino",
                          f"Nos últimos {ne} dias com registro você fez em média {int(round(exer))} minutos de exercício por dia. "
                          "Beber água ao longo do dia, e não só durante o treino, ajuda a recuperação.", hoje.isoformat(), [], acao="beber água"))

    fc, nf = _media(_serie("fc_repouso", de), ini, fim)
    bfc, nbf = _media(_serie("fc_repouso", de), base_ini, base_fim)
    if fc is not None and bfc is not None and nf >= MINIMO_DIAS and nbf >= MINIMO_DIAS and fc - bfc >= FC_SOBE_BPM and not _em_pausa(f, "recuperacao", hoje):
        saida.append(cand(f"habito|recuperacao|{semana}", "habito", "Dar à semana um dia de descanso",
                          f"Seu pulso em repouso está em média {int(round(fc))} bpm, acima dos {int(round(bfc))} bpm das 4 semanas anteriores. "
                          "Isso costuma acompanhar cansaço, pouco sono ou excesso de treino. Um dia mais leve ajuda a recuperar.",
                          hoje.isoformat(), [], acao="descansar"))
    elif not _em_pausa(f, "recuperacao", hoje):
        hv, nh = _media(_serie("hrv", de), ini, fim)
        bhv, nbh = _media(_serie("hrv", de), base_ini, base_fim)
        if hv is not None and bhv and nh >= MINIMO_DIAS and nbh >= MINIMO_DIAS and hv <= bhv * (1 - HRV_CAI_PCT):
            saida.append(cand(f"habito|recuperacao|{semana}", "habito", "Dar à semana um dia de descanso",
                              f"Sua variabilidade cardíaca está em média {int(round(hv))} ms, abaixo dos {int(round(bhv))} ms das 4 semanas anteriores. "
                              "Isso costuma acompanhar cansaço ou estresse. Um dia mais leve ajuda a recuperar.", hoje.isoformat(), [], acao="descansar"))
    return saida


def _regra_remedios(f: dict, hoje: date, ini: date, fim: date, semana: str, cand) -> list:
    """Esquecimentos no registro de remédios de receita: só com registro ativo (dias com alguma tomada) e remédio de uso contínuo (a receita não diz "se necessário").
    Nunca fala de dose nem orienta suspender ou trocar remédio; a conversa é com o médico ou o farmacêutico."""
    import studio_remedios as rem
    if _em_pausa(f, "remedios", hoje):
        return []
    t = rem.tomadas_por_dia(ini.isoformat())
    ativos = {d for dias in t.values() for d in dias if ini.isoformat() <= d <= fim.isoformat()}
    if len(ativos) < MINIMO_DIAS:
        return []
    con = banco.conectar()
    try:
        pos = {}
        for r in con.execute("SELECT medicamento, posologia FROM receitas ORDER BY dia DESC, id DESC"):
            pos.setdefault(rem._chave(r["medicamento"]), r["posologia"] or "")
    finally:
        con.close()
    saida = []
    for o in rem.opcoes(hoje):
        if o["origem"] != "receita" or re.search(r"(?i)necess|\bsos\b|se dor|quando precis", pos.get(o["chave"], "")):
            continue
        n = len(t.get(o["chave"], set()) & ativos)
        if n * 2 < len(ativos):
            saida.append(cand(f"habito|remedio|{o['chave']}|{semana}", "habito", f"Conferir o uso de {o['nome']}",
                              f"Nos últimos {len(ativos)} dias com registro de remédios, {o['nome']} aparece como tomado em {n}. "
                              f"Para quê: se foram esquecimentos, um alarme diário ajuda; se há dificuldade para tomar, vale conversar com o médico ou o farmacêutico. Não pare nem troque o remédio por conta própria.",
                              hoje.isoformat(), [], acao="conferir o uso do remédio"))
    return saida


SINTOMA_DIAS = 4               # dias com o mesmo sintoma na janela para sugerir conversar com o médico


def _regra_sintomas(f: dict, hoje: date, ini: date, fim: date, semana: str, cand) -> list:
    """Sintoma que se repete em vários dias vira a sugestão de conversar com o médico, sem nomear doença nem orientar remédio.
    Dor no peito e falta de ar fortes recebem o aviso de urgência no próprio texto."""
    import studio_sintomas as sint
    if _em_pausa(f, "sintomas", hoje):
        return []
    saida = []
    for nome, dias in sint.dias_por_sintoma(ini.isoformat()).items():
        ate = [d for d in dias if ini.isoformat() <= d <= fim.isoformat()]
        if len(ate) < SINTOMA_DIAS:
            continue
        forte = any(dias[d] >= 3 for d in ate)
        urgente = (" " + sint.TEXTO_ALERTA) if forte and sint.ALERTA.search(nome) else ""
        saida.append(cand(f"habito|sintoma|{sint._chave(nome)}|{semana}", "consulta", f"Conversar com o médico sobre {nome.lower()} frequente",
                          f"Nos últimos {len(ate)} dias com registro você anotou {nome.lower()}{', com episódios fortes' if forte else ''}. "
                          "Para quê: levar ao médico o histórico dos dias e da intensidade ajuda a entender o que está acontecendo e a combinar o acompanhamento." + urgente,
                          hoje.isoformat(), [], acao="conversar com o médico sobre o sintoma"))
    return saida


# ---- Horário do remédio: conversas com o médico a partir do cruzamento de dados (nunca mexe em dose nem em remédio por conta própria) ----
ANTIDEPRESSIVOS = ("sertralina", "fluoxetina", "escitalopram", "citalopram", "paroxetina", "venlafaxina", "desvenlafaxina", "duloxetina",
                   "bupropiona", "mirtazapina", "vortioxetina", "amitriptilina", "nortriptilina", "fluvoxamina", "clomipramina", "imipramina")
PARA_DORMIR = ("zolpidem", "zopiclona", "eszopiclona", "melatonina", "trazodona", "flurazepam", "doxepina")
HUMOR_MIN_LEITURAS = 3         # leituras de humor em cada período para valer
HUMOR_BOM = 3.5                # média "boa"
HUMOR_RUIM = 2.5               # média "baixa"
DOSES_MINIMAS = 3              # doses registradas, com hora, para saber o horário em que o remédio costuma ser tomado
HORA_TARDE_ANTIDEPRESSIVO = 10 * 60   # tomado a partir das 10h: dá para conversar sobre tomar mais cedo
HORA_TARDE_SONO = 23 * 60             # remédio para dormir tomado a partir das 23h
HISTORICO_BLOQUEIO = 56               # dias sem repetir uma direção que a pessoa já aceitou ou deixou em aberto


def _minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _mediana(v: list):
    v = sorted(v)
    return v[len(v) // 2] if v else None


def direcao_ja_tratada(f: dict, direcao: str, hoje: date) -> bool:
    """Regra C: uma direção de sugestão (ex.: horario-humor|sertralina) que a pessoa recusou em qualquer época não volta; a aceita ou ainda aberta
    só volta depois de 56 dias. Vale para toda sugestão desse tipo: olhar o histórico de aceites e recusas antes de sugerir."""
    corte = (hoje - timedelta(days=HISTORICO_BLOQUEIO)).isoformat()
    for r in f.get("horarios_historico", []):
        if not r["chave"].startswith(f"habito|{direcao}|"):
            continue
        if r["estado"] == "recusada":
            return True
        if (r.get("atualizado") or "")[:10] >= corte:
            return True
    return False


def humor_por_periodo(de: str) -> dict:
    """{manha, tarde, noite: (média, leituras)} das leituras de humor com hora, desde a data."""
    con = banco.conectar()
    try:
        linhas = con.execute("SELECT nivel, criado FROM humor_leituras WHERE dia >= ?", (de,)).fetchall()
    finally:
        con.close()
    grupos = {"manha": [], "tarde": [], "noite": []}
    for n, criado in linhas:
        try:
            h = int(str(criado)[11:13])
        except ValueError:
            continue
        grupos["manha" if h < 12 else "tarde" if h < 18 else "noite"].append(n)
    return {k: ((sum(v) / len(v)) if v else None, len(v)) for k, v in grupos.items()}


def _regra_horario_remedios(f: dict, hoje: date, ini: date, fim: date, semana: str, cand) -> list:
    """A) humor baixo de manhã e bom à tarde e à noite, com antidepressivo tomado tarde: conversar com o médico sobre tomar mais cedo.
    B) sono curto com remédio para dormir tomado tarde: conversar com o médico sobre tomar mais cedo.
    Só com dado real (leituras de humor por período, horas das doses, noites de sono) e sem repetir direção já recusada (regra C)."""
    import studio_remedios as rem
    saida = []
    de14 = (hoje - timedelta(days=14)).isoformat()
    opcoes = rem.opcoes(hoje)
    # A
    per = humor_por_periodo(de14)
    (mm, nm), (mt, nt), (mn, nn) = per["manha"], per["tarde"], per["noite"]
    if mm is not None and mt is not None and nm >= HUMOR_MIN_LEITURAS and nt >= HUMOR_MIN_LEITURAS \
            and mm <= HUMOR_RUIM and mt >= HUMOR_BOM and (mn is None or mn >= mt):
        for o in opcoes:
            if not any(a in rem._chave(o["nome"]) for a in ANTIDEPRESSIVOS):
                continue
            horas = [_minutos(h) for h in rem.horas_das_doses(o["chave"], de14)]
            mediana = _mediana(horas)
            direcao = f"horario-humor|{o['chave']}"
            if len(horas) < DOSES_MINIMAS or mediana < HORA_TARDE_ANTIDEPRESSIVO or direcao_ja_tratada(f, direcao, hoje):
                continue
            noite = f" e {mn:.1f} à noite" if mn is not None else ""
            saida.append(cand(f"habito|{direcao}|{semana}", "consulta", f"Conversar com o médico sobre o horário de {o['nome']}",
                              f"Nos últimos 14 dias, seu humor ficou em média {mm:.1f} de manhã e {mt:.1f} à tarde{noite}, e você costuma tomar {o['nome']} por volta das "
                              f"{mediana // 60:02d}h{mediana % 60:02d}. Para quê: vale perguntar ao médico se tomar mais cedo no dia faz sentido. Não mude o horário nem o remédio por conta própria.",
                              hoje.isoformat(), [], acao="conversar com o médico sobre o horário do remédio"))
    # B
    sono = _serie("sono_total", (fim - timedelta(days=JANELA + BASE_DIAS)).isoformat())
    ms, ns = _media(sono, ini, fim)
    if ms is not None and ns >= MINIMO_DIAS and ms < metas.limite("sono", SONO_BAIXO_MIN):
        for o in opcoes:
            if not any(a in rem._chave(o["nome"]) for a in PARA_DORMIR):
                continue
            horas = [(_minutos(h) + (24 * 60 if _minutos(h) < 5 * 60 else 0)) for h in rem.horas_das_doses(o["chave"], de14)]
            mediana = _mediana(horas)
            direcao = f"horario-sono|{o['chave']}"
            if len(horas) < DOSES_MINIMAS or mediana < HORA_TARDE_SONO or direcao_ja_tratada(f, direcao, hoje):
                continue
            mh = mediana % (24 * 60)
            saida.append(cand(f"habito|{direcao}|{semana}", "consulta", f"Conversar com o médico sobre o horário de {o['nome']}",
                              f"Nos últimos {ns} dias com registro, você dormiu em média {_horas(ms)} por noite e costuma tomar {o['nome']} por volta das {mh // 60:02d}h{mh % 60:02d}. "
                              "Para quê: vale perguntar ao médico se tomar mais cedo ajuda no sono. Não mude o horário nem o remédio por conta própria.",
                              hoje.isoformat(), [], acao="conversar com o médico sobre o horário do remédio"))
    return saida

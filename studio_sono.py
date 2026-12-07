#!/usr/bin/env python3
"""Resumo da última noite de sono, por regra (sem modelo): hora em que adormeceu, interrupções, duração e uma classificação (baixa, média ou alta).
A classificação é do StudioLibre, não a pontuação do relógio: soma os pontos de três critérios simples e diz o que puxou o resultado para baixo.
Deve rodar dentro de banco.da_pessoa."""
from datetime import date, timedelta

import studio_tempo as _tempo
import studio_saude as saude


def _hora(v) -> str:
    """Minutos desde as 12h do dia anterior -> 'HH:MM'."""
    m = (int(round(v)) + 720) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def duracao(minutos) -> str:
    """'45min' ou '7h12min' (formato único, em studio_tempo)."""
    return _tempo.duracao(minutos)


def classificar(inicio, total, acordado) -> tuple:
    """(classe, motivos). Pontos: duração (7 h ou mais = 2; de 6 a 7 h = 1), tempo acordado (até 20 min = 2; até 45 = 1) e hora de dormir
    (até 23h30 = 2; até 0h30 = 1). Soma 5 ou 6 = alta, 3 ou 4 = média, 0 a 2 = baixa. Critério que não veio do aparelho fica de fora."""
    pontos, maximo, motivos = 0, 0, []
    if total is not None:
        maximo += 2
        p = 2 if total >= 420 else 1 if total >= 360 else 0
        pontos += p
        if p < 2:
            motivos.append("dormiu menos do que o recomendado para adultos (7 horas ou mais)")
    if acordado is not None:
        maximo += 2
        p = 2 if acordado <= 20 else 1 if acordado <= 45 else 0
        pontos += p
        if p < 2:
            motivos.append("ficou bastante tempo acordado durante a noite")
    if inicio is not None:
        maximo += 2
        p = 2 if inicio <= 690 else 1 if inicio <= 750 else 0   # 23h30 = 690; 0h30 = 750 (minutos desde as 12h)
        pontos += p
        if p < 2:
            motivos.append("foi dormir tarde")
    if maximo == 0:
        return "", []
    razao = pontos / maximo
    return ("alta" if razao >= 5 / 6 else "média" if razao >= 0.5 else "baixa"), motivos


def ultima_noite() -> dict:
    """{'dia','inicio','duracao','acordado','despertares','classe','motivos','texto'} da noite mais recente dos últimos 7 dias; {} sem dados."""
    de = (date.today() - timedelta(days=7)).isoformat()
    total = saude._serie("sono_total", de)
    if not total:
        return {}
    dia = max(total)
    v = lambda m: saude._serie(m, de).get(dia)  # noqa: E731
    t, ini, ac, n = total[dia], v("sono_inicio"), v("sono_acordado"), v("sono_despertares")
    classe, motivos = classificar(ini, t, ac)
    linhas = []
    if ini is not None:
        linhas.append(("Hora de dormir", _hora(ini)))
    if ac is not None:
        vezes = f"{int(n)} {'vez' if int(n) == 1 else 'vezes'}" if n is not None else ""
        linhas.append(("Interrupções", (f"acordou {vezes}, " if vezes else "") + ("sem tempo acordado" if ac < 1 else f"{duracao(ac)} acordado")))
    linhas.append(("Duração", duracao(t)))
    if classe:
        linhas.insert(0, ("Qualidade do sono", classe))
    return {"dia": dia, "classe": classe, "motivos": motivos, "linhas": [{"rotulo": a, "valor": b} for a, b in linhas],
            "texto": ". ".join(f"{a}: {b}" for a, b in linhas) + "."}

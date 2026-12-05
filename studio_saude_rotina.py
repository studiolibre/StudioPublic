#!/usr/bin/env python3
"""Rotina de saúde por pessoa: o que roda depois de cada coleta e o resumo diário.

O dono tem o resumo das 7h também no fluxo do n8n (com texto redigido pelo modelo). Aqui roda o mesmo para os convidados, e vale para o dono quando
o fluxo não existe: o resumo é montado por regras a partir do que já está no banco da pessoa, comparando com o normal dela, e nunca é diagnóstico.
Tudo roda dentro de `banco.da_pessoa(pessoa)` e `pessoas.definir(pessoa)`: cada pessoa usa só os dados dela.
"""
import json
import sys
import time
from datetime import datetime, timedelta

import studio_alertas as alertas
import studio_anomalias as anomalias
import studio_avisos as avisos
import studio_banco as banco
import studio_notificar as notificar
import studio_pessoas as pessoas
import studio_saude as saude

def _hora_resumo() -> tuple:
    """Hora do resumo diário (padrão 7h, igual à do fluxo do n8n; STUDIO_SAUDE_RESUMO_HORA=HH:MM troca)."""
    import os
    try:
        h, m = os.environ.get("STUDIO_SAUDE_RESUMO_HORA", "7:00").split(":")
        return (max(0, min(23, int(h))), max(0, min(59, int(m))))
    except ValueError:
        return (7, 0)


def apos_coleta(res: dict) -> dict:
    """Avisos que nascem de uma coleta (ECG com fibrilação, pulso alto na madrugada, anomalias). Mexe em `res['triagem']` e o devolve.
    Cada falha é registrada e ignorada: os dados já foram gravados."""
    for f in res.pop("ecg_fibrilacao", []):   # a Apple classificou como fibrilação atrial: não é diagnóstico
        try:
            alertas.publicar({"id": f["id"], "titulo": "ECG classificado pela Apple como fibrilação atrial",
                              "resumo": f"Gravação de {f['inicio']}. Não é diagnóstico: mostre ao seu médico.", "nivel": "alto", "fonte": "saude"})
            res["triagem"] = res.get("triagem", 0) + 1
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} aviso do ECG falhou: {str(e)[:120]}\n")
    try:
        alerta = saude.alerta_fc() if res.get("fc_horas") else None
        if alerta:
            alertas.publicar(alerta)
            res["triagem"] = res.get("triagem", 0) + 1
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"{time.strftime('%H:%M:%S')} alerta de frequência cardíaca falhou: {str(e)[:120]}\n")
    try:
        alerta = anomalias.alerta()
        if alerta:
            estado_novo = alerta.pop("_estado", None)
            alertas.publicar(alerta)
            if estado_novo:
                anomalias.salvar_estado(estado_novo)   # só depois de publicado: aviso perdido não conta como entregue
            res["triagem"] = res.get("triagem", 0) + 1
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"{time.strftime('%H:%M:%S')} alerta de anomalias falhou: {str(e)[:120]}\n")
    return res


def _valor(dia: str, metrica: str):
    r = saude._ler("SELECT valor FROM saude_diaria WHERE dia = ? AND metrica = ?", (dia, metrica))
    return r[0]["valor"] if r else None


def _duracao(minutos) -> str:
    m = int(round(minutos))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def montar_resumo(hoje: str = None) -> str:
    """Texto do resumo do dia: sono da noite, passos de ontem e o que saiu do normal da pessoa (ou que nada saiu)."""
    hoje = hoje or datetime.now().strftime("%Y-%m-%d")
    ontem = (datetime.strptime(hoje, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    linhas = []
    sono, passos = _valor(hoje, "sono_total"), _valor(ontem, "passos")
    if sono:
        linhas.append(f"Sono da noite: {_duracao(sono)}.")
    if passos:
        linhas.append(f"Passos de ontem: {int(passos)}.")
    r = anomalias.analisar(hoje)
    fortes = [a for a in r["achados"] if a["nivel"] == "forte"]
    outros = [a for a in r["achados"] if a["nivel"] != "forte"]
    if r["combos"]:
        linhas += [c["texto"] + "." for c in r["combos"]]
    if fortes or outros:
        linhas.append("Mudanças em relação ao seu normal dos últimos 30 dias: " + "; ".join(a["texto"] for a in (fortes + outros)[:5]) + ".")
    elif r["analisadas"]:
        linhas.append("Nada saiu do esperado em relação ao seu normal dos últimos 30 dias.")
    else:
        linhas.append("Ainda estou formando o seu normal de referência; os números acima são só registro.")
    linhas.append("Procure atendimento médico se houver febre, falta de ar, dor no peito, palpitação forte, desmaio ou confusão. Este resumo não é diagnóstico.")
    return "\n".join(linhas)


def resumo_do_dia(hoje: str = None) -> dict:
    """Grava o resumo do dia da pessoa em uso (saude_resumos e subaba Alertas) e avisa pelo app, se ela o tiver. Uma vez por dia."""
    hoje = hoje or datetime.now().strftime("%Y-%m-%d")
    if saude._ler("SELECT 1 FROM saude_resumos WHERE dia = ?", (hoje,)):
        return {"feito": False, "motivo": "já existe"}
    if not saude._ler("SELECT 1 FROM saude_diaria WHERE dia >= ? LIMIT 1", ((datetime.strptime(hoje, "%Y-%m-%d") - timedelta(days=2)).strftime("%Y-%m-%d"),)):
        return {"feito": False, "motivo": "sem dados recentes"}
    texto = montar_resumo(hoje)
    banco.gravar("saude_resumos", [{"dia": hoje, "titulo": "Saúde", "texto": texto}])
    avisos.do_servico("saude").gravar("Saúde: resumo do dia", texto)
    app = notificar.enviar(avisos.texto_aviso("saude", "Saúde: resumo do dia", texto, destino="resumo"))
    return {"feito": True, "app": app}


SUGESTOES_HORA = 8              # as sugestões do dia são procuradas a partir das 8h
SUGESTOES_INTERVALO_DIAS = 3    # a notificação de sugestões nunca vem mais de uma vez a cada 3 dias


def sugestoes_do_dia(hoje: str = None) -> dict:
    """Procura sugestões novas (documentos e hábitos) da pessoa em uso, uma vez por dia, e avisa pelo app quando há novidade.
    Sem modelo: só regras, para não gastar a nuvem todo dia. O aviso traz a sugestão e respeita o intervalo mínimo."""
    import studio_clinico as clinico
    hoje = hoje or datetime.now().strftime("%Y-%m-%d")
    if clinico._ajuste("sugestoes_procuradas") == hoje:
        return {"feito": False, "motivo": "já procurou hoje"}
    r = clinico.atualizar(datetime.strptime(hoje, "%Y-%m-%d").date(), com_modelo=False)
    try:   # a camada de IA dos achados: só roda quando eles mudaram (ver studio_conclusoes)
        import studio_conclusoes as conclusoes
        r["novas"] += conclusoes.com_modelo(datetime.strptime(hoje, "%Y-%m-%d").date())["novas"]
    except Exception as e:  # noqa: BLE001 - o modelo é um extra: sem ele as regras valem
        sys.stderr.write(f"{time.strftime('%H:%M:%S')} conclusões por modelo: {type(e).__name__}: {str(e)[:120]}\n")
    clinico._definir_ajuste("sugestoes_procuradas", hoje)
    abertas = len(clinico.listar(hoje=datetime.strptime(hoje, "%Y-%m-%d").date()))
    ultimo = clinico._ajuste("sugestoes_avisada")
    espera = not ultimo or (datetime.strptime(hoje, "%Y-%m-%d") - datetime.strptime(ultimo, "%Y-%m-%d")).days >= SUGESTOES_INTERVALO_DIAS
    avisou = False
    if r["novas"] and abertas and espera:
        import studio_links as links
        lista = clinico.listar(hoje=datetime.strptime(hoje, "%Y-%m-%d").date())
        if len(lista) == 1:
            titulo, corpo = "Studio Health: " + lista[0]["titulo"], lista[0]["motivo"]
            destino = f"sugestao:{lista[0]['id']}"   # uma só: o toque abre a própria sugestão
        else:
            destino = "sugestoes"
            titulo, corpo = f"Studio Health: {len(lista)} sugestões de acompanhamento", "; ".join(s["titulo"] for s in lista[:4])
        avisou = notificar.enviar(links.com_link({"title": titulo, "body": corpo[:200], "group": "saude", "level": "active", "destino": destino}, "saude"))
        if avisou:
            clinico._definir_ajuste("sugestoes_avisada", hoje)
    return {"feito": True, "novas": r["novas"], "abertas": abertas, "avisou": avisou}


def melhoras_do_dia(hoje: str = None) -> dict:
    """Reconhece, uma única vez, o hábito aceito cuja métrica melhorou (ver studio_metas.reconhecer) e avisa pelo app com o resultado."""
    import studio_links as links
    import studio_metas as metas
    d = datetime.strptime(hoje or datetime.now().strftime("%Y-%m-%d"), "%Y-%m-%d").date()
    avisadas = 0
    for h in metas.reconhecer(d):
        if notificar.enviar(links.com_link({"title": "Studio Health: " + h["titulo"] + ", boa evolução", "body": h["texto"][:200], "group": "saude", "level": "active", "destino": "habitos"}, "saude")):
            avisadas += 1
    return {"melhoras": avisadas}


PRESENCA_HORA_INICIO, PRESENCA_HORA_FIM = 9, 20   # avisos de presença só em horário diurno
DOCUMENTOS_INTERVALO_DIAS = 2                     # lembrete de documentos aguardando conferência: no máximo a cada 2 dias
AUSENCIA_DIAS = 3                                 # sem abrir o app por 3 dias gera um aviso
AUSENCIA_INTERVALO_DIAS = 4                       # e depois no máximo um a cada 4 dias


def _dias_desde(iso: str, agora: datetime):
    try:
        return (agora - datetime.fromisoformat(iso)).total_seconds() / 86400
    except (TypeError, ValueError):
        return None


def presenca_do_dia(agora: datetime = None) -> dict:
    """Avisos que trazem a pessoa de volta ao app (pessoa em uso): documentos lidos que aguardam conferência e tempo sem abrir o app.
    Só em horário diurno e com intervalo mínimo; o toque abre a tela da informação."""
    import studio_clinico as clinico
    import studio_links as links
    agora = agora or datetime.now()
    if not PRESENCA_HORA_INICIO <= agora.hour <= PRESENCA_HORA_FIM:
        return {}
    saida = {}
    pend = saude._ler("SELECT criado FROM documentos_saude WHERE estado = 'pendente' ORDER BY criado")
    d = _dias_desde(clinico._ajuste("docs_avisados"), agora)
    if pend and (d is None or d >= DOCUMENTOS_INTERVALO_DIAS):
        n = len(pend)
        corpo = "Toque para conferir o documento lido e guardá-lo no prontuário." if n == 1 else f"{n} documentos lidos aguardam a sua conferência. Toque para conferir."
        if notificar.enviar(links.com_link({"title": "Studio Health: documento aguardando conferência" if n == 1 else f"Studio Health: {n} documentos aguardando conferência",
                                            "body": corpo, "group": "saude", "level": "active", "destino": "documentos"}, "saude")):
            clinico._definir_ajuste("docs_avisados", agora.isoformat(timespec="seconds"))
            saida["documentos"] = n
    ultimo = clinico._ajuste("app_ultimo_acesso")
    ausente = _dias_desde(ultimo, agora)
    if ausente is not None and ausente >= AUSENCIA_DIAS:
        d = _dias_desde(clinico._ajuste("ausencia_avisada"), agora)
        if d is None or d >= AUSENCIA_INTERVALO_DIAS:
            abertas = len(clinico.listar(hoje=agora.date()))
            partes = []
            if abertas:
                partes.append(f"{abertas} sugestão de acompanhamento aguarda você" if abertas == 1 else f"{abertas} sugestões de acompanhamento aguardam você")
            if pend:
                partes.append(f"{len(pend)} documento(s) para conferir")
            partes.append("veja o resumo e as tendências dos últimos dias")
            corpo = (", ".join(partes[:-1]) + ", e " if len(partes) > 1 else "") + partes[-1]
            corpo = corpo[0].upper() + corpo[1:] + "."
            if notificar.enviar(links.com_link({"title": f"Studio Health: faz {int(ausente)} dias que você não abre o app", "body": corpo, "group": "saude",
                                                "level": "passive", "destino": "resumo"}, "saude")):
                clinico._definir_ajuste("ausencia_avisada", agora.isoformat(timespec="seconds"))
                saida["ausencia"] = int(ausente)
    return saida


def rodar_sugestoes(agora: datetime = None) -> dict:
    """A partir das 8h, procura as sugestões do dia de cada pessoa (dono e convidados) e envia os avisos de presença. Devolve {pessoa: resultado}."""
    agora = agora or datetime.now()
    if agora.hour < SUGESTOES_HORA:
        return {}
    saida = {}
    for p in pessoas.existentes(banco.DB_DIR):
        try:
            with pessoas.definir(p), banco.da_pessoa(p):
                saida[p] = sugestoes_do_dia(agora.strftime("%Y-%m-%d"))
                saida[p].update(presenca_do_dia(agora))
                saida[p].update(melhoras_do_dia(agora.strftime("%Y-%m-%d")))
        except Exception as e:  # noqa: BLE001 - uma pessoa com problema não impede as outras
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} sugestões do dia ({p}): {type(e).__name__}: {str(e)[:120]}\n")
    return saida


def rodar_convidados(agora: datetime = None) -> dict:
    """A partir da hora do resumo (7h), faz o resumo do dia de cada convidado que ainda não tem. Devolve {pessoa: resultado}."""
    agora = agora or datetime.now()
    if (agora.hour, agora.minute) < _hora_resumo():
        return {}
    saida = {}
    for p in pessoas.existentes(banco.DB_DIR):
        if p == pessoas.DONO:
            continue   # o dono tem o fluxo do n8n, com o texto redigido pelo modelo
        try:
            with pessoas.definir(p), banco.da_pessoa(p):
                saida[p] = resumo_do_dia(agora.strftime("%Y-%m-%d"))
        except Exception as e:  # noqa: BLE001 - uma pessoa com problema não impede as outras
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} resumo de saúde ({p}): {type(e).__name__}: {str(e)[:120]}\n")
    return saida

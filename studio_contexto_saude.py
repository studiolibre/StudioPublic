#!/usr/bin/env python3
"""Contexto único de saúde para a IA: tudo o que o app sabe da pessoa, no mesmo pacote, para a camada que cria sugestões, a revisão e o Perguntar.

Reúne remédios tomados com a hora, horários dos lembretes, humor por período do dia, sono, sintomas, metas e o HISTÓRICO de sugestões (aceitas, recusadas,
adiadas, abertas, com data e motivo). Sem esse histórico a IA repetiria o que a pessoa já recusou ou afirmaria algo desatualizado. Só dado registrado pela
própria pessoa ou coletado do aparelho; nada é inferido aqui. `filtrar_sugestao` aplica por código a regra de não repetir direção recusada.
"""
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402

DIAS = 14
HISTORICO_DIAS = 240
HISTORICO_MAX = 60
SEMELHANCA = 0.5      # fração de palavras em comum que faz uma sugestão nova valer como a mesma direção de uma recusada
_VAZIAS = {"de", "do", "da", "dos", "das", "o", "a", "os", "as", "com", "para", "sobre", "um", "uma", "e", "em", "no", "na", "medico", "conversar", "falar"}


def _ler(sql: str, p: tuple = ()) -> list:
    con = banco.conectar()
    try:
        return [dict(r) for r in con.execute(sql, p).fetchall()]
    finally:
        con.close()


def _palavras(t: str) -> set:
    n = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z0-9]{3,}", n) if w not in _VAZIAS}


def historico_sugestoes(hoje: date) -> list:
    corte = (hoje - timedelta(days=HISTORICO_DIAS)).isoformat()
    linhas = _ler("SELECT titulo, tipo, estado, resposta, criado, atualizado FROM sugestoes_saude WHERE substr(atualizado,1,10) >= ? OR estado IN ('aberta','adiada') ORDER BY atualizado DESC LIMIT ?",
                  (corte, HISTORICO_MAX))
    return [{"titulo": r["titulo"], "tipo": r["tipo"], "situacao": {"recusada": "recusada pela pessoa" if not r["resposta"] else "retirada pelo sistema", "aceita": "aceita"}.get(r["estado"], r["estado"]),
             "desde": (r["criado"] or "")[:10], "ultima_mudanca": (r["atualizado"] or "")[:10]} for r in linhas]


def recusadas_pela_pessoa(hoje: date = None) -> list:
    """Títulos das sugestões que a própria pessoa recusou (as retiradas pelo sistema, com resposta preenchida, não contam), em qualquer época."""
    return [r["titulo"] for r in _ler("SELECT titulo FROM sugestoes_saude WHERE estado = 'recusada' AND resposta = ''")]


def parecida_com_recusada(titulo: str, motivo: str = "", hoje: date = None) -> bool:
    """True quando a sugestão nova repete a direção de uma que a pessoa recusou: palavras do título em comum (e, com o mesmo remédio ou assunto, o motivo)."""
    novo = _palavras(titulo)
    if not novo:
        return False
    for t in recusadas_pela_pessoa(hoje):
        antigo = _palavras(t)
        if antigo and len(novo & antigo) / min(len(novo), len(antigo)) >= SEMELHANCA:
            return True
    return False


def filtrar_sugestao(c: dict, hoje: date = None) -> bool:
    """True quando a sugestão pode seguir (não repete direção recusada)."""
    return not parecida_com_recusada(c.get("titulo", ""), c.get("motivo", ""), hoje)


def dados(hoje: date = None) -> dict:
    """Pacote completo (dicionário enxuto) para a IA."""
    hoje = hoje or date.today()
    de = (hoje - timedelta(days=DIAS - 1)).isoformat()
    saida = {"hoje": hoje.isoformat()}
    try:
        import studio_remedios as rem
        import studio_lembretes as lem
        cfg = {(i["alvo"]): i for i in lem.listar() if i["tipo"] == "remedio"}
        itens = []
        for o in rem.opcoes(hoje):
            tomadas = {}
            for r in _ler("SELECT dia, hora FROM remedios_doses WHERE chave = ? AND dia >= ? ORDER BY id", (o["chave"], de)):
                tomadas.setdefault(r["dia"], []).append(r["hora"] or "sem hora")
            c = cfg.get(o["chave"], {})
            itens.append({"remedio": o["nome"], "origem": o["origem"], "tomado_nos_ultimos_14_dias": tomadas,
                          "lembrete": {"ligado": bool(c.get("ativo")), "horarios": c.get("horarios", [])} if c else {"ligado": False}})
        if itens:
            saida["remedios"] = itens
    except Exception:  # noqa: BLE001
        pass
    try:
        import studio_habitos as hab
        per = hab.humor_por_periodo(de)
        saida["humor"] = {"media_por_periodo_do_dia_em_14_dias": {k: {"media": round(m, 1) if m is not None else None, "registros": n} for k, (m, n) in per.items()},
                          "escala": "1 muito baixo, 5 muito bom"}
        fim = hoje - timedelta(days=1)
        sono = hab._serie("sono_total", (fim - timedelta(days=34)).isoformat())
        m7, n7 = hab._media(sono, fim - timedelta(days=6), fim)
        m28, n28 = hab._media(sono, fim - timedelta(days=34), fim - timedelta(days=7))
        if m7 is not None:
            saida["sono"] = {"media_ultimos_7_dias": hab._horas(m7), "noites_com_dado": n7, "normal_da_pessoa_4_semanas": hab._horas(m28) if m28 else None}
    except Exception:  # noqa: BLE001
        pass
    try:
        import studio_sintomas as sin
        sx = sin.resumo_para_modelo(hoje)
        if sx:
            saida["sintomas"] = sx
    except Exception:  # noqa: BLE001
        pass
    try:
        import studio_metas as metas
        d = metas.definidas()
        if d:
            saida["metas_da_pessoa"] = d
    except Exception:  # noqa: BLE001
        pass
    try:
        saida["historico_de_sugestoes"] = historico_sugestoes(hoje)
    except Exception:  # noqa: BLE001
        pass
    return saida


def texto(hoje: date = None) -> str:
    """Mesmo pacote, em JSON compacto, para colar no pedido ao modelo ou no contexto do Perguntar."""
    import json
    return json.dumps(dados(hoje), ensure_ascii=False, default=str)[:6000]

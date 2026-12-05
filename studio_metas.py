#!/usr/bin/env python3
"""Metas da própria pessoa e acompanhamento dos hábitos aceitos (Studio Health).

Quatro metas diárias que a pessoa define (água em copos, frutas e legumes em porções, passos e horas de sono). Sem meta definida, valem os limites
padrão das regras de hábito; com meta, a regra passa a usar o valor da pessoa e a tela mostra em quantos dos últimos 7 dias ela foi cumprida.
Um hábito aceito há pelo menos 14 dias é comparado com os 14 dias anteriores ao aceite: se a média da métrica melhorou, o acompanhamento reconhece
(aviso com o resultado, uma única vez). Só compara dados reais, nunca diagnostica nem mexe em remédio.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# chave: (rótulo, unidade, mínimo, máximo, padrão sugerido, passo do campo)
METAS = {
    "agua": ("Água", "copos por dia", 1, 30, 8, 1),
    "frutas_legumes": ("Frutas e legumes", "porções por dia", 1, 20, 5, 1),
    "passos": ("Passos", "passos por dia", 1000, 50000, 6000, 500),
    "sono": ("Sono", "horas por noite", 4, 12, 7, 0.5),
}
# ação do hábito aceito -> métrica que o acompanha
ACAO_METRICA = {"dormir mais cedo": "sono", "caminhar 20 minutos": "passos", "beber água": "agua", "incluir frutas e legumes": "frutas_legumes"}
DIAS_PARA_AVALIAR = 14    # um hábito só é avaliado depois de 14 dias do aceite
MINIMO_DIAS = 4           # dias com dado em cada lado da comparação
MELHORA_PCT = 0.10        # melhora relativa mínima (10%); no sono, 15 minutos
MELHORA_SONO_MIN = 15


class ErroMetas(Exception):
    pass


def _clinico():
    import studio_clinico as c
    return c


def definidas() -> dict:
    """{metrica: valor} só das metas que a pessoa definiu."""
    c, saida = _clinico(), {}
    for m in METAS:
        v = c._ajuste(f"meta|{m}")
        if v:
            try:
                saida[m] = float(v)
            except ValueError:
                pass
    return saida


def definir(metrica: str, valor) -> dict:
    if metrica not in METAS:
        raise ErroMetas("Meta inválida.")
    rot, un, mn, mx, _, _ = METAS[metrica]
    if valor in (None, ""):
        _clinico()._definir_ajuste(f"meta|{metrica}", "")
        return {"metrica": metrica, "valor": None}
    try:
        v = float(str(valor).replace(",", "."))
    except ValueError:
        raise ErroMetas(f"Informe um número para a meta de {rot.lower()}.") from None
    if not mn <= v <= mx:
        raise ErroMetas(f"A meta de {rot.lower()} fica entre {mn:g} e {mx:g} ({un}).")
    _clinico()._definir_ajuste(f"meta|{metrica}", f"{v:g}")
    return {"metrica": metrica, "valor": v}


def limite(metrica: str, padrao: float) -> float:
    """O valor que a regra de hábito usa: a meta da pessoa (na unidade da métrica da regra) ou o `padrao` das regras. Água em mL, sono em minutos."""
    v = definidas().get(metrica)
    if v is None:
        return padrao
    return v * 250 if metrica == "agua" else v * 60 if metrica == "sono" else v


def serie(metrica: str, de: str) -> dict:
    """Valor por dia na unidade da meta (copos, porções, passos, horas)."""
    import studio_alimentacao as alim
    import studio_saude as hs
    if metrica == "agua":
        return {d: v / alim.COPO_ML for d, v in alim.agua_ml(de).items()}
    if metrica == "frutas_legumes":
        fr, lg = alim.serie("frutas", de), alim.serie("legumes", de)
        return {d: fr.get(d, 0) + lg.get(d, 0) for d in set(fr) | set(lg)}
    if metrica == "passos":
        return dict(hs._serie("passos", de))
    if metrica == "sono":
        return {d: v / 60 for d, v in hs._serie("sono_total", de).items()}
    return {}


def _media(s: dict, ini: date, fim: date):
    v = [x for d, x in s.items() if ini.isoformat() <= d <= fim.isoformat()]
    return (sum(v) / len(v), len(v)) if v else (None, 0)


def _fmt(metrica: str, v: float) -> str:
    return (f"{v:.1f}".replace(".", ",") if metrica in ("sono", "agua") else f"{v:.1f}".replace(".", ",") if metrica == "frutas_legumes" else f"{int(round(v)):,}".replace(",", "."))


def progresso(hoje: date = None) -> list:
    """Uma linha por métrica: meta (da pessoa ou sugerida), média dos últimos 7 dias fechados e em quantos dias a meta foi cumprida."""
    hoje = hoje or date.today()
    fim, ini = hoje - timedelta(days=1), hoje - timedelta(days=7)
    def_ = definidas()
    saida = []
    for m, (rot, un, mn, mx, pad, passo) in METAS.items():
        s = {d: v for d, v in serie(m, ini.isoformat()).items() if ini.isoformat() <= d <= fim.isoformat()}
        meta = def_.get(m)
        media = sum(s.values()) / len(s) if s else None
        saida.append({"chave": m, "rotulo": rot, "unidade": un, "minimo": mn, "maximo": mx, "passo": passo, "sugerida": pad,
                      "meta": meta, "media": media, "dias_com_dado": len(s),
                      "dias_na_meta": sum(1 for v in s.values() if v >= meta) if meta is not None else None})
    return saida


def texto_progresso(p: dict) -> str:
    if p["meta"] is None:
        return "Sem meta definida."
    if not p["dias_com_dado"]:
        return "Sem registro nos últimos 7 dias."
    return f"Meta cumprida em {p['dias_na_meta']} de {p['dias_com_dado']} dias com registro (média de {_fmt(p['chave'], p['media'])})."


def em_andamento(hoje: date = None) -> list:
    """Hábitos aceitos (que têm métrica) com a avaliação: andamento, melhorou, sem mudança ou sem dados suficientes."""
    hoje = hoje or date.today()
    c, saida = _clinico(), []
    for s in c.listar(todas=True, hoje=hoje):
        metrica = ACAO_METRICA.get(s.get("acao") or "")
        if s["tipo"] != "habito" or s["estado"] != "aceita" or not metrica:
            continue
        aceite = date.fromisoformat((s.get("atualizado") or s.get("criado") or hoje.isoformat())[:10])
        dias = (hoje - aceite).days
        item = {"id": s["id"], "titulo": s["titulo"], "metrica": metrica, "aceite": aceite.isoformat(), "dias": dias, "situacao": "andamento",
                "texto": f"Aceito há {dias} dias. A avaliação vem depois de {DIAS_PARA_AVALIAR} dias."}
        if dias >= DIAS_PARA_AVALIAR:
            antes, na = _media(serie(metrica, (aceite - timedelta(days=DIAS_PARA_AVALIAR)).isoformat()), aceite - timedelta(days=DIAS_PARA_AVALIAR), aceite - timedelta(days=1))
            depois, nd = _media(serie(metrica, aceite.isoformat()), aceite, hoje - timedelta(days=1))
            rot, un = METAS[metrica][0].lower(), METAS[metrica][1]
            if antes is None or depois is None or na < MINIMO_DIAS or nd < MINIMO_DIAS:
                item.update(situacao="sem_dados", texto=f"Ainda não há registros suficientes de {rot} antes e depois do aceite para comparar.")
            else:
                if metrica == "sono":
                    melhorou = (depois - antes) * 60 >= MELHORA_SONO_MIN
                else:
                    melhorou = depois > 0 if antes == 0 else (depois - antes) / antes >= MELHORA_PCT
                item.update(antes=antes, depois=depois, situacao="melhorou" if melhorou else "sem_mudanca")
                comp = f"{_fmt(metrica, antes)} para {_fmt(metrica, depois)} ({un})"
                item["texto"] = (f"A média de {rot} subiu de {comp} depois que você aceitou." if melhorou
                                 else f"A média de {rot} ficou em {_fmt(metrica, depois)} ({un}), perto dos {_fmt(metrica, antes)} de antes do aceite.")
        saida.append(item)
    return saida


def reconhecer(hoje: date = None) -> list:
    """Hábitos que melhoraram e ainda não foram reconhecidos: devolve a lista e marca cada um como avisado (uma única vez)."""
    c, novos = _clinico(), []
    for h in em_andamento(hoje):
        if h["situacao"] == "melhorou" and not c._ajuste(f"melhora_avisada|{h['id']}"):
            c._definir_ajuste(f"melhora_avisada|{h['id']}", (hoje or date.today()).isoformat())
            novos.append(h)
    return novos

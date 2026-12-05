#!/usr/bin/env python3
"""Registro simples de humor, por dia, feito pela própria pessoa (app ou web): uma nota de 1 (muito baixo) a 5 (muito bom).

Serve para o acompanhamento cruzar o humor com sono e exercício (studio_habitos) e para a pessoa ver a própria semana. Não é avaliação nem diagnóstico.
"""
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402

NIVEIS = ((1, "Muito baixo"), (2, "Baixo"), (3, "Regular"), (4, "Bom"), (5, "Muito bom"))
ROTULOS = dict(NIVEIS)
DIAS_EDITAVEIS = 7


class ErroHumor(Exception):
    pass


def _ler(sql: str, p: tuple = ()) -> list:
    con = banco.conectar()
    try:
        return [dict(r) for r in con.execute(sql, p).fetchall()]
    finally:
        con.close()


def registrar(nivel, dia: str = "", hoje: date = None, acrescentar: bool = False) -> dict:
    hoje = hoje or date.today()
    try:
        n = int(nivel)
    except (TypeError, ValueError):
        raise ErroHumor("Escolha uma nota de humor de 1 a 5.") from None
    if n not in ROTULOS:
        raise ErroHumor("Escolha uma nota de humor de 1 a 5.")
    try:
        d = date.fromisoformat(dia) if dia else hoje
    except ValueError:
        raise ErroHumor("Data inválida.") from None
    if d > hoje or (hoje - d).days > DIAS_EDITAVEIS:
        raise ErroHumor(f"Só dá para registrar o dia de hoje e os {DIAS_EDITAVEIS} dias anteriores.")
    agora = datetime.now().isoformat(timespec="seconds")
    con = banco.conectar()
    try:
        # Sem acrescentar, a nota substitui o dia inteiro; acrescentando (lembretes de várias leituras por dia), a nota do dia é a média das leituras.
        if not acrescentar:
            con.execute("DELETE FROM humor_leituras WHERE dia = ?", (d.isoformat(),))
        con.execute("INSERT INTO humor_leituras (dia, nivel, criado) VALUES (?,?,?)", (d.isoformat(), n, agora))
        medias = [r[0] for r in con.execute("SELECT nivel FROM humor_leituras WHERE dia = ?", (d.isoformat(),)).fetchall()]
        nota = min(5, max(1, int(sum(medias) / len(medias) + 0.5)))
        con.execute("INSERT INTO humor_diario (dia, nivel, atualizado) VALUES (?,?,?) ON CONFLICT(dia) DO UPDATE SET nivel=excluded.nivel, atualizado=excluded.atualizado",
                    (d.isoformat(), nota, agora))
        con.commit()
    finally:
        con.close()
    return {"dia": d.isoformat(), "nivel": nota, "rotulo": ROTULOS[nota], "leituras": len(medias)}


def leituras_do_dia(dia: str = "", hoje: date = None) -> int:
    """Quantas leituras de humor há no dia (cada lembrete n/N conta uma)."""
    d = dia or (hoje or date.today()).isoformat()
    return int(_ler("SELECT COUNT(*) AS n FROM humor_leituras WHERE dia = ?", (d,))[0]["n"])


def do_dia(dia: str = "", hoje: date = None) -> int:
    """Nota do dia (0 quando não há registro)."""
    d = dia or (hoje or date.today()).isoformat()
    r = _ler("SELECT nivel FROM humor_diario WHERE dia = ?", (d,))
    return r[0]["nivel"] if r else 0


def serie(de: str) -> dict:
    return {r["dia"]: float(r["nivel"]) for r in _ler("SELECT dia, nivel FROM humor_diario WHERE dia >= ?", (de,))}


def semana(hoje: date = None) -> list:
    """Últimos 7 dias, do mais antigo ao mais recente: [{dia, nivel, rotulo}] (nível 0 sem registro)."""
    hoje = hoje or date.today()
    dias = [(hoje - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    s = serie(dias[0])
    return [{"dia": d, "nivel": int(s.get(d, 0)), "rotulo": ROTULOS.get(int(s.get(d, 0)), "sem registro")} for d in dias]

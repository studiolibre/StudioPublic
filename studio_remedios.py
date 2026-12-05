#!/usr/bin/env python3
"""Registro do remédio tomado, por dia, feito pela própria pessoa (app ou web).

As opções vêm dos remédios das receitas já registradas (a receita mais recente de cada um, dos últimos 12 meses) e dos remédios que a pessoa cadastra à mão
quando não há receita. O registro é só de tomada ("tomei hoje"): não guarda nem sugere dose, nem orienta suspender ou trocar remédio. O acompanhamento usa o
registro para notar esquecimentos (studio_habitos) e para o modelo cruzar o que a pessoa toma com exames e sintomas (studio_clinico, studio_conclusoes).
"""
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402

MAX_NOME = 80
DIAS_EDITAVEIS = 7
MESES_RECEITA = 12


class ErroRemedios(Exception):
    pass


def _ler(sql: str, p: tuple = ()) -> list:
    con = banco.conectar()
    try:
        return [dict(r) for r in con.execute(sql, p).fetchall()]
    finally:
        con.close()


def _chave(nome: str) -> str:
    n = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\([^)]*\)", " ", n)            # o que vem entre parênteses (princípio ativo) não distingue o remédio
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-")[:60]


def _br(d: str) -> str:
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "") else ""


def opcoes(hoje: date = None) -> list:
    """Remédios que a pessoa pode marcar: [{chave, nome, origem (receita|manual), detalhe, id (só manual), tomado (hoje)}]."""
    hoje = hoje or date.today()
    corte = (hoje - timedelta(days=30 * MESES_RECEITA)).isoformat()
    saida, vistos = [], set()
    for r in _ler("SELECT medicamento, dia FROM receitas WHERE dia >= ? ORDER BY dia DESC, id DESC", (corte,)):
        k = _chave(r["medicamento"])
        if not k or k in vistos:
            continue
        vistos.add(k)
        saida.append({"chave": k, "nome": r["medicamento"].strip(), "origem": "receita", "detalhe": f"receita de {_br(r['dia'])}", "id": 0})
    for m in _ler("SELECT id, nome, chave FROM remedios_manuais ORDER BY nome"):
        if m["chave"] in vistos:
            continue
        vistos.add(m["chave"])
        saida.append({"chave": m["chave"], "nome": m["nome"], "origem": "manual", "detalhe": "cadastrado por você, sem receita", "id": m["id"]})
    tomados = {r["chave"] for r in _ler("SELECT chave FROM remedios_tomados WHERE dia = ?", (hoje.isoformat(),))}
    for o in saida:
        o["tomado"] = o["chave"] in tomados
    return saida


def adicionar(nome: str) -> dict:
    """Cadastra à mão um remédio sem receita; ele entra nas opções e no acompanhamento na hora."""
    nome = re.sub(r"\s+", " ", str(nome or "")).strip()
    if not nome:
        raise ErroRemedios("Informe o nome do remédio.")
    if len(nome) > MAX_NOME or re.search(r"[<>{}]", nome):
        raise ErroRemedios("Informe só o nome do remédio, com até 80 letras.")
    k = _chave(nome)
    if not k:
        raise ErroRemedios("Informe o nome do remédio.")
    if any(o["chave"] == k for o in opcoes()):
        raise ErroRemedios("Esse remédio já está na lista.")
    con = banco.conectar()
    try:
        con.execute("INSERT INTO remedios_manuais (nome, chave, criado) VALUES (?,?,?)", (nome, k, datetime.now().isoformat(timespec="seconds")))
        con.commit()
    finally:
        con.close()
    return {"nome": nome, "chave": k}


def remover(mid) -> None:
    """Remove um remédio cadastrado à mão (e as tomadas dele). Remédio de receita não se remove aqui."""
    try:
        i = int(mid)
    except (TypeError, ValueError):
        raise ErroRemedios("Remédio inválido.") from None
    r = _ler("SELECT chave FROM remedios_manuais WHERE id = ?", (i,))
    if not r:
        raise ErroRemedios("Esse remédio não está cadastrado à mão.")
    con = banco.conectar()
    try:
        con.execute("DELETE FROM remedios_tomados WHERE chave = ?", (r[0]["chave"],))
        con.execute("DELETE FROM remedios_manuais WHERE id = ?", (i,))
        con.commit()
    finally:
        con.close()


def marcar(chave: str, tomado, dia: str = "", hoje: date = None) -> dict:
    hoje = hoje or date.today()
    try:
        d = date.fromisoformat(dia) if dia else hoje
    except ValueError:
        raise ErroRemedios("Data inválida.") from None
    if d > hoje or (hoje - d).days > DIAS_EDITAVEIS:
        raise ErroRemedios(f"Só dá para registrar o dia de hoje e os {DIAS_EDITAVEIS} dias anteriores.")
    op = next((o for o in opcoes(hoje) if o["chave"] == chave), None)
    if not op:
        raise ErroRemedios("Remédio não encontrado na lista.")
    sim = tomado in (True, 1, "1", "true", "on", "sim")
    con = banco.conectar()
    try:
        if sim:
            con.execute("INSERT INTO remedios_tomados (dia, chave, nome, atualizado) VALUES (?,?,?,?) ON CONFLICT(dia, chave) DO UPDATE SET atualizado=excluded.atualizado",
                        (d.isoformat(), chave, op["nome"], datetime.now().isoformat(timespec="seconds")))
        else:
            con.execute("DELETE FROM remedios_tomados WHERE dia = ? AND chave = ?", (d.isoformat(), chave))
        con.commit()
    finally:
        con.close()
    return {"dia": d.isoformat(), "chave": chave, "nome": op["nome"], "tomado": sim}


def marcar_varios(tomados: set, dia: str = "", hoje: date = None) -> int:
    """Grava o dia inteiro: os remédios em `tomados` ficam marcados e os demais, desmarcados."""
    n = 0
    for o in opcoes(hoje):
        marcar(o["chave"], o["chave"] in tomados, dia, hoje)
        n += o["chave"] in tomados
    return n


def tomadas_por_dia(de: str) -> dict:
    """{chave: {dias com tomada}} a partir da data."""
    saida = {}
    for r in _ler("SELECT dia, chave FROM remedios_tomados WHERE dia >= ?", (de,)):
        saida.setdefault(r["chave"], set()).add(r["dia"])
    return saida


def resumo_para_modelo(hoje: date = None) -> list:
    """O que a pessoa registrou nos últimos 14 dias, enxuto, para o modelo cruzar com exames e documentos (só nome, origem e dias com tomada)."""
    hoje = hoje or date.today()
    de = (hoje - timedelta(days=13)).isoformat()
    t = tomadas_por_dia(de)
    return [{"remedio": o["nome"], "origem": o["origem"], "dias_com_tomada_em_14": len(t.get(o["chave"], ()))} for o in opcoes(hoje)]

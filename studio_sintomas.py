#!/usr/bin/env python3
"""Registro de sintomas, por dia, feito pela própria pessoa (app ou web), com intensidade leve, moderada ou forte.

Os sintomas lidos do app Saúde (saude_eventos) e os registrados à mão somam-se no acompanhamento: sintoma que se repete em vários dias gera
a sugestão de conversar com o médico (studio_habitos). Não é diagnóstico: o texto nunca nomeia doença nem orienta remédio.
"""
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402

CATALOGO = ("Dor de cabeça", "Dor nas costas", "Dor no corpo", "Dor abdominal", "Cansaço", "Tontura", "Náusea", "Febre", "Tosse", "Falta de ar",
            "Dor de garganta", "Congestão nasal", "Insônia", "Ansiedade", "Palpitação", "Inchaço", "Azia", "Diarreia", "Cólica", "Dor no peito")
INTENSIDADES = ((1, "Leve"), (2, "Moderada"), (3, "Forte"))
ROTULOS = dict(INTENSIDADES)
DIAS_EDITAVEIS = 7
MAX_NOME = 60
# Sintomas que pedem atenção imediata quando fortes: o aviso orienta procurar atendimento, sem diagnosticar.
ALERTA = re.compile(r"(?i)dor no peito|falta de ar|palpita")
TEXTO_ALERTA = "Dor no peito, falta de ar forte ou que começou de repente precisam de atendimento de urgência: procure um serviço de saúde ou ligue 192."


class ErroSintomas(Exception):
    pass


def _ler(sql: str, p: tuple = ()) -> list:
    con = banco.conectar()
    try:
        return [dict(r) for r in con.execute(sql, p).fetchall()]
    finally:
        con.close()


def _chave(nome: str) -> str:
    n = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-")[:60]


def registrar(sintoma: str, intensidade=2, dia: str = "", hoje: date = None) -> dict:
    hoje = hoje or date.today()
    nome = re.sub(r"\s+", " ", str(sintoma or "")).strip()
    if not nome:
        raise ErroSintomas("Escolha ou escreva o sintoma.")
    if len(nome) > MAX_NOME or re.search(r"[<>{}]", nome):
        raise ErroSintomas("Escreva só o nome do sintoma, com até 60 letras.")
    try:
        n = int(intensidade)
    except (TypeError, ValueError):
        raise ErroSintomas("Escolha a intensidade: leve, moderada ou forte.") from None
    if n not in ROTULOS:
        raise ErroSintomas("Escolha a intensidade: leve, moderada ou forte.")
    try:
        d = date.fromisoformat(dia) if dia else hoje
    except ValueError:
        raise ErroSintomas("Data inválida.") from None
    if d > hoje or (hoje - d).days > DIAS_EDITAVEIS:
        raise ErroSintomas(f"Só dá para registrar o dia de hoje e os {DIAS_EDITAVEIS} dias anteriores.")
    padrao = next((c for c in CATALOGO if _chave(c) == _chave(nome)), None)
    nome = padrao or nome[:1].upper() + nome[1:]
    con = banco.conectar()
    try:
        con.execute("INSERT INTO sintomas_registro (dia, chave, sintoma, intensidade, atualizado) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(dia, chave) DO UPDATE SET intensidade=excluded.intensidade, atualizado=excluded.atualizado",
                    (d.isoformat(), _chave(nome), nome, n, datetime.now().isoformat(timespec="seconds")))
        con.commit()
    finally:
        con.close()
    alerta = TEXTO_ALERTA if ALERTA.search(nome) and n >= 3 else ""
    return {"dia": d.isoformat(), "sintoma": nome, "intensidade": n, "rotulo": ROTULOS[n], "alerta": alerta}


def remover(sid) -> None:
    try:
        i = int(sid)
    except (TypeError, ValueError):
        raise ErroSintomas("Registro inválido.") from None
    if not _ler("SELECT id FROM sintomas_registro WHERE id = ?", (i,)):
        raise ErroSintomas("Esse registro não existe mais.")
    con = banco.conectar()
    try:
        con.execute("DELETE FROM sintomas_registro WHERE id = ?", (i,))
        con.commit()
    finally:
        con.close()


def semana(hoje: date = None) -> list:
    """Registros dos últimos 7 dias, do mais recente ao mais antigo: [{id, dia, sintoma, intensidade, rotulo}]."""
    hoje = hoje or date.today()
    de = (hoje - timedelta(days=6)).isoformat()
    return [{**r, "rotulo": ROTULOS.get(r["intensidade"], "")} for r in
            _ler("SELECT id, dia, sintoma, intensidade FROM sintomas_registro WHERE dia >= ? AND dia <= ? ORDER BY dia DESC, id DESC", (de, hoje.isoformat()))]


def dias_por_sintoma(de: str) -> dict:
    """{nome do sintoma: {dia: maior intensidade}} a partir da data, somando os registros da pessoa e os sintomas lidos do app Saúde."""
    saida = {}
    for r in _ler("SELECT dia, sintoma, intensidade FROM sintomas_registro WHERE dia >= ?", (de,)):
        saida.setdefault(r["sintoma"], {})[r["dia"]] = max(r["intensidade"], saida.get(r["sintoma"], {}).get(r["dia"], 0))
    try:
        for r in _ler("SELECT dia, titulo FROM saude_eventos WHERE tipo = 'sintoma' AND dia >= ?", (de,)):
            nome = (r["titulo"] or "").strip()
            if nome:
                saida.setdefault(nome[:1].upper() + nome[1:], {}).setdefault(r["dia"], 1)
    except Exception:  # noqa: BLE001  (banco sem a tabela de eventos)
        pass
    return saida


def resumo_para_modelo(hoje: date = None) -> list:
    """Sintomas dos últimos 14 dias, enxuto: nome, dias com registro e maior intensidade."""
    hoje = hoje or date.today()
    d = dias_por_sintoma((hoje - timedelta(days=13)).isoformat())
    return sorted(({"sintoma": k, "dias_com_registro_em_14": len(v), "maior_intensidade": ROTULOS.get(max(v.values()), "")} for k, v in d.items()),
                  key=lambda x: -x["dias_com_registro_em_14"])[:10]

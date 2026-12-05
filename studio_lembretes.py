#!/usr/bin/env python3
"""Lembretes do próprio Studio Health: a pessoa escolhe, por tipo, os horários e os dias em que quer ser lembrada.

Tipos (fase 1): remedio (um lembrete por remédio, horários fixos, sem contagem) e humor (de 1 a 5 leituras por dia, com a contagem n/N no texto).
O servidor guarda a configuração e calcula as notificações dos próximos dias com o texto pronto; o app do iPhone as agenda no próprio aparelho
(funcionam sem internet) e os demais clientes reaproveitam o mesmo cálculo. Remédio já marcado como tomado e leitura de humor já feita não geram
aviso no dia. O horário é sempre escolhido pela pessoa: o app não deduz horário nem dose a partir de receita.
"""
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402
import studio_humor as humor  # noqa: E402
import studio_remedios as remedios  # noqa: E402

# contagem: a notificação diz n/N (só nos hábitos que se anotam várias vezes ao dia); maximo: quantos horários por dia.
TIPOS = {
    "remedio": {"rotulo": "Remédio", "por_alvo": True, "contagem": False, "maximo": 6},
    "humor": {"rotulo": "Humor", "por_alvo": False, "contagem": True, "maximo": 5},
}
DIAS_SEMANA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
JANELA_DIAS = 3
_HORA = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class ErroLembretes(Exception):
    pass


def _ler(sql: str, p: tuple = ()) -> list:
    con = banco.conectar()
    try:
        return [dict(r) for r in con.execute(sql, p).fetchall()]
    finally:
        con.close()


def _horarios(valor) -> list:
    if isinstance(valor, str):
        valor = valor.split(",")
    saida = []
    for h in valor or []:
        h = str(h).strip()
        if not h:
            continue
        if not _HORA.match(h):
            raise ErroLembretes("Horário inválido. Use horas e minutos, como 08:00.")
        if h not in saida:
            saida.append(h)
    return sorted(saida)


def _dias(valor) -> str:
    if isinstance(valor, (list, tuple)):
        valor = "".join(str(x) for x in valor)
    d = "".join(sorted({c for c in str(valor or "") if c in "0123456"}))
    return d


def _alvos(tipo: str) -> list:
    """(alvo, nome) dos lembretes possíveis do tipo."""
    if tipo == "remedio":
        return [(o["chave"], o["nome"]) for o in remedios.opcoes()]
    return [("", "")]


def definir(tipo: str, alvo: str = "", ativo=False, horarios=(), dias="0123456", mostrar_nome=True) -> dict:
    if tipo not in TIPOS:
        raise ErroLembretes("Tipo de lembrete desconhecido.")
    alvo = str(alvo or "")
    if tipo not in ("remedio",):
        alvo = ""
    if TIPOS[tipo]["por_alvo"] and alvo not in {a for a, _ in _alvos(tipo)}:
        raise ErroLembretes("Esse remédio não está na lista.")
    hs = _horarios(horarios)
    if len(hs) > TIPOS[tipo]["maximo"]:
        raise ErroLembretes(f"No máximo {TIPOS[tipo]['maximo']} horários por dia.")
    ds = _dias(dias)
    ativo = bool(ativo) and str(ativo).lower() not in ("0", "false", "nao", "não")
    if ativo and not hs:
        raise ErroLembretes("Escolha ao menos um horário para ligar o lembrete.")
    if ativo and not ds:
        raise ErroLembretes("Escolha ao menos um dia da semana.")
    mostrar = bool(mostrar_nome) and str(mostrar_nome).lower() not in ("0", "false", "nao", "não")
    con = banco.conectar()
    try:
        con.execute("INSERT INTO lembretes (tipo, alvo, ativo, horarios, dias, mostrar_nome, atualizado) VALUES (?,?,?,?,?,?,?) "
                    "ON CONFLICT(tipo, alvo) DO UPDATE SET ativo=excluded.ativo, horarios=excluded.horarios, dias=excluded.dias, mostrar_nome=excluded.mostrar_nome, atualizado=excluded.atualizado",
                    (tipo, alvo, int(ativo), ",".join(hs), ds or "0123456", int(mostrar), datetime.now().isoformat(timespec="seconds")))
        con.commit()
    finally:
        con.close()
    return {"tipo": tipo, "alvo": alvo, "ativo": ativo, "horarios": hs, "dias": ds}


def listar() -> list:
    """Todos os lembretes configuráveis, com o que está salvo (desligados quando nunca configurados)."""
    salvos = {(r["tipo"], r["alvo"]): r for r in _ler("SELECT * FROM lembretes")}
    saida = []
    for tipo, info in TIPOS.items():
        for alvo, nome in _alvos(tipo):
            r = salvos.get((tipo, alvo))
            saida.append({
                "tipo": tipo, "alvo": alvo, "rotulo": nome or info["rotulo"], "grupo": info["rotulo"],
                "ativo": bool(r and r["ativo"]), "horarios": [h for h in (r["horarios"] if r else "").split(",") if h],
                "dias": r["dias"] if r else "0123456", "mostrar_nome": bool(r["mostrar_nome"]) if r else True,
                "maximo": info["maximo"], "contagem": info["contagem"],
            })
    return saida


def _hora_texto(h: str) -> str:
    hh, mm = h.split(":")
    return f"{hh}h" if mm == "00" else f"{hh}h{mm}"


def _texto(item: dict, h: str, n: int, total: int) -> str:
    if item["tipo"] == "remedio":
        nome = f" {item['rotulo']}" if item["mostrar_nome"] else ""
        return f"Está na hora de tomar seu remédio{nome}. Lembrete das {_hora_texto(h)}."
    contagem = f" Registro {n}/{total}." if total > 1 else ""
    return f"Como está o seu humor agora?{contagem}"


def proximos(agora: datetime = None, dias: int = JANELA_DIAS) -> list:
    """Notificações dos próximos dias (a partir de agora), com o texto pronto e o destino no app, em ordem de horário."""
    agora = agora or datetime.now()
    tomados = {o["chave"] for o in remedios.opcoes(agora.date()) if o["tomado"]}
    feitas_humor = humor.leituras_do_dia(hoje=agora.date())
    saida = []
    for item in listar():
        if not item["ativo"]:
            continue
        total = len(item["horarios"])
        for delta in range(dias):
            d = agora.date() + timedelta(days=delta)
            if str(d.weekday()) not in item["dias"]:
                continue
            for n, h in enumerate(item["horarios"], start=1):
                quando = datetime.combine(d, datetime.strptime(h, "%H:%M").time())
                if quando <= agora:
                    continue
                if delta == 0 and item["tipo"] == "remedio" and item["alvo"] in tomados:
                    continue
                if delta == 0 and item["tipo"] == "humor" and feitas_humor >= n:
                    continue
                saida.append({"id": f"{item['tipo']}:{item['alvo']}:{d.isoformat()}:{h}", "tipo": item["tipo"], "alvo": item["alvo"],
                              "dia": d.isoformat(), "hora": h, "titulo": "Studio Health", "corpo": _texto(item, h, n, total),
                              "n": n, "total": total, "ultima": n == total,
                              "destino": "habitos"})
    return sorted(saida, key=lambda x: (x["dia"], x["hora"], x["id"]))


def humor_por_periodos() -> bool:
    """Há lembrete de humor ligado com mais de um horário: cada registro do dia passa a ser uma leitura, e a nota do dia é a média."""
    r = _ler("SELECT horarios FROM lembretes WHERE tipo = 'humor' AND alvo = '' AND ativo = 1")
    return bool(r) and len([h for h in r[0]["horarios"].split(",") if h]) > 1

#!/usr/bin/env python3
"""Lembretes do próprio Studio Health: a pessoa escolhe, por tipo, os horários e os dias em que quer ser lembrada.

Tipos (fase 1): remedio (um lembrete por remédio, horários fixos, sem contagem) e humor (de 1 a 3 leituras por dia, com a contagem n/N no texto).
O servidor guarda a configuração e calcula as notificações dos próximos dias com o texto pronto; o app do iPhone as agenda no próprio aparelho
(funcionam sem internet) e os demais clientes reaproveitam o mesmo cálculo. Horário de remédio já coberto por uma dose registrada (a 2ª dose cobre o 2º horário) e leitura de humor já feita não geram
aviso no dia. O horário é sempre escolhido pela pessoa (um remédio pode ter até 6 por dia, como 6 em 6 horas); o app não deduz horário nem dose a partir
de receita. Só os dias da semana podem vir sugeridos, quando a posologia da receita os diz de forma explícita (segunda a sexta, fins de semana).
"""
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_banco as banco  # noqa: E402
import studio_humor as humor  # noqa: E402
import studio_perfil as perfil  # noqa: E402
import studio_remedios as remedios  # noqa: E402

# contagem: a notificação diz n/N (só nos hábitos que se anotam várias vezes ao dia); maximo: quantos horários por dia.
TIPOS = {
    "remedio": {"rotulo": "Remédio", "por_alvo": True, "contagem": False, "maximo": 6},
    "humor": {"rotulo": "Humor", "por_alvo": False, "contagem": True, "maximo": 3},
    "agua": {"rotulo": "Água", "por_alvo": False, "contagem": False, "maximo": 12},
    "frutas": {"rotulo": "Frutas", "por_alvo": False, "contagem": False, "maximo": 4},
    "legumes": {"rotulo": "Legumes", "por_alvo": False, "contagem": False, "maximo": 4},
    "ciclo": {"rotulo": "Ciclo menstrual", "por_alvo": False, "contagem": False, "maximo": 2, "so": "ciclo"},
    "prenatal": {"rotulo": "Pré-natal", "por_alvo": False, "contagem": False, "maximo": 2, "so": "gestante"},
}


def _tipo_serve(info: dict, pf: dict) -> bool:
    """Ciclo menstrual ativo e fase gestante: esses tipos só aparecem para quem os tem no perfil."""
    so = info.get("so")
    return not so or (perfil.ciclo_ativo(pf) if so == "ciclo" else pf.get("fase") == "gestante")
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


_ORDEM_DIAS = {"segunda": 0, "2a": 0, "terca": 1, "3a": 1, "quarta": 2, "4a": 2, "quinta": 3, "5a": 3,
               "sexta": 4, "6a": 4, "sabado": 5, "domingo": 6}


def dias_da_posologia(texto: str) -> str:
    """Dias da semana ditos de forma explícita na posologia da receita ("segunda a sexta", "aos sábados e domingos", "dias úteis"); vazio quando não há."""
    import unicodedata
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"(\d)\s*[ªº]", r"\1a", t).replace("-feira", "").replace("feira", "")
    nomes = "|".join(sorted(_ORDEM_DIAS, key=len, reverse=True))
    if re.search(r"dias? uteis", t):
        return "01234"
    if re.search(r"fins? de semana|final de semana", t):
        return "56"
    m = re.search(rf"\b({nomes})s?\s*(?:a|ate|-)\s*({nomes})s?\b", t)
    if m:
        a, b = _ORDEM_DIAS[m.group(1)], _ORDEM_DIAS[m.group(2)]
        return "".join(sorted(str(i) for i in (range(a, b + 1) if a <= b else list(range(a, 7)) + list(range(0, b + 1)))))
    achados = sorted({_ORDEM_DIAS[x] for x in re.findall(rf"\b({nomes})s?\b", t)})
    return "".join(str(i) for i in achados) if achados and re.search(r"\bs?(?:aos?|nas?|nos?|toda|todo|todas|todos|e)\b", t) else ""


def _sugestao_dias(chave: str) -> str:
    con = banco.conectar()
    try:
        for x in con.execute("SELECT medicamento, posologia FROM receitas ORDER BY dia DESC, id DESC"):
            if remedios._chave(x["medicamento"]) == chave:
                return dias_da_posologia(x["posologia"])
    finally:
        con.close()
    return ""


def _alvos(tipo: str) -> list:
    """(alvo, nome) dos lembretes possíveis do tipo."""
    if tipo == "remedio":
        return [(o["chave"], o["nome"]) for o in remedios.opcoes()]
    return [("", "")]


def definir(tipo: str, alvo: str = "", ativo=False, horarios=(), dias="0123456", mostrar_nome=True) -> dict:
    if tipo not in TIPOS:
        raise ErroLembretes("Tipo de lembrete desconhecido.")
    if not _tipo_serve(TIPOS[tipo], perfil.ler()):
        raise ErroLembretes("Esse lembrete não se aplica ao seu perfil.")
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
    pf = perfil.ler()
    for tipo, info in TIPOS.items():
        if not _tipo_serve(info, pf):
            continue
        for alvo, nome in _alvos(tipo):
            r = salvos.get((tipo, alvo))
            sug = _sugestao_dias(alvo) if tipo == "remedio" else ""
            saida.append({
                "tipo": tipo, "alvo": alvo, "rotulo": nome or info["rotulo"], "grupo": info["rotulo"],
                "ativo": bool(r and r["ativo"]), "horarios": [h for h in (r["horarios"] if r else "").split(",") if h],
                "dias": r["dias"] if r else (sug or "0123456"), "dias_sugeridos": sug, "mostrar_nome": bool(r["mostrar_nome"]) if r else True,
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
    hora = _hora_texto(h)
    if item["tipo"] == "agua":
        return f"Hora de beber água. Lembrete das {hora}."
    if item["tipo"] == "frutas":
        return f"Que tal uma fruta agora? Lembrete das {hora}."
    if item["tipo"] == "legumes":
        return f"Lembre-se de incluir legumes na sua refeição. Lembrete das {hora}."
    if item["tipo"] == "ciclo":
        return "Registre o seu ciclo menstrual de hoje: fluxo e sintomas."
    if item["tipo"] == "prenatal":
        return "Pré-natal: confira as próximas consultas e os exames e registre como você está hoje."
    contagem = f" Registro {n}/{total}." if total > 1 else ""
    return f"Como está o seu humor agora?{contagem}"


def proximos(agora: datetime = None, dias: int = JANELA_DIAS) -> list:
    """Notificações dos próximos dias (a partir de agora), com o texto pronto e o destino no app, em ordem de horário."""
    agora = agora or datetime.now()
    doses = {o["chave"]: o["doses"] for o in remedios.opcoes(agora.date())}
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
                if delta == 0 and item["tipo"] == "remedio" and doses.get(item["alvo"], 0) >= n:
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

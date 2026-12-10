#!/usr/bin/env python3
"""Registro do remédio tomado, dose a dose, feito pela própria pessoa (app ou web).

As opções vêm dos remédios das receitas já registradas (a receita mais recente de cada um, dos últimos 12 meses) e dos remédios que a pessoa cadastra à mão
quando não há receita. Cada "Tomei" de hoje registra uma dose com a hora (remédio de 6 em 6 horas ou de 8 em 8 horas tem várias por dia); o dia fica marcado como tomado.
O registro guarda só a tomada e a hora: não guarda nem sugere dose, nem orienta suspender ou trocar remédio. O acompanhamento usa o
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
        saida.append({"chave": k, "nome": r["medicamento"].strip(), "origem": "receita", "detalhe": f"receita de {_br(r['dia'])}", "id": 0, "tipo": "medicamento"})
    for m in _ler("SELECT id, nome, chave, tipo, dose, frequencia FROM remedios_manuais ORDER BY nome"):
        if m["chave"] in vistos:
            continue
        vistos.add(m["chave"])
        partes = [x for x in ((TIPOS.get(m["tipo"] or "medicamento", "Medicamento")).lower() + ", sem receita", m["dose"], m["frequencia"]) if x]
        saida.append({"chave": m["chave"], "nome": m["nome"], "origem": "manual", "detalhe": ", ".join(partes), "id": m["id"], "tipo": m["tipo"] or "medicamento"})
    tomados = {r["chave"] for r in _ler("SELECT chave FROM remedios_tomados WHERE dia = ?", (hoje.isoformat(),))}
    doses = {}
    for r in _ler("SELECT chave, hora FROM remedios_doses WHERE dia = ? ORDER BY id", (hoje.isoformat(),)):
        doses.setdefault(r["chave"], []).append(r["hora"])
    for o in saida:
        o["tomado"] = o["chave"] in tomados
        o["doses"] = max(len(doses.get(o["chave"], [])), 1 if o["tomado"] else 0)
        o["ultima_dose"] = next((h for h in reversed(doses.get(o["chave"], [])) if h), "")
        o["horas"] = [h for h in doses.get(o["chave"], []) if h]
        o["tomado_texto"] = texto_horas(o["horas"])
    return saida


def texto_horas(horas: list) -> str:
    """"tomado às 06h e 14h30" (vazio sem hora): o texto que a pessoa lê no lugar de contar tomadas."""
    h = [(x[:2] + "h" + (x[3:5] if x[3:5] != "00" else "")) for x in horas if re.fullmatch(r"\d\d:\d\d", x or "")]
    if not h:
        return ""
    return "tomado às " + (h[0] if len(h) == 1 else ", ".join(h[:-1]) + " e " + h[-1])


TIPOS = {"medicamento": "Medicamento", "suplemento": "Suplemento", "procedimento": "Procedimento"}


def adicionar(nome: str, tipo: str = "medicamento", dose: str = "", frequencia: str = "") -> dict:
    """Cadastra à mão um medicamento, suplemento ou procedimento sem receita (cada procedimento é um item próprio); entra nas opções na hora."""
    nome = re.sub(r"\s+", " ", str(nome or "")).strip()
    tipo = str(tipo or "medicamento").strip().lower()
    dose = re.sub(r"\s+", " ", str(dose or "")).strip()
    frequencia = re.sub(r"\s+", " ", str(frequencia or "")).strip()
    if not nome:
        raise ErroRemedios("Informe o nome.")
    if tipo not in TIPOS:
        raise ErroRemedios("Escolha o tipo: medicamento, suplemento ou procedimento.")
    if len(nome) > MAX_NOME or re.search(r"[<>{}]", nome + dose + frequencia):
        raise ErroRemedios("Informe só o nome, com até 80 letras, sem símbolos.")
    if len(dose) > 40 or len(frequencia) > 60:
        raise ErroRemedios("A dose aceita até 40 letras e a frequência até 60.")
    k = _chave(nome)
    if not k:
        raise ErroRemedios("Informe o nome.")
    if any(o["chave"] == k for o in opcoes()):
        raise ErroRemedios("Esse item já está na lista.")
    con = banco.conectar()
    try:
        con.execute("INSERT INTO remedios_manuais (nome, chave, criado, tipo, dose, frequencia) VALUES (?,?,?,?,?,?)", (nome, k, datetime.now().isoformat(timespec="seconds"), tipo, dose, frequencia))
        con.commit()
    finally:
        con.close()
    return {"nome": nome, "chave": k, "tipo": tipo}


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
        con.execute("DELETE FROM remedios_doses WHERE chave = ?", (r[0]["chave"],))
        con.execute("DELETE FROM remedios_manuais WHERE id = ?", (i,))
        con.commit()
    finally:
        con.close()


def marcar(chave: str, tomado, dia: str = "", hoje: date = None, agora: datetime = None) -> dict:
    """Tomei: cada chamada com tomado verdadeiro, no dia de hoje, registra mais uma dose com a hora. Em dia anterior, marca o dia (uma dose sem hora).
    Com tomado falso, desfaz a última dose do dia; sem doses restantes, o dia fica desmarcado."""
    agora = agora or datetime.now()
    hoje = hoje or agora.date()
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
    stamp = agora.isoformat(timespec="seconds")
    con = banco.conectar()
    try:
        if sim:
            n = con.execute("SELECT COUNT(*) FROM remedios_doses WHERE dia = ? AND chave = ?", (d.isoformat(), chave)).fetchone()[0]
            if d == hoje or n == 0:
                con.execute("INSERT INTO remedios_doses (dia, chave, nome, hora, criado) VALUES (?,?,?,?,?)",
                            (d.isoformat(), chave, op["nome"], agora.strftime("%H:%M") if d == hoje else "", stamp))
            con.execute("INSERT INTO remedios_tomados (dia, chave, nome, atualizado) VALUES (?,?,?,?) ON CONFLICT(dia, chave) DO UPDATE SET atualizado=excluded.atualizado",
                        (d.isoformat(), chave, op["nome"], stamp))
        else:
            ultima = con.execute("SELECT id FROM remedios_doses WHERE dia = ? AND chave = ? ORDER BY id DESC LIMIT 1", (d.isoformat(), chave)).fetchone()
            if ultima:
                con.execute("DELETE FROM remedios_doses WHERE id = ?", (ultima[0],))
            restantes = con.execute("SELECT COUNT(*) FROM remedios_doses WHERE dia = ? AND chave = ?", (d.isoformat(), chave)).fetchone()[0]
            if restantes == 0:
                con.execute("DELETE FROM remedios_tomados WHERE dia = ? AND chave = ?", (d.isoformat(), chave))
        con.commit()
    finally:
        con.close()
    atual = next((o for o in opcoes(hoje) if o["chave"] == chave), {}) if d == hoje else {}
    return {"dia": d.isoformat(), "chave": chave, "nome": op["nome"], "tomado": sim, "doses": atual.get("doses", 1 if sim else 0)}


def doses_do_dia(dia: str = "", hoje: date = None) -> list:
    """Doses registradas no dia: [{chave, nome, hora}] em ordem."""
    d = dia or (hoje or date.today()).isoformat()
    return _ler("SELECT chave, nome, hora FROM remedios_doses WHERE dia = ? ORDER BY id", (d,))


def horas_das_doses(chave: str, de: str) -> list:
    """Horas (HH:MM) das doses registradas desde a data, para o acompanhamento notar o horário em que o remédio costuma ser tomado."""
    return [r["hora"] for r in _ler("SELECT hora FROM remedios_doses WHERE chave = ? AND dia >= ? AND hora != '' ORDER BY id", (chave, de))]


def marcar_varios(tomados: set, dia: str = "", hoje: date = None) -> int:
    """Formulário do dia: o remédio marcado e ainda não tomado ganha uma dose; o desmarcado tem o dia limpo (todas as doses). Quem já estava tomado e segue marcado não muda."""
    n = 0
    for o in opcoes(hoje):
        d = dia or (hoje or date.today()).isoformat()
        ja = bool(_ler("SELECT 1 FROM remedios_tomados WHERE dia = ? AND chave = ?", (d, o["chave"])))
        if o["chave"] in tomados:
            if not ja:
                marcar(o["chave"], True, dia, hoje)
            n += 1
        elif ja:
            con = banco.conectar()
            try:
                con.execute("DELETE FROM remedios_doses WHERE dia = ? AND chave = ?", (d, o["chave"]))
                con.execute("DELETE FROM remedios_tomados WHERE dia = ? AND chave = ?", (d, o["chave"]))
                con.commit()
            finally:
                con.close()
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


_SAIS = {"cloridrato", "hemifumarato", "fumarato", "oxalato", "sulfato", "maleato", "succinato", "tartarato", "besilato", "bromidrato", "mesilato", "acetato", "citrato", "sodico", "potassica", "calcica", "comprimido", "capsula"}


def _tokens(nome: str) -> set:
    """Palavras que identificam a substância, sem sal, sem sinais e sem as palavras de ligação (o parêntese do nome comercial conta)."""
    n = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    return {t for t in re.split(r"[^a-z0-9]+", n) if len(t) >= 5 and t not in _SAIS}


def _mesmo(a: set, b: set) -> bool:
    return any(x == y or (len(x) >= 7 and len(y) >= 7 and x[:7] == y[:7]) for x in a for y in b)


def lista_completa(dias: int = 30, hoje: date = None) -> list:
    """Uma entrada por medicamento, suplemento ou procedimento, juntando a receita do Prontuário, o que a pessoa marca e o que veio do app Saúde.
    Cada item traz: chave, nome, tipo, origem (receita, manual ou saude), id, detalhe, tomado, doses, tomado_texto, saude (contagens), resumo (frase). Só fatos, sem dose sugerida."""
    hoje = hoje or date.today()
    dias = max(7, min(int(dias), 365))
    de = (hoje - timedelta(days=dias)).isoformat()
    ops = opcoes(hoje)
    receitas = {}
    for r in _ler("SELECT medicamento, dia, validade FROM receitas ORDER BY dia DESC, id DESC"):
        receitas.setdefault(_chave(r["medicamento"]), r)
    feitas = tomadas_por_dia(de)
    try:
        eventos = _ler("SELECT titulo, dia, texto FROM saude_eventos WHERE tipo = 'medicamento' AND dia >= ? ORDER BY inicio", (de,))
    except Exception:  # noqa: BLE001 - banco sem a tabela de eventos
        eventos = []
    coletadas = {}
    for e in eventos:
        t = (e["texto"] or "").strip().lower()
        estado = "sem_registro" if ("interagido" in t or "registrad" in t) else ("ignoradas" if t.startswith("ignorad") else "tomadas" if t.startswith("tomad") else "outras")
        d = coletadas.setdefault(_chave(e["titulo"]), {"nome": e["titulo"], "tokens": _tokens(e["titulo"]), "tomadas": 0, "ignoradas": 0, "sem_registro": 0, "outras": 0, "ultima": ""})
        d[estado] += 1
        if estado == "tomadas":
            d["ultima"] = max(d["ultima"], e["dia"])
    usadas = set()
    saida = []
    for o in ops:
        item = dict(o)
        item.setdefault("tipo", "medicamento")
        r = receitas.get(o["chave"])
        c = next((x for k, x in coletadas.items() if k not in usadas and _mesmo(x["tokens"], _tokens(o["nome"]))), None)
        if c:
            usadas.add(_chave(c["nome"]))
        partes = []
        if r:
            v = r["validade"]
            partes.append(f"receita de {_br(r['dia'])}" + (f", validade {_br(v)}" + (" (vencida)" if v < hoje.isoformat() else "") if v else ""))
        else:
            partes.append(o["detalhe"])
        n_dias = len(feitas.get(o["chave"], set()))
        if n_dias:
            partes.append(f"{n_dias} dia(s) marcados por você nos últimos {dias} dias")
        if c and (c["tomadas"] or c["ignoradas"]):
            partes.append(f"app Saúde: {c['tomadas']} tomada(s), {c['ignoradas']} ignorada(s)" + (f", a última em {_br(c['ultima'])}" if c["ultima"] else ""))
        elif c and c["sem_registro"]:
            partes.append(f"app Saúde: {c['sem_registro']} dose(s) previstas sem registro")
        if not n_dias and not (c and (c["tomadas"] or c["ignoradas"])):
            partes.append("nenhuma dose registrada no período")
        item["saude"] = {k: c[k] for k in ("tomadas", "ignoradas", "sem_registro", "ultima")} if c else None
        item["resumo"] = "; ".join(partes)
        saida.append(item)
    for k, c in coletadas.items():
        if k in usadas:
            continue
        saida.append({"chave": "saude-" + k, "nome": c["nome"], "origem": "saude", "tipo": "medicamento", "id": 0, "tomado": False, "doses": 0, "tomado_texto": "", "horas": [], "ultima_dose": "",
                      "detalhe": "só no app Saúde, sem receita no Prontuário", "saude": {x: c[x] for x in ("tomadas", "ignoradas", "sem_registro", "ultima")},
                      "resumo": f"só no app Saúde, sem receita no Prontuário; {c['tomadas']} tomada(s), {c['ignoradas']} ignorada(s), {c['sem_registro']} sem registro"})
    return saida


def relatorio_medicamentos(dias: int = 30, hoje: date = None) -> str:
    """Texto do cruzamento, uma linha por item (receita, registros marcados e doses do app Saúde juntos)."""
    itens = lista_completa(dias, hoje)
    if not itens:
        return ""
    return f"Medicamentos nos últimos {max(7, min(int(dias), 365))} dias, com a receita, o que você marcou e o que veio do app Saúde:\n" + "\n".join(f"{i['nome']}: {i['resumo']}." for i in itens)

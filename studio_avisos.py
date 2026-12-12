#!/usr/bin/env python3
"""Avisos de cada serviço sensível (Studio Health e Studio Finance): relatórios e análises que antes iam para o app Notas.

Agora ficam num banco local de cada serviço, só no Mac, e aparecem na subaba Alertas do próprio serviço. O Notes (e o Notion, no futuro) nunca recebem
saúde nem finanças. As notificações levam o título e o início do aviso (decisão do usuário em 04/12/2026): `texto_aviso` monta o texto.
"""
import html
import studio_pastas
import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
import studio_home

SERVICOS = {"saude": "Studio Health", "financas": "Studio Finance"}
PASTAS_SENSIVEIS = {"Saúde": "saude", "Saude": "saude", "Heimdall Finanças": "financas", "Studio Finance": "financas", "Finanças": "financas", "Financas": "financas"}
_trava = threading.Lock()
MAX_TITULO, MAX_TEXTO, MAX_AVISOS = 200, 20000, 500


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Avisos:
    """Banco de avisos de um serviço. `caminho` é o arquivo .db (fica na pasta de dados do serviço, que não sai do Mac)."""

    def __init__(self, caminho):
        self.caminho = Path(caminho)

    def _con(self) -> sqlite3.Connection:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.caminho, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("CREATE TABLE IF NOT EXISTS avisos (id INTEGER PRIMARY KEY AUTOINCREMENT, criado TEXT NOT NULL, titulo TEXT NOT NULL, "
                    "texto TEXT NOT NULL DEFAULT '', lido INTEGER NOT NULL DEFAULT 0, origem TEXT)")
        if "origem" not in [r[1] for r in con.execute("PRAGMA table_info(avisos)")]:   # banco criado antes da migração das notas antigas
            con.execute("ALTER TABLE avisos ADD COLUMN origem TEXT")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_avisos_origem ON avisos (origem) WHERE origem IS NOT NULL")
        return con

    def gravar(self, titulo: str, texto: str, criado: str = "", origem: str = "") -> int:
        """Grava um aviso. Com `origem` (usada ao trazer notas antigas), gravar de novo a mesma origem não duplica: devolve o id que já existe."""
        titulo = re.sub(r"\s+", " ", str(titulo or "")).strip()[:MAX_TITULO]
        if not titulo:
            raise ValueError("falta o título")
        with _trava:
            con = self._con()
            try:
                if origem:
                    ja = con.execute("SELECT id FROM avisos WHERE origem = ?", (origem,)).fetchone()
                    if ja:
                        return ja[0]
                cur = con.execute("INSERT INTO avisos (criado, titulo, texto, origem) VALUES (?, ?, ?, ?)", (criado or _agora(), titulo, str(texto or "")[:MAX_TEXTO], origem or None))
                con.execute("DELETE FROM avisos WHERE id NOT IN (SELECT id FROM avisos ORDER BY id DESC LIMIT ?)", (MAX_AVISOS,))
                con.commit()
                return cur.lastrowid
            finally:
                con.close()

    def listar(self, limite: int = 100) -> list:
        if not self.caminho.exists():
            return []
        con = self._con()
        try:
            return [dict(r) for r in con.execute("SELECT * FROM avisos ORDER BY id DESC LIMIT ?", (int(limite),))]
        finally:
            con.close()

    def tem_origem(self, origem: str) -> bool:
        if not self.caminho.exists():
            return False
        con = self._con()
        try:
            return con.execute("SELECT 1 FROM avisos WHERE origem = ?", (origem,)).fetchone() is not None
        finally:
            con.close()

    def nao_lidos(self) -> int:
        if not self.caminho.exists():
            return 0
        con = self._con()
        try:
            return con.execute("SELECT COUNT(*) FROM avisos WHERE lido = 0").fetchone()[0]
        finally:
            con.close()

    def marcar(self, id_: int, lido: bool = True) -> bool:
        with _trava:
            con = self._con()
            try:
                n = con.execute("UPDATE avisos SET lido = ? WHERE id = ?", (1 if lido else 0, int(id_))).rowcount
                con.commit()
                return n > 0
            finally:
                con.close()

    def marcar_todos(self) -> int:
        with _trava:
            con = self._con()
            try:
                n = con.execute("UPDATE avisos SET lido = 1 WHERE lido = 0").rowcount
                con.commit()
                return n
            finally:
                con.close()


def do_servico(servico: str) -> "Avisos":
    """Os avisos de um serviço, no lugar certo: saúde fica ao lado do banco pessoal; finanças, na pasta de dados do Studio Finance (STUDIO_FINANCE_DIR)."""
    import os
    if servico == "saude":
        import studio_banco
        return Avisos(studio_banco.pasta_em_uso() / "avisos_saude.db")   # a pasta da pessoa, dentro de banco.da_pessoa()
    if servico == "financas":
        return Avisos(Path(os.environ.get("STUDIO_FINANCE_DIR") or studio_pastas.finance(studio_home.home())) / "avisos_financas.db")
    raise ValueError("serviço sem avisos: " + str(servico))


CONFIG_PADRAO = {"bark": True}   # avisar no iPhone (Bark) quando entra aviso novo; é a configuração da aba Ajustes > Avisos


def _arquivo_config(servico: str) -> Path:
    return do_servico(servico).caminho.parent / f"avisos_config_{servico}.json"


def config(servico: str) -> dict:
    """Configuração dos avisos do serviço (arquivo JSON ao lado do banco de avisos); o que faltar ou estiver ilegível usa o padrão."""
    import json
    cfg = dict(CONFIG_PADRAO)
    try:
        lido = json.loads(_arquivo_config(servico).read_text(encoding="utf-8"))
        if isinstance(lido, dict):
            cfg.update({k: bool(v) for k, v in lido.items() if k in CONFIG_PADRAO})
    except (OSError, ValueError):
        pass
    return cfg


def salvar_config(servico: str, **valores) -> dict:
    import json
    cfg = config(servico)
    cfg.update({k: bool(v) for k, v in valores.items() if k in CONFIG_PADRAO})
    arq = _arquivo_config(servico)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    tmp.replace(arq)
    return cfg


def bark_ligado(servico: str) -> bool:
    return config(servico)["bark"]


def _limpo_md(texto: str, tam: int = 200) -> str:
    """Primeiras linhas de um texto em markdown, sem símbolos de formatação, para caber no corpo da notificação."""
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", texto or "")
    t = re.sub(r"[#*_>`]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= tam else t[:tam].rsplit(" ", 1)[0] + "…"


def texto_aviso(servico: str, titulo: str = "", resumo: str = "", quantos: int = 1, destino: str = "alertas") -> dict:
    """Notificação de um aviso novo: leva o título e o início do resumo do próprio aviso (decisão do usuário em 04/12/2026: as notificações
    trazem a informação). Sem título, usa o texto-padrão. `destino` diz a tela do app que o toque abre."""
    nome = SERVICOS.get(servico, "StudioLibre")
    t = _limpo_md(titulo, 120) or (f"{nome}: aviso novo" if quantos == 1 else f"{nome}: {quantos} avisos novos")
    p = {"title": t, "body": _limpo_md(resumo) or f"Abra a subaba Alertas do {nome}.", "group": servico, "level": "active", "destino": destino}
    import studio_links as links
    return links.com_link(p, servico)   # o toque na notificação abre a tela da informação (app) ou a subaba Alertas do produto (web)


def _data_br(iso: str) -> str:
    try:
        d = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone()
        return d.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


def _paragrafos(texto: str) -> str:
    """Markdown simples do aviso em parágrafos e listas de texto, sem interpretar HTML: o conteúdo vem de modelos e nunca é confiável."""
    saida, lista = [], []
    def fecha():
        if lista:
            saida.append("<ul>" + "".join(f"<li>{x}</li>" for x in lista) + "</ul>")
            lista.clear()
    for ln in str(texto).splitlines():
        t = ln.strip()
        if not t:
            fecha()
            continue
        t = html.escape(re.sub(r"^#+\s*", "", t) if t.startswith("#") else t, quote=True)
        if re.match(r"^[-*]\s+", ln.strip()):
            lista.append(re.sub(r"^[-*]\s+", "", t))
        else:
            fecha()
            saida.append(f"<p>{t}</p>")
    fecha()
    return "".join(saida)


def pagina(avisos: list, csrf: str, acao: str = "/avisos/lido", nome: str = "Avisos") -> str:
    """Corpo da subaba Alertas: não lidos primeiro, cada um com o botão Marcar como lido (botão age) e um aviso para o leitor de tela."""
    e = lambda t: html.escape(str(t), quote=True)  # noqa: E731
    if not avisos:
        return '<p>Ainda não há avisos. Relatórios e análises novos aparecem aqui.</p>'
    ordem = sorted(avisos, key=lambda a: (a["lido"], -a["id"]))
    nao = sum(1 for a in avisos if not a["lido"])
    partes = [f'<p role="status">{nao} não lido(s) de {len(avisos)}.</p>']
    if nao:
        partes.append(f'<form method="post" action="{e(acao)}"><input type="hidden" name="csrf" value="{e(csrf)}"><input type="hidden" name="id" value="todos">'
                      '<button type="submit">Marcar todos como lidos</button></form>')
    for a in ordem:
        i = f"aviso-{a['id']}"
        estado = "lido" if a["lido"] else "não lido"
        botao = "" if a["lido"] else (f'<form method="post" action="{e(acao)}"><input type="hidden" name="csrf" value="{e(csrf)}"><input type="hidden" name="id" value="{a["id"]}">'
                                      f'<button type="submit">Marcar como lido</button></form>')
        partes.append(f'<section aria-labelledby="{i}"><h2 id="{i}">{e(a["titulo"])} ({estado})</h2><p>{e(_data_br(a["criado"]))}</p>{_paragrafos(a["texto"])}{botao}</section>')
    return "".join(partes)

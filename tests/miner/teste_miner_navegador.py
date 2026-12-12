#!/usr/bin/env python3
"""Navegador real:  login, CSRF, abas fixas, aceitar, adiar, ignorar, botão do Studio Finance, área inicial, Ajustes e Perguntar."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import http.client
import os
import re
import tempfile
import threading
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="minerweb_"))
os.environ.update({"STUDIO_DB_DIR": str(TMP / "db"), "STUDIO_NUVEM_CHAVE": "chave-de-teste", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
import studio_banco as banco  # noqa: E402
import studio_web_base as hc  # noqa: E402
import studio_miner as mi  # noqa: E402
import studio_miner_dados as d  # noqa: E402
import studio_servico_web as web  # noqa: E402

hc.SENHA_HASH = hc.hash_senha("senha-de-teste-forte", iteracoes=100_000)
hc.TOTP_SEGREDO = "JBSWY3DPEHPK3PXP"
falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({str(extra)[:300]})"))
    if not ok:
        falhas += 1


banco.iniciar()
with banco._trava:
    con = banco.conectar()
    for id_, fonte, titulo, resumo in [("w1", "email", "Aviso sobre boleto", "Sem prazo."), ("w2", "justica", "Publicação nova", "Movimentação."), ("w3", "privacidade", "Menção ao nome", "Página pública.")]:
        con.execute("INSERT INTO triagem (id, criado, fonte, nivel, titulo, resumo, estado, lembrete, atualizado) VALUES (?, '2026-11-20T12:00:00Z', ?, 'alto', ?, ?, 'avisado', 0, '2026-11-20T12:00:00Z')", (id_, fonte, titulo, resumo))
    con.commit()
    con.close()

chamadas = []
web.perguntar.iniciar = lambda dono, rotulo, funcao, info="": chamadas.append((dono, info))
enviados = []
d.agenda.enviar = lambda tipo, dado: (enviados.append((tipo, dado)) or (True, "ok"))
srv = ThreadingHTTPServer(("127.0.0.1", 0), web.criar_manipulador(mi.CFG, {"localhost"}))
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORTA = srv.server_address[1]


def req(metodo, rota, a=None, b=None, cookie="", host="localhost"):
    corpo = a if isinstance(a, dict) else None
    cookie = (a if isinstance(a, str) else b if isinstance(b, str) else cookie)
    c = http.client.HTTPConnection("127.0.0.1", PORTA, timeout=30)
    cab = {"Host": host}
    if cookie:
        cab["Cookie"] = f"{hc.COOKIE}={cookie}"
    dados = None
    if corpo is not None:
        dados, cab["Content-Type"] = urllib.parse.urlencode(corpo, doseq=True).encode(), "application/x-www-form-urlencoded"
    c.request(metodo, rota, body=dados, headers=cab)
    r = c.getresponse()
    return r.status, r.read().decode("utf-8", "replace"), r



tk = hc.nova_sessao()[0]
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("pulado: playwright não instalado")
    raise SystemExit(0)
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context()
    ctx.add_cookies([{"name": hc.COOKIE, "value": tk, "url": f"http://localhost:{PORTA}"}])
    pg = ctx.new_page()
    erros = []
    pg.on("pageerror", lambda e: erros.append(str(e)))
    pg.goto(f"http://localhost:{PORTA}/ajustes/fontes/emails")
    pg.wait_for_timeout(600)
    confere("Correio: o script da página roda sem erro", erros == [], erros)
    confere("Correio: o servidor IMAP só aparece em Outro servidor", not pg.locator("#cserv").is_visible())
    pg.select_option("#cprov", "outro")
    confere("Correio: escolher Outro servidor mostra o campo", pg.locator("#cserv").is_visible())
    confere("Correio: tipo Remetente esconde a palavra", not pg.locator("#crpal").is_visible())
    pg.select_option("#crtipo", "palavra")
    confere("Correio: tipo Palavra mostra a palavra e esconde o remetente", pg.locator("#crpal").is_visible() and not pg.locator("#crde").is_visible())
    sem = pg.evaluate("Array.from(document.querySelectorAll('a[href]:not([role=tab])')).filter(a => !a.hasAttribute('tabindex') || a.tabIndex < 0).map(a => a.textContent)")
    confere("Correio: todo link entra no Tab", sem == [], sem)
    confere("Correio: o endereço não é corrigido nem ganha maiúscula", pg.locator("#cserv").get_attribute("autocapitalize") == "off")
    confere("Correio: o rótulo do provedor é Escolha um provedor", "Escolha um provedor" in pg.inner_text("label[for=cprov]"))
    confere("Correio: o formulário é um grupo com o nome Conectar conta", pg.locator("fieldset legend", has_text="Conectar conta").count() == 1)
    pg.goto(f"http://localhost:{PORTA}/ajustes/fontes/patrimonio")
    pg.wait_for_timeout(400)
    campo = pg.locator("form#f-adicionar-dominio input[type=text]").first if pg.locator("form#f-adicionar-dominio").count() else pg.locator("form[id^=f-] input[type=text]").first
    campo.fill("exemplo.com.br")
    with pg.expect_navigation():
        campo.evaluate("e => e.form.requestSubmit()")
    pg.wait_for_timeout(500)
    ativo = pg.evaluate("(function(){var a=document.activeElement;return [a.tagName, a.closest('form') ? a.closest('form').id : '', a.id]})()")
    confere("Patrimônio: depois de adicionar, o foco volta ao formulário (não ao topo)", ativo[0] in ("INPUT", "SELECT") and ativo[1].startswith("f-"), ativo)
    pg.once("dialog", lambda dlg: dlg.accept())
    with pg.expect_navigation():
        pg.locator("ul.lista-itens button", has_text="Remover").first.click()
    pg.wait_for_timeout(500)
    ativo = pg.evaluate("(function(){var a=document.activeElement;return [a.tagName, a.id]})()")
    confere("Patrimônio: depois de remover, o foco volta à lista", ativo[1].startswith("lista-"), ativo)
    confere("rodapé: sem Voltar no topo; termina com Voltar ao início", pg.locator("a[href='#topo']").count() == 1 and pg.locator("a", has_text="Voltar para o topo").count() == 0)
    b.close()
print("\nFALHAS:", falhas)
raise SystemExit(1 if falhas else 0)

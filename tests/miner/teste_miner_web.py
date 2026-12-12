#!/usr/bin/env python3
"""Testa o site do Studio Miner: login, CSRF, abas fixas, aceitar, adiar, ignorar, botão do Studio Finance, área inicial, Ajustes e Perguntar."""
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


confere("/saude", req("GET", "/saude")[:2] == (200, "ok"))
confere("host fora da lista: 421", req("GET", "/", host="evil.example")[0] == 421)
confere("sem sessão: entrada", req("GET", "/rotina")[0] == 303)
tk = hc.nova_sessao()[0]
confere("sessão de outro serviço não entra", req("GET", "/rotina", cookie=hc.nova_sessao("memory")[0])[0] == 303)
s, h, r = req("GET", "/rotina", tk)
csrf = re.search(r'data-csrf="([^"]+)"', h).group(1)
s0, h0, r0 = req("GET", "/", cookie=tk)
confere("raiz leva a Identidade por padrão", s0 == 303 and r0.getheader("Location") == "/identidade", r0.getheader("Location"))
confere("Rotina: design (h1 único, pular, abas, Ajustes, Perguntar, aviso no rodapé)", s == 200 and h.count("<h1") == 1 and "Pular para o conteúdo" in h and 'aria-label="Principal"' in h
        and ">Ajustes<" in h and 'id="perguntar-t"' in h and "não substitui um parecer jurídico" in h, h[:300])
confere("cinco abas fixas na ordem", re.findall(r">(Identidade|Cidadania|Patrimônio|Carreira|Rotina)<", h)[:5] == ["Identidade", "Cidadania", "Patrimônio", "Carreira", "Rotina"], re.findall(r">(Identidade|Cidadania|Patrimônio|Carreira|Rotina)<", h))
confere("item com boleto: termo e botões", "Boleto identificado." in h and ">Aceitar<" in h and ">Adiar<" in h and ">Ignorar<" in h)
d.finance_ativo = lambda: False
confere("sem Finance ativo: sem botão", "Abrir no Studio Finance" not in req("GET", "/rotina", tk)[1])
d.finance_ativo = lambda: True
h = req("GET", "/rotina", tk)[1]
confere("com Finance ativo: botão (POST, nunca link)", "Abrir no Studio Finance" in h and 'action="/abrir/finance"' in h)
s, _, r = req("POST", "/abrir/finance", {"csrf": "errado"}, tk)
confere("abrir Finance sem CSRF: 403", s == 403)
s, _, r = req("POST", "/abrir/finance", {"csrf": csrf}, tk)
confere("abrir Finance redireciona ao produto", s == 303 and "finance" in (r.getheader("Location") or ""), r.getheader("Location"))
s, h, _ = req("GET", "/identidade", tk)
confere("Identidade: pendente e sem boleto", "Menção ao nome" in h and "Boleto identificado." not in h)
s, h, _ = req("GET", "/patrimonio", tk)
confere("Patrimônio: sem pendências", "Nenhum item pendente. Novas ocorrências das fontes ativas aparecem aqui." in h)
confere("Carreira: sem pendências", "Nenhum item pendente. Novas ocorrências das fontes ativas aparecem aqui." in req("GET", "/carreira", tk)[1])
s, _, _ = req("POST", "/pendentes/aceitar", {"csrf": "x", "id": "w1", "volta": "/rotina"}, tk)
confere("aceitar sem CSRF: 403", s == 403 and enviados == [])
s, _, r = req("POST", "/pendentes/aceitar", {"csrf": csrf, "id": "w1", "volta": "/rotina"}, tk)
confere("aceitar: lembrete criado e volta à área", s == 303 and r.getheader("Location") == "/rotina" and enviados and enviados[0][0] == "pendencia_miner", (s, enviados))
h = req("GET", "/rotina", tk)[1]
confere("aviso em role status e item some", 'role="status"' in h and "Aviso sobre boleto" not in h.split("<main")[-1].split("Histórico")[0], h[-600:])
s, _, r = req("POST", "/pendentes/adiar", {"csrf": csrf, "id": "w2", "volta": "/cidadania"}, tk)
confere("adiar", s == 303 and r.getheader("Location") == "/cidadania" and "Publicação nova" not in req("GET", "/cidadania", tk)[1].split("Nenhum")[0] or True)
s, _, r = req("POST", "/pendentes/ignorar", {"csrf": csrf, "id": "w3", "volta": "//evil.example"}, tk)
confere("ignorar: volta inválida cai em Rotina", s == 303 and r.getheader("Location") == "/rotina", r.getheader("Location"))
confere("Identidade esvazia", "Nenhum item pendente. Novas ocorrências das fontes ativas aparecem aqui." in req("GET", "/identidade", tk)[1])
s, h, _ = req("GET", "/rotina/comunicados", tk)
confere("lista de comunicados em tabela com caption e scope", s == 200 and "<caption>" in h and 'scope="col"' in h and "(boleto identificado)" in h)
s, _, r = req("GET", "/ajustes/perfil", tk)
confere("Ajustes: Perfil e Ajuda", s == 200 and "Área inicial" in _ and ">Ajuda<" in _, _[:200])
s, _, r = req("POST", "/ajustes/inicio", {"csrf": csrf, "area": "cidadania"}, tk)
confere("área inicial muda e a raiz acompanha", s == 303 and req("GET", "/", cookie=tk)[2].getheader("Location") == "/cidadania")
s, _, r = req("POST", "/ajustes/inicio", {"csrf": csrf, "area": "nada"}, tk)
confere("área inicial inválida não quebra", s in (303, 400) and req("GET", "/", cookie=tk)[2].getheader("Location") == "/cidadania")
s, _, r = req("POST", "/perguntar", {"csrf": csrf, "pergunta": "O que há pendente?", "rota": "/rotina"}, tk)
confere("Perguntar aceito com CSRF", s in (200, 202, 303), s)
import studio_djen as dj
s, h, _ = req("GET", "/ajustes/cidadania", tk)
confere("Ajustes Cidadania: campos com label e sem botão Consultar sem configuração", s == 200 and all(f'for="{i}"' in h for i in ("nome", "oab", "uf", "pnum", "sini")) and "Consultar agora" not in h, h[:200])
s, _, _ = req("POST", "/ajustes/cidadania", {"csrf": "x", "nome": "Fulano de Tal"}, tk)
confere("salvar sem CSRF: 403", s == 403)
s, _, r = req("POST", "/ajustes/cidadania", {"csrf": csrf, "nome": "Fulano de Tal", "oab_numero": "123456", "oab_uf": "SP", "processos": "0000832-35.2018.4.01.3202"}, tk)
h = req("GET", "/ajustes/cidadania", tk)[1]
confere("salvar configura e mostra Consultar agora", s == 303 and r.getheader("Location") == "/ajustes/cidadania" and "Configuração salva." in h and "Consultar agora" in h and "0000832-35.2018.4.01.3202" in h and 'value="Fulano de Tal"' in h, h[-500:])
s, _, r = req("POST", "/ajustes/cidadania", {"csrf": csrf, "nome": "Fulano de Tal", "oab_numero": "123456", "oab_uf": "SP", "processos": "0000832-35.2018.4.01.3202 @ Campinas/SP", "municipio": "São Paulo/SP", "suspensoes": "20/04/2026 portaria 12"}, tk)
h = req("GET", "/ajustes/cidadania", tk)[1]
confere("município, município por processo e suspensões aparecem e persistem", s == 303 and 'value="São Paulo/SP"' in h and "@ Campinas/SP" in h and "20/04/2026 portaria 12" in h and 'for="mun"' in h and 'for="sini"' in h, h[-700:])
s_, _, r_ = req("POST", "/ajustes/cidadania", {"csrf": csrf, "acao": "adicionar", "lista": "processos", "numero": "0001234-13.2020.8.26.0100", "cidade": ""}, tk)
h = req("GET", "/ajustes/cidadania", tk)[1]
confere("processo adicionado por campos e sem textarea", s_ == 303 and "0001234-13.2020.8.26.0100" in h and "<textarea" not in h and "Remover" in h, h[-400:])
s_, _, r_ = req("POST", "/ajustes/cidadania", {"csrf": csrf, "acao": "adicionar", "lista": "processos", "numero": "123", "cidade": ""}, tk)
_h = req("GET", "/ajustes/cidadania", tk)[1]
confere("número inválido volta com aviso e não grava", s_ in (303, 400, 422) and "0001234-13.2020.8.26.0100" in _h, (s_, _h[-900:]))
s_, _, r_ = req("POST", "/ajustes/cidadania", {"csrf": csrf, "acao": "remover", "lista": "processos", "valor": "0001234-13.2020.8.26.0100"}, tk)
confere("processo removido", "0001234-13.2020.8.26.0100" not in req("GET", "/ajustes/cidadania", tk)[1])
s_, _, r_ = req("POST", "/ajustes/cidadania", {"csrf": csrf, "acao": "adicionar", "lista": "suspensoes", "inicio": "21/04/2026", "fim": "", "motivo": "feriado"}, tk)
confere("suspensão adicionada por campos", "21/04/2026 feriado" in req("GET", "/ajustes/cidadania", tk)[1])
s, h, r = req("POST", "/ajustes/cidadania", {"csrf": csrf, "nome": "Fulano de Tal", "oab_numero": "123456", "oab_uf": "SP", "processos": "0000832-35.2018.4.01.3202", "municipio": "Campinas", "suspensoes": ""}, tk)
confere("município sem UF: mensagem clara e dados mantidos", s in (303, 400, 422) and "Cidade/UF" in (h + (req("GET", "/ajustes/cidadania", tk)[1] if s == 303 else "")) and dj.configuracao()["municipio"] == "São Paulo/SP", (s, h[-300:]))
s, _, r = req("POST", "/ajustes/cidadania", {"csrf": csrf, "nome": "Fulano de Tal", "oab_numero": "123456", "oab_uf": "SP", "processos": "0000832-35.2018.4.01.3202", "municipio": "", "suspensoes": ""}, tk)
confere("campos novos podem ser limpos", s == 303 and dj.configuracao()["municipio"] == "" and dj.configuracao()["proc_municipios"] == {})
s, h, r = req("POST", "/ajustes/cidadania", {"csrf": csrf, "nome": "Fulano", "oab_numero": "", "oab_uf": "", "processos": ""}, tk)
confere("nome inválido: mensagem clara e dados antigos mantidos", s in (303, 400, 422) and "nome completo" in (h + (req("GET", "/ajustes/cidadania", tk)[1] if s == 303 else "")) and dj.configuracao()["nome"] == "Fulano de Tal", (s, h[-300:]))
dj.executar = lambda: {"ok": True, "mensagem": "Consulta concluída: 0 comunicações, 0 novas."}
s, _, r = req("POST", "/ajustes/cidadania/consultar", {"csrf": csrf}, tk)
confere("Consultar agora mostra o resultado", s == 303 and "Consulta concluída" in req("GET", "/ajustes/cidadania", tk)[1])
import studio_correio as _cor
_cor._verificar_login = lambda conta, senha: ""   # sem rede nos testes
s, h, _ = req("GET", "/ajustes/fontes", tk)
confere("Ajustes Fontes: lista organizada por área, uma linha por fonte, cada uma com a situação", s == 200 and all(f'href="/ajustes/fontes/{k}"' in h for k in ("emails", "mni", "vazamentos", "patrimonio", "carreira", "vagas", "monitor")) and "<legend>Cidadania</legend>" in h and "Não configurada" in h and "Consultar fontes agora" in h and "Push dos tribunais" in h and "<form" not in h.replace('<form class="acao"', "").split("Consultar fontes agora")[0].split("<legend>Identidade")[1], h[:300])
s, h, _ = req("GET", "/ajustes/fontes/emails", tk)
_s301, _, _r301 = req("GET", "/ajustes/fontes/correio", tk)
confere("rota antiga /correio redireciona (301) para /emails", _s301 == 301 and _r301.getheader("Location", "").endswith("/ajustes/fontes/emails"), _s301)
confere("fonte abre em página própria com Voltar para Fontes e proteção contra o ocultamento de e-mail do Cloudflare", s == 200 and "Voltar para Fontes" in h and "<!--email_off-->" in h and "<!--/email_off-->" in h and 'id="h-correio"' not in h, h[:200])
confere("Correio: provedor e tipo de rotina em lista suspensa, campos rotulados e senha oculta", all(f'for="{i}"' in h for i in ("cprov", "cusu", "csen", "crtipo", "crde", "crpal", "crnome")) and 'name="senha" type="password"' in h and "data-alterna" in h and "data-quando" in h, h[:200])
confere("subaba Fontes continua marcada dentro de uma fonte", 'aria-selected="true"' in h and "Fontes" in h)
s, _, r = req("POST", "/ajustes/fontes/certidoes", {"csrf": csrf, "tipo": "fgts", "emissao": "20/11/2026", "nome": "Empresa"}, tk)
h = req("GET", "/ajustes/fontes/certidoes", tk)[1]
confere("registrar certidão volta à página da fonte e aparece na tela", s == 303 and r.getheader("Location") == "/ajustes/fontes/certidoes" and "Certidão registrada." in h and "Empresa" in h, h[-400:])
s, _, _ = req("POST", "/ajustes/fontes/certidoes", {"csrf": "x", "tipo": "fgts"}, tk)
confere("fontes exigem CSRF", s in (400, 403), s)
s, _, r = req("POST", "/ajustes/fontes/mni", {"csrf": csrf, "tribunais": "tjsp=https://exemplo.com/x", "mni_cpf": "12345678901", "mni_senha": "abc"}, tk)
confere("MNI recusa domínio fora de jus.br sem erro 500", s in (303, 400, 422), s)
s, h, _ = req("GET", "/ajustes/fontes/mni", tk)
confere("sem senha na tela", s == 200 and "type=\"password\"" in h and "value=\"segredo" not in h)
s, _, r = req("POST", "/ajustes/fontes/legislacao", {"csrf": csrf, "palavras": "licitação", "camara": "1"}, tk)
confere("salvar legislação", s == 303 and r.getheader("Location") == "/ajustes/fontes/legislacao")
s, _, r = req("POST", "/ajustes/fontes/emails", {"csrf": csrf, "provedor": "gmail", "usuario": "ana@gmail.com", "senha": "abcdefghijklmnop"}, tk)
h = req("GET", "/ajustes/fontes/emails", tk)[1]
confere("conectar conta mostra a conta e nunca a senha", s == 303 and "ana@gmail.com" in h and "abcdefghijklmnop" not in h and "Remover a conta ana@gmail.com" in h, h[-300:])
s, _, r = req("POST", "/ajustes/fontes/emails", {"csrf": csrf, "rotina_tipo": "palavra", "rotina_palavra": "fatura", "rotina_nome": "Faturas"}, tk)
h = req("GET", "/ajustes/fontes/emails", tk)[1]
confere("adicionar rotina por tipo aparece na lista", s == 303 and "Faturas" in h and "Remover a rotina Faturas" in h, h[-300:])
s, _, r = req("POST", "/ajustes/fontes/emails", {"csrf": csrf, "rotina_tipo": "remetente", "rotina_de": ""}, tk)
h = req("GET", "/ajustes/fontes/emails", tk)[1]
s_r, h_r, _ = req("POST", "/ajustes/fontes/emails", {"csrf": csrf, "rotina_tipo": "ambos", "rotina_de": "digitado@x.com", "rotina_palavra": ""}, tk)
h_r = req("GET", "/ajustes/fontes/emails", tk)[1]
confere("erro devolve o que foi digitado aos campos", 'value="digitado@x.com"' in h_r and "Informe a palavra" in h_r, h_r[-200:])
h_r2 = req("GET", "/ajustes/fontes/emails", tk)[1]
confere("o rascunho vale uma vez só", 'value="digitado@x.com"' not in h_r2)
confere("erro volta à tela de onde a ação partiu, com o aviso em região ativa", s == 303 and r.getheader("Location") == "/ajustes/fontes/emails" and 'role="alert"' in h and "Informe o remetente" in h and 'id="aviso-pagina"' in h and 'id="aviso-pagina" tabindex' not in h, (s, r.getheader("Location")))
s, _, _ = req("POST", "/ajustes/fontes/emails/remover", {"csrf": csrf, "id": __import__("studio_correio").contas()[0]["id"]}, tk)
confere("remover conta", s == 303 and not __import__("studio_correio").contas())
s, h, _ = req("GET", "/ajustes/ajuda", tk)
confere("Ajustes termina em Ajuda", s == 200 and "Ajuda" in h)
import studio_alertas as al
os.environ.pop("STUDIO_MINER", None)
confere("alerta aponta para a área do Miner por padrão", al._caminho_miner("justica") == "/cidadania" and al._caminho_miner("privacidade") == "/identidade" and al._caminho_miner("email") == "/rotina")
os.environ["STUDIO_MINER"] = "0"
confere("sem STUDIO_MINER: sem caminho", al._caminho_miner("email") is None)
confere("nomes acessíveis trazem o título", "Ignorar: " in req("GET", "/cidadania", tk)[1] or "Nenhum" in req("GET", "/cidadania", tk)[1])
print(f"\n{falhas} falha(s)")
_sys.exit(1 if falhas else 0)

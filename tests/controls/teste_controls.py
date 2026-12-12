#!/usr/bin/env python3
"""Testa o Controls: login só do dono, CSRF, terminal persistente, cópia das últimas saídas, auditoria e acessibilidade da página."""
import os as _os, tempfile as _tf
_os.environ.setdefault("STUDIO_HOME", _tf.mkdtemp(prefix="studio_home_test_"))   # nunca grava nos dados reais, nem rodando o teste direto
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="controls_"))
os.environ.update({"STUDIO_CONTROLS_SHELL": "/bin/bash", "STUDIO_CONTROLS_RC": "0", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
sys.path.insert(0, str(RAIZ))
import studio_web_base as hc  # noqa: E402
import studio_controls as hcx  # noqa: E402

hcx.AUDITORIA = TMP / "logs" / "controls_audit.log"
falhas = 0


def confere(nome, ok, detalhe=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome)
    if not ok:
        falhas += 1
        print("     " + str(detalhe)[:700])


SENHA, SEGREDO = "senha-de-teste-forte", "JBSWY3DPEHPK3PXP"
hc.SENHA_HASH = hc.hash_senha(SENHA, iteracoes=100_000)
hc.TOTP_SEGREDO = SEGREDO

srv = ThreadingHTTPServer(("127.0.0.1", 0), hcx.Painel)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORTA = srv.server_address[1]


def req(metodo, rota, corpo=None, cookie="", host="localhost", extra=None):
    c = http.client.HTTPConnection("127.0.0.1", PORTA, timeout=30)
    cab = {"Host": host}
    if cookie:
        cab["Cookie"] = f"{hc.COOKIE}={cookie}"
    cab.update(extra or {})
    dados = None
    if corpo is not None:
        dados = urllib.parse.urlencode(corpo, doseq=True).encode()
        cab["Content-Type"] = "application/x-www-form-urlencoded"
    c.request(metodo, rota, body=dados, headers=cab)
    r = c.getresponse()
    return r.status, r.read().decode("utf-8", "replace"), r


# --- host, login
confere("/saude responde sem login", req("GET", "/saude")[:2] == (200, "ok"))
confere("host fora da lista: 421", req("GET", "/", host="evil.example")[0] == 421)
s, _, r = req("GET", "/terminal")
confere("sem sessão vai para a entrada", s == 303 and r.getheader("Location") == "/entrar")
s, corpo, _ = req("GET", "/entrar")
confere("entrada: campos com label", s == 200 and 'for="senha"' in corpo and 'for="codigo"' in corpo and corpo.count("<h1") == 1)
s, corpo, _ = req("POST", "/entrar", {"senha": "errada", "codigo": "000000"})
confere("senha errada: 401", s == 401)
token = hc.nova_sessao()[0]
sess = hc.sessao_valida(token, "controls")
CSRF = sess["csrf"]

# --- só o dono
convidado = hc.nova_sessao("controls")[0]
s, _, r = req("GET", "/terminal", cookie=convidado)
confere("sessão de convidado (escopo controls) é recusada", s == 303 and r.getheader("Location") == "/entrar")
s, _, _ = req("POST", "/terminal/executar", {"comando": "echo oi", "csrf": "x"}, cookie=convidado, extra={"X-Studio-Ajax": "1"})
confere("convidado não executa comando", s == 401)

# --- páginas
s, corpo, r = req("GET", "/terminal", cookie=token)
csp = r.getheader("Content-Security-Policy") or ""
nonce = re.search(r"nonce-([\w-]+)", csp)
confere("terminal: um só h1, campo único com rótulo, região de aviso", s == 200 and corpo.count("<h1") == 1 and 'for="terminal"' in corpo and '<textarea class="terminal" id="terminal"' in corpo and 'role="alert"' in corpo, corpo[:300])
confere("terminal: sem campo separado de resposta; lista de atalhos presente", "Resposta ao programa" not in corpo and 'id="h-atalhos"' in corpo and "Option+Shift+C" in corpo and "Ctrl+C" in corpo and "Ctrl+L" in corpo)
confere("terminal: script só com nonce, sem manipulador inline", bool(nonce) and f'<script nonce="{nonce.group(1)}">' in corpo and " onclick=" not in corpo and "javascript:" not in corpo)
confere("terminal: botões de copiar a última e as últimas N", "Copiar a última saída" in corpo and 'id="qtd"' in corpo and 'for="qtd"' in corpo and "Copiar as últimas saídas" in corpo)
confere("terminal: pular para o conteúdo e lang pt-BR", 'href="#principal"' in corpo and 'lang="pt-BR"' in corpo)

# --- CSRF e origem
s, corpo, _ = req("POST", "/terminal/executar", {"comando": "echo oi", "csrf": "errado"}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("CSRF errado: 403 e nada executa", s == 403 and "recusado" in corpo)
s, _, _ = req("POST", "/terminal/executar", {"comando": "echo oi", "csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1", "Origin": "https://evil.example"})
confere("Origin de outro site: 403", s == 403)


def exec_(cmd, espera=15):
    s, corpo, _ = req("POST", "/terminal/executar", {"comando": cmd, "csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1"})
    n = json.loads(corpo).get("n") if s == 200 else None
    fim = time.time() + espera
    while time.time() < fim:
        st = json.loads(req("GET", "/terminal/estado?desde=0", cookie=token, extra={"X-Studio-Ajax": "1"})[1])
        if not st["rodando"]:
            return n, st
        time.sleep(0.2)
    return n, st


# --- terminal persistente
n1, st = exec_("cd /usr && export HD_TESTE=42 && pwd")
b1 = next(b for b in st["blocos"] if b["n"] == n1)
confere("executa e mostra a saída", b1["estado"] == "concluido" and b1["codigo"] == 0 and "/usr" in b1["saida"])
n2, st = exec_("echo $HD_TESTE; pwd")
b2 = next(b for b in st["blocos"] if b["n"] == n2)
confere("pasta e variável continuam entre comandos", "42" in b2["saida"] and "/usr" in b2["saida"] and st["pasta"] == "/usr", b2["saida"])
n3, st = exec_("echo errado; exit_code_test() { return 3; }; exit_code_test")
b3 = next(b for b in st["blocos"] if b["n"] == n3)
confere("código de saída aparece no campo, no aviso e no JSON", b3["codigo"] == 3 and "[código 3, em" in st["texto"] and "Código 3" in b3["aviso"], st["texto"][-200:])
n4, st = exec_("printf '\\033[31mverm\\033[0m <script>alert(1)</script>\\n'")
b4 = next(b for b in st["blocos"] if b["n"] == n4)
s_, pag, _ = req("GET", "/terminal", cookie=token)
confere("sem códigos de cor; HTML escapado na página", "\x1b" not in b4["saida"] and "verm" in b4["saida"] and "&lt;script&gt;alert(1)" in pag and "<script>alert(1)" not in pag, b4["saida"])
confere("campo: só o último comando, com prompt, saída e situação", st["texto"].startswith("usr% printf") and "% cd /usr" not in st["texto"] and "% echo $HD_TESTE" not in st["texto"] and st["prompt"] == "usr%" and st["texto"].endswith("\n\n") and st["texto"][st["inicio_ultima"]:].startswith("verm"), st["texto"])
confere("histórico à parte traz os comandos anteriores ao último, do mais antigo ao mais novo", st["historico"].index("% cd /usr") < st["historico"].index("usr% echo $HD_TESTE") and "printf" not in st["historico"] and st["n_hist"] == 3, st["historico"][-300:])
st_h = json.loads(req("GET", f"/terminal/estado?desde=0&h={st['n_hist']}", cookie=token, extra={"X-Studio-Ajax": "1"})[1])
confere("histórico só vai quando mudou (h igual: não manda de novo)", st_h["historico"] is None and st_h["n_hist"] == st["n_hist"])
confere("a página traz o histórico ACIMA do terminal, sem verificação de ortografia e com foco automático no terminal",
        pag.index('id="historico"') < pag.index('id="terminal"') and 'id="historico" aria-readonly="true"' in pag and '<label for="historico">Histórico</label>' in pag and '<label for="terminal">Terminal</label>' in pag and "readonly" not in pag.split('id="historico"')[1].split(">")[0].replace("aria-readonly", "") and 'spellcheck="false" autofocus' in pag, pag[pag.index('id="historico"') - 60:pag.index('id="historico"') + 200])
confere("aviso curto traz a saída; histórico de comandos no JSON", "Saída: verm" in b4["aviso"] and any("printf" in c for c in st["comandos"]), b4["aviso"])

# --- completar com Tab
import tempfile as _tf  # noqa: E402
dc = Path(_tf.mkdtemp(prefix="comp_"))
(dc / "sub dir").mkdir()
(dc / "pasta").mkdir()
for nome in ("alfa.txt", "alfabeto.txt", "beta.txt", ".oculto"):
    (dc / nome).write_text("")
r1 = hcx.completar(str(dc), "cat be")
confere("Tab: um só arquivo completa com espaço", r1["palavra_nova"] == "beta.txt " and r1["inicio"] == 4, r1)
r2 = hcx.completar(str(dc), "cat alf")
confere("Tab: vários completam o prefixo comum e listam as opções", r2["palavra_nova"] == "alfa" and r2["opcoes"] == ["alfa.txt", "alfabeto.txt"], r2)
r3 = hcx.completar(str(dc), "ls pa")
confere("Tab: pasta completa com barra, sem espaço", r3["palavra_nova"] == "pasta/", r3)
r4 = hcx.completar(str(dc), "ls sub")
confere("Tab: espaço no nome é escapado", r4["palavra_nova"] == "sub\\ dir/", r4)
confere("Tab: arquivo oculto só aparece se a palavra começar com ponto", ".oculto" not in hcx.completar(str(dc), "cat ")["opcoes"] and ".oculto" in hcx.completar(str(dc), "cat .")["opcoes"])
r5 = hcx.completar(str(dc), "ec")  # o Mac tem outros programas que começam com "ec" (ecperf no Homebrew): basta o echo estar entre as opções
confere("Tab: primeira palavra completa comando", "echo" in r5["opcoes"] and r5["inicio"] == 0 and r5["palavra_nova"] in ("echo ", "ec"), r5)
_h = Path(_tf.mkdtemp(prefix="home_")); (_h / "heimdall-ai").mkdir(); (_h / "heimfile").write_text("x")
_ant = os.environ.get("HOME"); os.environ["HOME"] = str(_h)
rcd = hcx.completar(str(dc), "cd heim")
confere("Tab: cd heim (sem pasta parecida na atual) completa pela pasta pessoal, só pastas", rcd["palavra_nova"] == "~/heimdall-ai/" and rcd["inicio"] == 3 and rcd["opcoes"] == ["heimdall-ai/"], rcd)
confere("Tab: cd só oferece pastas", hcx.completar(str(dc), "cd sub")["palavra_nova"] == "sub\\ dir/" and "beta.txt" not in hcx.completar(str(dc), "cd ")["opcoes"])
if _ant is None: os.environ.pop("HOME")
else: os.environ["HOME"] = _ant
confere("duração: número colado no s, sem fração quando zero", [hcx.duracao(x) for x in (0, 0.004, 0.3, 12.3, 37.21, 65.4)] == ["0s", "0s", "0,3s", "12,3s", "37,21s", "1min e 5,4s"], [hcx.duracao(x) for x in (0, 0.004, 0.3, 12.3, 37.21, 65.4)])
import studio_shell as _hs  # noqa: E402
confere("eco da linha digitada sai da saída; saída parecida fica", _hs._sem_eco("cd ../", "cd ../\nok") == "ok" and _hs._sem_eco("ls", "a\nls") == "a\nls" and _hs._sem_eco("echo oi", "oi") == "oi")
confere("histórico sem linha em branco no fim", not st["historico"].endswith("\n"), repr(st["historico"][-20:]))
confere("Tab: nada que combine devolve lista vazia", hcx.completar(str(dc), "cat zzz")["opcoes"] == [])
confere("Tab: depois de ; volta a completar comando", hcx.completar(str(dc), "ls; ech")["palavra_nova"] == "echo ")
s_, corpo_, _ = req("GET", "/terminal/completar?linha=" + urllib.parse.quote("ls /us"), cookie=token, extra={"X-Studio-Ajax": "1"})
confere("Tab pelo servidor: exige sessão e responde JSON", s_ == 200 and "/usr/" in json.loads(corpo_)["palavra_nova"] and req("GET", "/terminal/completar?linha=ls", extra={"X-Studio-Ajax": "1"})[0] == 401, corpo_)

# --- cópia
s, t, _ = req("GET", "/terminal/texto?ultimos=1", cookie=token)
confere("copiar a última saída: comando e saída", s == 200 and t.startswith("$ printf") and "verm" in t and "alert(1)" in t, t)
s, t, _ = req("GET", "/terminal/texto?ultimos=2&comando=0", cookie=token)
confere("copiar as últimas 2 sem o comando", "$ " not in t and "verm" in t and "[concluido, código 3]" in t, t)
s, t, _ = req("GET", f"/terminal/texto?bloco={n2}", cookie=token)
confere("copiar um bloco específico", "$ echo $HD_TESTE" in t and "42" in t and "verm" not in t, t)
s, t, _ = req("GET", "/terminal/texto?ultimos=999", cookie=token)
confere("pedido grande de saídas é limitado, não quebra", s == 200 and "/usr" in t)

n_longo, st_l = exec_("seq 1 40")
bl = next(b for b in st_l["blocos"] if b["n"] == n_longo)
confere("aviso de saída longa traz a saída inteira", "Saída: 1\n2\n3" in bl["aviso"] and bl["aviso"].rstrip().endswith("40"), bl["aviso"][-60:])

# --- programa que pergunta, e interrupção
s, corpo, _ = req("POST", "/terminal/executar", {"comando": 'read -p "nome? " x; echo ola $x', "csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1"})
n5 = json.loads(corpo)["n"]
time.sleep(0.6)
s, corpo, _ = req("POST", "/terminal/entrada", {"texto": "Ana", "csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("resposta a um programa em execução", s == 200)
fim = time.time() + 10
while time.time() < fim and hcx.obter_shell().rodando():
    time.sleep(0.2)
confere("o programa recebeu a resposta", "ola Ana" in hcx.obter_shell().bloco(n5).saida, hcx.obter_shell().bloco(n5).saida)
s, corpo, _ = req("POST", "/terminal/executar", {"comando": "sleep 60", "csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1"})
n6 = json.loads(corpo)["n"]
s, corpo, _ = req("POST", "/terminal/executar", {"comando": "echo outro", "csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("não aceita segundo comando enquanto um roda", s == 409 and "em execução" in corpo, corpo)
time.sleep(0.3)
s, corpo, _ = req("POST", "/terminal/interromper", {"csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1"})
hcx.obter_shell().esperar(10)
confere("interromper (Ctrl+C)", json.loads(corpo)["ok"] and hcx.obter_shell().bloco(n6).estado == "interrompido")

# --- serviços (rádios) e manutenção (ações)
import studio_servicos as hsv  # noqa: E402
import studio_kuma as hku  # noqa: E402
hku.monitores = lambda: ([{"id": 7, "nome": "Lab (8010)", "status": "no ar"}], "")
chamadas = []
hsv.aplicar = lambda sid, lig: (chamadas.append((sid, lig)) or (True, f"{sid} ok"))
hku.pausar_ou_retomar = lambda mid, pausar: ""
estado_falso = {"lab": True, "news": False}
hsv.no_ar = lambda sv: estado_falso.get(sv["id"], True)
s, corpo, _ = req("GET", "/servicos", cookie=token)
confere("serviços: duas chaves (role=switch) por serviço, ligar e avisar, com estado e sem botão Aplicar", s == 200 and corpo.count('role="switch"') == 2 * len(hsv.catalogo()) and corpo.count("data-aviso=") == len(hsv.catalogo())
        and 'aria-checked="true"' in corpo and 'aria-checked="false"' in corpo and "Kuma: no ar" in corpo and "Aplicar" not in corpo and corpo.count("<h1") == 1 and 'role="status"' in corpo)
confere("serviços: lista em grupos Produtos e Serviços, com a chave Avisar se sair do ar e nome acessível",
        "<legend>Produtos</legend>" in corpo and "<legend>Serviços</legend>" in corpo and corpo.index("<legend>Produtos</legend>") < corpo.index('data-servico="finance"') < corpo.index("<legend>Serviços</legend>") < corpo.index('data-servico="docling"')
        and 'aria-label="Avisar se sair do ar: Docling"' in corpo and 'id="av-docling" data-aviso="docling" aria-checked="false"' in corpo and 'id="av-finance" data-aviso="finance" aria-checked="true"' in corpo)
confere("serviços: o próprio Controls não é desligável", "Controls" not in "".join(x["nome"] for x in hsv.catalogo()))
confere("abas: tablist, tab com aria-selected, painel e atalho",
        'role="tablist"' in corpo and corpo.split('data-nivel="2"')[0].count('role="tab"') == 5 and 'aria-selected="true"' in corpo and 'aria-label="Seções de Serviços"' in corpo and ">Manutenção</a>" in corpo and 'role="tabpanel"' in corpo and "Alt+Shift" not in corpo)
confere("Ajustes é botão no topo e não aba", ">Ajustes</button>" in corpo and "Ajustes</a>" not in corpo.split("<main")[0])
s_aj, c_aj, _ = req("GET", "/ajustes", cookie=token)
confere("tela de Ajustes: sem abas de cima, sem Voltar no topo (o Voltar fica no rodapé) e as subabas Variáveis e Suporte", s_aj == 200 and c_aj.count('role="tablist"') == 1
        and 'aria-label="Seções dos Ajustes"' in c_aj and "Voltar ao Controls" not in c_aj and 'href="#topo"' in c_aj and 'aria-current="true">Ajustes' in c_aj and ">Suporte</a>" in c_aj and ">Ajuda</a>" not in c_aj and c_aj.count("<h1") == 1)
s_ah, c_ah, _ = req("GET", "/suporte", cookie=token)
confere("subaba Suporte do Controls: perguntas do Controls e a caixa de mensagens dos usuários, Ajustes marcado no topo",
        s_ah == 200 and "/suporte/mensagens" in c_ah and "Mensagens dos usuários" in c_ah and "Falar com o suporte" not in c_ah and 'aria-current="true">Ajustes' in c_ah
        and 'aria-selected="true" tabindex="0" aria-controls="painel-subaba">Suporte</a>' in c_ah and c_ah.count("<h1") == 1, c_ah[:600])
s_ra, _, r_ra = req("GET", "/ajuda", cookie=token)
confere("rota antiga /ajuda redireciona (301) para /suporte", s_ra == 301 and r_ra.getheader("Location") == "/suporte")
confere("abas: o Terminal carrega a página inteira (data-completa)", corpo.count(" data-completa>") == 1)
confere("abas e chaves: os scripts vão com nonce", "ArrowRight" in corpo and "/servicos/alternar" in corpo and "nonce=" in corpo)
# --- aba Monitor: consumo da Cloudflare (sem rede: a consulta é trocada por uma resposta pronta) ---------------------
import studio_cfmonitor as hcm  # noqa: E402
_orig_consultar = hcm.consultar
hcm.consultar = lambda dias=30, **k: hcm._resumir([{"count": 3, "sum": {"cost": 0.0042, "tokensIn": 1200, "tokensOut": 800, "erroredRequests": 1, "cachedRequests": 0},
                                                   "dimensions": {"model": "@cf/openai/gpt-oss-120b", "date": "2026-11-21"}}], dias)
s, corpo, _ = req("GET", "/monitor?dias=7", cookie=token)
confere("monitor: resumo, tabelas com caption e scope, período atual marcado e um só h1",
        s == 200 and "Consumo de IA na nuvem" in corpo and "<caption>Consumo por modelo</caption>" in corpo and 'scope="row">@cf/openai/gpt-oss-120b' in corpo
        and "US$ 0.0042" in corpo and 'aria-current="page">7 dias' in corpo and corpo.count("<h1") == 1, [c for c in ("<caption>Consumo por modelo</caption>", 'scope="row">@cf/openai/gpt-oss-120b', "US$ 0.0042", 'aria-current="page">7 dias') if c not in corpo])
confere("monitor: é a subaba Consumo de IA dentro da aba Nuvem, sem aba Monitor própria",
        'data-nivel="2"' in corpo and 'aria-selected="true" tabindex="0" aria-controls="painel-subaba">Consumo de IA</a>' in corpo and ">Monitor</a>" not in corpo
        and 'aria-selected="true"' in corpo.split('data-nivel="2"')[0].split(">Nuvem<")[0][-200:], corpo[:1500])
hcm.consultar = lambda dias=30, **k: {"ok": False, "erro": "O token não tem permissão de ler análises."}
s, corpo, _ = req("GET", "/monitor", cookie=token)
confere("monitor: sem permissão, mostra o aviso com role=alert e nenhum valor inventado", s == 200 and 'role="alert"' in corpo and "permissão de ler análises" in corpo and "<caption>" not in corpo)
hcm.consultar = _orig_consultar

# --- aba Nuvem: continuidade, cópia, limites de gasto (sem rede: tudo trocado por respostas prontas) ---------------------
import studio_nuvempainel as hnp  # noqa: E402
_orig_estado, _orig_ligar, _orig_enviar = hnp.estado, hnp.ligar, hnp.enviar_agora
hnp.estado = lambda **k: {"ligado": True, "senha": True, "painel": hnp.PAINEL_NUVEM, "teto": 15.0,
                          "copia": {"ok": True, "quando": "2026-11-23T23:28:34+00:00", "arquivos": ["db/a.db", "db/b.db"]},
                          "gastos": {"ok": True, "itens": [{"produto": "Durable Objects (contêiner)", "acao": "Bloqueio", "limite": 5.0, "situacao": "below_limit"}]},
                          "avisos": {"ok": True, "itens": [{"quando": "2026-11-23T21:00:00+00:00", "nome": "Origem fora", "tipo": "t", "texto": "O túnel caiu"}]},
                          "consumo": {"ok": True, "total": 6.75, "teto": 15.0, "itens": [{"servico": "Workers Standard", "custo": 5.0}, {"servico": "Containers", "custo": 1.75}]}}
s, corpo, _ = req("GET", "/nuvem", cookie=token)
confere("nuvem: estado, cópia, tabela de limites com caption e scope e um só h1",
        s == 200 and "Continuidade: <strong>ligada</strong>" in corpo and "(2 bancos)" in corpo and "<caption>Limites de gasto" in corpo and 'scope="row">Durable Objects' in corpo
        and "US$ 5,00" in corpo and "abaixo do limite" in corpo and "US$ 15 por mês" in corpo and corpo.count("<h1") == 1 and 'role="status"' in corpo, corpo[:300])
confere("nuvem: consumo do mês com total, teto e tabela", "Total no mês: <strong>US$ 6,75</strong> de um teto de US$ 15,00" in corpo and "<caption>Consumo faturável do mês por serviço" in corpo and 'scope="row">Containers' in corpo and "perto do teto" not in corpo)
confere("nuvem: avisos da Cloudflare em tabela com caption e scope", "<caption>Últimos avisos enviados pela Cloudflare" in corpo and "Origem fora" in corpo and "O túnel caiu" in corpo)
confere("nuvem: aparece como aba e com o link da página de controle na nuvem", 'role="tab"' in corpo and ">Nuvem<" in corpo and "controls.studiolibre.io/continuidade" in corpo)
gravado = []
hnp.ligar = lambda v: (gravado.append(v), "")[1]
hnp.enviar_agora = lambda: {"ok": True, "enviados": ["db/a.db"], "iguais": ["db/b.db"]}
s, _, _ = req("POST", "/nuvem/acao", {"acao": "desligar", "csrf": "errado"}, cookie=token)
confere("nuvem: ação sem CSRF válido é recusada", s == 403 and gravado == [])
s, _, _ = req("POST", "/nuvem/acao", {"acao": "desligar", "csrf": CSRF}, cookie=token)
confere("nuvem: desligar grava o interruptor", s in (302, 303) and gravado == [False])
s, _, _ = req("POST", "/nuvem/acao", {"acao": "enviar", "csrf": CSRF}, cookie=token)
s2, corpo2, _ = req("GET", "/nuvem", cookie=token)
confere("nuvem: enviar cópia mostra o resultado", s in (302, 303) and "Cópia enviada: 1 bancos" in corpo2, corpo2[-400:])
hnp.estado = lambda **k: {"ligado": False, "senha": False, "painel": hnp.PAINEL_NUVEM, "teto": 15.0, "copia": {"ok": False, "erro": "A senha da continuidade ainda não foi criada."},
                          "gastos": {"ok": False, "erro": "O token não tem a permissão Faturamento (leitura)."}}
s, corpo, _ = req("GET", "/nuvem", cookie=token)
confere("nuvem: sem configuração, mostra os motivos sem inventar valores", s == 200 and "desligada" in corpo and "senha da continuidade" in corpo and "Faturamento" in corpo and "<caption>Limites" not in corpo)
hnp.estado, hnp.ligar, hnp.enviar_agora = _orig_estado, _orig_ligar, _orig_enviar
s, corpo, _ = req("GET", "/monitor", cookie=None)
confere("monitor: exige login", s in (302, 303, 401, 403) or "Entrar" in corpo or "senha" in corpo.lower())

s, corpo, _ = req("POST", "/servicos/alternar", {"csrf": CSRF, "id": "lab", "estado": "off"}, cookie=token, extra={"X-Studio-Ajax": "1"})
d = json.loads(corpo)
confere("alternar: liga ou desliga o serviço escolhido e devolve o estado", s == 200 and chamadas == [("lab", False)] and d["ok"] and "Monitor do Kuma pausado" in d["mensagem"] and "situacao" in d, corpo)
s, corpo, _ = req("POST", "/servicos/alternar", {"csrf": CSRF, "id": "inventado", "estado": "on"}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("alternar: serviço desconhecido é recusado", s == 409, corpo)
s, corpo, _ = req("POST", "/servicos/alternar", {"csrf": "errado", "id": "lab", "estado": "off"}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("alternar sem o token de segurança é recusado, com o motivo", s == 403 and "token" in corpo, corpo)
import studio_config as hcf  # noqa: E402
import tempfile as _tf  # noqa: E402
hcf.ARQUIVO = Path(_tf.mkdtemp()) / ".env"
hcf.ARQUIVO.write_text("STUDIO_TESTE='um'\n", encoding="utf-8")
s, corpo, _ = req("GET", "/ajustes", cookie=token)
confere("configurações: lista o que está no .env, com o valor inteiro, e as opções do código", s == 200 and "STUDIO_TESTE" in corpo and 'value="um"' in corpo
        and "<details" in corpo and "Definidas" in corpo and "Sem valor" in corpo and "Controls: " in corpo and corpo.count("<h1") == 1 and 'type="search"' in corpo, corpo[:200])
import re as _re
_tit = _re.findall(r"<summary>([^<]*)</summary>", corpo)
_nom = [t.split(":")[0] for t in _tit]
confere("configurações: nenhum grupo repetido e opções com explicação ligada ao campo", len(_nom) == len(set(_nom)) and 'aria-describedby="desc-' in corpo and "Porta em que o serviço escuta" in corpo, str(_nom))
confere("configurações: cada campo tem label", corpo.count("<label") >= corpo.count('type="text"') - 1)
confere("configurações: segredos vêm ocultos com botão Mostrar; há rodapé com Voltar e Recarregar desabilitado",
        'type="password"' in corpo and 'data-mostrar="cfg-' in corpo and 'href="#topo" tabindex="0">Voltar ao início<' in corpo and 'id="topo"' in corpo and "Recarregar StudioLibre</button>" in corpo and 'id="recarregar"' in corpo and " disabled>" in corpo)
confere("configurações: opções com valor padrão vêm preenchidas e não há mais o botão de gravar padrões", 'value="8010"' in corpo and "Gravar valores padrão" not in corpo)
s, corpo, _ = req("POST", "/ajustes/salvar", {"csrf": CSRF, "nome": "STUDIO_TESTE", "valor": "dois", "acao": "salvar"}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("salvar grava no .env e diz que vale depois de reiniciar", s == 200 and json.loads(corpo)["ok"] and "STUDIO_TESTE='dois'" in hcf.ARQUIVO.read_text() and "reiniciado" in corpo, corpo)
s, corpo, _ = req("POST", "/ajustes/salvar", {"csrf": CSRF, "nome": "STUDIO_TESTE", "valor": "a'b", "acao": "salvar"}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("valor com aspa simples é recusado com o motivo", not json.loads(corpo)["ok"] and "aspa" in corpo and "a'b" not in hcf.ARQUIVO.read_text())
s, corpo, _ = req("POST", "/ajustes/salvar", {"csrf": "errado", "nome": "STUDIO_TESTE", "valor": "x"}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("salvar sem o token de segurança é recusado", s == 403 and "dois" in hcf.ARQUIVO.read_text())
s, corpo, _ = req("POST", "/ajustes/salvar", {"csrf": CSRF, "nome": "STUDIO_TESTE", "acao": "remover"}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("remover tira do .env", json.loads(corpo)["ok"] and "STUDIO_TESTE" not in hcf.ARQUIVO.read_text())
# --- usuários
hcf.ARQUIVO.write_text("STUDIO_CFACCESS_EMAILS='dono@x.com'\n", encoding="utf-8")
s, corpo, _ = req("GET", "/usuarios", cookie=token)
confere("usuários: botão Adicionar usuário, grupos Donos, Convidados e Cloudflare; o dono tem campo de nome",
        s == 200 and "dono@x.com" in corpo and 'action="/usuarios/novo"' in corpo and ">Adicionar usuário<" in corpo and "<h1>Usuários</h1>" in corpo and "Cloudflare ainda não configurado" in corpo
        and 'for="usr-email"' not in corpo and 'name="nome"' in corpo and ">Salvar nome<" in corpo
        and all(f"<legend>{x}</legend>" in corpo for x in ("Donos", "Convidados", "Cloudflare Access")) and "Nenhum convidado. Use Adicionar usuário" in corpo, corpo[:100])
s, corpo, _ = req("GET", "/usuarios/novo", cookie=token)
confere("nova tela: campos Nome e E-mail rotulados, produtos liberáveis com Health e Finance, e Voltar para Usuários no fim",
        s == 200 and "<h1>Novo usuário</h1>" in corpo and 'for="usr-nome"' in corpo and 'for="usr-email"' in corpo and 'value="saude"' in corpo and 'value="finance"' in corpo and 'value="jogos"' in corpo
        and 'value="chat"' not in corpo and 'value="controls"' not in corpo and 'value="lab"' not in corpo and ">Voltar para Usuários<" in corpo and "<legend>Novo usuário</legend>" in corpo, corpo[:100])
s, corpo, r = req("POST", "/usuarios/salvar", {"csrf": CSRF, "novo": "1", "nome": "", "email": "ana@x.com", "servico": ["jogos"]}, cookie=token, extra={"Origin": "null"})
confere("novo usuário sem nome é recusado e nada é gravado", s == 303 and "ana@x.com" not in hcf.ARQUIVO.read_text(), hcf.ARQUIVO.read_text())
s, corpo, r = req("POST", "/usuarios/salvar", {"csrf": CSRF, "novo": "1", "nome": "Ana Souza", "email": "ana@x.com", "servico": ["jogos", "saude"]}, cookie=token, extra={"Origin": "null"})
confere("adicionar usuário grava e-mail, serviços e nome no .env", s == 303 and "STUDIO_CFACCESS_CONVIDADOS='ana@x.com=jogos+saude'" in hcf.ARQUIVO.read_text() and "STUDIO_CFACCESS_NOMES='ana@x.com=Ana Souza'" in hcf.ARQUIVO.read_text(), hcf.ARQUIVO.read_text())
# acesso automático: adicionar aplica na Cloudflare e envia o convite; editar só aplica; se a Cloudflare falhar, o convite não sai
import studio_convite as _cv0
_conv0, _sinc = [], []
_cv0.enviar = lambda em, quem=None: (_conv0.append(em) or True, "Convite enviado para " + em + ".")
_sinc_orig = hcx.usuarios.sincronizar
hcx.usuarios.sincronizar = lambda: (_sinc.append(1) or ["Health: feito."])
req("POST", "/usuarios/salvar", {"csrf": CSRF, "novo": "1", "nome": "Bia Lima", "email": "bia@x.com", "servico": ["saude"]}, cookie=token, extra={"Origin": "null"})
confere("adicionar usuário aplica o acesso na Cloudflare e envia o convite", _sinc == [1] and _conv0 == ["bia@x.com"], (_sinc, _conv0))
req("POST", "/usuarios/salvar", {"csrf": CSRF, "email": "bia@x.com", "servico": ["saude", "news"]}, cookie=token, extra={"Origin": "null"})
confere("mudar os acessos aplica na Cloudflare e não reenvia o convite", _sinc == [1, 1] and _conv0 == ["bia@x.com"], (_sinc, _conv0))
hcx.usuarios.sincronizar = lambda: ["Health: NÃO deu: a Cloudflare recusou (409)"]
req("POST", "/usuarios/salvar", {"csrf": CSRF, "novo": "1", "nome": "Caio Reis", "email": "caio@x.com", "servico": ["saude"]}, cookie=token, extra={"Origin": "null"})
confere("com falha na Cloudflare o convite não sai", _conv0 == ["bia@x.com"], _conv0)
hcx.usuarios.sincronizar = _sinc_orig
for em in ("bia@x.com", "caio@x.com"):
    hcx.usuarios.remover(em)
s, corpo, r = req("POST", "/usuarios/nome", {"csrf": CSRF, "email": "dono@x.com", "nome": "Maria"}, cookie=token, extra={"Origin": "null"})
confere("o dono também tem nome", s == 303 and "dono@x.com=Maria" in hcf.ARQUIVO.read_text(), hcf.ARQUIVO.read_text())
s, corpo, _ = req("GET", "/usuarios", cookie=token)
confere("o convidado aparece com nome, serviços marcados, Salvar acessos e Remover com confirmação; o aviso de mudança liga o Recarregar",
        "<legend>Acessos de Ana Souza (ana@x.com)</legend>" in corpo and 'value="saude" checked' in corpo and 'value="jogos" checked' in corpo and 'value="news" checked' not in corpo and 'aria-label="Salvar acessos de ana@x.com"' in corpo
        and '>Remover<' in corpo and "data-confirma=" in corpo and "Maria" in corpo and "data-mudou" in corpo)
enviados_convite = []
import studio_convite as _cv
_cv.enviar = lambda em, quem=None: (enviados_convite.append(em) or True, "Convite enviado para " + em + ".")
s, corpo, _ = req("GET", "/usuarios", cookie=token)
confere("cada convidado tem o botão Enviar convite por e-mail, com confirmação", ">Enviar convite por e-mail<" in corpo and "Authenticator" in corpo)
s, corpo, _ = req("POST", "/usuarios/convite", {"csrf": CSRF, "email": "ana@x.com"}, cookie=token, extra={"Origin": "null"})
confere("enviar convite pela web chama o envio e volta para Usuários", s == 303 and enviados_convite == ["ana@x.com"], (s, enviados_convite))
s, corpo, _ = req("POST", "/usuarios/salvar", {"csrf": CSRF, "email": "ana@x.com", "servico": ["news"]}, cookie=token, extra={"Origin": "null"})
confere("trocar os acessos: marcar e desmarcar serviços de um convidado existente", s == 303 and "STUDIO_CFACCESS_CONVIDADOS='ana@x.com=news'" in hcf.ARQUIVO.read_text(), hcf.ARQUIVO.read_text())
s, corpo, _ = req("POST", "/usuarios/salvar", {"csrf": CSRF, "email": "ana@x.com"}, cookie=token, extra={"Origin": "null"})
s2, c2, _ = req("GET", "/usuarios", cookie=token)
confere("desmarcar todos os serviços é recusado (para tirar tudo, use Remover)", "escolha pelo menos um serviço" in c2 and "ana@x.com=news" in hcf.ARQUIVO.read_text())
s, corpo, _ = req("POST", "/usuarios/remover", {"csrf": CSRF, "email": "dono@x.com"}, cookie=token, extra={"Origin": "null"})
s2, c2, _ = req("GET", "/usuarios", cookie=token)
confere("dono não é removido pela aba", "dono não se remove" in c2 and "dono@x.com" in hcf.ARQUIVO.read_text())
s, corpo, _ = req("POST", "/usuarios/salvar", {"csrf": "errado", "email": "zé@x.com", "servico": ["jogos"]}, cookie=token, extra={"Origin": "null"})
confere("sem o token de segurança é recusado", s == 403 and "zé@x.com" not in hcf.ARQUIVO.read_text())
s, corpo, _ = req("POST", "/usuarios/remover", {"csrf": CSRF, "email": "ana@x.com"}, cookie=token, extra={"Origin": "null"})
confere("remover tira do .env", s == 303 and "ana@x.com" not in hcf.ARQUIVO.read_text())
# Origin "null" (formulário comum com no-referrer), origem de fora e Sec-Fetch-Site
s, _, _ = req("POST", "/manutencao/acao", {"acao": "inventada", "csrf": CSRF}, cookie=token, extra={"Origin": "null"})
confere("formulário comum com Origin null passa (o token continua valendo)", s == 303)
s, _, _ = req("POST", "/manutencao/acao", {"acao": "inventada", "csrf": CSRF}, cookie=token, extra={"Origin": "https://mal.example"})
confere("Origin de outro site é recusado", s == 403)
s, _, _ = req("POST", "/manutencao/acao", {"acao": "inventada", "csrf": CSRF}, cookie=token, extra={"Origin": "null", "Sec-Fetch-Site": "cross-site"})
confere("Origin null vindo de outro site (Sec-Fetch-Site) é recusado", s == 403)
s, corpo, _ = req("POST", "/manutencao/acao", {"acao": "inventada", "csrf": "errado"}, cookie=token, extra={"Origin": "null"})
confere("Origin null com token errado continua recusado", s == 403)
s, corpo, _ = req("GET", "/", cookie=token)
confere("Resumo mostra a tabela de versões com legenda", '<caption>Versões do Mac, do Docker e dos serviços</caption>' in corpo and "Python do StudioLibre" in corpo and "studio doctor" not in corpo, corpo[-300:])
confere("a página inicial é o Resumo, primeira aba, com a situação dos serviços e a aba Ajustes", s == 200 and corpo.count('aria-selected="true"') == 1 and _re.search(r'aria-selected="true"[^>]*>Resumo|>Resumo</a>', corpo)
        and "serviços no ar" in corpo and 'href="/ajustes"' in corpo and "<h1>Resumo</h1>" in corpo, corpo[:100])
confere("menu Conta mostra o nome de quem entrou e tem o Sair", "<summary>Conta: Dono</summary>" in corpo and 'action="/sair"' in corpo and "senha e código" in corpo)
tk2, _ = hc.nova_sessao("*")
csrf2 = hc.sessao_valida(tk2, hcx.SERVICO)["csrf"]
s, _, r = req("POST", "/sair", {"csrf": csrf2}, cookie=tk2, extra={"Origin": "null"})
confere("Sair com Origin null encerra a sessão e volta ao login", s == 303 and r.getheader("Location") == "/entrar", str((s, r.getheader("Location"))))
s, _, _ = req("GET", "/", cookie=tk2)
confere("depois do Sair a sessão não vale mais", s in (303, 401))
s, corpo, _ = req("GET", "/", cookie=token)
confere("páginas marcadas para o Cloudflare não trocar e-mails por link (email_off)", "<!--email_off-->" in corpo and "<!--/email_off-->" in corpo)
s, corpo, _ = req("GET", "/manutencao", cookie=token)
confere("manutenção: botões de ação e um só h1", s == 200 and "Update e restart" in corpo and ">Start<" in corpo and ">Stop<" in corpo and "Exibir log" in corpo and corpo.count("<h1") == 1)
hsv.parar_tudo = lambda: [("Lab", True, "parado"), ("News", True, "parado")]
hsv.iniciar_tudo = lambda: (True, "subida iniciada")
s, _, r = req("POST", "/manutencao/acao", {"acao": "stop", "csrf": CSRF}, cookie=token)
s2, corpo, _ = req("GET", "/manutencao", cookie=token)
confere("Stop para tudo menos o painel e avisa", s == 303 and "Tudo parado, menos este painel" in corpo, corpo[:200])
s, _, r = req("POST", "/manutencao/acao", {"acao": "start", "csrf": CSRF}, cookie=token)
s2, corpo, _ = req("GET", "/manutencao", cookie=token)
confere("Start sobe o StudioLibre e avisa", s == 303 and "Subida iniciada" in corpo, corpo[:200])
confere("nomes dos serviços em inglês, sem mistura", not any(x in "".join(sv["nome"] for sv in hsv.catalogo()) for x in ("Notas", "Saúde", "Jogos", "Agente", "(")))
s, _, r = req("POST", "/manutencao/acao", {"acao": "inventada", "csrf": CSRF}, cookie=token)
confere("ação desconhecida não executa nada", s == 303)
s, _, r = req("POST", "/manutencao/acao", {"acao": "log", "servico": "mcp; rm -rf /", "csrf": CSRF}, cookie=token)
confere("serviço do log fora da lista é recusado", s == 303)
confere("a lista de ações não aceita comando livre", all(v[1].startswith(("studio ", "./subir.sh")) for v in hcx.ACOES.values()))

# --- limpar e reiniciar
s, _, _ = req("POST", "/terminal/limpar", {"csrf": CSRF}, cookie=token, extra={"X-Studio-Ajax": "1"})
confere("limpar a lista de saídas", s == 200 and not hcx.obter_shell().blocos)
s, _, _ = req("POST", "/terminal/reiniciar", {"csrf": CSRF}, cookie=token)
n7, st = exec_("echo ${HD_TESTE:-vazio}")
b7 = next(b for b in st["blocos"] if b["n"] == n7)
confere("reiniciar o shell abre um novo e limpo", "vazio" in b7["saida"], b7["saida"])

# --- Access exigido em endereço público
hcx.HOSTS_OK.add("controls.studiolibre.io")
import studio_cfaccess as cfa  # noqa: E402
orig_ativo = cfa.ativo
cfa.ativo = lambda: True
s, corpo, _ = req("GET", "/terminal", cookie=token, host="controls.studiolibre.io")
confere("endereço público com Access ligado e sem token do Access: 403", s == 403)
cfa.ativo = orig_ativo

# --- auditoria
log = hcx.AUDITORIA.read_text(encoding="utf-8")
confere("auditoria guarda o comando e não a saída", "HD_TESTE=42" in log and "ola Ana" not in log and "(texto não gravado)" in log and "verm" in log.replace("printf", "") , log[-400:])
confere("arquivo de auditoria só do dono", oct(hcx.AUDITORIA.stat().st_mode)[-3:] == "600")

# --- sair
s, _, r = req("POST", "/sair", {"csrf": CSRF}, cookie=token)
confere("sair encerra a sessão", s == 303 and "Max-Age=0" in (r.getheader("Set-Cookie") or ""))
hcx.obter_shell().encerrar()
print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
sys.exit(1 if falhas else 0)



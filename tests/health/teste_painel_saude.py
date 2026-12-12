#!/usr/bin/env python3
"""Testa o painel de saúde: login, páginas, somente leitura, host permitido, escape de HTML e estado dos dados."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import os
import random
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="painel_saude_"))
os.environ.update({"STUDIO_DB_DIR": str(TMP / "banco"), "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
sys.path.insert(0, str(RAIZ))
import studio_banco as banco  # noqa: E402
import studio_web_base as hc  # noqa: E402
import studio_painel_saude as ps  # noqa: E402
import studio_saude as hs  # noqa: E402

falhas = 0


def confere(nome, ok, detalhe=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome)
    if not ok:
        falhas += 1
        print("     " + str(detalhe)[:600])


SENHA, SEGREDO = "senha-de-teste-forte", "JBSWY3DPEHPK3PXP"
hc.SENHA_HASH = hc.hash_senha(SENHA, iteracoes=100_000)
hc.TOTP_SEGREDO = SEGREDO

hs._garantir_banco()
con = sqlite3.connect(banco.DB_PATH)
random.seed(3)
agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
for i in range(120):
    d = (datetime.now() - timedelta(days=i + 1)).strftime("%Y-%m-%d")   # o dado mais novo é de ontem
    s = random.gauss(400, 50)
    for m, v in (("sono_total", s), ("hrv", 30 + (s - 400) * .05 + random.gauss(0, 3)), ("fc_repouso", 64 + random.gauss(0, 2)), ("passos", max(500, random.gauss(6500, 2000))),
                 ("x:apple_exercise_time", max(0, random.gauss(25, 10)))):
        con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, unidade, atualizado) VALUES (?,?,?,?,?)", (d, m, v, "", agora))
con.commit()
con.close()

srv = ThreadingHTTPServer(("127.0.0.1", 0), ps.Painel)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORTA = srv.server_address[1]
BASE = f"http://127.0.0.1:{PORTA}"


class Sem303(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


abre = urllib.request.build_opener(Sem303).open


def pedir(caminho, cookie="", host=None, dados=None, ua=None):
    cab = {}
    if ua:
        cab["User-Agent"] = ua
    if cookie:
        cab["Cookie"] = cookie
    if host:
        cab["Host"] = host
    req = urllib.request.Request(BASE + caminho, data=dados, headers=cab)
    try:
        with abre(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8"), dict(r.headers)
    except urllib.error.HTTPError as ex:
        return ex.code, ex.read().decode("utf-8", "replace"), dict(ex.headers)


st, _, cab = pedir("/")
confere("sem login vai para /entrar", st == 303 and cab.get("Location") == "/entrar", (st, cab))
st, _, _ = pedir("/", host="outro.exemplo.test")
confere("host fora da lista é recusado", st == 421, st)
st, corpo, _ = pedir("/saude")
confere("/saude responde ok sem login", st == 200 and corpo == "ok", (st, corpo))
st, corpo, _ = pedir("/entrar", dados=urllib.parse.urlencode({"senha": "errada", "codigo": "000000"}).encode())
confere("login errado é recusado", st == 401 and "incorretos" in corpo, (st, corpo[:200]))

token, sess = hc.nova_sessao()
ck = f"{ps.COOKIE}={token}"
import studio_clinico as _cl
import urllib.parse as _up


def postar(rota, campos, cookie=ck, csrf=None):
    campos = dict(campos, csrf=sess["csrf"] if csrf is None else csrf)
    return pedir(rota, cookie, dados=_up.urlencode(campos).encode())


confere("estrutura: abas de cima agrupam por assunto (4) e Ajustes é botão", [n for _, n in ps.SECOES] == ["Resumo", "Medidas", "Prontuário", "Acompanhamento"] and ps.GRUPOS[-1][0] == "ajustes")
confere("Resumo em ordem de período: Hoje, Dia a dia, Semana, Tendências", [n for _, n in ps.GRUPOS[0][2]] == ["Hoje", "Dia a dia", "Semana", "Tendências"] and ps.localizar("/hoje")[1] == "/")
confere("estrutura: subaba nunca tem o nome da aba nem se repete", all(sub != g[1] for g in ps.GRUPOS for _, sub in g[2]) and len({r for g in ps.GRUPOS for r, _ in g[2]}) == sum(len(g[2]) for g in ps.GRUPOS)
        and len({n for g in ps.GRUPOS for _, n in g[2]}) == sum(len(g[2]) for g in ps.GRUPOS))
st, _, cab = pedir("/", ck)
confere("primeiro acesso: a visão geral leva ao Perfil de saúde", st == 303 and cab.get("Location") == "/perfil", (st, cab))
st, corpo, _ = pedir("/perfil", ck)
confere("Perfil fica em Ajustes: tela sem as abas de cima, sem Voltar no topo e subabas Perfil de saúde e Estado dos dados",
        'aria-label="Seções dos Ajustes"' in corpo and "Voltar ao Health" not in corpo and 'aria-label="Seções do Studio Health"' not in corpo and "Estado dos dados" in corpo and ">Ajustes<" in corpo, corpo[:300])
st_aj, corpo_aj, _ = pedir("/ajuda", ck)
confere("subaba Ajuda nos Ajustes: perguntas do Health, caminho para o suporte, sem abas de cima e um só h1",
        st_aj == 200 and "Perguntas frequentes" in corpo_aj and "/ajuda?servico=saude" in corpo_aj and "Voltar ao Health" not in corpo_aj
        and 'aria-label="Seções do Studio Health"' not in corpo_aj and corpo_aj.count("<h1>") == 1 and ">Ajuda</a>" in corpo_aj
        and 'action="/perguntar"' not in corpo_aj, corpo_aj[:600])
confere("página Perfil: convite, formulário com rótulos, botões de concluir e de preencher depois",
        st == 200 and "primeiro acesso" in corpo and 'for="texto-perfil"' in corpo and 'for="tipo-perfil"' in corpo and "Preencher depois" in corpo and "Não tenho nada a informar" in corpo
        and "Pular para o conteúdo" in corpo and corpo.count("<h1>") == 1, corpo[:400])
st, _, cab = postar("/perfil/adicionar", {"tipo": "condicao", "texto": "hipoglicemia", "desde": "2020"}, csrf="errado")
confere("perfil: gravar com token errado é recusado", st == 403 and not _cl.perfil_listar(), st)
st, _, cab = postar("/perfil/adicionar", {"tipo": "condicao", "texto": "hipoglicemia", "desde": "2020"})
confere("perfil: adicionar grava e volta ao Perfil", st == 303 and cab.get("Location") == "/perfil" and len(_cl.perfil_listar()) == 1, (st, cab))
st, corpo, _ = pedir("/perfil", ck)
confere("perfil: item na tabela e aviso de confirmação uma vez", "hipoglicemia" in corpo and 'role="status"' in corpo and "Adicionado ao perfil" in corpo and "Adicionado ao perfil" not in pedir("/perfil", ck)[1], corpo[:300])
st, _, cab = postar("/perfil/adicionar", {"tipo": "humor", "texto": "x"})
st, corpo, _ = pedir("/perfil", ck)
confere("perfil: erro de validação vira aviso (alert), não página de erro", st == 200 and 'role="alert"' in corpo and "Tipo inválido" in corpo, corpo[:300])
st, corpo, _ = pedir("/perfil", ck)
confere("perfil: seções em grupo com legenda, sem h2 solto", '<legend>Adicionar ao perfil</legend>' in corpo and "<h2>Adicionar ao perfil</h2>" not in corpo and "<h2>Terminou?</h2>" not in corpo, corpo[:200])
_antes = ps.clinico.perfil_listar
ps.clinico.perfil_listar = lambda: []
_vazio = ps.pg_perfil({"_csrf": ["x"]})[1]
ps.clinico.perfil_listar = _antes
confere("perfil vazio diz o que fazer a seguir", "ainda está vazio" in _vazio and "formulário abaixo" in _vazio)
st, corpo, _ = pedir("/habitos", ck)
confere("página Hábitos: campos com rótulo, botão e tabela dos 7 dias", st == 200 and 'for="frutas-alim"' in corpo and 'for="agua-alim"' in corpo and "Últimos 7 dias" in corpo and "Salvar o dia de hoje" in corpo, corpo[:200])
st, _, cab = postar("/habitos/registrar", {"dia": __import__("datetime").date.today().isoformat(), "frutas": "2", "legumes": "3", "integrais": "1", "agua": "6"})
confere("alimentação: salvar volta à página", st == 303 and cab.get("Location") == "/habitos", (st, cab))
st, corpo, _ = pedir("/habitos", ck)
confere("alimentação: o registro salvo aparece e há aviso de confirmação", "Registro do dia salvo" in corpo and 'value="3"' in corpo, corpo[:200])
st, _, cab = postar("/habitos/registrar", {"dia": __import__("datetime").date.today().isoformat(), "frutas": "99"})
st, corpo, _ = pedir("/habitos", ck)
confere("alimentação: valor inválido vira aviso de erro", 'role="alert"' in corpo and "0 a 20" in corpo, corpo[:200])
st, _, cab = postar("/habitos/remedio-adicionar", {"nome": "Creatina", "tipo": "suplemento", "dose": "5 g", "frequencia": "1 vez ao dia"})
st, corpo, _ = pedir("/medicamentos", ck)
confere("remédio sem receita: adicionar mostra aviso, entra em Remédios de hoje e tem Remover com confirmação", "Suplemento adicionado: Creatina" in corpo and 'for="rem-creatina"' in corpo and "Itens cadastrados por você" in corpo and "5 g" in corpo and "1 vez ao dia" in corpo and "Remédios de hoje" in corpo and "data-confirma" in corpo, corpo[:200])
st, _, cab = postar("/habitos/remedios", {"dia": __import__("datetime").date.today().isoformat(), "r_creatina": "1"})
st, corpo, _ = pedir("/medicamentos", ck)
confere("remédio tomado: salvar marca o remédio", "Remédios de hoje salvos: 1" in corpo and 'name="r_creatina" value="1" checked' in corpo, corpo[:200])
postar("/habitos/remedio-adicionar", {"nome": ""})
st, corpo, _ = pedir("/medicamentos", ck)
confere("item sem nome vira aviso de erro", 'role="alert"' in corpo and "Informe o nome." in corpo, corpo[:200])
postar("/habitos/sintoma", {"dia": __import__("datetime").date.today().isoformat(), "sintoma": "Tosse", "outro": "", "intensidade": "2"})
st, corpo, _ = pedir("/habitos", ck)
confere("sintoma: registrar mostra o aviso e a tabela dos 7 dias com Remover", "Sintoma registrado: tosse, moderada" in corpo and "Sintomas dos últimos 7 dias" in corpo and "Remover" in corpo, corpo[:200])
st, corpo, _ = pedir("/ciclo", ck)
confere("ciclo: sem perfil ativo a página explica como ligar", "não está ativo" in corpo, corpo[:200])
st, corpo, _ = pedir("/habitos", ck)
confere("ciclo: a subaba não aparece enquanto o perfil não registra o ciclo", 'href="/ciclo"' not in corpo, "")
postar("/perfil/dados", {"sexo": "feminino", "nascimento": "1990-03-04", "sangue": "O+", "atividade": "fixa"})
st, corpo, _ = pedir("/perfil", ck)
confere("perfil: salvar dados pessoais volta ao perfil e não mostra a caixa do ciclo para feminino", "Perfil salvo" in corpo and 'for=\"perfil-ciclo\"' not in corpo, corpo[:200])
st, corpo, _ = pedir("/habitos", ck)
confere("ciclo: com sexo feminino a subaba Ciclo aparece", 'href="/ciclo"' in corpo, "")
postar("/ciclo/registrar", {"dia": __import__("datetime").date.today().isoformat(), "fluxo": "2"})
st, corpo, _ = pedir("/ciclo", ck)
confere("ciclo: registrar dia de fluxo mostra o aviso e a tabela com Remover", "Fluxo registrado" in corpo and "Dias de fluxo dos últimos 90 dias" in corpo, corpo[:200])
postar("/perfil/dados", {"sexo": "masculino", "nascimento": "", "sangue": "", "atividade": "nao_informado"})
st, corpo, _ = pedir("/perfil", ck)
confere("perfil masculino: sem gestação e sem caixa do ciclo", 'for="perfil-gestacao"' not in corpo and 'for="perfil-ciclo"' not in corpo and "Andropausa" in corpo, corpo[:200])
confere("rota antiga /alimentacao redireciona (301) para /habitos", pedir("/alimentacao", ck)[0] == 301 and pedir("/alimentacao", ck)[2].get("Location") == "/habitos", pedir("/alimentacao", ck)[0])
st, corpo, _ = pedir("/habitos", ck)
confere("hábitos: metas, hábitos em andamento e registro do dia na mesma página", all(x in corpo for x in ("Metas diárias", 'for="meta-agua"', "Hábitos em andamento", "Ainda não há hábitos aceitos", "Registro de hoje")), corpo[:200])
st, _, cab = postar("/habitos/metas", {"agua": "8", "frutas_legumes": "", "passos": "7000", "sono": "7,5"})
st, corpo, _ = pedir("/habitos", ck)
confere("hábitos: salvar metas volta à página com aviso e mostra os valores", "Metas salvas" in corpo and 'value="8"' in corpo and 'value="7000"' in corpo and 'value="7.5"' in corpo, corpo[:200])
st, _, cab = postar("/habitos/metas", {"agua": "99"})
st, corpo, _ = pedir("/habitos", ck)
confere("hábitos: meta fora do limite vira aviso de erro", 'role="alert"' in corpo and "entre 1 e 30" in corpo, corpo[:200])

_antes = ps.clinico.listar
ps.clinico.listar = lambda todas=False, **k: []
_vazio = ps.pg_sugestoes({"_csrf": ["x"]})[1]
ps.clinico.listar = _antes
confere("sugestões vazias dizem de onde vêm e o que fazer", "Nenhuma sugestão aberta" in _vazio and "Procurar novas sugestões" in _vazio and "terminal" not in _vazio.lower())

st, corpo, _ = pedir("/", ck)
confere("com itens no perfil o panorama abre, com 'Precisa da sua atenção' e as abas Resumo, Medidas, Prontuário e Acompanhamento",
        st == 200 and "Precisa da sua atenção" in corpo and all(f">{n}<" in corpo for n in ("Resumo", "Medidas", "Prontuário", "Acompanhamento")) and 'aria-label="Seções de Resumo"' in corpo, corpo[:300])
import re as _re2
for rota in ("/", "/diario", "/semana", "/tendencias", "/sono", "/coracao", "/exames", "/documentos", "/receitas", "/atestados", "/consultas", "/sugestoes", "/alertas", "/perfil", "/dados"):
    st, corpo, _ = pedir(rota, ck)
    txt = _re2.sub(r"<[^>]+>", " ", corpo)
    confere(f"página {rota}: sem comando de terminal, sem 'não é diagnóstico' repetido e um só aviso no rodapé", "studio health" not in txt and "--labs" not in txt and txt.count("não substituem a avaliação") == 1
            and "não é diagnóstico" not in txt.lower() and 'class="aviso"' not in corpo and not any(f"{n} aberta" in txt for g in ps.GRUPOS for n in [g[1]] + [x for _, x in g[2]]) and "Atalho:" not in txt, rota)
for rota in ("/receitas", "/atestados", "/consultas", "/documentos", "/exames", "/alertas", "/dados"):
    st, corpo, _ = pedir(rota, ck)
    confere(f"página {rota} abre com subabas do grupo", st == 200 and 'data-nivel="2"' in corpo and corpo.count("<h1>") == 1, st)
st, _, cab = postar("/perfil/remover", {"id": str(_cl.perfil_listar()[0]["id"])})
confere("perfil: remover", st == 303 and not _cl.perfil_listar(), st)
st, _, cab = postar("/perfil/adiar", {})
st, _, _ = pedir("/", ck)
confere("preencher depois: a visão geral abre por alguns dias", st == 200, st)
_cl.perfil_concluir()
st, _, _ = pedir("/", ck)
confere("concluído: a visão geral abre", st == 200, st)
st, corpo, _ = pedir("/sugestoes", ck)
confere("página Sugestões abre, sem texto explicativo, com o botão de procurar", st == 200 and "Procurar novas sugestões" in corpo and "nunca diagnóstico" not in corpo, corpo[:300])
ex_ = _cl.ex
ex_._escrever(lambda con: con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, motivo, quando, compromisso, acao) VALUES ('pontos|1','consulta','Retirada de pontos em 02/12/2099','m','2099-11-29','2099-12-02','retirada de pontos')"))
ex_._escrever(lambda con: con.execute("INSERT INTO sugestoes_saude (chave, tipo, titulo, motivo, quando) VALUES ('habito|sono|2099-W01','habito','Dormir mais cedo esta semana','m','2099-01-01')"))
st, corpo, _ = pedir("/sugestoes", ck)
confere("sugestão com data fixa diz que vira evento; campos de data e hora têm rótulo; hábito só aceita e recusa, sem resposta por texto",
        "Aceitar e criar evento em 02/12/2099" in corpo and 'for="hora-1"' in corpo and "Guardar resposta" not in corpo and "Dormir mais cedo esta semana" in corpo and 'aria-label="Recusar: ' not in corpo, corpo[:600])
import re as _re
_det = _re.search(r'<details class="grupo" id="sugestao-1"><summary>(.*?)</summary>(.*?)</details>', corpo, _re.S)
confere("sugestão na web: botões só dentro do bloco que abre, com o porquê", bool(_det) and "Por quê e para quê:" in _det.group(2) and "Aceitar" in _det.group(2) and "Recusar" in _det.group(2)
        and "Recusar" not in _re.sub(r"<details.*?</details>", "", corpo, flags=_re.S), corpo[:200])
import studio_agenda as _ag
_enviados = []
_ag.AGENTE = "http://127.0.0.1:1"
_orig = _ag.enviar
_ag.enviar = lambda tipo, dado, post=None: (_enviados.append((tipo, dado)) or (True, "ok"))
st, _, cab = postar("/sugestoes/acao", {"id": "1", "acao": "aceitar", "data": "", "hora": ""})
confere("aceitar pelo painel cria evento (tipo de agenda de evento) com a data do documento", st == 303 and _enviados and _enviados[0][0] == "sugestao_saude_evento" and _enviados[0][1]["data"] == "2099-12-02", _enviados)
st, corpo, _ = pedir("/sugestoes", ck)
confere("aviso diz que criou o evento", "Evento criado no Calendário para 02/12/2099" in corpo, corpo[:300])
st, corpo, _ = postar("/sugestoes/acao", {"id": "2", "acao": "responder", "texto": "x"})
st, corpo, _ = pedir("/sugestoes", ck)
confere("ação responder não existe mais no painel", 'role="alert"' in corpo and "Ação desconhecida" in corpo, corpo[:200])
_ag.enviar = _orig
st, _, cab = postar("/sugestoes/acao", {"id": "999", "acao": "recusar"})
st, corpo, _ = pedir("/sugestoes", ck)
confere("sugestão inexistente vira aviso", 'role="alert"' in corpo, corpo[:200])

# cada pessoa no seu banco: sessão de convidado (escopo saude) lê e grava só no banco dela
_tk, _ss = hc.nova_sessao("saude", "p0123456789ab")
_ck2 = f"{ps.COOKIE}={_tk}"
st, _, cab = pedir("/", _ck2)
confere("convidado: primeiro acesso dele (banco novo) também leva ao Perfil", st == 303 and cab.get("Location") == "/perfil", (st, cab))
_cp = dict(csrf=_ss["csrf"], tipo="alergia", texto="dipirona")
st, _, _ = pedir("/perfil/adicionar", _ck2, dados=_up.urlencode(_cp).encode())
confere("convidado: o perfil dele vai para db/people/<id>/ e não aparece no do dono",
        st == 303 and not [r for r in _cl.perfil_listar() if r["texto"] == "dipirona"] and "dipirona" in pedir("/perfil", _ck2)[1]
        and (ps.banco.pasta_da_pessoa("p0123456789ab") / "studiolibre.db").exists(), st)
_cp = dict(csrf=_ss["csrf"], id="1", acao="aceitar")
st, _, _ = pedir("/sugestoes/acao", _ck2, dados=_up.urlencode(_cp).encode())
confere("convidado: não cria evento nem lembrete no Mac do dono", not _enviados[1:], _enviados)
st, _, cab = pedir("/hoje", ck)
confere("rota antiga /hoje redireciona (301) para a atual /", st == 301 and cab.get("Location") == "/", (st, cab.get("Location")))
for rota, esperado in (("/", "Como você está agora"), ("/semana", "Saúde: semana de"), ("/sono", "noites com dado"), ("/atividade", "Passos"), ("/recuperacao", "Recuperação"), ("/alertas", "Anomalias"),
                       ("/coracao", "Frequência"), ("/oxigenio", "Oxigênio"), ("/medicamentos", "Medicamentos"), ("/diario", "Valores por dia"), ("/dados", "Último dia com dado")):
    st, corpo, cab = pedir(rota, ck)
    confere(f"página {rota}", st == 200 and esperado in corpo and "Pular para o conteúdo" in corpo, (st, corpo[:300]))
st, corpo, cab = pedir("/", ck)
confere("cabeçalhos de segurança e sem cache", "frame-ancestors 'none'" in cab.get("Content-Security-Policy", "") and cab.get("Cache-Control") == "no-store", cab)
confere("datas no padrão brasileiro, sem AAAA-MM-DD", not __import__("re").search(r"\d{4}-\d\d-\d\d", pedir("/diario", ck)[1]), "")
st, corpo, _ = pedir("/diario?dias=7", ck)
confere("período selecionável e tabela com cabeçalhos", "7 dias (selecionado)" in corpo and 'scope="row"' in corpo and 'scope="col"' in corpo, corpo[:400])
st, corpo, _ = pedir("/sono?dias=999%3Cscript%3E", ck)
confere("período inválido volta ao padrão sem quebrar nem refletir", st == 200 and "<script>alert" not in corpo, st)
st, corpo, _ = pedir("/dados", ck)
confere("estado dos dados mostra em dia", "em dia" in corpo and "passos" not in corpo.lower().split("<table")[0], corpo[:500])
st, corpo, _ = pedir("/nao-existe", ck)
confere("página inexistente dá 404", st == 404, st)
st, corpo, _ = pedir("/semana", ck, dados=b"x=1")
confere("POST fora das rotas de gravação é recusado", st == 405, st)
import studio_avisos as _av
import studio_perguntar as _hp
import time as _tm
st, corpo, cab = pedir("/sono", ck)
import re as _re
_n = _re.search(r"script-src 'nonce-([A-Za-z0-9_-]+)'", cab.get("Content-Security-Policy", ""))
confere("abas no lugar do menu, atalho Option+Shift+número, voltar ao topo e script só com nonce", 'role="tablist"' in corpo and 'aria-selected="true"' in corpo
        and 'id="topo"' in corpo and 'href="#topo"' in corpo and _n and f'<script nonce="{_n.group(1)}">' in corpo and "<nav aria-label=\"Principal\"><ul>" not in corpo, corpo[:200])
_s301 = [(pedir(a, ck)[0]) for a in ("/avisos", "/anomalias", "/laudos", "/eventos")]
confere("rotas antigas de Saúde redirecionam (301)", _s301 == [301, 301, 301, 301], _s301)
confere("campo Perguntar nas telas de dados e não na subaba Alertas", 'id="perguntar-t"' in corpo and 'id="perguntar-t"' not in pedir("/alertas", ck)[1])
_hp.chamar_local = lambda sistema, usuario, modelo="", max_tokens=700, timeout=240: "Seu sono ficou estável."
st, _, _ = pedir("/perguntar", ck, dados=b"pergunta=como+foi+meu+sono&volta=%2Fsono&csrf=errado")
confere("Perguntar com CSRF errado é recusado", st == 403, st)
st, _, cab = pedir("/perguntar", ck, dados=("pergunta=como+foi+meu+sono&volta=%2Fsono&csrf=" + sess["csrf"]).encode())
confere("Perguntar volta para a mesma aba", st == 303 and cab.get("Location") == "/sono", (st, cab))
for _ in range(60):
    corpo = pedir("/sono", ck)[1]
    if "Seu sono ficou estável." in corpo:
        break
    _tm.sleep(0.1)
confere("a resposta do modelo local aparece no fim da aba, com a pergunta", "Seu sono ficou estável." in corpo and "como foi meu sono" in corpo, corpo[-400:])
st, _, cab = pedir("/perguntar", ck, dados=("pergunta=x&volta=https%3A%2F%2Foutro.com&csrf=" + sess["csrf"]).encode())
confere("volta para fora do painel cai no início", cab.get("Location") == "/", cab)
_av.do_servico("saude").gravar("Relatório da semana de teste", "- sono bom\n<b>x</b>")
st, corpo, _ = pedir("/alertas", ck)
confere("subaba Alertas lista o relatório, sem HTML do texto, com botão de marcar", st == 200 and "Relatório da semana de teste" in corpo and "&lt;b&gt;" in corpo and "Marcar como lido" in corpo and 'aria-current="page"' in corpo, corpo[:300])
st, _, _ = pedir("/alertas/lido", ck, dados=b"id=todos&csrf=errado")
confere("marcar como lido sem CSRF é recusado", st == 403, st)
st, _, cab = pedir("/alertas/lido", ck, dados=("id=todos&csrf=" + sess["csrf"]).encode())
confere("marcar todos como lidos", st == 303 and _av.do_servico("saude").nao_lidos() == 0, (st, cab))
st, corpo, _ = pedir("/sair", ck, dados=b"csrf=errado")
confere("sair sem token CSRF é recusado", st == 403, st)
st, corpo, cab = pedir("/sair", ck, dados=("csrf=" + sess["csrf"]).encode())
confere("sair encerra a sessão", st == 303 and "Max-Age=0" in cab.get("Set-Cookie", "") and pedir("/", ck)[0] == 303, (st, cab))

# botão "Atualizar dados agora": só no iPhone, aponta para o atalho e volta para /dados
import time as _t
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"
token, _ = hc.nova_sessao()
ck2 = f"{ps.COOKIE}={token}"
st, corpo, _ = pedir("/", ck2, ua=IPHONE)
confere("iPhone vê o botão com o atalho e o retorno para /dados", "shortcuts://x-callback-url/run-shortcut?name=Exportar%20dados%20de%20sa%C3%BAde" in corpo
        and "Atualizar dados agora" in corpo and "x-success=http%3A%2F%2F127.0.0.1%3A" in corpo, corpo[:600])
st, corpo, _ = pedir("/", ck2)
confere("fora do iPhone não há botão, só o aviso", "shortcuts://" not in corpo and "abra este painel no iPhone" in corpo, corpo[:300])
st, corpo, _ = pedir("/?_iphone=1&_base=http://malicioso.test", ck2)
confere("parâmetros internos não podem ser forjados pela consulta", "shortcuts://" not in corpo and "malicioso" not in corpo, corpo[:300])
st, corpo, _ = pedir("/", ck2, ua=IPHONE, host="localhost:9<x>")
confere("Host estranho não vira HTML nem endereço de retorno", st in (200, 421) and "<x>" not in corpo, (st, corpo[:200]))
st, corpo, _ = pedir(f"/dados?atualizado={int(_t.time()) - 3600}", ck2)
confere("pedido antigo com gravação mais nova: dados atualizados, sem recarga", "Dados atualizados" in corpo and 'http-equiv="refresh"' not in corpo, corpo[:400])
st, corpo, _ = pedir(f"/dados?atualizado={int(_t.time()) + 30}", ck2)
confere("aguardando: recarga única e link para conferir", "Aguardando os dados" in corpo and 'content="20;url=/dados?atualizado=' in corpo and "v=1" in corpo and "Conferir de novo" in corpo, corpo[:500])
st, corpo, _ = pedir(f"/dados?atualizado={int(_t.time()) + 30}&v=1", ck2)
confere("depois da recarga não recarrega mais", "Aguardando os dados" in corpo and 'http-equiv="refresh"' not in corpo, corpo[:300])
st, corpo, _ = pedir("/dados?atualizado=abc%3Cscript%3E", ck2)
confere("valor inválido de atualizado é ignorado", st == 200 and "<script>" not in corpo and "Aguardando" not in corpo and "Dados atualizados" not in corpo, corpo[:200])
con = sqlite3.connect(banco.DB_PATH)
con.execute("UPDATE saude_diaria SET atualizado = '2020-01-01T00:00:00-03:00'")
con.commit()
con.close()
st, corpo, _ = pedir(f"/dados?atualizado={int(_t.time()) - 300}", ck2)
confere("passou o prazo sem gravação nova: alerta", "nenhum dado novo foi gravado" in corpo and 'role="alert"' in corpo and 'http-equiv="refresh"' not in corpo, corpo[:500])

# estado atrasado: dado mais antigo que 2 dias aparece como alerta
con = sqlite3.connect(banco.DB_PATH)
con.execute("DELETE FROM saude_diaria WHERE metrica = 'passos' AND dia >= ?", ((datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d"),))
con.commit()
con.close()
token, _ = hc.nova_sessao()
st, corpo, _ = pedir("/dados", f"{ps.COOKIE}={token}")
confere("dado parado há dias vira alerta", "dias sem dado novo" in corpo and "Sem dado novo há mais de 2 dias" in corpo and "Passos" in corpo, corpo[:600])

# escape de HTML vindo dos dados
confere("texto das análises é escapado", "&lt;" in ps.texto_html("<img src=x onerror=alert(1)>") and "<img" not in ps.texto_html("<img src=x>"), ps.texto_html("<img>"))
print("Tudo certo." if not falhas else f"{falhas} falha(s).")
sys.exit(1 if falhas else 0)

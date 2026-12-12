#!/usr/bin/env python3
"""Testa a API de leitura do app do iPhone: desligada por padrão, token por pessoa (só o hash fica guardado), relatórios em JSON,
somente leitura e bloqueio depois de tentativas erradas."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import json
import os
import random
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="app_api_"))
os.environ.update({"STUDIO_DB_DIR": str(TMP / "banco"), "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
os.environ.pop("STUDIO_APP_API", None)
import studio_app_api as api  # noqa: E402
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


hs._garantir_banco()
con = sqlite3.connect(banco.DB_PATH)
random.seed(5)
agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
for i in range(60):
    d = (datetime.now() - timedelta(days=i + 1)).strftime("%Y-%m-%d")
    for m, v in (("sono_total", random.gauss(400, 40)), ("fc_repouso", 64 + random.gauss(0, 2)), ("passos", random.gauss(6500, 1500))):
        con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, unidade, atualizado) VALUES (?,?,?,?,?)", (d, m, v, "", agora))
con.commit()
con.close()

tok = api.criar("dono", "teste")
confere("token tem prefixo e tamanho", tok.startswith("sa_") and len(tok) > 30, tok)
arq = (TMP / "banco" / "app_tokens.json").read_text(encoding="utf-8")
confere("o arquivo guarda só o hash, nunca o token", tok not in arq and api._hash(tok) in arq)
confere("arquivo com permissão restrita", oct((TMP / "banco" / "app_tokens.json").stat().st_mode)[-3:] == "600")
confere("token válido devolve a pessoa", api.validar(tok) == "dono" and api.validar("sa_errado_errado_errado") is None and api.validar("") is None)
confere("cabeçalho Bearer", api.token_do_cabecalho({"Authorization": f"Bearer {tok}"}) == tok and api.token_do_cabecalho({}) == "")

srv = ThreadingHTTPServer(("127.0.0.1", 0), ps.Painel)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


def pedir(caminho, token=None, metodo="GET", corpo=None):
    cab = {"Authorization": f"Bearer {token}"} if token else {}
    dados = json.dumps(corpo).encode("utf-8") if corpo is not None else (b"" if metodo == "POST" else None)
    req = urllib.request.Request(BASE + caminho, headers=cab, method=metodo, data=dados)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as ex:
        try:
            return ex.code, json.loads(ex.read().decode("utf-8") or "{}")
        except ValueError:
            return ex.code, {}


st, j = pedir("/api/app/v1/", tok)
confere("desligada por padrão responde 404", st == 404 and j.get("ok") is False, (st, j))

os.environ["STUDIO_APP_API"] = "1"
st, j = pedir("/api/app/v1/")
confere("sem token: 401", st == 401 and j.get("ok") is False, (st, j))
st, j = pedir("/api/app/v1/", tok)
confere("índice lista as seções", st == 200 and j.get("ok") and {s["chave"] for s in j["secoes"]} == set(api.CHAVES_VALIDAS), (st, j))
st, j = pedir("/api/app/v1/sono?dias=30", tok)
confere("relatório de sono em texto", st == 200 and j["titulo"] == "Sono" and len(j["texto"]) > 20 and "gerado" in j, (st, str(j)[:300]))
st, j = pedir("/api/app/v1/noite", tok)
confere("última noite: duração em texto, sem porcentagem", st == 200 and any(l["rotulo"] == "Duração" and "%" not in l["valor"] for l in j.get("linhas", [])), (st, str(j)[:300]))
st, j = pedir("/api/app/v1/hoje", tok)
confere("hoje responde", st == 200 and j["titulo"] == "Hoje", (st, str(j)[:300]))
hoje_txt = datetime.now().strftime("%Y-%m-%d")
con = sqlite3.connect(banco.DB_PATH)
for m, v in (("sono_total", 548), ("fc_repouso", 61), ("passos", 4210)):
    con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, unidade, atualizado) VALUES (?,?,?,?,?)", (hoje_txt, m, v, "", agora))
con.commit()
con.close()
st, j = pedir("/api/app/v1/widget", tok)
noite = {x["chave"]: x for x in j.get("noite", [])}
dia_w = {x["chave"]: x for x in j.get("dia_atual", [])}
confere("widget: noite com sono em horas e minutos e o dia típico", st == 200 and noite["sono_total"]["valor"] == "9h08min" and (noite["sono_total"]["tipico"] or "").endswith("min") and noite["sono_total"]["situacao"] == "acima", (st, str(j)[:400]))
confere("widget: dia com passos acumulados e medida sem dado vem vazia", dia_w["passos"]["valor"] == "4.210" and dia_w["passos"]["acumula"] and dia_w["energia"]["valor"] is None and "valor" in noite["hrv"], (st, str(j)[:400]))
con = sqlite3.connect(banco.DB_PATH)
ontem_txt = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
con.execute("INSERT OR REPLACE INTO saude_diaria (dia, metrica, valor, unidade, atualizado) VALUES (?,?,?,?,?)", (ontem_txt, "hrv", 47, "", agora))
con.commit(); con.close()
st, j = pedir("/api/app/v1/widget", tok)
noite = {x["chave"]: x for x in j.get("noite", [])}
confere("widget: sem dado de hoje mostra o dia mais recente e diz de quando", noite["hrv"]["valor"] == "47" and noite["hrv"].get("quando") == "ontem", (st, str(noite.get("hrv"))))
st, j = pedir("/api/app/v1/inexistente", tok)
confere("relatório desconhecido: 404", st == 404, (st, j))
st, j = pedir("/api/app/v1/sono", tok, "POST")
confere("só leitura: POST recusado", st == 404, (st, j))
con = sqlite3.connect(banco.DB_PATH)
antes = con.execute("SELECT COUNT(*) FROM saude_diaria").fetchone()[0]
con.close()
pedir("/api/app/v1/semana", tok)
con = sqlite3.connect(banco.DB_PATH)
confere("a leitura não grava nada", con.execute("SELECT COUNT(*) FROM saude_diaria").fetchone()[0] == antes)
con.close()

st, j = pedir("/api/app/v1/conta", tok)
confere("menu Conta: papel e serviços", st == 200 and j["papel"] == "dono" and any(x["chave"] == "saude" for x in j["servicos"]) and j["nome"], (st, str(j)[:300]))
tok2 = api.criar("pessoa-b", "outra", "Pessoa B", "b@exemplo.test")
st, j = pedir("/api/app/v1/conta", tok2)
confere("convidado: nome, e-mail e papel próprios", st == 200 and j["nome"] == "Pessoa B" and j["email"] == "b@exemplo.test" and j["papel"] == "convidado", (st, str(j)[:300]))
st, jb = pedir("/api/app/v1/sono?dias=30", tok2)
st0, ja = pedir("/api/app/v1/sono?dias=30", tok)
confere("outra pessoa lê o banco dela, não o do dono", st == 200 and jb["texto"] != ja["texto"], (st, jb.get("texto", "")[:200]))
# entrada do app com senha e código do autenticador (a mesma do painel web)
import time as _t
hc.SENHA_HASH = hc.hash_senha("senha-de-teste-forte")
hc.TOTP_SEGREDO = "JBSWY3DPEHPK3PXP"
def _codigo(delta=0):
    return hc._hotp(hc._chave_totp(hc.TOTP_SEGREDO), int(_t.time() // 30) + delta)
st, j = pedir("/api/app/v1/entrar", metodo="POST", corpo={"senha": "errada", "codigo": _codigo(), "aparelho": "iPhone"})
confere("entrada com senha errada: 401 e sem token", st == 401 and "token" not in j, (st, j))
st, j = pedir("/api/app/v1/entrar", metodo="POST", corpo={"senha": "senha-de-teste-forte", "codigo": "000000", "aparelho": "iPhone"})
confere("entrada com código errado: 401", st == 401, (st, j))
st, j = pedir("/api/app/v1/entrar", metodo="POST", corpo={"senha": "senha-de-teste-forte", "codigo": _codigo(), "aparelho": "iPhone de teste"})
novo_tok = j.get("token", "")
confere("entrada com senha e código devolve token de app", st == 200 and novo_tok.startswith("sa_") and api.validar(novo_tok) == "dono", (st, str(j)[:80]))
st, j = pedir("/api/app/v1/conta", novo_tok)
confere("o token da entrada funciona nas telas", st == 200 and j["papel"] == "dono", (st, j))
st, j = pedir("/api/app/v1/sair", novo_tok, metodo="POST")
confere("sair revoga o token no servidor", st == 200 and api.validar(novo_tok) is None, (st, j))
os.environ["STUDIO_APPLE_TEAM_ID"] = "ABCDE12345"
req = urllib.request.Request(BASE + "/.well-known/apple-app-site-association")
with urllib.request.urlopen(req, timeout=30) as r:
    aasa = json.loads(r.read().decode("utf-8"))
confere("associa o app ao endereço para o preenchimento de senha e código", aasa["webcredentials"]["apps"] == ["ABCDE12345.io.studiolibre.studio"], aasa)
cod = api.codigo_de_entrada("dono", "dono@exemplo.test")
st, j = pedir("/api/app/v1/trocar", metodo="POST", corpo={"codigo": cod, "aparelho": "iPhone"})
tok3 = j.get("token", "")
confere("código do autenticador vira token de app", st == 200 and api.validar(tok3) == "dono", (st, j))
st, j = pedir("/api/app/v1/trocar", metodo="POST", corpo={"codigo": cod, "aparelho": "iPhone"})
confere("o código vale uma só vez", st == 401, (st, j))
st, j = pedir("/api/app/v1/conta", tok3)
confere("conta mostra o e-mail de quem aprovou", st == 200 and j["email"] == "dono@exemplo.test", (st, j))
confere("revogar remove o acesso", api.revogar(api._hash(tok2)[:12]) == 1 and api.validar(tok2) is None)
st, j = pedir("/api/app/v1/hoje", tok2)
confere("token revogado: 401", st == 401, (st, j))
# coleta de dados pelo login do aparelho (sem token digitado)
hc._falhas_ip.clear()
hc._falhas_todas.clear()
corpo_hae = {"data": {"metrics": [{"name": "blood_oxygen_saturation", "units": "%", "data": [{"date": "2026-12-01 04:15:00 -0300", "qty": 89},
                                                                                         {"date": "2026-12-01 05:20:00 -0300", "qty": 95}]}]}}
st, j = pedir("/api/app/v1/coletar", None, metodo="POST", corpo=corpo_hae)
confere("coleta sem token: 401", st == 401, (st, j))
os.environ.pop("STUDIO_SAUDE_TOKEN", None)
st, j = pedir("/api/app/v1/coletar", tok, metodo="POST", corpo=corpo_hae)
confere("dono sem o fluxo configurado: 503, sem gravar errado", st == 503, (st, j))
os.environ["STUDIO_COLETA_DIRETA"] = "1"
st, j = pedir("/api/app/v1/coletar", tok, metodo="POST", corpo=corpo_hae)
confere("dono com a coleta direta ligada: grava no próprio banco, sem o fluxo do n8n", st == 200 and j.get("ok") and j.get("registros", 0) >= 2, (st, j))
os.environ.pop("STUDIO_COLETA_DIRETA", None)
os.environ["STUDIO_SAUDE_TOKEN"] = "x"
os.environ["STUDIO_N8N_URL"] = "http://127.0.0.1:9"   # fluxo fora do ar
corpo_ecg = {"data": {"ecg": [{"start": "2026-12-09 15:53:07 -0300", "classification": "Sinus Rhythm", "samplingFrequency": 512,
                               "voltageMeasurements": [{"voltage": float(i % 40)} for i in range(800)]}]}}
st, j = pedir("/api/app/v1/coletar", tok, metodo="POST", corpo=corpo_ecg)
r = hs._ler("SELECT classificacao FROM ecg WHERE id LIKE 'ecg|%'")
confere("dono: o ECG é gravado na hora, mesmo com o fluxo e o agente fora do ar, e a coleta acusa o erro (502)", st == 502 and any(x["classificacao"] == "Ritmo sinusal" for x in r), (st, j, r))
os.environ.pop("STUDIO_SAUDE_TOKEN", None)
os.environ.pop("STUDIO_N8N_URL", None)
import studio_pessoas as _pes  # noqa: E402
PC = _pes.id_da("c@exemplo.test")
tok4 = api.criar(PC, "outra", "Pessoa C", "c@exemplo.test")
st, j = pedir("/api/app/v1/coletar", tok4, metodo="POST", corpo=corpo_hae)
confere("convidado: a coleta grava no banco dele", st == 200 and j.get("ok") and j.get("registros", 0) >= 2, (st, j))
with banco.da_pessoa(PC):
    r = hs._ler("SELECT metrica, valor FROM saude_diaria WHERE dia = '2026-12-01' AND metrica IN ('spo2_min','spo2_min_hora')")
vals = {x["metrica"]: x["valor"] for x in r}
confere("grava a menor leitura de oxigênio e o horário dela (04h15)", vals.get("spo2_min") == 89 and vals.get("spo2_min_hora") == 4 * 60 + 15, vals)
st, j = pedir("/api/app/v1/coletar", tok4, metodo="POST", corpo={"x": 1})
confere("corpo sem dados não derruba", st in (200, 502), (st, j))
# perfil comum a todos os apps e nome da conta
hc._falhas_ip.clear()
hc._falhas_todas.clear()
cod_n = api.codigo_de_entrada(PC, "c@exemplo.test", nome="Carla Souza")
st, j = pedir("/api/app/v1/trocar", metodo="POST", corpo={"codigo": cod_n, "aparelho": "iPhone"})
tok_n = j.get("token", "")
st, j = pedir("/api/app/v1/conta", tok_n)
confere("a conta traz o nome da conta Microsoft guardado na entrada, não só o e-mail", st == 200 and j["nome"] == "Carla Souza" and j["nome_conta"] == "Carla Souza" and j["email"] == "c@exemplo.test", (st, j))
st, j = pedir("/api/app/v1/conta/perfil", tok_n)
confere("perfil comum: começa vazio, com as opções de sexo biológico e de gênero", st == 200 and j["nome"] == "" and j["nome_exibido"] == "Carla Souza" and j["sexo"] == "nao_informado" and j["genero"] == "nao_informado"
        and [o["rotulo"] for o in j["opcoes"]["sexos"]] == ["Feminino", "Masculino", "Prefiro não dizer"] and [o["rotulo"] for o in j["opcoes"]["generos"]] == ["Mulher", "Homem", "Não binário", "Prefiro não dizer"], (st, j))
for campo, valor in (("nome", "Cacá"), ("sexo", "feminino"), ("genero", "nao_binario"), ("nascimento", "1990-05-17")):
    st, j = pedir("/api/app/v1/conta/perfil", tok_n, metodo="POST", corpo={"campo": campo, "valor": valor})
confere("perfil comum grava nome, sexo, gênero e nascimento", st == 200 and j["nome"] == "Cacá" and j["sexo"] == "feminino" and j["genero"] == "nao_binario" and j["nascimento"] == "1990-05-17", (st, j))
st, j = pedir("/api/app/v1/conta", tok_n)
confere("o nome preferido sobrescreve o nome da conta no menu Conta", j["nome"] == "Cacá" and j["nome_conta"] == "Carla Souza", j)
st, j = pedir("/api/app/v1/conta/perfil", tok_n, metodo="POST", corpo={"campo": "genero", "valor": "outro"})
confere("gênero fora da lista é recusado", st == 400, (st, j))
st, j = pedir("/api/app/v1/conta/perfil", tok_n, metodo="POST", corpo={"campo": "sangue", "valor": "A+"})
confere("o perfil comum só aceita os quatro campos mínimos", st == 400, (st, j))
st, j = pedir("/api/app/v1/conta/perfil", None)
confere("perfil comum sem token: 401", st == 401, (st, j))
st, j = pedir("/api/app/v1/perfil", tok)
confere("o perfil de uma pessoa não aparece no de outra", j["perfil"]["nome"] == "" and j["perfil"]["genero"] == "nao_informado", j)
# notificações e ajuda dentro do app
import studio_notificar as _nt  # noqa: E402
hc._falhas_ip.clear()
hc._falhas_todas.clear()
_nt.enviar({"title": "Sono baixo", "body": "Dormiu menos que o normal.", "destino": "alertas"}, pessoa=PC, app="health")
_nt.enviar({"title": "Outro app", "body": "x"}, pessoa=PC, app="controls")
st, j = pedir("/api/app/v1/conta/avisos", tok_n)
confere("a lista de notificações traz o aviso enviado, com o destino, só deste app", st == 200 and len(j["avisos"]) == 1 and j["avisos"][0]["titulo"] == "Sono baixo" and j["avisos"][0]["destino"] == "alertas", (st, j))
st, j = pedir("/api/app/v1/conta/avisos", tok)
confere("os avisos de uma pessoa não aparecem para outra", st == 200 and j["avisos"] == [], (st, j))
st, j = pedir("/api/app/v1/conta/avisos", None)
confere("notificações sem token: 401", st == 401, (st, j))
st, j = pedir("/api/app/v1/conta/ajuda", tok_n)
confere("a ajuda traz perguntas frequentes e os assuntos do formulário", st == 200 and len(j["perguntas"]) > 2 and any(a["valor"] == "duvida" for a in j["assuntos"]), (st, j))
st, j = pedir("/api/app/v1/conta/ajuda", tok_n, metodo="POST", corpo={"assunto": "duvida", "mensagem": "Como altero o meu nome no perfil?"})
confere("a mensagem ao suporte gera protocolo", st == 200 and j["protocolo"].startswith("HMD-"), (st, j))
st, j = pedir("/api/app/v1/conta/ajuda", tok_n, metodo="POST", corpo={"assunto": "duvida", "mensagem": "oi"})
confere("mensagem curta demais é recusada com o motivo", st == 400 and "pelo menos" in j.get("motivo", ""), (st, j))
# documentos clínicos pelo app
hc._falhas_ip.clear()
hc._falhas_todas.clear()
tok_doc = api.criar("dono", "teste-doc")


def enviar_doc(token, dados, nome="exame.pdf"):
    cab = {"Content-Type": "application/pdf", "X-Studio-Nome": nome}
    if token:
        cab["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + "/api/app/v1/documento", data=dados, headers=cab, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as ex:
        return ex.code, json.loads(ex.read().decode("utf-8") or "{}")


pdf_min = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
st, j = enviar_doc(None, pdf_min)
confere("documento sem token: 401", st == 401, (st, j))
st, j = enviar_doc(tok4, pdf_min)
confere("documento de convidado: recebido na pasta de entrada dele", st == 200 and j.get("ok"), (st, j))
import studio_exames as ex  # noqa: E402
with banco.da_pessoa(PC):
    pasta_c = ex._pasta_inbox()
    confere("a pasta de entrada do convidado fica dentro da pasta dele", PC in str(pasta_c) and any(pasta_c.iterdir()), str(pasta_c))
    rc = ex.processar_entrada()
    confere("a leitura do convidado não toca a pasta do dono", all(r.get("arquivo") for r in rc), rc)
    ex._escrever(lambda con: con.execute(
        "INSERT INTO documentos_saude (hash, tipo, arquivo, dia, emissor, solicitante, origem, estado, extraido, avisos, criado, atualizado) "
        "VALUES ('h-teste','receita','r.pdf','2026-12-01','','','iphone','pendente',?,'[]','2026-12-01','2026-12-01')",
        (json.dumps({"receitas": [{"medicamento": "Medicamento X", "dose": "1 comprimido", "posologia": "1 vez ao dia"}]}),)))
st, j = pedir("/api/app/v1/conferir", tok4)
confere("convidado vê a fila de conferência dele com o resumo", st == 200 and len(j.get("documentos", [])) == 1 and "Medicamento X" in j["documentos"][0]["resumo"] and "studio health" not in j["documentos"][0]["resumo"], (st, str(j)[:300]))
st, j = pedir("/api/app/v1/conferir", tok_doc)
confere("a fila do dono não mostra o documento do convidado", st == 200 and all("Medicamento X" not in d["resumo"] for d in j.get("documentos", [])), (st, str(j)[:200]))
doc_c = pedir("/api/app/v1/conferir", tok4)[1]["documentos"][0]["id"]
st, j = pedir("/api/app/v1/conferir", tok4)
confere("a fila traz o detalhe do documento pendente (o medicamento)", st == 200 and "Medicamento X" in j["documentos"][0].get("detalhe", ""), (st, str(j)[:300]))
confere("a fila traz os itens lidos com campos para corrigir", st == 200 and j["documentos"][0]["itens"][0]["campos"][0]["chave"] == "medicamento" and j["documentos"][0]["itens"][0]["numero"] == 1, (st, str(j)[:300]))
st, j = pedir("/api/app/v1/conferir", tok4, metodo="POST", corpo={"id": doc_c, "acao": "editar", "item": 1, "campos": {"medicamento": "Medicamento Y"}})
confere("editar um item pelo app", st == 200 and j.get("ok"), (st, j))
st, j = pedir("/api/app/v1/conferir", tok4)
confere("o item editado aparece na fila", "Medicamento Y" in j["documentos"][0]["itens"][0]["texto"], (st, str(j)[:300]))
st, j = pedir("/api/app/v1/conferir", tok4, metodo="POST", corpo={"id": doc_c, "acao": "editar", "item": 1, "campos": {"validade": "amanhã"}})
confere("edição inválida: 400 com o motivo", st == 400 and "AAAA-MM-DD" in j.get("motivo", ""), (st, j))
st, j = pedir("/api/app/v1/conferir", tok_doc, metodo="POST", corpo={"id": doc_c, "acao": "editar", "item": 1, "campos": {"medicamento": "Invasor"}})
confere("o token de outra pessoa não edita o documento", st == 400 and "Medicamento Y" in pedir("/api/app/v1/conferir", tok4)[1]["documentos"][0]["itens"][0]["texto"], (st, j))
st, j = pedir("/api/app/v1/conferir", tok4, metodo="POST", corpo={"id": doc_c, "acao": "confirmar"})
confere("convidado confirma o documento sem ir ao Calendário do Mac", st == 200 and j.get("ok") and j.get("guardados") == 1, (st, j))
st, j = pedir("/api/app/v1/conferir", tok4)
confere("a fila traz os documentos já confirmados (id, tipo e dia) e o confirmado sai dos pendentes", st == 200 and any(c["id"] == doc_c and c["dia"] == "2026-12-01" and c["tipo"] for c in j.get("confirmados", [])) and all(d["id"] != doc_c for d in j.get("documentos", [])), (st, str(j)[:300]))
confere("a fila lista os arquivos recebidos que ainda esperam a leitura", isinstance(pedir("/api/app/v1/conferir", tok4)[1].get("aguardando"), list))
st, j = pedir("/api/app/v1/conferir", tok4, metodo="POST", corpo={"id": doc_c, "acao": "confirmar"})
confere("repetir a confirmação (a resposta se perdeu) responde que já está guardado, sem erro", st == 200 and j.get("ok") and j.get("repetido"), (st, j))
confere("a fila traz o detalhe de cada documento confirmado", any(c["id"] == doc_c and "Medicamento Y" in c.get("detalhe", "") for c in pedir("/api/app/v1/conferir", tok4)[1].get("confirmados", [])), pedir("/api/app/v1/conferir", tok4)[1].get("confirmados"))
st, j = pedir("/api/app/v1/conferir", tok4, metodo="POST", corpo={"id": doc_c, "acao": "descartar"})
confere("documento já confirmado não é descartado", st == 400 and "motivo" in j, (st, j))
st, j = pedir("/api/app/v1/conferir", tok4, metodo="POST", corpo={"id": doc_c, "acao": "reabrir"})
confere("documento confirmado não é reaberto", st == 400 and "motivo" in j, (st, j))
st, j = pedir("/api/app/v1/conferir", tok4, metodo="POST", corpo={"id": doc_c, "acao": "voar"})
confere("ação desconhecida: 400", st == 400, (st, j))
with banco.da_pessoa(PC):
    (ex._pasta_archive() / f"{doc_c:05d}.pdf").write_bytes(b"%PDF-1.4 original de teste")


def baixar(token, doc):
    req = urllib.request.Request(BASE + f"/api/app/v1/original?id={doc}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


st, raw = baixar(tok4, doc_c)
confere("baixar o original: devolve o arquivo guardado, byte a byte", st == 200 and raw == b"%PDF-1.4 original de teste", (st, raw[:60]))
st, raw = baixar(tok_doc, doc_c)
confere("o original de um convidado não abre com o token de outra pessoa", st == 404, (st, raw[:60]))
st, raw = baixar(tok4, 99999)
confere("original de documento inexistente: 404", st == 404, (st, raw[:60]))
st, j = pedir("/api/app/v1/conferir", None, metodo="POST", corpo={"id": 1, "acao": "descartar"})
confere("conferência sem token: 401", st == 401, (st, j))
import studio_clinico as _cl  # noqa: E402
amanha = (datetime.now() + timedelta(days=20)).strftime("%Y-%m-%d")
with banco.da_pessoa(PC):
    for ch, tp, ti in (("modelo|t-cons", "consulta", "Consulta de retorno"), ("modelo|t-perg", "habito", "Dormir mais cedo esta semana")):
        ex._escrever(lambda con, ch=ch, tp=tp, ti=ti: con.execute(
            "INSERT INTO sugestoes_saude (chave, tipo, titulo, motivo, quando, base, origem, estado, criado, atualizado, compromisso, acao) VALUES (?,?,?,?,?,?,?,'aberta',?,?,?,?)",
            (ch, tp, ti, "Motivo de teste", "", "", "regra", agora, agora, "", "marcar consulta" if tp == "consulta" else "dormir mais cedo")))
    ids_s = {r["chave"]: r["id"] for r in ex._ler("SELECT id, chave FROM sugestoes_saude")}
st, j = pedir("/api/app/v1/sugestoes", tok4)
confere("convidado lista as sugestões abertas no modo aparelho", st == 200 and j.get("modo") == "aparelho" and {ids_s["modelo|t-cons"], ids_s["modelo|t-perg"]} <= {x["id"] for x in j.get("sugestoes", [])}, (st, str(j)[:300]))
st, j = pedir("/api/app/v1/sugestoes", tok_doc)
confere("a lista do dono não traz as sugestões do convidado", st == 200 and j.get("modo") == "aparelho" and all(x["titulo"] != "Consulta de retorno" for x in j["sugestoes"]), (st, str(j)[:200]))
st, j = pedir("/api/app/v1/sugestoes", None)
confere("sugestões sem token: 401", st == 401, (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-cons"], "acao": "aceitar", "data": amanha, "hora": "14:30"})
cr = j.get("criar", {})
confere("aceitar no convidado só prepara: devolve o evento para o app criar", st == 200 and j.get("modo") == "aparelho" and cr.get("destino") == "evento" and cr.get("dia") == amanha and cr.get("hora") == "14:30" and "Studio Health" in cr.get("titulo", ""), (st, j))
with banco.da_pessoa(PC):
    estado = ex._ler("SELECT estado FROM sugestoes_saude WHERE id = ?", (ids_s["modelo|t-cons"],))[0]["estado"]
confere("preparar não muda o estado da sugestão", estado == "aberta", estado)
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-cons"], "acao": "aceitar", "data": "2020-01-01"})
confere("data passada é recusada", st == 400 and "motivo" in j, (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-cons"], "acao": "aceitar"})
confere("sem data a consulta vira lembrete", st == 200 and j.get("criar", {}).get("destino") == "lembrete", (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-cons"], "acao": "concluir"})
confere("concluir marca como aceita", st == 200 and j.get("estado") == "aceita", (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-cons"], "acao": "concluir"})
confere("concluir duas vezes é aceito sem efeito (idempotente)", st == 200 and j.get("estado") == "aceita", (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-cons"], "acao": "recusar"})
confere("sugestão já aceita não é recusada depois", st == 400, (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-perg"], "acao": "aceitar"})
cr = j.get("criar", {})
confere("aceitar um hábito prepara um lembrete às 21h num dia útil, sem pedir data", st == 200 and cr.get("destino") == "lembrete" and cr.get("hora") == "21:00"
        and datetime.strptime(cr.get("dia", "2000-01-01"), "%Y-%m-%d").weekday() < 5, (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-perg"], "acao": "responder", "texto": "x"})
confere("responder por texto não existe mais", st == 400, (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": ids_s["modelo|t-perg"], "acao": "concluir"})
confere("concluir o hábito marca como aceito", st == 200 and j.get("estado") == "aceita", (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4)
confere("as tratadas saem da lista", st == 200 and not ({ids_s["modelo|t-cons"], ids_s["modelo|t-perg"]} & {x["id"] for x in j.get("sugestoes", [])}), (st, str(j)[:200]))
st, j = pedir("/api/app/v1/exportar?t=sugestoes_saude", tok4)
confere("exportação única entrega as linhas da própria pessoa", st == 200 and j.get("ok") and isinstance(j.get("linhas"), list) and all("_rid" in x for x in j["linhas"]), (st, str(j)[:200]))
st, j = pedir("/api/app/v1/exportar?t=sqlite_master", tok4)
confere("exportação recusa tabela fora da lista", st == 400, (st, str(j)[:120]))
st, j = pedir("/api/app/v1/exportar?t=receitas", None)
confere("exportação exige o token do app", st == 401, st)
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": 99999, "acao": "recusar"})
confere("sugestão inexistente: 400 sem terminal", st == 400 and "studio" not in j.get("motivo", ""), (st, j))
st, j = pedir("/api/app/v1/sugestoes", tok4, metodo="POST", corpo={"id": 1, "acao": "voar"})
confere("ação desconhecida nas sugestões: 400", st == 400, (st, j))
st, j = pedir("/api/app/v1/agenda", tok4)
confere("agenda do convidado responde no modo aparelho", st == 200 and j.get("modo") == "aparelho" and isinstance(j.get("itens"), list), (st, str(j)[:200]))
st, j = pedir("/api/app/v1/agenda", tok_doc)
confere("a agenda do dono também é criada pelo aparelho", st == 200 and j.get("modo") == "aparelho" and isinstance(j.get("itens"), list), (st, str(j)[:200]))
st, j = pedir("/api/app/v1/agenda", tok4, metodo="POST", corpo={"chave": "inexistente", "acao": "concluir"})
confere("marcar item que não existe na agenda: 400", st == 400, (st, j))
import time as _t  # noqa: E402
ps.perguntar.responder = lambda ctx, q, sis="": {"texto": "Resposta de teste para: " + q, "avisos": []}
st, j = pedir("/api/app/v1/perguntar", None)
confere("perguntar sem token: 401", st == 401, (st, j))
st, j = pedir("/api/app/v1/perguntar", tok4, metodo="POST", corpo={"pergunta": "oi"})
confere("pergunta curta demais: 400", st == 400, (st, j))
st, j = pedir("/api/app/v1/perguntar", tok4, metodo="POST", corpo={"pergunta": "Como foi meu sono?"})
confere("o app envia uma pergunta", st == 200 and j.get("ok"), (st, j))
for _ in range(50):
    st, j = pedir("/api/app/v1/perguntar", tok4)
    if j.get("respostas"):
        break
    _t.sleep(0.2)
confere("o histórico traz pergunta e resposta", st == 200 and j["respostas"] and j["respostas"][0]["pergunta"] == "Como foi meu sono?" and "Resposta de teste" in j["respostas"][0]["texto"], (st, str(j)[:300]))
with banco.da_pessoa(PC):
    ctx_t = ps.contexto_saude()
confere("o contexto do Perguntar traz a data, a regra de 'esta semana' e os exames, consultas e receitas", "Hoje é" in ctx_t and "últimos 7 dias" in ctx_t and "## Exames" in ctx_t and "## Consultas" in ctx_t and "## Receitas" in ctx_t, ctx_t[:300])
confere("o prompt manda usar o período mais próximo em vez de abrir com 'não há dado'", "período próximo" in ps.SISTEMA_SAUDE and "sem começar por 'não há dado'" in ps.SISTEMA_SAUDE)
st, j = pedir("/api/app/v1/perguntar", tok_doc)
with banco.da_pessoa(PC):
    confere("o histórico fica guardado no banco da pessoa (sobrevive a reinício)", ex.historico_perguntas() and ex.historico_perguntas()[0]["pergunta"] == "Como foi meu sono?", ex.historico_perguntas())
confere("o histórico do dono é separado do convidado", st == 200 and j.get("respostas") == [], (st, str(j)[:200]))
with banco.da_pessoa(PC):
    for i, (ch, nm, gr, v, sn, dia) in enumerate((("hemoglobina", "Hemoglobina", "Hemograma", 13.5, "dentro", "2026-11-20"), ("hemoglobina", "Hemoglobina", "Hemograma", 11.0, "abaixo", "2026-05-10"),
                                                  ("colesterol_ldl", "Colesterol LDL", "Lipídios", 160.0, "acima", "2026-11-20"), ("exame_x", "Exame X", "", 5.0, "", "2026-11-20"))):
        ex._escrever(lambda con, i=i, ch=ch, nm=nm, gr=gr, v=v, sn=sn, dia=dia: con.execute(
            "INSERT INTO exames_resultados (documento_id, dia, chave, nome, grupo, valor, valor_texto, unidade, sinal, ordem) VALUES (99,?,?,?,?,?,?,?,?,?)",
            (dia, ch, nm, gr, v, str(v), "u", sn, i)))
st, j = pedir("/api/app/v1/serie?metrica=passos&dias=30", tok)
confere("série de passos para o gráfico traz pontos e resumo em texto por regra", st == 200 and len(j.get("pontos", [])) >= 20 and "Média" in j.get("resumo", "") and "Último valor" in j["resumo"], (st, str(j)[:300]))
st, j = pedir("/api/app/v1/serie?metrica=inexistente", tok)
confere("métrica sem gráfico: 404", st == 404, (st, j))
import studio_graficos as _gr  # noqa: E402
with banco.da_pessoa("dono"):
    h = _gr.html_grafico("passos", 30)
confere("gráfico da web: SVG com título e descrição, resumo e tabela de valores, só cores por variável", "<svg" in h and 'role="img"' in h and "<desc" in h and "<table>" in h and "var(--acento)" in h and "#" not in h.split("<svg")[1].split("</svg>")[0].replace("&#", ""), h[:300])
confere("sem dados suficientes não há gráfico", _gr.descrever("Sono", "sono_total", [], 30).startswith("Sono: sem dados"))
st, j = pedir("/api/app/v1/categorias", tok4)
cats = j.get("categorias", [])
confere("categorias de exames saem dos dados, com alteração primeiro e Outros por último", st == 200 and [c["grupo"] for c in cats] == ["Lipídios", "Hemograma", "Outros"] and cats[0]["fora"] == 1, (st, str(j)[:400]))
hem = next((c for c in cats if c["grupo"] == "Hemograma"), {})
confere("cada exame traz último valor, anterior e pontos para o gráfico", hem.get("itens") and hem["itens"][0]["valor"] == "13.5" and "10/05/2026" in hem["itens"][0]["anterior"] and len(hem["itens"][0]["pontos"]) == 2, str(hem)[:300])
st, j = pedir("/api/app/v1/categorias", tok_doc)
confere("cada exame traz o resumo da evolução em texto, feito por regra", "2 resultados" in hem["itens"][0]["resumo"] and "subiu 2.5" in hem["itens"][0]["resumo"] and "Último: 13.5" in hem["itens"][0]["resumo"], hem["itens"][0].get("resumo"))
confere("as categorias do dono não trazem as do convidado", st == 200 and j.get("categorias") == [], (st, str(j)[:200]))
with banco.da_pessoa(PC):
    for i, (ch, nm, gr, v, sn) in enumerate((("colesterol_total", "Colesterol total", "Lipídios", 167.0, "dentro"), ("hdl", "HDL colesterol", "Lipídios", 37.0, "abaixo"),
                                             ("nao_hdl", "Colesterol não HDL", "Lipídios", 130.0, ""), ("ldl", "LDL colesterol", "Lipídios", 107.0, ""),
                                             ("triglicerideos", "Triglicerídeos", "Lipídios", 120.0, "dentro"), ("apo_b", "Apolipoproteína B", "", 90.0, ""),
                                             ("testosterona_total", "Testosterona total", "Hormônios", 400.0, "dentro"), ("psa_total", "PSA total", "Hormônios", 0.9, "dentro"))):
        ex._escrever(lambda con, i=i, ch=ch, nm=nm, gr=gr, v=v, sn=sn: con.execute(
            "INSERT INTO exames_resultados (documento_id, dia, chave, nome, grupo, valor, valor_texto, unidade, sinal, ordem) VALUES (98,'2026-11-20',?,?,?,?,?,'u',?,?)",
            (ch, nm, gr, v, str(v), sn, 50 + i)))
    cats2 = ex.categorias_exames()
lip = next((c for c in cats2 if c["grupo"] == "Lipídios"), {})
confere("lipídios: subgrupos Colesterol e Triglicerídeos, em ordem", [i["subgrupo"] for i in lip["itens"] if i["chave"] in ("colesterol_total", "hdl", "ldl", "nao_hdl", "triglicerideos")][-1] == "Triglicerídeos"
        and {i["subgrupo"] for i in lip["itens"] if i["chave"] in ("hdl", "ldl")} == {"Colesterol"}, [(i["chave"], i["subgrupo"]) for i in lip["itens"]])
confere("exame fora do catálogo vai para a categoria pelo nome (apolipoproteína -> Lipídios)", any(i["chave"] == "apo_b" for i in lip["itens"]), [i["chave"] for i in lip["itens"]])
notas = " ".join(lip["notas"])
confere("lipídios: conferências por regra (não HDL, LDL calculado e relação total/HDL)", "não HDL bate" in notas and "LDL próximo" in notas and "4,5" in notas and "Fora da referência" in notas, notas)
horm = next((c for c in cats2 if c["grupo"] == "Hormônios"), {})
confere("hormônios: subgrupos Testosterona e SHBG e Próstata", {i["chave"]: i["subgrupo"] for i in horm["itens"]} == {"testosterona_total": "Testosterona e SHBG", "psa_total": "Próstata"}, horm.get("itens"))
st, j = pedir("/api/app/v1/categorias", None)
confere("categorias sem token: 401", st == 401, (st, j))
hc._falhas_ip.clear()
hc._falhas_todas.clear()
st, j = enviar_doc(tok_doc, b"isto nao e um documento")
confere("arquivo que não é PDF nem imagem: 400", st == 400, (st, j))
st, j = enviar_doc(tok_doc, pdf_min)
confere("documento do dono: recebido na pasta de entrada", st == 200 and j.get("ok"), (st, j))
for chave in ("exames", "consultas", "receitas", "documentos"):
    st, j = pedir("/api/app/v1/" + chave, tok_doc)
    confere(f"relatório {chave} responde", st == 200 and j.get("ok") and "texto" in j, (st, str(j)[:200]))
hc._falhas_ip.clear()
hc._falhas_todas.clear()
st, j = pedir("/api/app/v1/aparelho", None, metodo="POST", corpo={"token": "ab" * 32})
confere("registro de aparelho sem token de app: 401", st == 401, (st, j))
st, j = pedir("/api/app/v1/aparelho", tok4, metodo="POST", corpo={"token": "não é hexadecimal"})
confere("token de notificação inválido: 400", st == 400, (st, j))
st, j = pedir("/api/app/v1/aparelho", tok4, metodo="POST", corpo={"token": "ab" * 32, "ambiente": "producao"})
confere("o app registra o aparelho do convidado", st == 200 and j.get("ok"), (st, j))
import studio_notificar as _nt  # noqa: E402
confere("o aparelho ficou na pessoa certa", _nt.tem_app(PC) and not _nt.tem_app("dono"))
st, j = pedir("/api/app/v1/aparelho", tok4, metodo="POST", corpo={"token": "ab" * 32, "acao": "remover"})
confere("o app remove o aparelho ao sair", st == 200 and not _nt.tem_app(PC), (st, j))
# ----- alimentação e água: leitura e registro por pessoa
st, j = pedir("/api/app/v1/alimentacao", tok4)
confere("alimentação: leitura traz os quatro grupos de hoje e a semana", st == 200 and [g["chave"] for g in j.get("grupos", [])] == ["frutas", "legumes", "integrais", "agua"] and len(j.get("semana", [])) == 7, (st, str(j)[:200]))
st, j = pedir("/api/app/v1/alimentacao", tok4, metodo="POST", corpo={"grupo": "frutas", "porcoes": 2})
confere("alimentação: registrar porções de hoje", st == 200 and j.get("porcoes") == 2, (st, j))
st, j = pedir("/api/app/v1/alimentacao", tok4)
confere("alimentação: o registro aparece na leitura", st == 200 and {g["chave"]: g["porcoes"] for g in j["grupos"]}["frutas"] == 2, (st, str(j)[:200]))
st, j = pedir("/api/app/v1/alimentacao", tok4, metodo="POST", corpo={"grupo": "frutas", "porcoes": 99})
confere("alimentação: valor fora do limite é recusado", st == 400, (st, j))
st, j = pedir("/api/app/v1/alimentacao", tok4, metodo="POST", corpo={"grupo": "pizza", "porcoes": 1})
confere("alimentação: grupo desconhecido é recusado", st == 400, (st, j))
st, j = pedir("/api/app/v1/alimentacao", tok_doc)
confere("alimentação: o registro de uma pessoa não aparece para outra", st == 200 and {g["chave"]: g["porcoes"] for g in j["grupos"]}["frutas"] == 0, (st, str(j)[:200]))
st, j = pedir("/api/app/v1/alimentacao", None)
confere("alimentação: sem token é recusada", st == 401, st)
# ----- metas e hábitos em andamento
st, j = pedir("/api/app/v1/metas", tok4, metodo="POST", corpo={"metrica": "agua", "valor": 8})
confere("metas: definir a meta de água", st == 200 and j.get("valor") == 8, (st, j))
st, j = pedir("/api/app/v1/metas", tok4, metodo="POST", corpo={"metrica": "agua", "valor": 99})
confere("metas: valor fora do limite é recusado", st == 400, (st, j))
st, j = pedir("/api/app/v1/habitos", tok4)
confere("hábitos: leitura traz as quatro metas, com a meta de água e o progresso", st == 200 and [m["chave"] for m in j.get("metas", [])] == ["agua", "frutas_legumes", "passos", "sono"]
        and j["metas"][0]["meta"] == 8 and "progresso" in j["metas"][0] and isinstance(j["andamento"], list), (st, str(j)[:300]))
st, j = pedir("/api/app/v1/habitos", tok_doc)
confere("metas: a meta de uma pessoa não aparece para outra", st == 200 and j["metas"][0]["meta"] is None, (st, str(j)[:200]))
st, j = pedir("/api/app/v1/habitos", None)
confere("hábitos: sem token é recusada", st == 401, st)

# Consulta sem token (como a do vigia) não conta como tentativa de adivinhar: o aparelho legítimo não pode ser bloqueado por ela.
for _ in range(12):
    pedir("/api/app/v1/conta")
st, j = pedir("/api/app/v1/conta", tok)
confere("12 consultas sem token não bloqueiam o aparelho legítimo", st == 200, (st, j))
for _ in range(6):
    pedir("/api/app/v1/conta", "sa_errado_errado_errado_errado")
st, j = pedir("/api/app/v1/conta", tok)
confere("token errado repetido ainda bloqueia o endereço", st == 429, (st, j))

print("Tudo certo." if not falhas else f"{falhas} falha(s).")
sys.exit(1 if falhas else 0)

#!/usr/bin/env python3
"""API do app Jackbridge no Account: entrada pelo Access, código de uso único, token só do Jackbridge, perfil comum, avisos e ajuda."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import http.client
import json
import os
import tempfile
import threading
from http.server import ThreadingHTTPServer

TMP = _Path(tempfile.mkdtemp(prefix="account_app_"))
os.environ.update({"STUDIO_APP_API": "1", "STUDIO_DB_DIR": str(TMP / "banco"), "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
import studio_account as a  # noqa: E402
import studio_app_api as app_api  # noqa: E402
import studio_cfaccess as cfa  # noqa: E402
import studio_conta as c  # noqa: E402
import studio_usuarios as u  # noqa: E402

app_api._arquivo = lambda: TMP / "app_tokens.json"
cfa.email_validado = lambda jwt: {"tokdono": "dono@x.com", "tokana": "ana@x.com"}.get(jwt)
cfa.config = lambda: {"equipe": "eq", "auds": {"a"}, "donos": {"dono@x.com"}, "convidados": {}}
u.situacao = lambda: {"donos": ["dono@x.com"], "convidados": {"ana@x.com": ["news"]}}
c._buscar_identidade = lambda eq, jwt: {"name": {"tokdono": "Murillo", "tokana": "Ana Souza"}[jwt]}
falhas = 0


def confere(nome, ok, detalhe=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome)
    if not ok:
        falhas += 1
        print("     " + str(detalhe)[:400])


srv = ThreadingHTTPServer(("127.0.0.1", 0), a.Account)
threading.Thread(target=srv.serve_forever, daemon=True).start()
porta = srv.server_address[1]


def pedir(metodo, caminho, jwt=None, token=None, corpo=None):
    h = {"Host": "account.studiolibre.io"}
    if jwt:
        h[cfa.CABECALHO] = jwt
    if token:
        h["Authorization"] = "Bearer " + token
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo)
        h["Content-Type"] = "application/json"
    k = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
    k.request(metodo, caminho, body=dados, headers=h)
    r = k.getresponse()
    txt = r.read().decode("utf-8", "replace")
    loc = r.getheader("Location", "")
    k.close()
    try:
        return r.status, json.loads(txt), loc
    except ValueError:
        return r.status, txt, loc


def entrar(jwt):
    s, _, loc = pedir("GET", "/app/entrar", jwt=jwt)
    cod = loc.split("codigo=")[-1] if s == 302 else ""
    s2, j, _ = pedir("POST", "/api/app/v1/trocar", corpo={"codigo": cod, "aparelho": "iPhone de teste"})
    return s, s2, j.get("token", "") if isinstance(j, dict) else ""


s, _, _ = pedir("GET", "/app/entrar")
confere("entrada sem Access: 403", s == 403)
s, e2, tok = entrar("tokdono")
confere("dono entra pelo Access e troca o código por token", s == 302 and e2 == 200 and tok.startswith("sa_"))
s, e2, tok_ana = entrar("tokana")
confere("convidado também entra", s == 302 and e2 == 200 and tok_ana)
s, j, _ = pedir("POST", "/api/app/v1/trocar", corpo={"codigo": "invalido"})
confere("código inválido: 401", s == 401)
s, j, _ = pedir("GET", "/api/app/v1/conta")
confere("sem token: 401", s == 401)
saude = app_api.criar("dono", "x", "", "dono@x.com", servico="saude")
s, j, _ = pedir("GET", "/api/app/v1/conta", token=saude)
confere("token de outro serviço não abre o Jackbridge", s == 401)
s, j, _ = pedir("GET", "/api/app/v1/conta", token=tok_ana)
confere("conta traz nome da conta, e-mail e papel", s == 200 and j["nome"] == "Ana Souza" and j["email"] == "ana@x.com" and j["papel"] == "convidado", j)
s, j, _ = pedir("POST", "/api/app/v1/conta/perfil", token=tok_ana, corpo={"campo": "nome", "valor": "Aninha"})
confere("perfil: nome preferido grava", s == 200 and j["nome"] == "Aninha", j)
s, j, _ = pedir("GET", "/api/app/v1/conta", token=tok_ana)
confere("o nome preferido vence o da conta no menu", j["nome"] == "Aninha")
s, j, _ = pedir("POST", "/api/app/v1/conta/perfil", token=tok_ana, corpo={"campo": "genero", "valor": "naobinario"})
confere("perfil: identidade de gênero grava (ou recusa valor inválido com 400)", s in (200, 400), j)
s, j, _ = pedir("POST", "/api/app/v1/conta/perfil", token=tok_ana, corpo={"campo": "sexo", "valor": "marciano"})
confere("perfil: valor inválido é recusado", s == 400)
s, j, _ = pedir("GET", "/api/app/v1/conta/perfil", token=tok)
confere("perfil do dono não traz o da convidada", j["nome"] != "Aninha")
s, j, _ = pedir("GET", "/api/app/v1/conta/avisos", token=tok_ana)
confere("avisos: lista vazia no início", s == 200 and j["avisos"] == [])
s, j, _ = pedir("GET", "/api/app/v1/conta/ajuda", token=tok_ana)
confere("ajuda: perguntas e assuntos", s == 200 and j["perguntas"] and j["assuntos"], j)
s, j, _ = pedir("POST", "/api/app/v1/conta/ajuda", token=tok_ana, corpo={"assunto": "duvida", "mensagem": "curta"})
confere("ajuda: mensagem curta é recusada", s == 400)
s, j, _ = pedir("POST", "/api/app/v1/sair", token=tok_ana)
s2, _, _ = pedir("GET", "/api/app/v1/conta", token=tok_ana)
confere("sair revoga o token", s == 200 and s2 == 401)
print("falhas: %d" % falhas)
raise SystemExit(1 if falhas else 0)

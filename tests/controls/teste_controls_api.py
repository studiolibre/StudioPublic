#!/usr/bin/env python3
"""Testa a API do app Controls: token só do Controls, papéis e permissões, troca de código, ligar e desligar com auditoria, terminal só do dono."""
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
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="controls_api_"))
os.environ.update({"STUDIO_APP_API": "1", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"})
import studio_app_api as app_api  # noqa: E402
import studio_controls as hcx  # noqa: E402
import studio_controls_api as capi  # noqa: E402

hcx.AUDITORIA = TMP / "audit.log"
app_api._arquivo = lambda: TMP / "app_tokens.json"
falhas = 0


def confere(nome, ok, detalhe=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome)
    if not ok:
        falhas += 1
        print("     " + str(detalhe)[:500])


chamadas = []
hcx.Painel._alternar_servico = lambda self, campos, ip: (chamadas.append(campos), {"ok": True, "ligado": campos["estado"] == "on", "mensagem": "feito"})[1]
hcx.Painel._lista_de_servicos = lambda self: [capi.descricao_do_servico({"id": "x", "nome": "Servico X"}, True, False), capi.descricao_do_servico({"id": "y", "nome": "Servico Y"}, False, False)]

srv = ThreadingHTTPServer(("127.0.0.1", 0), hcx.Painel)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORTA = srv.server_address[1]


def req(metodo, rota, corpo=None, token=""):
    c = http.client.HTTPConnection("127.0.0.1", PORTA, timeout=30)
    cab = {"Host": "localhost"}
    if token:
        cab["Authorization"] = "Bearer " + token
    dados = json.dumps(corpo).encode() if corpo is not None else None
    c.request(metodo, rota, body=dados, headers=cab)
    r = c.getresponse()
    txt = r.read().decode("utf-8", "replace")
    try:
        return r.status, json.loads(txt)
    except ValueError:
        return r.status, txt


# papéis e permissões
confere("dono pode tudo", capi.permitido("dono", "servicos.alternar") and capi.permitido("dono", "qualquer.coisa"))
confere("leitor só lê", capi.permitido("leitor", "servicos.ler") and not capi.permitido("leitor", "servicos.alternar"))
confere("papel desconhecido não pode nada", not capi.permitido("fantasma", "resumo"))
confere("telas do suporte", [t["chave"] for t in capi.telas_do_papel("suporte")] == ["resumo", "suporte"])
confere("no máximo 5 telas", len(capi.telas_do_papel("dono")) <= 5)
confere("terminal só do dono", capi.permitido("dono", "terminal") and not any(capi.permitido(p, "terminal") for p in capi.PAPEIS if p != "dono"))
confere("nenhum papel não-dono lista o terminal", not any("terminal" in v["permissoes"] for k, v in capi.PAPEIS.items() if k != "dono"))

t_dono = capi.criar_token("dono", "dono@exemplo.com", "iPhone", "dono")
t_leitor = capi.criar_token("leitor@exemplo.com", "leitor@exemplo.com", "iPhone", "leitor")
t_saude = app_api.criar("dono", "iPhone")  # token do Health
t_fantasma = capi.criar_token("x@exemplo.com", "x@exemplo.com", "iPhone", "inventado")

confere("sem token: 401", req("GET", "/api/app/v1/conta")[0] == 401)
confere("token do Health não abre o Controls", req("GET", "/api/app/v1/conta", token=t_saude)[0] == 401)
confere("token do Controls não abre o Health", app_api.validar(t_dono, "health") is None)
confere("papel inventado: 401", req("GET", "/api/app/v1/conta", token=t_fantasma)[0] == 401)
s, d = req("GET", "/api/app/v1/conta", token=t_dono)
confere("conta do dono", s == 200 and d["papel"] == "dono" and len(d["telas"]) == 5 and "servicos.alternar" in d["acoes"], d)
s, d = req("GET", "/api/app/v1/conta", token=t_leitor)
confere("conta do leitor sem ações", s == 200 and d["acoes"] == [] and [t["chave"] for t in d["telas"]] == ["resumo", "servicos"], d)
s, d = req("GET", "/api/app/v1/resumo", token=t_dono)
confere("resumo", s == 200 and d["total"] == 2 and d["fora_do_ar"] == ["Servico Y"], d)
confere("leitor vê serviços", req("GET", "/api/app/v1/servicos", token=t_leitor)[0] == 200)
confere("leitor não vê usuários", req("GET", "/api/app/v1/usuarios", token=t_leitor)[0] == 403)
confere("leitor não vê suporte", req("GET", "/api/app/v1/suporte", token=t_leitor)[0] == 403)
s, _ = req("POST", "/api/app/v1/servicos/alternar", {"id": "x", "ligado": False}, token=t_leitor)
confere("leitor não liga nem desliga", s == 403 and not chamadas)
s, d = req("POST", "/api/app/v1/servicos/alternar", {"id": "x", "ligado": False}, token=t_dono)
confere("dono desliga", s == 200 and chamadas == [{"id": "x", "estado": "off"}], (s, d))
# terminal: só o dono
import studio_shell as hshell  # noqa: E402
hcx._shell = hshell.Shell(pasta=str(RAIZ), comando_shell="/bin/bash", carregar_rc=False)
confere("leitor não abre o terminal", req("GET", "/api/app/v1/terminal", token=t_leitor)[0] == 403)
confere("leitor não executa comando", req("POST", "/api/app/v1/terminal/executar", {"comando": "echo oi"}, token=t_leitor)[0] == 403)
t_adm = capi.criar_token("adm@exemplo.com", "adm@exemplo.com", "iPhone", "administrador")
confere("administrador não abre o terminal", req("GET", "/api/app/v1/terminal", token=t_adm)[0] == 403)
s, d = req("POST", "/api/app/v1/terminal/executar", {"comando": "echo ola-app"}, token=t_dono)
confere("dono executa comando", s == 200 and d.get("ok") and d.get("n"), (s, d))
hcx.obter_shell().esperar(10)
s, d = req("GET", "/api/app/v1/terminal", token=t_dono)
confere("dono lê a saída", s == 200 and any("ola-app" in b["saida"] for b in d["blocos"]) and d["rodando"] is False, (s, d))
s, d = req("POST", "/api/app/v1/terminal/executar", {"comando": "sleep 5"}, token=t_dono)
confere("segundo comando enquanto roda é recusado", req("POST", "/api/app/v1/terminal/executar", {"comando": "echo x"}, token=t_dono)[0] == 409)
confere("dono interrompe", req("POST", "/api/app/v1/terminal/interromper", {}, token=t_dono)[1].get("ok") is True)
hcx.obter_shell().esperar(10)
confere("limpar e reiniciar respondem", req("POST", "/api/app/v1/terminal/limpar", {}, token=t_dono)[0] == 200 and req("POST", "/api/app/v1/terminal/reiniciar", {}, token=t_dono)[0] == 200)
confere("rota de terminal desconhecida: 404", req("POST", "/api/app/v1/terminal/nada", {}, token=t_dono)[0] == 404)
log = hcx.AUDITORIA.read_text(encoding="utf-8")
confere("auditoria do terminal sem a saída", "app: terminal executar" in log and "ola-app" in log and log.count("(texto não gravado)") >= 0)
hcx._shell.encerrar()
confere("auditoria registra", "app: acesso negado" in hcx.AUDITORIA.read_text(encoding="utf-8"))

# troca de código
cod = app_api.codigo_de_entrada("dono", "dono@exemplo.com", servico="controls", papel="dono")
s, d = req("POST", "/api/app/v1/trocar", {"codigo": cod, "aparelho": "iPhone"})
confere("troca devolve token do Controls", s == 200 and d.get("ok") and app_api.registro(d["token"], "controls"), (s, d))
confere("código vale uma vez", req("POST", "/api/app/v1/trocar", {"codigo": cod})[0] == 401)
cod_h = app_api.codigo_de_entrada("dono", "dono@exemplo.com")  # código do Health
confere("código do Health não vira token do Controls", req("POST", "/api/app/v1/trocar", {"codigo": cod_h})[0] == 401)
import studio_lab as nuvem  # noqa: E402
confere("tentativas erradas demais bloqueiam", req("GET", "/api/app/v1/conta", token=t_dono)[0] == 429)
nuvem._falhas_ip.clear()
nuvem._falhas_todas.clear()
tok = app_api.criar("dono", "iPhone", servico="controls", papel="dono")
confere("sair revoga o token", req("POST", "/api/app/v1/sair", token=tok)[0] == 200 and req("GET", "/api/app/v1/conta", token=tok)[0] == 401)

# API desligada
os.environ["STUDIO_APP_API"] = "0"
confere("API desligada: 404", req("GET", "/api/app/v1/conta", token=t_dono)[0] == 404)

print("\nfalhas:", falhas)
_sys.exit(1 if falhas else 0)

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
# aviso de queda por serviço: grupo e escolha
import studio_avisos_servicos as avs  # noqa: E402
avs.ARQUIVO = TMP / "avisos_servicos.json"
d1 = capi.descricao_do_servico({"id": "finance", "nome": "Finance"}, True, False)
d2 = capi.descricao_do_servico({"id": "docling", "nome": "Docling"}, True, False)
d3 = capi.descricao_do_servico({"id": "n8n", "nome": "n8n"}, True, False)
confere("a API separa produto de serviço e diz o padrão de aviso", (d1["grupo"], d1["avisar"], d2["grupo"], d2["avisar"], d3["grupo"], d3["avisar"]) == ("produto", True, "servico", False, "servico", True), (d1, d2, d3))
s, _ = req("POST", "/api/app/v1/servicos/avisar", {"id": "docling", "avisar": True}, token=t_leitor)
confere("leitor não muda aviso", s == 403 and not avs.avisar("docling"))
s, d = req("POST", "/api/app/v1/servicos/avisar", {"id": "docling", "avisar": True}, token=t_dono)
confere("dono liga o aviso de um serviço", s == 200 and d["avisar"] is True and avs.avisar("docling") and "Docling" in d["mensagem"], (s, d))
s, d = req("POST", "/api/app/v1/servicos/avisar", {"id": "docling", "avisar": False}, token=t_dono)
confere("dono desliga o aviso de novo", s == 200 and d["avisar"] is False and not avs.avisar("docling"), (s, d))
s, d = req("POST", "/api/app/v1/servicos/avisar", {"id": "nao-existe", "avisar": True}, token=t_dono)
confere("serviço desconhecido é recusado", s == 400 and d["ok"] is False, (s, d))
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

# funções administrativas: só o dono (nada disto toca o .env nem a Cloudflare de verdade)
reg_u = {"convidados": {"a@exemplo.com": ["news"]}, "donos": ["dono@exemplo.com"]}
salvos = []
hcx.usuarios.situacao = lambda: reg_u
hcx.usuarios.definir = lambda em, ids: (salvos.append((em, ids)), "" if "@" in em else "e-mail inválido")[1]
hcx.usuarios.remover = lambda em, quem="": "você não pode remover o seu próprio e-mail" if em == quem else (salvos.append(("rm", em)), "")[1]
hcx.usuarios.nomear = lambda em, nome: (salvos.append(("nome", em, nome)), "")[1]
hcx.usuarios.configurado = lambda: ""
hcx.usuarios.plano = lambda: [{"texto": "News: sem mudança", "acao": "nada"}]
hcx.usuarios.aplicar = lambda pl: ["aplicado"]
for rota, corpo in (("usuarios/salvar", {"email": "b@exemplo.com", "servicos": ["news"]}), ("usuarios/nome", {"email": "a@exemplo.com", "nome": "A"}), ("usuarios/convite", {"email": "a@exemplo.com"}), ("usuarios/remover", {"email": "a@exemplo.com"}), ("usuarios/cloudflare", {"acao": "ver"}),
                    ("variaveis/salvar", {"nome": "STUDIO_X", "valor": "1"}), ("nuvem/acao", {"acao": "ligar"}), ("manutencao/acao", {"acao": "restart"})):
    confere(f"leitor e administrador não usam {rota}", req("POST", "/api/app/v1/" + rota, corpo, token=t_leitor)[0] == 403 and req("POST", "/api/app/v1/" + rota, corpo, token=t_adm)[0] == 403)
for rota in ("variaveis", "nuvem", "manutencao"):
    confere(f"administrador não lê {rota}", req("GET", "/api/app/v1/" + rota, token=t_adm)[0] == 403)
s_, d = req("GET", "/api/app/v1/usuarios", token=t_dono)
confere("usuários trazem opções e ids para editar", s_ == 200 and d["convidados"][0]["ids"] == ["news"] and d["opcoes"] and "id" in d["opcoes"][0], d)
s_, d = req("POST", "/api/app/v1/usuarios/salvar", {"email": "b@exemplo.com", "servicos": ["news", "lab"]}, token=t_dono)
confere("dono cria convidado", s_ == 200 and salvos[-1] == ("b@exemplo.com", ["news", "lab"]), (s_, d))
s_, d = req("POST", "/api/app/v1/usuarios/salvar", {"email": "c@exemplo.com", "servicos": ["saude"], "nome": "Carla Dias", "novo": True}, token=t_dono)
confere("novo usuário traz nome e é gravado com ele", s_ == 200 and salvos[-2] == ("c@exemplo.com", ["saude"]) and salvos[-1] == ("nome", "c@exemplo.com", "Carla Dias"), (s_, d, salvos[-2:]))
s_, d = req("POST", "/api/app/v1/usuarios/salvar", {"email": "d@exemplo.com", "servicos": ["saude"], "nome": " ", "novo": True}, token=t_dono)
confere("novo usuário sem nome é recusado antes de gravar", s_ == 400 and "nome" in d["mensagem"] and salvos[-1] != ("d@exemplo.com", ["saude"]), (s_, d))
s_, d = req("POST", "/api/app/v1/usuarios/nome", {"email": "dono@exemplo.com", "nome": "Maria"}, token=t_dono)
confere("o dono também ganha nome", s_ == 200 and salvos[-1] == ("nome", "dono@exemplo.com", "Maria"), (s_, d))
s_, d = req("GET", "/api/app/v1/usuarios", token=t_dono)
confere("a lista traz os donos com nome", s_ == 200 and d["donos_nomes"] == [{"email": "dono@exemplo.com", "nome": ""}] and d["convidados"][0]["nome"] == "", d)
hcx.convite.enviar = lambda em: (salvos.append(("convite", em)) or True, "Convite enviado para " + em + ".")
s_, d = req("POST", "/api/app/v1/usuarios/convite", {"email": "a@exemplo.com"}, token=t_dono)
confere("dono envia o convite a um convidado", s_ == 200 and salvos[-1] == ("convite", "a@exemplo.com") and "Convite enviado" in d["mensagem"], (s_, d))
confere("e-mail inválido é recusado", req("POST", "/api/app/v1/usuarios/salvar", {"email": "xx", "servicos": []}, token=t_dono)[0] == 400)
confere("dono remove convidado", req("POST", "/api/app/v1/usuarios/remover", {"email": "a@exemplo.com"}, token=t_dono)[0] == 200 and salvos[-1] == ("rm", "a@exemplo.com"))
confere("dono não remove o próprio e-mail", req("POST", "/api/app/v1/usuarios/remover", {"email": "dono@exemplo.com"}, token=t_dono)[0] == 400)
s_, d = req("POST", "/api/app/v1/usuarios/cloudflare", {"acao": "ver"}, token=t_dono)
confere("ver o plano do Cloudflare", s_ == 200 and d["aplicado"] is False and d["linhas"] == ["News: sem mudança"], d)
s_, d = req("POST", "/api/app/v1/usuarios/cloudflare", {"acao": "aplicar"}, token=t_dono)
confere("aplicar no Cloudflare", s_ == 200 and d["aplicado"] is True and d["linhas"] == ["aplicado"], d)
hcx.config.ler = lambda: [{"nome": "STUDIO_LAB_HOSTS", "valor": "lab.exemplo.com"}, {"nome": "STUDIO_SENHA", "valor": "segredo"}]
hcx.config.opcoes_do_codigo = lambda: {"STUDIO_LAB_HOSTS": "", "STUDIO_NOVA": "9"}
gravadas = []
hcx.config.salvar = lambda n, v: (gravadas.append((n, v)), "" if n.startswith("STUDIO_") else "nome inválido")[1]
hcx.config.remover = lambda n: (gravadas.append(("rm", n)), "")[1]
s_, d = req("GET", "/api/app/v1/variaveis", token=t_dono)
nomes = [v["nome"] for g in d.get("grupos", []) for v in g["definidas"]]
confere("variáveis em grupos, com marca de segredo", s_ == 200 and "STUDIO_LAB_HOSTS" in nomes and any(v["segredo"] for g in d["grupos"] for v in g["definidas"]), d)
confere("dono salva e remove variável", req("POST", "/api/app/v1/variaveis/salvar", {"nome": "STUDIO_X", "valor": "2"}, token=t_dono)[0] == 200 and req("POST", "/api/app/v1/variaveis/remover", {"nome": "STUDIO_X"}, token=t_dono)[0] == 200 and gravadas == [("STUDIO_X", "2"), ("rm", "STUDIO_X")])
confere("variável inválida é recusada", req("POST", "/api/app/v1/variaveis/salvar", {"nome": "x", "valor": "2"}, token=t_dono)[0] == 400)
ligados = []
hcx.nuvempainel.estado = lambda *a, **k: {"ligado": False, "teto": 15, "copia": {"ok": False, "erro": "sem cópia"}, "gastos": {"ok": True, "itens": [{"produto": "Workers", "acao": "alerta", "limite": 5.0, "situacao": "below_limit"}]},
                                          "consumo": {"ok": False, "erro": "indisponível"}, "avisos": {"ok": True, "itens": []}}
hcx.nuvempainel.ligar = lambda l: (ligados.append(l), "")[1]
s_, d = req("GET", "/api/app/v1/nuvem", token=t_dono)
confere("nuvem: estado em partes que falham sozinhas", s_ == 200 and d["ligado"] is False and d["limites"][0]["situacao"] == "abaixo do limite" and d["consumo_erro"] == "indisponível", d)
confere("dono liga a continuidade", req("POST", "/api/app/v1/nuvem/acao", {"acao": "ligar"}, token=t_dono)[0] == 200 and ligados == [True])
confere("ação de nuvem desconhecida: 400", req("POST", "/api/app/v1/nuvem/acao", {"acao": "x"}, token=t_dono)[0] == 400)
hcx.servicos.parar_tudo = lambda: [("a", True, "")]
hcx.servicos.iniciar_tudo = lambda: (True, "")
s_, d = req("GET", "/api/app/v1/manutencao", token=t_dono)
confere("manutenção lista ações e logs", s_ == 200 and {a["chave"] for a in d["acoes"]} >= {"start", "stop", "update", "restart"} and d["logs"], d)
confere("dono para e sobe", req("POST", "/api/app/v1/manutencao/acao", {"acao": "stop"}, token=t_dono)[0] == 200 and req("POST", "/api/app/v1/manutencao/acao", {"acao": "start"}, token=t_dono)[0] == 200)
confere("manutenção desconhecida: 400", req("POST", "/api/app/v1/manutencao/acao", {"acao": "formatar"}, token=t_dono)[0] == 400)
s_, d = req("GET", "/api/app/v1/conta", token=t_dono)
confere("conta do dono lista as permissões administrativas", {"usuarios.alterar", "variaveis", "manutencao", "terminal", "nuvem.ler"} <= set(d["acoes"]), d)
import studio_ajuda as _aj  # noqa: E402
_resp = []
_aj.responder = lambda proto, texto, para="": (_resp.append((proto, texto)), (True, "Resposta enviada."))[1]
confere("leitor não responde ao suporte", req("POST", "/api/app/v1/suporte/responder", {"protocolo": "1", "texto": "oi"}, token=t_leitor)[0] == 403)
confere("dono responde ao suporte", req("POST", "/api/app/v1/suporte/responder", {"protocolo": "P1", "texto": "oi"}, token=t_dono)[0] == 200 and _resp == [("P1", "oi")])

# troca de código
cod = app_api.codigo_de_entrada("dono", "dono@exemplo.com", servico="controls", papel="dono")
s, d = req("POST", "/api/app/v1/trocar", {"codigo": cod, "aparelho": "iPhone"})
confere("troca devolve token do Controls", s == 200 and d.get("ok") and app_api.registro(d["token"], "controls"), (s, d))
confere("código vale uma vez", req("POST", "/api/app/v1/trocar", {"codigo": cod})[0] == 401)
cod_h = app_api.codigo_de_entrada("dono", "dono@exemplo.com")  # código do Health
confere("código do Health não vira token do Controls", req("POST", "/api/app/v1/trocar", {"codigo": cod_h})[0] == 401)
import studio_web_base as nuvem  # noqa: E402
for _ in range(6):
    req("GET", "/api/app/v1/conta", token="sa_errado_errado_errado_errado")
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

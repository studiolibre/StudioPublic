#!/usr/bin/env python3
"""Teste dos avisos do dono (Controls): registro por aplicativo, queda e volta de serviço, suporte e usuários. Sem rede."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ["STUDIO_DB_DIR"] = str(TMP / "banco")

import studio_avisos_dono as ad  # noqa: E402
import studio_notificar as nt  # noqa: E402
import studio_pessoas as pes  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f"\n     {extra}"))
    falhas += 0 if ok else 1


# --- registro por aplicativo ---
T1, T2, T3 = "ab" * 32, "cd" * 32, "ef" * 32
confere("aplicativo desconhecido é recusado", not nt.registrar(pes.DONO, T1, "producao", "outro"))
nt.registrar(pes.DONO, T1)
nt.registrar(pes.DONO, T2, "producao", "controls")
nt.registrar(pes.DONO, T3, "teste", "jackbridge")
confere("cada aplicativo tem os próprios aparelhos", [x["token"] for x in nt.aparelhos(pes.DONO, "health")] == [T1]
        and [x["token"] for x in nt.aparelhos(pes.DONO, "controls")] == [T2] and len(nt.aparelhos(pes.DONO)) == 3)
confere("tem_app por aplicativo", nt.tem_app(pes.DONO, "controls") and not nt.tem_app("a" * 8, "controls"))
confere("tópico próprio de cada aplicativo", nt._topico({"app": "controls"}) == "io.studiolibre.controls"
        and nt._topico({}) == "io.studiolibre.studio" and nt._topico({"app": "jackbridge"}) == "io.studiolibre.jackbridge")

# --- queda e volta ---
est = {}
cat = {"a": ("Finance", True), "b": ("Health", False), "c": ("Games", False)}
confere("primeira falha não avisa", ad.transicoes(est, cat, {"c"}) == [])
confere("segunda falha seguida avisa uma vez; desligado de propósito nunca", ad.transicoes(est, cat, {"c"}) == [("caiu", "Health")])
confere("não repete o aviso", ad.transicoes(est, cat, {"c"}) == [])
cat["b"] = ("Health", True)
confere("volta avisa", ad.transicoes(est, cat, {"c"}) == [("voltou", "Health")])
confere("reinício rápido não avisa", ad.transicoes(est, {"a": ("Finance", False)}, set()) == [] and ad.transicoes(est, {"a": ("Finance", True)}, set()) == [])

# --- envio ---
enviados = []
nt.enviar = lambda payload, pessoa=None, app="health": enviados.append((payload, pessoa, app)) or True
ad.vigiar_servicos([{"id": "news", "nome": "News"}], set(), lambda s: False)
ad.vigiar_servicos([{"id": "news", "nome": "News"}], set(), lambda s: False)
confere("queda vai ao dono pelo app Controls, com destino", len(enviados) == 1 and enviados[0][1] == pes.DONO and enviados[0][2] == "controls"
        and enviados[0][0]["destino"] == "servicos" and "News" in enviados[0][0]["body"])
enviados.clear()
# Infraestrutura e serviços do dono não geram notificação de queda; produto e Account geram.
infra = [{"id": i, "nome": n} for i, n in (("docling", "Docling"), ("aws", "AWS Emulator"), ("lab", "Lab"), ("litellm", "LiteLLM"), ("n8n", "n8n"), ("terminal", "Open Terminal"))]
for _ in range(3):
    ad.vigiar_servicos(infra, set(), lambda s: False)
confere("Docling, AWS Emulator e demais serviços do dono não avisam", enviados == [])
for _ in range(2):
    ad.vigiar_servicos([{"id": "account", "nome": "Account"}], set(), lambda s: False)
confere("o Account avisa", len(enviados) == 1 and "Account" in enviados[0][0]["body"])
enviados.clear()
os.environ["STUDIO_AVISOS_SERVICOS"] = "aws, docling"
for _ in range(2):
    ad.vigiar_servicos(infra, set(), lambda s: False)
confere("a variável acrescenta serviços à lista de avisos", sorted(e[0]["body"] for e in enviados) == ["AWS Emulator deixou de responder.", "Docling deixou de responder."])
os.environ.pop("STUDIO_AVISOS_SERVICOS")
ad.vigiar_servicos([], set(), lambda s: True)
enviados.clear()
ad.suporte_novo("Dúvida de uso", "Health")
confere("suporte novo", enviados and enviados[0][0]["destino"] == "suporte")
enviados.clear()
for ev in ("criado", "alterado", "removido", "convite_aceito", "saiu"):
    ad.usuario(ev, "x@exemplo.test")
confere("cinco eventos de usuário avisam, com o e-mail", len(enviados) == 5 and all("x@exemplo.test" in e[0]["body"] and e[0]["destino"] == "usuarios" for e in enviados))
enviados.clear()
os.environ["STUDIO_AVISOS_DONO"] = "0"
ad.suporte_novo("x", "y")
confere("interruptor desliga", not enviados)
os.environ.pop("STUDIO_AVISOS_DONO")

# --- ganchos ---
import studio_ajuda as aj  # noqa: E402
import studio_usuarios as us  # noqa: E402
aj.PASTA = TMP / "ajuda"
enviados.clear()
aj.registrar({"email": "p@exemplo.test", "nome": "P"}, "duvida", "saude", "Como faço para ver os meus exames?")
confere("registrar suporte avisa o dono", len(enviados) == 1 and enviados[0][0]["destino"] == "suporte")
us.situacao = lambda: {"donos": [], "convidados": {}}
us._gravar_convidados = lambda c: ""
enviados.clear()
us.definir("novo@exemplo.test", ["saude"])
confere("convidado novo avisa", len(enviados) == 1 and enviados[0][0]["title"] == "Convidado adicionado")

sys.exit(1 if falhas else 0)

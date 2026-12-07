#!/usr/bin/env python3
"""Teste das Novidades dos apps do iPhone: histórico por aplicativo (Novidades.json), botão no menu Conta, aviso depois da atualização e marca de versão no envio."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import json
import re

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f"\n     {extra}"))
    falhas += 0 if ok else 1


IOS = RAIZ / "iosapp"
projeto = (IOS / "project.yml").read_text(encoding="utf-8")
nov = (IOS / "StudioLibre" / "Novidades.swift").read_text(encoding="utf-8")
for pasta in ("StudioLibre", "Controls", "Jackbridge"):
    try:
        lista = json.loads((IOS / pasta / "Novidades.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        lista = None
        confere(f"{pasta}: Novidades.json existe e é JSON válido", False, str(e))
        continue
    ids = [e.get("id") for e in lista]
    confere(f"{pasta}: entradas com id inteiro único, data, título e itens", lista and len(set(ids)) == len(ids) and all(isinstance(i, int) for i in ids)
            and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", e.get("data", "")) and e.get("titulo") and e.get("itens") and all(isinstance(x, str) and x for x in e["itens"]) for e in lista))
    textos = " ".join(x for e in lista for x in e["itens"]).lower()
    confere(f"{pasta}: texto de produto, sem variável, comando nem caminho", not re.search(r"studio_|heimdall|\.py|\.sh|/api/", textos))
confere("Controls e Jackbridge compartilham o módulo de Novidades", projeto.count("StudioLibre/Novidades.swift") == 2)
confere("o app lembra a última novidade vista e só mostra o que é novo", "novidades_ultima_vista" in nov and "$0.id > ultima" in nov and "marcarVistas" in nov)
confere("o histórico mostra versão e compilação do app", "CFBundleShortVersionString" in nov and "CFBundleVersion" in nov)
confere("botão Novidades no menu Conta dos três apps", all("NovidadesView()" in (IOS / a).read_text(encoding="utf-8") for a in ("StudioLibre/Telas.swift", "Controls/Telas.swift", "Jackbridge/Telas.swift")))
confere("as novidades aparecem depois de cada atualização (Health só depois dos primeiros passos)", "novidadesAoAbrir(ativo: estado.primeirosPassosConcluidos)" in (IOS / "StudioLibre/Telas.swift").read_text(encoding="utf-8")
        and "novidadesAoAbrir()" in (IOS / "Controls/ControlsApp.swift").read_text(encoding="utf-8") and "novidadesAoAbrir()" in (IOS / "Jackbridge/JackbridgeApp.swift").read_text(encoding="utf-8"))
script = (RAIZ / "scripts" / "enviar_testflight_iphone.sh").read_text(encoding="utf-8")
confere("cada envio ao TestFlight cria a marca de versão ios-<app>-<versão> no git", 'git tag "ios-$NOME-$VERSAO"' in script)
confere("a versão é <série>.<n> (série em iosapp/versao.txt, n conta os envios) e a compilação é o mesmo n", 'VERSAO="$SERIE.$N"; BUILD="$N"' in script and 'MARKETING_VERSION="$VERSAO"' in script
        and re.fullmatch(r"\d+\.\d+", (IOS / "versao.txt").read_text(encoding="utf-8").strip()))
print("falhas: %d" % falhas)
raise SystemExit(1 if falhas else 0)

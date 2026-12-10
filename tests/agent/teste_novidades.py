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
confere("a janela usa sheet(item:) e há o texto padrão Correção de bugs e melhorias quando a versão muda sem entrada nova", ".sheet(item:" in nov and "Correção de bugs e melhorias" in nov and "novidades_versao_vista" in nov)
confere("a janela de novidades marca como vista ao aparecer, não ao fechar (aparece uma só vez)", "Novidades.marcarVistas()" in nov and "onDismiss" not in nov.split("private struct NovidadesAoAbrir")[1])
confere("as novidades aparecem depois de cada atualização (Health só depois dos primeiros passos)", "novidadesAoAbrir(ativo: estado.primeirosPassosConcluidos)" in (IOS / "StudioLibre/Telas.swift").read_text(encoding="utf-8")
        and "novidadesAoAbrir()" in (IOS / "Controls/ControlsApp.swift").read_text(encoding="utf-8") and "novidadesAoAbrir()" in (IOS / "Jackbridge/JackbridgeApp.swift").read_text(encoding="utf-8"))
script = (RAIZ / "scripts" / "enviar_testflight_iphone.sh").read_text(encoding="utf-8")
confere("cada envio ao TestFlight cria a marca de versão ios-<app>-<versão>-b<compilação> no git", 'git tag "ios-$NOME-$VERSAO-b$BUILD"' in script)
sys_path = str(RAIZ / "scripts")
_sys.path.insert(0, sys_path)
import versao_do_app as vd  # noqa: E402
E = lambda i, t: {"id": i, "tipo": t}
confere("regra: começa em 1.0.0; recurso sobe a 2ª casa, correção a 3ª, grande a 1ª (zerando as seguintes)", vd.versao([]) == "1.0.0" and vd.versao([E(1, "recurso"), E(2, "correcao"), E(3, "correcao")]) == "1.1.2"
        and vd.versao([E(1, "recurso"), E(2, "correcao"), E(3, "recurso")]) == "1.2.0" and vd.versao([E(1, "recurso"), E(2, "correcao"), E(3, "grande"), E(4, "correcao")]) == "2.0.1" and vd.versao([E(2, "recurso"), E(1, "grande")]) == "2.1.0")
confere("o app respeita o piso versao_base ao mostrar a versão de cada entrada", "versao_base" in nov and "versaoBase" in nov)
confere("versao_base impede a queda: recomeça do piso e aplica o tipo", vd.versao([E(1, "recurso"), {"id": 2, "tipo": "correcao", "versao_base": "2.16.0"}]) == "2.16.1")
try:
    vd.versao([{"id": 1, "tipo": "outro"}])
    confere("tipo desconhecido é recusado", False)
except ValueError:
    confere("tipo desconhecido é recusado", True)
confere("toda entrada tem tipo válido e a versão de cada app sai do histórico", all(e.get("tipo") in vd.TIPOS for p_ in ("StudioLibre", "Controls", "Jackbridge") for e in json.loads((IOS / p_ / "Novidades.json").read_text(encoding="utf-8")))
        and all(re.fullmatch(r"\d+\.\d+\.\d+", vd.do_app(p_)) for p_ in ("StudioLibre", "Controls", "Jackbridge")))
confere("o envio calcula a versão pela regra e a compilação é o contador de envios", "versao_do_app.py" in script and 'MARKETING_VERSION="$VERSAO"' in script and "BUILD=$(( $(git tag" in script)
confere("o app mostra a versão de cada entrada pela mesma regra", 'case "grande"' in nov and 'case "recurso"' in nov and "Versão \\(versoes" in nov)
print("falhas: %d" % falhas)
raise SystemExit(1 if falhas else 0)

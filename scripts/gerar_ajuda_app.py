#!/usr/bin/env python3
"""Gera AjudaSaude.json (perguntas frequentes e assuntos do suporte do Studio Health) dentro dos pacotes do iPhone e do Android, a partir de
studio_app_conta.ajuda('health'), para a Ajuda do app funcionar sem o servidor. --conferir só confere se estão em dia."""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import studio_app_conta as conta  # noqa: E402

DESTINOS = [RAIZ / "iosapp" / "StudioLibre" / "AjudaSaude.json", RAIZ / "androidapp" / "app" / "src" / "main" / "assets" / "AjudaSaude.json"]


def principal() -> int:
    d = conta.ajuda("health")
    texto = json.dumps({"ok": True, "perguntas": d["perguntas"], "assuntos": d["assuntos"]}, ensure_ascii=False, indent=1) + "\n"
    if "--conferir" in sys.argv:
        velhos = [str(a.relative_to(RAIZ)) for a in DESTINOS if not a.exists() or a.read_text(encoding="utf-8") != texto]
        if velhos:
            print("Ajuda do app desatualizada: " + ", ".join(velhos) + ". Rode python3 scripts/gerar_ajuda_app.py")
            return 1
        print("Ajuda do app em dia.")
        return 0
    for a in DESTINOS:
        a.write_text(texto, encoding="utf-8")
    print("Gerado:", ", ".join(str(a.relative_to(RAIZ)) for a in DESTINOS))
    return 0


if __name__ == "__main__":
    sys.exit(principal())

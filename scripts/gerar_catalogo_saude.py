#!/usr/bin/env python3
"""Gera cloudflare/continuity/saude_catalogo.js a partir do catálogo de exames do Python (fonte única; --conferir acusa defasagem)."""
import json, sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import studio_exames as e

dados = {
    "ANALITOS": [[a[0], a[1], a[2], a[3], a[4], list(a[5])] for a in e.ANALITOS],
    "SUBGRUPOS": {g: [[n, c] for n, c in v] for g, v in e._SUBGRUPOS.items()},
    "GRUPO_POR_NOME": [[g, p] for g, p in e._GRUPO_POR_NOME],
}
saida = "// Gerado por scripts/gerar_catalogo_saude.py a partir de studio_exames.py. Não edite à mão.\nexport const CATALOGO = " + json.dumps(dados, ensure_ascii=False, indent=1) + ";\n"
alvo = RAIZ / "cloudflare/continuity/saude_catalogo.js"
if "--conferir" in sys.argv:
    print("Catálogo em dia." if alvo.exists() and alvo.read_text() == saida else "Catálogo defasado: rode scripts/gerar_catalogo_saude.py"); sys.exit(0 if alvo.exists() and alvo.read_text() == saida else 1)
alvo.write_text(saida); print("Catálogo gerado:", len(dados["ANALITOS"]), "exames")

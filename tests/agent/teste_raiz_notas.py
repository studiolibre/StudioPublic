#!/usr/bin/env python3
"""Testa a raiz Studio Board do app Notas: caminhos, nomes antigos aceitos, laço evitado e a cópia sem apagar nada (sem Mac)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import os
os.environ.pop("STUDIO_NOTAS_RAIZ", None)
import studio_agente as ag  # noqa: E402

falhas = 0


def confere(nome, cond, detalhe=""):
    global falhas
    print(("ok   " if cond else "FALHOU ") + nome + ("" if cond else f"  -> {detalhe}"))
    falhas += 0 if cond else 1


confere("raiz nova", ag.RAIZ_NOTAS == "Studio Board" and ag.RAIZ_ANTIGA == "Heimdall-ai")
confere("digest vai para a raiz nova", ag.caminho_notas("Digest") == "Studio Board/Digest")
confere("tema de estudo vai para Estudos", ag.caminho_notas("python") == "Studio Board/Estudos/python")
confere("nome antigo de finanças grava na pasta nova", ag.caminho_notas("Heimdall Finanças") == "Studio Board/Studio Finance")
confere("nome antigo do catálogo grava na pasta nova", ag.caminho_notas("Heimdall Notas") == "Studio Board/Catálogo")
confere("nome antigo do digest cai na pasta atual", ag.caminho_notas("Heimdall Digest") == "Studio Board/Digest")
confere("raiz nova, raiz antiga e pastas novas nunca são lidas como fonte",
        all(ag.pasta_ignorada(n) for n in ("Studio Board", "Studio Hub", "Heimdall-ai", "Studio Finance", "Catálogo", "Heimdall Notas")))
confere("pasta pessoal comum continua lida", not ag.pasta_ignorada("Receitas") and not ag.pasta_ignorada("Notas"))
confere("nenhum nome do caminho novo leva Heimdall", "heimdall" not in ag.caminho_notas("Heimdall Finanças").lower())

import mover_notas_antigas as mv  # noqa: E402

destinos = [d for _, d in mv.MAPA]
confere("destinos todos dentro da raiz nova", all(d.startswith("Studio Board/") for d in destinos))
confere("só copia: o script não move nem apaga", "move" not in mv.AS_COPIAR.split("on run")[1].lower() and "delete" not in mv.AS_COPIAR.lower())
confere("cria nota nova e pula as que já existem", "make new note" in mv.AS_COPIAR and "jaTem does not contain" in mv.AS_COPIAR)
confere("origem da raiz antiga está no mapa", (f"{ag.RAIZ_ANTIGA}/Saúde", "Studio Board/Saúde") in mv.MAPA and ("Heimdall Finanças", "Studio Board/Studio Finance") in mv.MAPA)
# ---- peneirar as notas soltas: pelo título, pelo texto e pelo cofre ----
import tempfile  # noqa: E402
from pathlib import Path as _P  # noqa: E402
_tmp = _P(tempfile.mkdtemp())
(_tmp / "knowledge" / "Hermetismo").mkdir(parents=True)
(_tmp / "vault" / "hermetismo").mkdir(parents=True)
(_tmp / "vault" / "monitor-de-privacidade").mkdir(parents=True)
(_tmp / "vault" / "gitops").mkdir(parents=True)
(_tmp / "vault" / "hermetismo" / "alma-como-essencia-imortal.md").write_text("x", encoding="utf-8")
(_tmp / "vault" / "monitor-de-privacidade" / "e-mails-oficiais-2026-11-19-1944.md").write_text("x", encoding="utf-8")
(_tmp / "vault" / "gitops" / "revisao-de-commits-22-11-2026.md").write_text("x", encoding="utf-8")
ag.VAULT, ag.KNOWLEDGE = _tmp / "vault", _tmp / "knowledge"
_ix = mv.indice_cofre()
confere("cofre: nota de estudo vai para Estudos/<tema>", _ix.get("alma-como-essencia-imortal") == "Estudos/hermetismo", str(_ix))
confere("cofre: e-mails oficiais vão para o Monitor de Privacidade", _ix.get("e-mails-oficiais-2026-11-19-1944") == "Monitor de Privacidade")
confere("cofre: revisão de commits vai para GitOps", _ix.get("revisao-de-commits-22-11-2026") == "GitOps")
confere("título Digest e Second Brain são classificados sem o cofre", mv.classificar("Digest 2026-11-01 6h", "") == "Digest" and mv.classificar("Second Brain: atenção", "") == "Second Brain")

confere("avisos de diários e e-mail oficial vão para o Monitor de Privacidade", mv.classificar("Diários oficiais: consulta incompleta", "") == "Monitor de Privacidade" and mv.classificar("E-mail oficial: falha na verificação", "") == "Monitor de Privacidade")
sys_exit = 1 if falhas else 0
print("FALHAS:", falhas)
raise SystemExit(sys_exit)

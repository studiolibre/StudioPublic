#!/usr/bin/env python3
"""Testa a pasta de dados (studio_home.py): ordem de busca, falha clara e nenhum módulo deduzindo dados do lugar do próprio código.
    python tests/core/test_home.py
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "CLAUDE.md").exists())
_sys.path.insert(0, str(RAIZ))
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

falhas = 0


def ok(cond, msg):
    global falhas
    print(("ok      " if cond else "FALHOU  ") + msg)
    if not cond:
        falhas += 1


def rodar(codigo, env_extra, cwd, home_do_usuario):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home_do_usuario), "PYTHONPATH": os.pathsep.join([str(RAIZ), str(Path(__import__("studio_home").__file__).resolve().parent)])}
    env.update(env_extra)
    return subprocess.run([sys.executable, "-c", codigo], env=env, cwd=cwd, capture_output=True, text=True)


tmp = Path(tempfile.mkdtemp(prefix="studio-home-"))
dados = tmp / "dados"; dados.mkdir(); (dados / ".env").write_text("A=1\n")
casa = tmp / "casa"; casa.mkdir()
outro = tmp / "outro"; outro.mkdir()

# 1. STUDIO_HOME definida, com o código em outra pasta
r = rodar("import studio_home as h; print(h.home()); print(h.env_file()); print(h.data_dir('db'))", {"STUDIO_HOME": str(dados)}, outro, casa)
linhas = r.stdout.split()
ok(r.returncode == 0 and Path(linhas[0]) == dados, "STUDIO_HOME definida vale, com o código fora da pasta de dados")
ok(Path(linhas[1]) == dados / ".env" and Path(linhas[2]) == dados / "db", "env_file e data_dir saem da pasta de dados")

# 2. STUDIO_HOME apontando para pasta inexistente falha em voz alta
r = rodar("import studio_home as h; h.home()", {"STUDIO_HOME": str(tmp / "nao_existe")}, outro, casa)
ok(r.returncode != 0 and "STUDIO_HOME" in r.stderr, "STUDIO_HOME inexistente falha com mensagem clara")

# 3. Sem variável: ~/StudioPublic com .env
(casa / "StudioPublic").mkdir(); (casa / "StudioPublic" / ".env").write_text("")
r = rodar("import studio_home as h; print(h.home())", {}, outro, casa)
ok(r.returncode == 0 and Path(r.stdout.strip()) == (casa / "StudioPublic"), "sem variável, usa ~/StudioPublic quando tem .env")
(casa / "StudioPublic" / ".env").unlink()

# 4. Sem variável e sem .env em lugar nenhum: falha
r = rodar("import studio_home as h; h.home()", {}, outro, casa)
ok(r.returncode != 0 and "STUDIO_HOME" in r.stderr, "sem variável e sem .env, falha em vez de adivinhar")

# 5. ~/StudioLibre/data como último recurso
(casa / "StudioLibre" / "data").mkdir(parents=True); (casa / "StudioLibre" / "data" / ".env").write_text("")
r = rodar("import studio_home as h; print(h.home())", {}, outro, casa)
ok(r.returncode == 0 and Path(r.stdout.strip()) == (casa / "StudioLibre" / "data"), "último recurso: ~/StudioLibre/data")

# 6. A pasta de dados nunca entra no caminho de importação
r = rodar("import sys, studio_home as h; h.home(); print(str(h.home()) in sys.path)", {"STUDIO_HOME": str(dados)}, outro, casa)
ok(r.stdout.strip() == "False", "a pasta de dados não entra no sys.path")

# 7. O módulo de pastas segue a pasta de dados, não o código
r = rodar("import studio_pastas as p; print(p.db()); print(p.finance())", {"STUDIO_HOME": str(dados)}, outro, casa)
ok(r.returncode == 0 and all(l.startswith(str(dados)) for l in r.stdout.split()), "studio_pastas usa a pasta de dados")

# 8. Nenhum módulo deduz caminho de dados do lugar do próprio arquivo
DADOS = r'(\.env|"db"|"finance"|"health"|"brain"|"knowledge"|"logs"|"data"|\.studio_desligados|\.studio_avisos_servicos|\.email_oficial_estado)'
CODIGO = r'(PROJECT_DIR|AQUI|BASE_DIR|RAIZ|Path\(__file__\)\.resolve\(\)\.parent|os\.path\.dirname\(os\.path\.abspath\(__file__\)\))'
suspeitos = []
git = subprocess.run(["git", "ls-files", "*.py"], cwd=RAIZ, capture_output=True, text=True)
for f in git.stdout.split():
    if f.startswith("tests/") or f.startswith("scripts/"):
        continue
    for i, linha in enumerate((RAIZ / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if linha.lstrip().startswith("#"):
            continue
        if re.search(CODIGO + r'\s*/\s*' + DADOS, linha) or re.search(r'studio_pastas\.\w+\(' + CODIGO + r'[,)]', linha):
            suspeitos.append(f"{f}:{i}")
ok(not suspeitos, "nenhum módulo deriva caminho de dados do lugar do código" + ("" if not suspeitos else ": " + ", ".join(suspeitos[:10])))

print()
print("FALHOU" if falhas else "Tudo certo.")
sys.exit(1 if falhas else 0)

"""As perguntas frequentes registradas pelos apps são idênticas, em conteúdo e em ordem, às que o Core trazia antes da inversão."""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]

def _fonte(arquivo):
    """Caminho do arquivo de um módulo: da raiz do repositório ou, para os módulos do Core, de onde o Python o encontra."""
    import importlib.util as _iu
    from pathlib import Path as _P
    p = _P(RAIZ) / arquivo
    if p.exists():
        return p
    spec = _iu.find_spec(arquivo[:-3]) if arquivo.endswith(".py") else None
    return _P(spec.origin) if spec and spec.origin else p

sys.path.insert(0, str(RAIZ))
import studio_ajuda as aj  # noqa: E402

snap = json.loads((Path(__file__).with_name("ajuda_faq_snapshot.json")).read_text(encoding="utf-8"))
falhas = 0


def ok(c, n):
    global falhas
    print(("ok      " if c else "FALHOU  ") + n)
    falhas += 0 if c else 1


ok(list(aj.SERVICOS.items()) == [tuple(x) for x in snap["SERVICOS"]], "lista de serviços igual e na mesma ordem")
ok({k: [list(x) for x in v] for k, v in aj.FAQ.items()} == snap["FAQ"], "perguntas e respostas iguais")
t = _fonte("studio_ajuda.py").read_text(encoding="utf-8")
ok("Cada app registra" in t and '"controls": "Controls"' not in t, "o Core não traz mais o nome nem as perguntas dos apps")
sys.exit(1 if falhas else 0)

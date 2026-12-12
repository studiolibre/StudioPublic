"""Registro de módulos entre o Core e os apps: o Core pede pelo nome e nunca importa o app."""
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

import studio_registry as r  # noqa: E402

falhas = 0


def ok(cond, nome):
    global falhas
    print(("ok      " if cond else "FALHOU  ") + nome)
    if not cond:
        falhas += 1


r.limpar()
ok(r.modulo("inexistente", obrigatorio=False) is None, "chave sem app devolve None quando não é obrigatória")
try:
    r.modulo("inexistente")
    ok(False, "chave obrigatória sem app falha")
except r.ModuloNaoRegistrado as e:
    ok("inexistente" in str(e), "chave obrigatória sem app falha com mensagem clara")

obj = object()
r.registrar("teste", obj)
ok(r.modulo("teste") is obj, "módulo registrado é devolvido")

r.limpar()
for _m in ('studio_app_api','studio_integracoes'):
    sys.modules.pop(_m, None)   # força o app a se registrar de novo ao ser carregado
m = r.modulo("app_api")   # o ponto de entrada studio_apps registra os apps instalados
ok(m is not None and hasattr(m, "ativa"), "ponto de entrada studio_apps registra o app_api")

# o Core não importa mais os apps de forma direta
for arq in ("studio_account.py", "studio_app_conta.py", "studio_continuidade.py"):
    t = _fonte(arq).read_text(encoding="utf-8")
    ok("import studio_app_api" not in t and "import studio_integracoes" not in t, f"{arq} não importa app direto")

sys.exit(1 if falhas else 0)

"""Registro de módulos entre o Core e os apps.

O Core nunca importa um app. Quando precisa de algo que pertence a um app (a API do app do iPhone, a caixa de saúde), pede ao registro
pelo nome combinado: `studio_registry.modulo("app_api")`. Cada app registra o seu módulo ao ser carregado
(`studio_registry.registrar("app_api", sys.modules[__name__])`), e o ponto de entrada de cada serviço importa `studio_apps`, que carrega
os apps instalados. Sem o app instalado, o pedido falha com uma mensagem clara, e `modulo(..., obrigatorio=False)` devolve None.
"""
import importlib
import sys

_REGISTRO: dict = {}


class ModuloNaoRegistrado(ImportError):
    pass


def registrar(chave: str, modulo) -> None:
    _REGISTRO[chave] = modulo


def modulo(chave: str, obrigatorio: bool = True):
    if chave not in _REGISTRO:
        try:
            importlib.import_module("studio_apps")   # ponto de entrada fora do Core: carrega os apps instalados
        except ImportError:
            pass
    if chave in _REGISTRO:
        return _REGISTRO[chave]
    if obrigatorio:
        raise ModuloNaoRegistrado(f"Nenhum app registrou '{chave}'. Instale o app que o fornece e importe studio_apps no ponto de entrada.")
    return None


def limpar() -> None:
    """Só para testes."""
    _REGISTRO.clear()
    sys.modules.pop("studio_apps", None)

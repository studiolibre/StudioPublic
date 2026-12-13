"""Ponto de entrada do módulo de interface do StudioLibre.

O módulo em si fica no repositório Core (studiolibre_design_system.py na raiz) e, até o fim da migração, também no StudioPrivate (pasta
pacote/, cópia idêntica). Este arquivo só o localiza e o carrega, para que `import studiolibre_design_system` continue funcionando em todo
o código. Ordem de busca: variável STUDIO_CORE, a pasta Core ao lado (~/StudioLibre/Core), a variável STUDIO_PRIVADO, a pasta .privado/ deste
repositório (usada na implantação) e a pasta StudioPrivate ao lado deste repositório.
"""
import importlib.util
import os
import sys
from pathlib import Path

_AQUI = Path(__file__).resolve().parent


def _localizar() -> Path:
    for base in (os.environ.get("STUDIO_CORE"), str(Path.home() / "StudioLibre" / "Core"), str(_AQUI.parent / "Core")):
        if base and (Path(base) / "studiolibre_design_system.py").is_file():
            return Path(base) / "studiolibre_design_system.py"
    candidatos = []
    if os.environ.get("STUDIO_PRIVADO"):
        candidatos.append(Path(os.environ["STUDIO_PRIVADO"]))
    candidatos += [_AQUI / ".privado", _AQUI.parent / "StudioPrivate", _AQUI.parent / "studioprivate"]
    for base in candidatos:
        arq = base / "pacote" / "studiolibre_design_system.py"
        if arq.is_file():
            return arq
    raise ImportError("Módulo de interface não encontrado. Clone o repositório privado ao lado deste (StudioPrivate) ou defina STUDIO_PRIVADO.")


def _carregar():
    arq = _localizar()
    spec = importlib.util.spec_from_file_location("studiolibre_design_system", arq)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["studiolibre_design_system"] = modulo   # os testes e os serviços recebem o módulo real, não este arquivo
    spec.loader.exec_module(modulo)
    return modulo


_carregar()

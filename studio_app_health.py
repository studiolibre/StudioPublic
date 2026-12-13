"""O app Health se registra no Core e na camada de execução (o Mac e o Worker chamam o Health pelo registro, sem importar módulo de saúde).

Cada chave aponta para um módulo do app Health; quem precisa de saúde pede `studio_registry.modulo("exames")` e assim por diante.
Sem o Health instalado, o pedido falha com uma mensagem clara (ou devolve None, com obrigatorio=False).
"""
import importlib

import studio_registry

MODULOS = {
    "saude": "studio_saude",
    "saude_diaria": "studio_saude_diaria",
    "saude_rotina": "studio_saude_rotina",
    "exames": "studio_exames",
    "clinico": "studio_clinico",
    "analista_saude": "studio_analista_saude",
    "anomalias": "studio_anomalias",
}

for _chave, _nome in MODULOS.items():
    studio_registry.registrar(_chave, importlib.import_module(_nome))

"""Ponto de entrada que carrega os apps instalados e os registra no Core (camada de execução, não faz parte do Core).

Hoje, com tudo no mesmo repositório, importa os apps que o Core consulta pelo registro. Cada app que sai do repositório entra aqui
como um try/except de importação, porque o Mac pode ter só alguns clonados.
"""
for _nome in ("studio_app_api", "studio_integracoes", "studio_app_health", "studio_tools_finance", "studio_tools_learn", "studio_correio"):
    try:
        __import__(_nome)
    except ModuleNotFoundError as _e:
        if _e.name != _nome:   # o app existe mas um módulo dele falhou: o erro aparece
            raise

"""Carrega as perguntas frequentes dos apps instalados e as registra no Core (camada de execução, não faz parte do Core).

Cada app que sai do repositório continua entrando aqui como uma importação opcional. A ordem é a da lista de serviços na tela de ajuda.
"""
for _nome in ("studio_faq_controls", "studio_faq_finance", "studio_faq_health", "studio_faq_news", "studio_faq_learn", "studio_faq_trading",
              "studio_faq_miner", "studio_faq_board", "studio_faq_games", "studio_faq_lab", "studio_faq_chat"):
    try:
        __import__(_nome)
    except ModuleNotFoundError as _e:
        if _e.name != _nome:   # o app existe mas um módulo dele falhou: o erro aparece
            raise

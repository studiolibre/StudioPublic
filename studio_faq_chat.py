"""Perguntas frequentes do serviço Chat, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('chat', 'Chat', [
    ("Como troco de modelo ou crio um projeto?",
     "Use o seletor de modelos do chat. Cada modelo (General, Alerts, Notes, Health, Finance, Code, Learn) tem seu próprio conjunto de funções."),
    ("As conversas usam a nuvem?",
     "Depende da configuração do dono. Com a nuvem ligada, o chat usa modelos da Cloudflare; sem ela, usa os modelos locais do Mac."),
])

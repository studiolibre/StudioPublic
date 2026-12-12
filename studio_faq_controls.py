"""Perguntas frequentes do serviço Controls, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('controls', 'Controls', [
    ("O que posso fazer no Controls?",
     "Ligar, parar e reiniciar os serviços, acompanhar o consumo da nuvem, gerenciar usuários e editar as variáveis do ambiente em Ajustes. O Controls é exclusivo do dono."),
    ("Mudei uma variável em Ajustes e nada mudou. Por quê?",
     "Salvar grava o valor na hora, mas cada serviço só lê o valor novo ao reiniciar. Use o botão Recarregar StudioLibre, no fim da página de Ajustes."),
    ("Como acompanho o gasto da nuvem?",
     "Na aba Nuvem, com as subabas Continuidade e Consumo de IA, que mostram o consumo e os limites de gasto configurados."),
])

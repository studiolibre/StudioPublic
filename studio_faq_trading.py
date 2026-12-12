"""Perguntas frequentes do serviço Trading, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('trading', 'Trading', [
    ("O Trading faz operações de verdade?",
     "Não. É uma mesa em simulação: nenhuma ordem é enviada a corretora e nenhum dinheiro real é usado. A conta simulada começa com um caixa inicial que você define em Ajustes, na aba Conta."),
    ("Como envio uma ordem?",
     "Na Mesa, informe o código do ativo, a quantidade e o tipo (a mercado ou limitada) e use Comprar ou Vender. A ordem a mercado executa ao preço atual; a limitada fica aberta até o preço alcançar o limite. Os atalhos de teclado da Mesa estão no Guia de comandos."),
    ("Para que servem os limites?",
     "O limite por ordem recusa ordens grandes demais, o limite de perda por dia bloqueia novas compras quando o resultado do dia passa dele, e o máximo de ordens abertas evita acúmulo. As ordens recusadas aparecem no Histórico com o motivo. Fechar posição nunca é bloqueado pelos limites."),
    ("De onde vêm as cotações?",
     "Por padrão, as cotações são reais, da B3, pela brapi (um token da brapi, configurado por quem administra o StudioLibre, amplia o acesso). Em Ajustes, na aba Cotações, você pode trocar a fonte por simulada (preços gerados, sem internet) ou manual (você informa o preço de cada ativo)."),
    ("A inteligência artificial recomenda comprar ou vender?",
     "Nunca. Os sinais descrevem de forma objetiva o movimento recente do preço, e o campo Perguntar explica os números da conta. A decisão é sempre sua, e nada aqui é aconselhamento financeiro."),
])

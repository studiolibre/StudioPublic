"""Perguntas frequentes do serviço Finance, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('finance', 'Finance', [
    ("De onde vêm os dados do Finance?",
     "Das contas conectadas pelo Open Finance (por meio da Pluggy), de planilhas, de boletos e de arquivos que você envia. Os valores exibidos refletem o que essas fontes informaram."),
    ("O que o campo Perguntar do Finance enxerga?",
     "Somente os dados da tela em que você está, no período exibido. Ele não executa pagamentos nem altera dados."),
    ("Não vejo um lançamento recente. O que pode ter acontecido?",
     "A instituição financeira pode ainda não ter informado o lançamento, ou a conexão pode precisar de nova autorização. Verifique o estado da conexão nos Ajustes do Finance."),
])

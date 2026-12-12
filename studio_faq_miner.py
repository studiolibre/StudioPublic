"""Perguntas frequentes do serviço Miner, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('miner', 'Miner', [
    ("O que o Studio Miner faz?",
     "Acompanha fontes públicas e reúne o que pede atenção em cinco áreas: Identidade, Cidadania, Patrimônio, Carreira e Rotina. Ele informa o que a fonte registra; não substitui um parecer jurídico."),
    ("O que significa aceitar um item?",
     "Nada vira lembrete ou evento sem o seu aceite. Ao aceitar, o item com prazo oficial vira evento no Calendário e os demais viram lembrete. Você também pode adiar para rever depois ou ignorar."),
    ("Como o Miner trata boletos?",
     "Apenas identifica que o aviso trata de boleto. Se o Studio Finance estiver ativo, o botão Abrir no Studio Finance leva à conferência lá; o Miner não paga nem confere valores."),
    ("Posso escolher a área que abre primeiro?",
     "Sim. Em Ajustes, na subaba Perfil, escolha a área inicial."),
    ("Como acompanho intimações e processos?",
     "Em Ajustes, na subaba Cidadania, informe seu nome completo, o número e a UF da OAB (se for advogado) e os números dos processos que você acompanha. Todos os dias o Miner consulta o Diário de Justiça Eletrônico Nacional e avisa as comunicações novas, com o que o ato significa e uma estimativa de prazo. Para cada processo informado, o Miner também avisa os andamentos novos registrados pelo CNJ (DataJud), com alguns dias de atraso e sem o texto das decisões; processos sigilosos e do STF não aparecem ali. A busca por nome pode trazer homônimos, por isso o aviso pede conferência. A estimativa de prazo considera feriados nacionais, estaduais e municipais, o recesso forense e as suspensões que você informar em Ajustes (informe também o município do foro, como Campinas/SP, padrão ou por processo); o aviso diz o que foi considerado. Feriado local e suspensão de prazo precisam ser comprovados no ato do recurso, e a estimativa nunca substitui a conferência no processo e no calendário do tribunal."),
    ("Como o Miner lê o meu e-mail?",
     "Em Ajustes, na subaba Fontes, conecte a conta com uma senha de aplicativo (Gmail, Outlook, iCloud, Yahoo, UOL, Zoho ou outro servidor IMAP). A leitura é só de consulta: nada é marcado como lido, movido, apagado nem enviado, e a caixa não é guardada. Você cria rotinas com remetente ou domínio e, se quiser, uma palavra; cada e-mail que casar vira um aviso na área Rotina. Remover a conta apaga a senha. Algumas contas, como as de empresa, podem bloquear esse tipo de acesso."),
    ("Como uso as outras fontes da Cidadania?",
     "Em Ajustes, na subaba Fontes, ative as que interessam e informe os termos de busca: Diário Oficial da União, legislação, editais e sanções, diários municipais, certidões, agendamentos e o webservice dos tribunais. Você pode registrar a validade das suas certidões e receber o aviso antes de vencerem. Logins e senhas ficam num cofre cifrado e não aparecem em avisos. O Miner informa o que a fonte registra e nunca substitui a conferência no site oficial."),
    ("Como acompanho vazamentos, domínios, veículos, concursos e páginas?",
     "Em Ajustes, na subaba Fontes, preencha as fontes que interessam. Vazamentos: informe os seus e-mails e confirme que são seus; o Miner avisa cada vazamento conhecido em que eles aparecem. Domínios e veículos: informe os domínios e o código Fipe para receber o aviso de vencimento e de variação de preço. Vagas de emprego: informe cargos e escolha Vagas.com.br e Gupy; o aviso traz cada vaga nova (também dá para incluir vagas para pessoas com deficiência; LinkedIn e Catho não permitem leitura automática, então crie o alerta de vagas no site deles e marque a leitura de alertas por e-mail, com o Correio conectado). Concursos, editais e bolsas: informe termos e páginas ou feeds de oportunidades. Monitor de páginas: informe páginas públicas e, se quiser, um termo; o aviso vem quando o texto muda. O Miner respeita as regras de leitura de cada site e não usa login nem resolve captcha."),
])

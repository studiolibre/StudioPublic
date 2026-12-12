#!/usr/bin/env python3
"""Ajuda e suporte do StudioLibre, em um lugar só (hospedado no Account): perguntas frequentes de todos os serviços, formulário de suporte
e as páginas de Termos de Uso e de Privacidade, que o rodapé de todos os serviços liga (studiolibre_design_system.rodape).

Suporte: a mensagem recebe um protocolo, é gravada em db/suporte/mensagens.jsonl (permissão 600) e, se o envio de e-mail estiver configurado, segue para
o endereço de suporte pelo Cloudflare Email Sending (POST /email/sending/send). Sem a configuração, a mensagem fica só gravada e a página diz isso.
Variáveis no .env: STUDIO_SUPORTE_EMAIL=1 liga o envio; STUDIO_SUPORTE_DE (remetente no domínio já ativado no Email Sending) e
STUDIO_SUPORTE_PARA (destino; padrão ajuda@studiolibre.io); CLOUDFLARE_API_TOKEN e CLOUDFLARE_ACCOUNT_ID, como nos demais usos da Cloudflare.
STUDIO_POLITICA_APROVADA=1 tira o aviso de minuta das páginas de política, depois que o texto for revisado e aprovado pelo dono.
"""
import html
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
import studio_home

import studiolibre_design_system as design

AQUI = Path(__file__).resolve().parent
e = html.escape
REMETENTES = {"convite": "convite@studiolibre.io", "ajuda": "ajuda@studiolibre.io", "vendas": "vendas@studiolibre.io"}   # um endereço por finalidade
NOME_REMETENTE = "Equipe StudioLibre"
EMAIL_AJUDA = REMETENTES["ajuda"]
PASTA = studio_home.data_dir("db") / "suporte"
LIMITE_POR_HORA = 5
MAX_MENSAGEM = 4000
MIN_MENSAGEM = 10
VERSAO_POLITICA = "2026-11-24"

ASSUNTOS = {"duvida": "Dúvida de uso", "problema": "Problema ou erro", "sugestao": "Sugestão", "dados": "Pedido sobre os meus dados (acesso, correção ou exclusão)", "outro": "Outro assunto"}

SERVICOS = {
    "geral": "Geral",
    "account": "Account", "controls": "Controls", "finance": "Finance", "saude": "Health", "news": "News",
    "learn": "Learn", "trading": "Trading", "miner": "Miner", "memory": "Board", "jogos": "Games", "lab": "Lab", "chat": "Chat",
}

# Perguntas frequentes: uma lista de (pergunta, resposta) por serviço. Linguagem de produto: clara, objetiva e neutra.
FAQ = {
    "geral": [
        ("Como entro nos serviços do StudioLibre?",
         "O acesso é pelo Cloudflare Access, com a sua conta Microsoft e a aprovação no Microsoft Authenticator. Depois de entrar, o menu Conta, no alto de qualquer página, leva a todos os serviços a que você tem acesso."),
        ("Como navego com leitor de tela ou só com o teclado?",
         "Todas as páginas têm o link Pular para o conteúdo no início, um único título principal e abas com setas, Home e End (as setas já abrem a aba). Option+Shift+1 a 5 abre a aba pelo número no macOS, e Alt+Shift+1 a 5 no Windows e no Linux (cada serviço tem no máximo 5 posições; se a quinta for o menu Mais, o mesmo atalho o abre). Nos serviços com o campo Perguntar, Option+Shift+P (Alt+Shift+P no Windows e no Linux) leva ao campo. A tabela completa está no Guia de comandos."),
        ("O que é o campo Perguntar e posso confiar nas respostas?",
         "O Perguntar responde com base apenas nos dados da tela em que você está. As respostas são geradas por inteligência artificial e podem conter erros: confira os números e as datas. As respostas não substituem orientação médica, jurídica, contábil ou financeira."),
        ("Quem pode ver os meus dados?",
         "Cada pessoa vê os próprios dados nos serviços que já separam os dados por pessoa. O dono do StudioLibre administra o ambiente. O texto completo está na Política de Privacidade, ligada no rodapé de todas as páginas."),
        ("Como falo com o suporte?",
         "Use o formulário desta página, em Falar com o suporte. Você recebe um número de protocolo para acompanhar o atendimento. Não inclua senhas, chaves nem números de cartão na mensagem."),
    ],
    "account": [
        ("Para que serve o Account?",
         "É a porta de entrada: mostra os serviços liberados para você, com um passo a passo de cada um, e reúne as Integrações, onde você liga o StudioLibre aos seus aplicativos."),
        ("Como ligo a Saúde do iPhone?",
         "Em Integrações, ative a Saúde, copie o token mostrado (ele aparece uma vez) e configure o app Health Auto Export no iPhone com o endereço e o token indicados na página."),
        ("Perdi o token da Saúde. O que faço?",
         "Em Integrações, use Trocar o token. O token anterior deixa de valer e um novo é mostrado uma única vez."),
    ],
    "controls": [
        ("O que posso fazer no Controls?",
         "Ligar, parar e reiniciar os serviços, acompanhar o consumo da nuvem, gerenciar usuários e editar as variáveis do ambiente em Ajustes. O Controls é exclusivo do dono."),
        ("Mudei uma variável em Ajustes e nada mudou. Por quê?",
         "Salvar grava o valor na hora, mas cada serviço só lê o valor novo ao reiniciar. Use o botão Recarregar StudioLibre, no fim da página de Ajustes."),
        ("Como acompanho o gasto da nuvem?",
         "Na aba Nuvem, com as subabas Continuidade e Consumo de IA, que mostram o consumo e os limites de gasto configurados."),
    ],
    "finance": [
        ("De onde vêm os dados do Finance?",
         "Das contas conectadas pelo Open Finance (por meio da Pluggy), de planilhas, de boletos e de arquivos que você envia. Os valores exibidos refletem o que essas fontes informaram."),
        ("O que o campo Perguntar do Finance enxerga?",
         "Somente os dados da tela em que você está, no período exibido. Ele não executa pagamentos nem altera dados."),
        ("Não vejo um lançamento recente. O que pode ter acontecido?",
         "A instituição financeira pode ainda não ter informado o lançamento, ou a conexão pode precisar de nova autorização. Verifique o estado da conexão nos Ajustes do Finance."),
    ],
    "saude": [
        ("De onde vêm os dados do Health?",
         "Do app Saúde do iPhone e do Apple Watch, enviados pelo Health Auto Export, e dos exames, receitas e encaminhamentos que você envia ao StudioLibre."),
        ("O Health faz diagnóstico?",
         "Não. As análises, os alertas e o relatório semanal são informativos e comparam suas medidas com o seu padrão recente. Em caso de sintoma ou dúvida, procure um profissional de saúde."),
        ("Por que um exame ficou pendente?",
         "Todo documento enviado fica pendente até a sua conferência, para que nenhum dado seja registrado sem a sua confirmação."),
        ("Como funcionam as sugestões de acompanhamento?",
         "Elas nascem dos seus documentos, exames e medidas. A lista mostra só o título; ao abrir uma sugestão você vê por que ela existe e de quais documentos veio, e só então escolhe Aceitar, Adiar ou Recusar. Nada vira lembrete ou evento sem o seu aceite."),
        ("Para que serve o registro de alimentação?",
         "Em Acompanhamento, na subaba Hábitos, você define metas diárias (água, frutas e legumes, passos e sono), anota por dia as porções de frutas, de legumes e verduras, de alimentos integrais e os copos de água, registra o humor do dia de 1 a 5 registra sintomas, e marca os remédios que tomou, escolhendo entre os das receitas ou cadastrando um remédio sem receita. A água do app Saúde também é lida. Com esses dados o Health sugere hábitos, como beber mais água ou incluir mais frutas e legumes, quando o seu registro indica essa necessidade. Com metas definidas, as sugestões usam o seu valor e a subaba mostra em quantos dos últimos 7 dias a meta foi cumprida. Depois de 14 dias de um hábito aceito, o Health compara a sua média antes e depois e avisa quando houve melhora. Em Ajustes, na subaba Lembretes, você escolhe os horários e os dias em que quer ser lembrado de tomar cada remédio e de registrar o humor; no humor, com até três horários por dia, cada aviso mostra a contagem (por exemplo, 2/3) e a nota do dia é a média dos registros. Cada vez que você marca Tomei, o Health guarda a hora (por exemplo, tomado às 06h e 14h); para um remédio tomado várias vezes ao dia, use Tomei de novo. Quando os seus registros mostram, por exemplo, humor melhor só no fim do dia com o remédio tomado mais tarde, o Health pode sugerir conversar com o médico sobre o horário; ele nunca muda dose ou remédio e não repete a sugestão que você recusou."),
    ],
    "news": [
        ("De onde vêm as notícias?",
         "De fontes que você escolhe. Em Ajustes, na subaba Fontes, você adiciona uma fonte com o nome, o endereço do feed e a categoria, e remove a que não quer mais (a remoção pede confirmação). O resumo de cada notícia é gerado por inteligência artificial e deve ser conferido na fonte original."),
        ("Como leio no iPhone?",
         "Copie o endereço do feed RSS da fonte e assine no seu leitor de RSS."),
    ],
    "learn": [
        ("Como começo a estudar?",
         "Crie uma pasta, escolha a categoria (aleatório ou sequencial) e o tipo, e importe PDF, Markdown, texto, Word, EPUB ou áudio. As subpastas herdam as configurações da pasta de cima."),
        ("Como funcionam os cards e as lições?",
         "Em pastas aleatórias, o Learn sorteia trechos para perguntas e respostas. Em pastas sequenciais, gera lições crescentes com exercícios. Em Ajustes você define quantos cards e lições recebe por dia e se quer notificações."),
        ("Como apago um estudo?",
         "Em Ajustes, cada pasta tem Arquivar, que a tira do Learn sem apagar os arquivos, e Excluir, que apaga de vez os arquivos, as lições, os estudos e os cards dela. A exclusão pede confirmação e não tem volta."),
        ("Meu áudio fica guardado?",
         "Por padrão, não: o áudio da sua resposta é apagado depois de transcrito. A opção de guardá-lo fica nos Ajustes do Learn."),
    ],
    "trading": [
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
    ],
    "miner": [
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
    ],
    "memory": [
        ("O que mostra a aba Notas?",
         "As notas e os documentos de estudo guardados pelo Board, com áudio, busca e o Catálogo de notas escritas. A aba Notas é exclusiva do dono da conta."),
        ("O que acontece quando salvo uma nota no Catálogo?",
         "A inteligência artificial separa a nota em ideias, contatos, endereços, lembretes e eventos. Lembretes e eventos vão para os apps Lembretes e Calendário, com a opção Desfazer. Se a data estiver ausente ou ambígua, o item fica pendente até você informá-la."),
        ("Como conecto o Dropbox ou o OneDrive?",
         "Em Conexões, na subaba Nuvem, toque em Conectar no serviço desejado e autorize no site do provedor. Há duas formas de conectar. A padrão é só de leitura: o Board não altera, move nem apaga nada na sua nuvem. A conexão com organização pede também a permissão de escrita e permite mover cada arquivo importado para a pasta Importados pelo StudioLibre, dentro da pasta vigiada; o Board nunca apaga arquivos. Depois informe a pasta a vigiar e, se quiser, marque Incluir subpastas (até 5 níveis) e, na conexão com organização, o movimento dos importados. A cada 15 minutos o Board importa os arquivos novos ou alterados para o seu acervo, e você pode tocar em Sincronizar agora. Arquivos que estão na pasta Importados não são importados de novo. Para retirar a permissão de escrita, desconecte, conecte de novo pela forma padrão e, se quiser, remova o acesso do StudioLibre nas configurações de segurança do Dropbox ou da conta Microsoft. Cada pessoa conecta a própria conta e só enxerga os próprios documentos. Desconectar apaga o acesso; os documentos já importados continuam no acervo. O iCloud Drive não oferece acesso a aplicativos de terceiros, e o Google Drive e o Box ainda não estão disponíveis."),
        ("Como conecto o OneNote, o Microsoft To Do, o Planner, o Calendário, os Contatos, o Google, o iCloud, o Notion, o Todoist e o Trello?",
         "Em Conexões, na subaba Apps, marque os serviços da Microsoft que o Board pode ler e toque em Conectar Microsoft. Você autoriza uma vez no site da Microsoft, com conta pessoal ou de trabalho ou escola, e a leitura passa a ser automática, a cada 15 minutos. Cada nota, tarefa, evento (de 30 dias atrás a 180 dias à frente) e contato vira um documento de texto no seu acervo, pesquisável junto com os demais e disponível no Perguntar. Se o item mudar no app, o mesmo documento é atualizado. O Board só lê: não altera nada no app. O Microsoft Planner só existe em conta Microsoft de trabalho ou escola; em conta pessoal ele é recusado e os outros serviços continuam. O iCloud não tem autorização por site: crie uma senha de aplicativo em account.apple.com, em Entrada e segurança (exige a verificação em duas etapas e funciona pelo navegador em qualquer sistema), e informe o Apple ID e essa senha na subaba Apps; nunca use a senha do Apple ID. O Board lê o Calendário e os Contatos do iCloud, não os Lembretes. O Google (Agenda principal, Tarefas e Contatos), o Notion, o Todoist e o Trello têm a própria seção. No Notion, você escolhe na autorização quais páginas compartilhar e o Board lê só elas; para incluir outras, conecte de novo e marque-as. Em todas: toque em Conectar e autorize no site do serviço; o Board lê as tarefas ativas do Todoist e os cartões dos quadros abertos do Trello. Se você revogar o acesso no app, o Board pede para conectar de novo. Para mudar os serviços, marque de novo e toque em Alterar serviços. Funciona em qualquer sistema, porque a leitura é feita pelo servidor. Apple Notas, Bear e Google Keep não têm acesso por conta e ainda não estão disponíveis."),
        ("Como o leitor de códigos de barras funciona?",
         "Com o motor Paperless-ngx, o Board lê códigos de barras nos arquivos enviados. Uma folha separadora com o código PATCHT divide um lote escaneado em vários documentos, e uma etiqueta ASN numera o papel para localizá-lo depois. Sem códigos de barras, nada é dividido. Desligue com STUDIO_PAPERLESS_BARCODES=false."),
        ("Que arquivos posso enviar?",
         "PDF (com texto ou escaneado), fotos (JPG, PNG, HEIC, TIFF, WEBP), Word (DOCX), texto, Markdown e CSV, até 30 MB por arquivo. O mesmo arquivo nunca entra duas vezes."),
        ("Como funciona a pesquisa?",
         "O Board lê o texto de cada documento e pesquisa em todo o conteúdo, no título, no emissor e nas etiquetas. A busca ignora acentos e maiúsculas e encontra palavras pelo começo."),
        ("O que significa A revisar?",
         "Ao receber um documento, o Board sugere título, tipo, data, emissor e etiquetas. Enquanto você não confirmar ou corrigir, o documento fica em A revisar. Nada é apagado: excluir manda para a lixeira, em Ajustes."),
        ("Como o Board importa documentos por e-mail?",
         "Com o motor Paperless-ngx ligado, em Conexões, na subaba E-mail, informe o servidor IMAP, o seu endereço e a pasta (ou marcador) que o Board deve ler. Só os anexos dessa pasta são importados e ficam em A revisar. Informe também a senha de aplicativo, gerada no provedor de e-mail (não use a senha principal): ela fica guardada só no Paperless e nunca é mostrada de volta. Cada pessoa conecta o próprio e-mail e só enxerga os próprios documentos; nem o dono do StudioLibre vê os documentos dos convidados."),
        ("Como a classificação melhora com o tempo?",
         "Com o motor Paperless-ngx, cada correção de título, tipo, emissor ou etiquetas gravada em A revisar ensina o classificador, que roda no próprio computador e é treinado de hora em hora. Quanto mais documentos você confirma, mais acertos ele tem."),
        ("O texto de fotos e PDFs escaneados não aparece. O que fazer?",
         "A leitura de texto em imagens (OCR) depende do Tesseract instalado no computador que hospeda o StudioLibre. Sem ele, o arquivo é guardado e pode ser baixado, mas não é pesquisável pelo conteúdo. Em Ajustes, o Estado informa se o OCR está disponível."),
    ],
    "jogos": [
        ("Os jogos funcionam com leitor de tela?",
         "Sim. Os jogos usam áudio e narração e foram feitos para teclado e VoiceOver. Em cada jogo, as instruções e os atalhos ficam na tela inicial."),
        ("Posso ajustar volume e ritmo da narração?",
         "Sim, nas opções do jogo, quando disponíveis (por exemplo, volume dos efeitos e ritmo da narração)."),
    ],
    "lab": [
        ("O que é o Lab?",
         "Um ambiente de estudo de AWS que usa um emulador no Mac do dono: S3, Lambda, Glue, Athena e um console geral. Nada é criado na AWS real nem gera custo."),
        ("O emulador não responde. O que faço?",
         "O emulador sobe sob demanda. Quem administra o StudioLibre o liga no Controls, na aba Serviços; depois, recarregue a página."),
    ],
    "chat": [
        ("Como troco de modelo ou crio um projeto?",
         "Use o seletor de modelos do chat. Cada modelo (General, Alerts, Notes, Health, Finance, Code, Learn) tem seu próprio conjunto de funções."),
        ("As conversas usam a nuvem?",
         "Depende da configuração do dono. Com a nuvem ligada, o chat usa modelos da Cloudflare; sem ela, usa os modelos locais do Mac."),
    ],
}

# ---------------------------------------------------------------------------------------------------------------------
# Termos de Uso e Política de Privacidade (MINUTA): o texto descreve o que o StudioLibre faz hoje. Os dados de identificação do responsável
# ficam no .env (STUDIO_RESPONSAVEL, STUDIO_ENCARREGADO, STUDIO_FORO), nunca no código, porque o repositório é público.
# ---------------------------------------------------------------------------------------------------------------------
def _cfg(chave: str, padrao: str = "") -> str:
    return (os.environ.get(chave) or _env_arquivo(chave) or padrao).strip()


def responsavel() -> str:
    return _cfg("STUDIO_RESPONSAVEL", "[NOME E DOCUMENTO DO RESPONSÁVEL: defina STUDIO_RESPONSAVEL]")


def encarregado() -> str:
    return _cfg("STUDIO_ENCARREGADO", f"o próprio responsável, pelo e-mail {EMAIL_AJUDA}")


def foro() -> str:
    return _cfg("STUDIO_FORO", "São Paulo")


def data_por_extenso(iso: str = None) -> str:
    meses = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
    a, m, d = (iso or VERSAO_POLITICA).split("-")
    return f"{int(d)} de {meses[int(m) - 1]} de {a}"


def termos_de_uso() -> list:
    return [
        ("1. Aceitação e definições", [
            f"Estes Termos de Uso regulam o acesso e a utilização dos serviços do StudioLibre (Account, Finance, Health, Board, News, Learn, Games, Lab e Chat), operados por {responsavel()} (\"Responsável\"). "
            "\"Usuário\" é a pessoa que acessa os serviços mediante convite. Ao entrar, o Usuário declara ter lido e concordado com o quanto se segue, bem como com a Política de Privacidade, que integra estes termos."]),
        ("2. Descrição dos serviços", [
            "O StudioLibre reúne serviços pessoais de organização e acompanhamento: Account (acesso, integrações, ajuda e suporte), Finance (finanças), Health (saúde), Board (documentos e notas), News (notícias), "
            "Learn (estudos), Games (jogos), Lab (laboratório de serviços de nuvem) e Chat (conversa com modelos de inteligência artificial). Cada Usuário vê apenas os serviços liberados no seu convite."]),
        ("3. Acesso e conta", [
            "O acesso é pessoal e por convite, mediante autenticação pelo Cloudflare Access com conta Microsoft. O Usuário é responsável por manter sua conta e seus dispositivos seguros e por não compartilhar o acesso com terceiros. "
            "Deve avisar o suporte, sem demora, caso suspeite de uso indevido da sua conta."]),
        ("4. Uso permitido e condutas vedadas", [
            "O Usuário se compromete a usar os serviços de forma lícita. É vedado:",
            "tentar acessar dados de outras pessoas ou áreas para as quais não recebeu acesso;",
            "interferir no funcionamento dos serviços, contornar a autenticação ou testar a segurança deles sem autorização por escrito;",
            "enviar conteúdo ilícito ou que viole direitos de terceiros;",
            "usar os serviços para acesso automatizado em massa ou para fins comerciais não autorizados."]),
        ("5. Recursos de inteligência artificial", [
            "Parte dos serviços usa inteligência artificial para resumir, classificar e responder perguntas. As respostas podem conter erros e devem ser conferidas pelo Usuário. "
            "São informativas e não substituem orientação médica, jurídica, contábil ou financeira."]),
        ("6. Saúde e finanças", [
            "As análises de saúde e de finanças são informativas. O StudioLibre não realiza diagnóstico nem recomenda tratamento, investimento ou operação financeira, e nenhuma decisão deve ser tomada apenas com base nelas. "
            "Em caso de urgência médica, procure atendimento imediato."]),
        ("7. Disponibilidade e suporte", [
            "Os serviços são oferecidos no estado em que se encontram, sem garantia de disponibilidade contínua. Podem ficar indisponíveis por manutenção, falha de energia, de rede ou de provedores externos, e alguns recursos podem operar em modo reduzido nessas situações. "
            f"O suporte é prestado pelo formulário da página Ajuda e suporte, que gera um número de protocolo, ou pelo e-mail {EMAIL_AJUDA}. As respostas são enviadas ao e-mail da conta do Usuário, sem prazo garantido."]),
        ("8. Conteúdo do Usuário", [
            "Os dados e arquivos enviados pelo Usuário continuam sendo dele. O Usuário autoriza o Responsável a tratá-los apenas para prestar os serviços, conforme a Política de Privacidade, e declara ter o direito de enviá-los."]),
        ("9. Propriedade intelectual", [
            "O software, a interface, os textos e as marcas do StudioLibre pertencem ao Responsável ou a seus licenciantes. Estes termos não transferem direitos de propriedade: concedem ao Usuário uma licença pessoal, "
            "não exclusiva, intransferível e revogável de uso dos serviços enquanto o acesso estiver ativo."]),
        ("10. Limitação de responsabilidade", [
            "Na extensão permitida pela lei, e ressalvados os direitos do consumidor, o Responsável não responde por danos decorrentes de indisponibilidade dos serviços, de falhas de provedores externos, "
            "de erros nas respostas de inteligência artificial, de decisões tomadas com base nas informações exibidas ou do uso indevido da conta pelo próprio Usuário."]),
        ("11. Suspensão e encerramento", [
            "O acesso pode ser suspenso ou encerrado em caso de descumprimento destes termos ou de risco à segurança. O Usuário pode pedir o encerramento da sua conta e a exclusão dos seus dados pelo suporte."]),
        ("12. Alterações", [
            "Estes termos podem ser atualizados. A data da versão vigente aparece no início desta página, e mudanças relevantes serão comunicadas aos Usuários. O uso dos serviços após a atualização indica concordância com o novo texto."]),
        ("13. Lei aplicável e foro", [
            "Aplica-se a legislação brasileira para todos os efeitos desta relação, independentemente de onde se dar o uso dos serviços, quer seja em território nacional ou estrangeiro. "
            f"Fica eleito o foro de {foro()} para dirimir quaisquer conflitos, ressalvados os direitos do consumidor, quando cabíveis."]),
        ("14. Contato", [f"Dúvidas sobre estes termos podem ser enviadas pelo formulário de suporte ou para {EMAIL_AJUDA}."]),
    ]


def politica_privacidade() -> list:
    return [
        ("1. Controlador e contato", [
            f"O controlador dos dados pessoais é {responsavel()}, com contato em {EMAIL_AJUDA}. Encarregado pelo tratamento de dados pessoais (art. 41 da LGPD): {encarregado()}."]),
        ("2. Quais dados tratamos", [
            "Conta: nome e e-mail fornecidos pela conta Microsoft no login pelo Cloudflare Access.",
            "Saúde: medidas do app Saúde do iPhone e do Apple Watch enviadas pelo Health Auto Export, e exames, receitas e encaminhamentos que o Usuário envia. São dados pessoais sensíveis.",
            "Finanças: lançamentos, saldos e investimentos das contas conectadas pelo Open Finance (por meio da Pluggy), planilhas, boletos e arquivos que o Usuário envia.",
            "Notas, estudos e preferências: o que o Usuário escreve, importa ou configura nos serviços.",
            "Suporte: o conteúdo das mensagens enviadas e os dados de contato.",
            "Registros técnicos: horários de acesso e eventos de funcionamento necessários para segurança e diagnóstico."]),
        ("3. Finalidades e bases legais", [
            "Prestar os serviços contratados e mantê-los em funcionamento: execução de contrato (art. 7, V, da LGPD).",
            "Tratar dados de saúde e conectar contas financeiras: consentimento do Usuário, dado ao ativar o serviço ou a integração (art. 11, I, e art. 7, I).",
            "Manter a segurança, prevenir fraudes e diagnosticar falhas: legítimo interesse (art. 7, IX).",
            "Responder ao suporte e cumprir obrigações legais ou ordens de autoridades: execução de contrato e cumprimento de obrigação legal (art. 7, II e V).",
            "Os dados dos serviços (saúde, finanças, notas e demais conteúdos do Usuário) não são vendidos, não são usados para publicidade e não são lidos pelo Responsável."]),
        ("4. Onde os dados ficam", [
            "Os serviços são hospedados em um servidor local do Responsável. Cópias cifradas de bancos e arquivos podem ser guardadas na nuvem da Cloudflare (armazenamento R2, com criptografia), para continuidade e recuperação.",
            "Se a hospedagem passar para um servidor contratado, esta política será atualizada e os Usuários serão avisados."]),
        ("5. Compartilhamento e operadores", [
            "Cloudflare: entrada segura (Access e túnel), armazenamento de cópias, envio e recebimento de e-mails do suporte, execução de modelos de inteligência artificial e gateway de IA.",
            "Microsoft: autenticação da conta.",
            "Pluggy: conexão com instituições financeiras pelo Open Finance, mediante autorização do Usuário.",
            "Apple: Calendário, Lembretes, Notas e iCloud, quando o Usuário usa essas integrações.",
            "Provedores de modelos de inteligência artificial acessados pelo gateway da Cloudflare, quando a nuvem está ligada. O gateway é configurado para não guardar o conteúdo das conversas.",
            "Serviço de notificações da Apple e, como reserva, o Bark: as notificações levam o título e o início do aviso, que podem incluir informações de saúde e de finanças. Para não receber esse conteúdo, desative as notificações do StudioLibre nos ajustes do aparelho.",
            "Notion: opcional, somente para ideias, contatos e endereços das notas, nunca saúde ou finanças.",
            "Os dados também podem ser compartilhados quando a lei ou uma ordem judicial exigir."]),
        ("6. Transferência internacional", [
            "Provedores como a Cloudflare podem tratar dados fora do Brasil. Nesses casos, a transferência ocorre com as garantias previstas no art. 33 da LGPD, como as cláusulas contratuais firmadas com os provedores "
            "(por exemplo, o aditamento de tratamento de dados da Cloudflare) ou, quando necessário, mediante consentimento específico do Usuário."]),
        ("7. Inteligência artificial", [
            "Os recursos de inteligência artificial recebem apenas o contexto necessário para responder, como os dados da tela em que o Usuário pergunta. As respostas podem conter erros e não substituem orientação profissional. "
            "Dependendo da configuração, os modelos rodam no servidor local do Responsável ou na nuvem."]),
        ("8. Por quanto tempo guardamos", [
            "Os dados são guardados enquanto a conta existir ou for necessário para as finalidades acima. A caixa de correio da Cloudflare, usada para receber dados do dispositivo móvel, apaga o que não foi retirado em 7 dias. "
            "Mensagens de suporte são guardadas pelo tempo necessário ao atendimento e à comprovação de contato. Os dados podem ser eliminados a pedido do Usuário, ressalvadas as hipóteses de guarda obrigatória por lei."]),
        ("9. Direitos do titular", [
            "Conforme o art. 18 da LGPD, o titular pode pedir confirmação do tratamento, acesso, correção, anonimização, portabilidade, informação sobre compartilhamento, eliminação de dados tratados com consentimento e revogação do consentimento. "
            "Para exercer esses direitos, use o formulário de suporte, com o assunto Pedido sobre os meus dados. O titular também pode reclamar à Autoridade Nacional de Proteção de Dados (ANPD)."]),
        ("10. Segurança e incidentes", [
            "São adotadas medidas como autenticação em dois fatores pelo Access, criptografia das cópias na nuvem (AES-256-GCM), proteção contra requisições forjadas, acesso restrito por papel e separação dos dados por pessoa nos serviços em que ela já existe. "
            "Nenhum sistema é totalmente imune a falhas. Em caso de incidente de segurança que possa acarretar risco ou dano relevante, os titulares afetados e a ANPD serão comunicados, conforme a lei."]),
        ("11. Crianças e adolescentes", ["Os serviços destinam-se a maiores de 18 anos. O StudioLibre não trata intencionalmente dados de crianças e adolescentes."]),
        ("12. Cookies e armazenamento no navegador", [
            "São usados apenas cookies e armazenamento essenciais ao funcionamento e à segurança, como o cookie de sessão do Cloudflare Access. Não há cookies de publicidade nem de rastreamento."]),
        ("13. Alterações desta política", [
            "Esta política pode ser atualizada. A data da versão vigente aparece no início da página, e mudanças relevantes serão comunicadas aos Usuários."]),
    ]


def aviso_minuta() -> str:
    if os.environ.get("STUDIO_POLITICA_APROVADA") == "1" or _env_arquivo("STUDIO_POLITICA_APROVADA") == "1":
        return ""
    return ('<p role="note"><strong>Minuta em revisão.</strong> Este texto ainda não foi aprovado pelo responsável e pode mudar antes da publicação.</p>')


def _env_arquivo(chave: str) -> str:
    try:
        for ln in (studio_home.env_file()).read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln.startswith("export "):
                ln = ln[7:]
            k, _, v = ln.partition("=")
            if k.strip() == chave:
                return v.strip().strip("'\"")
    except OSError:
        pass
    return ""


def _item_html(texto: str) -> str:
    return e(texto)


def _secoes(titulo_id: str, partes: list) -> str:
    """Seções numeradas. Texto com um só parágrafo vira parágrafo; com vários, o primeiro vira introdução se terminar em dois-pontos, e os demais, itens de lista."""
    saida = ""
    for i, (tit, ps) in enumerate(partes):
        if len(ps) == 1:
            corpo = f"<p>{e(ps[0])}</p>"
        elif ps[0].endswith(":"):
            corpo = f"<p>{e(ps[0])}</p><ul>" + "".join(f"<li>{e(p)}</li>" for p in ps[1:]) + "</ul>"
        else:
            corpo = "<ul>" + "".join(f"<li>{e(p)}</li>" for p in ps) + "</ul>"
        saida += f'<section aria-labelledby="{titulo_id}-{i}"><h2 id="{titulo_id}-{i}">{e(tit)}</h2>{corpo}</section>'
    return saida


def _indice(titulo_id: str, partes: list) -> str:
    itens = "".join(f'<li><a href="#{titulo_id}-{i}">{e(tit)}</a></li>' for i, (tit, _) in enumerate(partes))
    return f'<nav aria-label="Conteúdo desta página"><h2>Conteúdo</h2><ul>{itens}</ul></nav>'


def _cabecalho_doc(titulo: str) -> str:
    return (f"<h1>{e(titulo)}</h1><p>Em vigor desde {e(data_por_extenso())}. Versão de {e(VERSAO_POLITICA)}.</p>{aviso_minuta()}")


def texto_documento(qual: str) -> str:
    """Um dos documentos em texto puro: 'termos' ou 'privacidade'."""
    titulo, partes = (("Termos de Uso do StudioLibre", termos_de_uso()) if qual == "termos" else ("Política de Privacidade do StudioLibre", politica_privacidade()))
    s = f"{titulo}\nEm vigor desde {data_por_extenso()}. Versão de {VERSAO_POLITICA}.\n"
    if aviso_minuta():
        s += "MINUTA EM REVISÃO: este texto ainda não foi aprovado pelo responsável e pode mudar antes da publicação.\n"
    s += "\nConteúdo\n" + "".join(f"{tit}\n" for tit, _ in partes) + "\n"
    for tit, ps in partes:
        s += tit + "\n"
        if len(ps) == 1:
            s += ps[0] + "\n"
        elif ps[0].endswith(":"):
            s += ps[0] + "\n" + "".join(f"- {p}\n" for p in ps[1:])
        else:
            s += "".join(f"- {p}\n" for p in ps)
        s += "\n"
    return s


def pagina_termos_de_uso() -> tuple:
    p = termos_de_uso()
    corpo = (_cabecalho_doc("Termos de Uso") + _indice("pu", p) + _secoes("pu", p)
             + '<p><a href="/politica-de-privacidade">Política de Privacidade</a></p><p><a href="/ajuda">Voltar para Ajuda e suporte</a></p>')
    return "Termos de Uso - StudioLibre", corpo


def pagina_privacidade() -> tuple:
    p = politica_privacidade()
    corpo = (_cabecalho_doc("Política de Privacidade") + _indice("pp", p) + _secoes("pp", p)
             + '<p><a href="/termos-de-uso">Termos de Uso</a></p><p><a href="/ajuda">Voltar para Ajuda e suporte</a></p>')
    return "Política de Privacidade - StudioLibre", corpo


# ---------------------------------------------------------------------------------------------------------------------
# Ajuda e suporte
# ---------------------------------------------------------------------------------------------------------------------
def servico_valido(chave: str) -> str:
    return chave if chave in SERVICOS and chave != "geral" else ""


def _faq_html(servico: str) -> str:
    ordem = (["geral"] if not servico else [servico, "geral"]) + [k for k in SERVICOS if k not in ("geral", servico)]
    saida = ""
    for k in ordem:
        itens = FAQ.get(k) or []
        if not itens:
            continue
        tid = f"faq-{k}"
        blocos = "".join(f'<h3>{e(q)}</h3><p>{e(a)}</p>' for q, a in itens)
        saida += f'<section aria-labelledby="{tid}"><h2 id="{tid}">Perguntas frequentes: {e(SERVICOS[k])}</h2>{blocos}</section>'
    return saida


def ajuda_do_servico(servico: str, base: str = "", dono: bool = False) -> str:
    """Conteúdo da subaba Ajuda, dentro dos Ajustes de um serviço: as perguntas frequentes dele e o caminho para a Ajuda e suporte completa
    (com o formulário de mensagem), no Account. `base` é o endereço do Account (design.base_ajuda()).
    Com `dono`, é a subaba Suporte do painel do dono: em vez de pedir ajuda, leva às mensagens que os usuários enviaram."""
    servico = servico if servico in SERVICOS and servico != "geral" else ""
    itens = FAQ.get(servico) or []
    blocos = "".join(f"<h3>{e(q)}</h3><p>{e(a)}</p>" for q, a in itens)
    perguntas = (f'<section aria-labelledby="ajuda-faq"><h2 id="ajuda-faq">Perguntas frequentes</h2>{blocos}</section>' if blocos
                 else "<p>Ainda não há perguntas frequentes deste serviço.</p>")
    q = f"?servico={servico}" if servico else ""
    destino = f"{base}/ajuda{q}" if base else f"/ajuda{q}"
    if dono:
        caixa = f"{base}/suporte/mensagens" if base else "/suporte/mensagens"
        return perguntas + (f'<section aria-labelledby="ajuda-contato"><h2 id="ajuda-contato">Mensagens dos usuários</h2>'
                            f'<p>Os usuários escrevem pelo formulário de Ajuda e suporte do Account. Abra as <a href="{e(caixa)}">mensagens de suporte recebidas</a> para ler e responder.</p></section>')
    contato = (f'<section aria-labelledby="ajuda-contato"><h2 id="ajuda-contato">Falar com o suporte</h2>'
               f'<p>Para enviar uma mensagem ao suporte e receber um protocolo, ou para ver as perguntas dos demais serviços, abra a '
               f'<a href="{e(destino)}">Ajuda e suporte do Account</a>.</p></section>')
    return perguntas + contato


# Atalhos de teclado: um só atalho por ação, com a forma do macOS e a do Windows e Linux (Option vira Alt; Control vira Ctrl; o resto é igual).
ATALHOS = [
    ("Abrir a aba pelo número (de 1 a 5)", "Option+Shift+1 a 5", "Alt+Shift+1 a 5"),
    ("Abrir ou fechar o menu Mais (a quinta posição, quando há mais de 5 itens; Esc também fecha)", "Option+Shift+5", "Alt+Shift+5"),
    ("Passar para a subaba anterior ou seguinte", "Option+Shift+seta esquerda ou direita", "Alt+Shift+seta esquerda ou direita"),
    ("Ir ao campo Perguntar", "Option+Shift+P", "Alt+Shift+P"),
    ("Board: ir ao campo Buscar do topo", "Option+Shift+B", "Alt+Shift+B"),
    ("Board: abrir o campo da nova anotação (Esc fecha)", "Option+Shift+A", "Alt+Shift+A"),
    ("Controls, Terminal: voltar ao campo do terminal", "Option+Shift+T", "Alt+Shift+T"),
    ("Controls, Terminal: ir à lista de atalhos", "Option+Shift+H", "Alt+Shift+H"),
    ("Controls, Terminal: completar comando ou arquivo", "Control+I", "Ctrl+I"),
    ("Controls, Terminal: interromper o programa", "Control+C ou Option+Shift+I", "Ctrl+C ou Alt+Shift+I"),
    ("Controls, Terminal: limpar as saídas", "Control+L ou Option+Shift+L", "Ctrl+L ou Alt+Shift+L"),
    ("Controls, Terminal: reiniciar o shell", "Option+Shift+R", "Alt+Shift+R"),
    ("Controls, Terminal: copiar a última saída", "Option+Shift+C", "Alt+Shift+C"),
    ("Controls, Terminal: copiar as últimas 1 a 9 saídas", "Control+Shift+1 a 9", "Ctrl+Shift+1 a 9"),
    ("Controls, Terminal: copiar todas as saídas", "Control+Shift+0", "Ctrl+Shift+0"),
    ("Controls, Terminal: ir ao início da última saída", "Option+Shift+U", "Alt+Shift+U"),
    ("Controls, Terminal: ler o começo da última saída", "Option+Shift+O", "Alt+Shift+O"),
    ("Controls, Terminal: comando anterior ou seguinte do histórico", "Option+Shift+P ou Option+Shift+N", "Alt+Shift+P ou Alt+Shift+N"),
    ("Trading, Mesa: comprar", "Option+Shift+B", "Alt+Shift+B"),
    ("Trading, Mesa: vender", "Option+Shift+S", "Alt+Shift+S"),
    ("Trading, Mesa: fechar a posição do ativo", "Option+Shift+F", "Alt+Shift+F"),
    ("Trading, Mesa: cancelar as ordens abertas", "Option+Shift+X", "Alt+Shift+X"),
    ("Trading, Mesa: ir ao campo do ativo", "Option+Shift+Q", "Alt+Shift+Q"),
]


def _atalhos_html() -> str:
    linhas = "".join(f'<tr><th scope="row">{e(a)}</th><td><kbd>{e(m)}</kbd></td><td><kbd>{e(w)}</kbd></td></tr>' for a, m, w in ATALHOS)
    return ('<h3 id="atalhos">Atalhos de teclado</h3>'
            f'<table><caption>Atalhos de teclado por sistema</caption><thead><tr><th scope="col">Ação</th><th scope="col">macOS</th><th scope="col">Windows e Linux</th></tr></thead><tbody>{linhas}</tbody></table>'
            '<p>Cada ação tem um só atalho. A tecla Option do Mac corresponde à Alt no Windows e no Linux. Se o sistema ou o leitor de tela já usar uma combinação '
            '(por exemplo, Alt+Shift para trocar o idioma do teclado no Windows), altere a combinação do sistema. No iPhone e no Android os atalhos só valem com teclado físico; '
            'na tela, use os botões e as abas.</p>')


def _comandos_html() -> str:
    """Guia de atalhos de teclado: só o que serve a qualquer usuário. Comandos de terminal são do dono e ficam no catálogo de comandos."""
    return ('<section aria-labelledby="atalhos-t"><h2 id="atalhos-t">Atalhos e dispositivos</h2>'
            + _atalhos_html() +
            '<h3>iPhone e Android</h3>'
            '<p>Abra os serviços pelo navegador (Safari no iPhone, Chrome no Android) para consultar os dados, ver sugestões e editar o perfil. '
            'No iPhone, o botão Atualizar dados agora, no Health, abre o app Atalhos.</p></section>')


def _aviso(erro: str = "", aviso: str = "") -> str:
    """Aviso de resultado no padrão do Design System (id aviso-pagina, classe erro ou ok)."""
    return design.aviso_flash("erro", e(erro)) if erro else (design.aviso_flash("ok", e(aviso)) if aviso else "")


def formulario_suporte(csrf: str, servico: str = "", valores: dict = None) -> str:
    v = valores or {}
    f = design.forms
    campos = (f.select("s-servico", "Serviço", "servico", list(SERVICOS.items()), v.get("servico") or servico or "geral")
              + f.select("s-assunto", "Assunto", "assunto", list(ASSUNTOS.items()), v.get("assunto", ""))
              + f.textarea("s-msg", f"Mensagem (de {MIN_MENSAGEM} a {MAX_MENSAGEM} caracteres)", "mensagem", v.get("mensagem", ""), rows=8, maxlength=MAX_MENSAGEM, required=True))
    return ('<section aria-labelledby="suporte-t"><h2 id="suporte-t">Falar com o suporte</h2>'
            '<p>Descreva sua dúvida ou problema. Você recebe um número de protocolo ao enviar. Não inclua senhas, chaves nem números de cartão. O suporte responde para o e-mail da sua conta.</p>'
            + f.form("/suporte", csrf, campos, button="Enviar mensagem", legend="Mensagem ao suporte") + '</section>')


def pagina_ajuda(csrf: str, servico: str = "", aviso: str = "", erro: str = "", valores: dict = None, dono: bool = False) -> tuple:
    servico = servico_valido(servico)
    topo = _aviso(erro, aviso)
    nome = f" do {SERVICOS[servico]}" if servico else ""
    corpo = (f"<h1>Ajuda e suporte{e(nome)}</h1>{topo}"
             '<p>Encontre abaixo as perguntas frequentes, o guia de comandos por sistema operacional e, no fim da página, o formulário para falar com o suporte. '
             f'Documentos: <a href="/termos-de-uso">Termos de Uso</a> e <a href="/politica-de-privacidade">Política de Privacidade</a>.</p>'
             + ('<p><a href="/suporte/mensagens">Mensagens de suporte recebidas (somente dono)</a></p>' if dono else "")
             + _faq_html(servico) + _comandos_html() + formulario_suporte(csrf, servico, valores))
    return "Ajuda e suporte - StudioLibre", corpo


# ---- Suporte: gravar e enviar ----
class ErroSuporte(Exception):
    """Erro de validação com mensagem própria para o usuário."""


def _limpar(texto: str) -> str:
    texto = (texto or "").replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[^\S\n]+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", texto)).strip()


def _ler_registros() -> list:
    try:
        return [json.loads(ln) for ln in (PASTA / "mensagens.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, ValueError):
        return []


def novo_protocolo(agora: datetime = None) -> str:
    return "HMD-" + (agora or datetime.now()).strftime("%Y%m%d") + "-" + secrets.token_hex(3).upper()


def validar(assunto: str, servico: str, mensagem: str) -> tuple:
    if assunto not in ASSUNTOS:
        raise ErroSuporte("Escolha um assunto da lista.")
    if servico not in SERVICOS:
        raise ErroSuporte("Escolha um serviço da lista.")
    m = _limpar(mensagem)
    if len(m) < MIN_MENSAGEM:
        raise ErroSuporte(f"A mensagem precisa ter pelo menos {MIN_MENSAGEM} caracteres.")
    if len(m) > MAX_MENSAGEM:
        raise ErroSuporte(f"A mensagem pode ter no máximo {MAX_MENSAGEM} caracteres.")
    return assunto, servico, m


def registrar(p: dict, assunto: str, servico: str, mensagem: str, agora: datetime = None) -> dict:
    """Valida, aplica o limite por hora, grava e devolve o registro (com o protocolo)."""
    assunto, servico, m = validar(assunto, servico, mensagem)
    agora = agora or datetime.now()
    email = p.get("email") or "local"
    recentes = [r for r in _ler_registros() if r.get("email") == email and agora.timestamp() - r.get("ts", 0) < 3600]
    if len(recentes) >= LIMITE_POR_HORA:
        raise ErroSuporte(f"Você já enviou {LIMITE_POR_HORA} mensagens na última hora. Aguarde um pouco para enviar outra.")
    reg = {"protocolo": novo_protocolo(agora), "data": agora.isoformat(timespec="seconds"), "ts": agora.timestamp(), "email": email, "nome": p.get("nome", ""),
           "assunto": assunto, "servico": servico, "mensagem": m, "estado": "recebida"}
    PASTA.mkdir(parents=True, exist_ok=True)
    arq = PASTA / "mensagens.jsonl"
    with open(arq, "a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    try:
        os.chmod(arq, 0o600)
    except OSError:
        pass
    try:
        import studio_avisos_dono as avisos_dono
        avisos_dono.suporte_novo(ASSUNTOS.get(assunto, assunto), SERVICOS.get(servico, servico))
    except Exception:  # noqa: BLE001 - o aviso é um extra
        pass
    return reg


def _atualizar_estado(protocolo: str, estado: str, motivo: str = "") -> None:
    arq = PASTA / "mensagens.jsonl"
    regs = _ler_registros()
    for r in regs:
        if r.get("protocolo") == protocolo:
            r["estado"] = estado
            if motivo:
                r["motivo"] = motivo
            else:
                r.pop("motivo", None)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in regs), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(arq)


def _conf() -> dict:
    ch = ("STUDIO_SUPORTE_EMAIL", "STUDIO_SUPORTE_DE", "STUDIO_SUPORTE_PARA", "STUDIO_SUPORTE_TOKEN", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID")
    c = {k: (os.environ.get(k) or _env_arquivo(k)) for k in ch}
    c["TOKEN_ENVIO"] = c.get("STUDIO_SUPORTE_TOKEN") or c.get("CLOUDFLARE_API_TOKEN") or ""
    return c


def envio_configurado(c: dict = None) -> bool:
    c = c if c is not None else _conf()
    return c.get("STUDIO_SUPORTE_EMAIL") == "1" and bool(c.get("STUDIO_SUPORTE_DE")) and bool(c.get("TOKEN_ENVIO")) and bool(c.get("CLOUDFLARE_ACCOUNT_ID"))


def _post(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout)


def remetente(finalidade: str, c: dict = None) -> str:
    """Endereço de envio da finalidade (convite, ajuda ou vendas); STUDIO_EMAIL_<FINALIDADE> troca o padrão."""
    return ((c or {}).get("STUDIO_EMAIL_" + finalidade.upper()) or "").strip() or REMETENTES[finalidade]


def _enviar_cf(c: dict, para: str, assunto: str, texto: str, responder_para: str = "", html: str = "", finalidade: str = "ajuda") -> tuple:
    """Envia um e-mail pelo Cloudflare Email Sending (texto e, se houver, HTML), de "Equipe StudioLibre" no endereço da finalidade. Devolve (ok, motivo).
    Se a Cloudflare recusar o nome do remetente ou o reply_to, tenta de novo sem eles."""
    url = f"https://api.cloudflare.com/client/v4/accounts/{c['CLOUDFLARE_ACCOUNT_ID']}/email/sending/send"
    cab = {"Authorization": f"Bearer {c['TOKEN_ENVIO']}", "Content-Type": "application/json"}
    corpo = {"to": para, "subject": assunto, "text": texto}
    if html:
        corpo["html"] = html
    endereco = remetente(finalidade, c)
    tentativas = []
    for de in ({"address": endereco, "name": NOME_REMETENTE}, endereco):
        for resp in ([responder_para] if responder_para else []) + [""]:
            tentativas.append(dict(corpo, **{"from": de}, **({"reply_to": resp} if resp else {})))
    motivo = ""
    for i, dados in enumerate(tentativas):
        req = urllib.request.Request(url, data=json.dumps(dados).encode("utf-8"), method="POST", headers=cab)
        try:
            with _post(req, 20) as r:
                if bool(json.loads(r.read().decode("utf-8", "replace")).get("success")):
                    return True, ""
                motivo = "A Cloudflare não confirmou o envio."
        except urllib.error.HTTPError as err:
            motivo = f"HTTP {err.code}: {err.read().decode('utf-8', 'replace')[:300]}"
            if err.code == 400 and i < len(tentativas) - 1:
                continue  # nome do remetente ou reply_to recusado: tenta a forma mais simples
            return False, motivo
        except Exception as err:  # noqa: BLE001
            return False, f"{type(err).__name__}: {str(err)[:200]}"
    return False, motivo


def _email_valido(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", s or ""))


def enviar_email(reg: dict) -> bool:
    """Envia ao suporte pelo Cloudflare Email Sending, com o e-mail de quem escreveu como endereço de resposta. Devolve True se a Cloudflare aceitou; qualquer falha deixa a mensagem gravada e devolve False."""
    c = _conf()
    if not envio_configurado(c):
        faltam = [k for k in ("STUDIO_SUPORTE_EMAIL", "STUDIO_SUPORTE_DE", "TOKEN_ENVIO", "CLOUDFLARE_ACCOUNT_ID") if not c.get(k) or (k == "STUDIO_SUPORTE_EMAIL" and c.get(k) != "1")]
        reg["motivo"] = "Envio desligado ou incompleto: " + ", ".join(faltam)
        _atualizar_estado(reg["protocolo"], "gravada_sem_envio", reg["motivo"])
        return False
    assunto = f"[{reg['protocolo']}] {ASSUNTOS.get(reg['assunto'], reg['assunto'])} - {SERVICOS.get(reg['servico'], reg['servico'])}"
    texto = (f"Protocolo: {reg['protocolo']}\nData: {reg['data']}\nDe: {reg.get('nome') or '-'} <{reg['email']}>\nServiço: {SERVICOS.get(reg['servico'], reg['servico'])}\n"
             f"Assunto: {ASSUNTOS.get(reg['assunto'], reg['assunto'])}\n\n{reg['mensagem']}\n")
    ok, motivo = _enviar_cf(c, c.get("STUDIO_SUPORTE_PARA") or EMAIL_AJUDA, assunto, texto, reg["email"] if _email_valido(reg["email"]) else "")
    reg["motivo"] = motivo
    _atualizar_estado(reg["protocolo"], "enviada" if ok else "gravada_sem_envio", motivo)
    return ok


def responder(protocolo: str, texto: str, para: str = "") -> tuple:
    """Responde de ajuda@ a quem escreveu. Devolve (ok, mensagem). Com protocolo, usa o e-mail gravado; sem protocolo, exige 'para'."""
    texto = (texto or "").strip()
    if len(texto) < 2 or len(texto) > MAX_MENSAGEM:
        return False, f"A resposta precisa ter de 2 a {MAX_MENSAGEM} caracteres."
    reg = next((r for r in _ler_registros() if r.get("protocolo") == protocolo), None) if protocolo else None
    destino = para or (reg or {}).get("email", "")
    if not _email_valido(destino):
        return False, "Não há um e-mail válido para responder." + (" Informe o endereço." if not reg else " Quem escreveu entrou pela porta local, sem e-mail gravado; informe o endereço.")
    c = _conf()
    if not envio_configurado(c):
        return False, "O envio de e-mail não está configurado (STUDIO_SUPORTE_EMAIL, STUDIO_SUPORTE_DE e token da Cloudflare)."
    assunto = f"Re: [{protocolo}] {ASSUNTOS.get((reg or {}).get('assunto'), 'Suporte')}" if protocolo else "Resposta do suporte StudioLibre"
    rodape = f"\n\n--\nEquipe StudioLibre\n{EMAIL_AJUDA}" + (f"\nProtocolo: {protocolo}" if protocolo else "")
    ok, motivo = _enviar_cf(c, destino, assunto, texto + rodape, EMAIL_AJUDA)
    if not ok:
        return False, "Não foi possível enviar: " + motivo
    if reg:
        regs = _ler_registros()
        for r in regs:
            if r.get("protocolo") == protocolo:
                r["estado"] = "respondida"
                r.setdefault("respostas", []).append({"data": datetime.now().isoformat(timespec="seconds"), "texto": texto})
        arq = PASTA / "mensagens.jsonl"
        tmp = arq.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in regs), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(arq)
    return True, f"Resposta enviada para {destino}."


def pagina_mensagens(csrf: str, aviso: str = "", erro: str = "") -> tuple:
    """Lista as mensagens recebidas, com formulário de resposta (somente dono)."""
    topo = _aviso(erro, aviso)
    regs = list(reversed(_ler_registros()))[:50]
    blocos = []
    for r in regs:
        resp = "".join(f'<p>Resposta de {e(x["data"])}: {e(x["texto"])}</p>' for x in r.get("respostas", []))
        mot = f'<p>Motivo da falha de envio: {e(r["motivo"])}</p>' if r.get("motivo") else ""
        pode = _email_valido(r.get("email", ""))
        form = design.forms.form("/suporte/responder", csrf, design.forms.hidden(protocolo=r["protocolo"])
                                     + design.forms.textarea(f'r-{r["protocolo"]}', f'Resposta para {r["email"]}', "texto", rows=5, maxlength=MAX_MENSAGEM, required=True),
                                     button="Enviar resposta", legend=f'Responder a {r["protocolo"]}') if pode else "<p>Sem e-mail gravado para responder (mensagem enviada pela porta local).</p>"
        blocos.append(f'<section aria-labelledby="m-{e(r["protocolo"])}"><h2 id="m-{e(r["protocolo"])}">{e(r["protocolo"])}</h2>'
                      f'<p>{e(r["data"])}. De {e(r.get("nome") or "-")} ({e(r["email"])}). {e(SERVICOS.get(r["servico"], r["servico"]))}, {e(ASSUNTOS.get(r["assunto"], r["assunto"]))}. Estado: {e(r["estado"])}.</p>'
                      f'<p>{e(r["mensagem"])}</p>{mot}{resp}{form}</section>')
    corpo = (f'<h1>Mensagens de suporte</h1>{topo}<p>Somente o dono vê esta página. As respostas saem de {e(EMAIL_AJUDA)} para o e-mail de quem escreveu. '
             f'<a href="/ajuda">Voltar para Ajuda e suporte</a>.</p>' + ("".join(blocos) or "<p>Nenhuma mensagem recebida ainda.</p>"))
    return "Mensagens de suporte - StudioLibre", corpo


def enviar(p: dict, assunto: str, servico: str, mensagem: str) -> tuple:
    """(registro, enviado_por_email)."""
    reg = registrar(p, assunto, servico, mensagem)
    return reg, enviar_email(reg)


def mensagem_de_confirmacao(reg: dict, enviado: bool) -> str:
    base = f"Mensagem recebida. Seu protocolo é {reg['protocolo']}."
    if enviado:
        return base + f" Ela foi enviada ao suporte, que responde para {reg['email']}."
    return base + f" Ela foi registrada, mas o envio por e-mail não está ativo agora. Se for urgente, escreva para {EMAIL_AJUDA} informando o protocolo."


def _api(metodo: str, caminho: str, token: str, corpo=None) -> dict:
    req = urllib.request.Request("https://api.cloudflare.com/client/v4" + caminho, method=metodo, data=(json.dumps(corpo).encode("utf-8") if corpo is not None else None),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with _post(req, 25) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except ValueError:
            return {"success": False, "errors": [{"message": f"HTTP {e.code}"}]}


def _gravar_no_env(chave: str, valor: str) -> None:
    arq = studio_home.env_file()
    linhas = [ln for ln in (arq.read_text(encoding="utf-8").splitlines() if arq.exists() else []) if not ln.startswith(chave + "=")]
    linhas.append(f"{chave}='{valor}'")
    tmp = arq.with_suffix(".novo")
    tmp.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(arq)


def criar_token_envio() -> int:
    """Cria, com o token atual da Cloudflare, um token só com a permissão Email Sending e o grava no .env (STUDIO_SUPORTE_TOKEN), sem exibi-lo."""
    c = _conf()
    base, conta = c.get("CLOUDFLARE_API_TOKEN"), c.get("CLOUDFLARE_ACCOUNT_ID")
    if not base or not conta:
        print("Faltam CLOUDFLARE_API_TOKEN e CLOUDFLARE_ACCOUNT_ID no .env.")
        return 1
    g = _api("GET", "/user/tokens/permission_groups", base)
    if not g.get("success"):
        print("O token atual da Cloudflare não pode criar tokens (falta a permissão API Tokens: Edit). Motivo: " + "; ".join(e.get("message", "") for e in g.get("errors", [])))
        print("Alternativa: no painel, Perfil, Tokens de API, Criar token personalizado, permissão Conta, Email Sending, Edit; depois copie o valor e rode: bash scripts/guardar_no_env.sh STUDIO_SUPORTE_TOKEN")
        return 1
    grupos = [x for x in g["result"] if "email sending" in x.get("name", "").lower() and "account" in " ".join(x.get("scopes", [])).lower()]
    escolhido = next((x for x in grupos if re.search(r"write|edit", x["name"], re.I)), None)
    if not escolhido:
        print("A Cloudflare não lista a permissão Email Sending para este token. Grupos de e-mail encontrados: " + ", ".join(x["name"] for x in g["result"] if "email" in x.get("name", "").lower()))
        return 1
    corpo = {"name": "StudioLibre - envio de e-mail do suporte", "policies": [{"effect": "allow", "resources": {f"com.cloudflare.api.account.{conta}": "*"}, "permission_groups": [{"id": escolhido["id"]}]}]}
    r = _api("POST", "/user/tokens", base, corpo)
    if not r.get("success") or not r.get("result", {}).get("value"):
        print("Não foi possível criar o token: " + "; ".join(e.get("message", "") for e in r.get("errors", [])))
        return 1
    _gravar_no_env("STUDIO_SUPORTE_TOKEN", r["result"]["value"])
    print(f"Token criado com a permissão '{escolhido['name']}' e gravado no .env como STUDIO_SUPORTE_TOKEN (não é exibido). Rode: studio support --test")
    return 0


def main() -> int:
    import sys
    if "--ultimas" in sys.argv:
        for r in _ler_registros()[-10:]:
            print(f"{r['protocolo']}  {r['estado']:18}  {r['email']}  {ASSUNTOS.get(r['assunto'])}  {r['mensagem'][:60]}")
            if r.get("motivo"):
                print(f"    motivo: {r['motivo']}")
        return 0
    if "--documentos" in sys.argv:
        pasta = studio_home.data_dir("db") / "juridico"
        pasta.mkdir(parents=True, exist_ok=True)
        for nome, qual in (("termos_de_uso.txt", "termos"), ("politica_de_privacidade.txt", "privacidade")):
            (pasta / nome).write_text(texto_documento(qual), encoding="utf-8")
        print(f"Gravados em {pasta.relative_to(AQUI)}: termos_de_uso.txt e politica_de_privacidade.txt (a pasta db/ não vai para o GitHub).")
        return 0
    if "--responder" in sys.argv:
        a = sys.argv[1:]
        def _v(op):
            return a[a.index(op) + 1] if op in a and a.index(op) + 1 < len(a) else ""
        proto, para = _v("--responder"), _v("--para")
        texto = " ".join(x for x in a if x not in ("--responder", "--para", proto, para))
        if proto.startswith("--") or not texto:
            print('Uso: studio support --reply PROTOCOLO "texto da resposta"   (ou --reply - --to endereco "texto", para e-mails sem protocolo)')
            return 2
        ok, msg = responder("" if proto == "-" else proto, texto, para)
        print(msg)
        return 0 if ok else 1
    if "--token" in sys.argv:
        return criar_token_envio()
    if "--testar" in sys.argv:
        c = _conf()
        destino = c.get("STUDIO_SUPORTE_PARA") or EMAIL_AJUDA
        reg, ok = enviar({"email": destino, "nome": "Teste do envio"}, "outro", "geral", "Teste do envio de e-mail do suporte, feito por studio support --test.")
        print(f"Protocolo {reg['protocolo']}: " + ("enviado para " + destino + ". Confira a caixa de entrada e o spam." if ok else "não enviado."))
        if not ok:
            print("Motivo: " + (reg.get("motivo") or "não informado"))
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Perguntas frequentes do serviço Health, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('saude', 'Health', [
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
])

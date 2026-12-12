"""Perguntas frequentes do serviço Learn, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('learn', 'Learn', [
    ("Como começo a estudar?",
     "Crie uma pasta, escolha a categoria (aleatório ou sequencial) e o tipo, e importe PDF, Markdown, texto, Word, EPUB ou áudio. As subpastas herdam as configurações da pasta de cima."),
    ("Como funcionam os cards e as lições?",
     "Em pastas aleatórias, o Learn sorteia trechos para perguntas e respostas. Em pastas sequenciais, gera lições crescentes com exercícios. Em Ajustes você define quantos cards e lições recebe por dia e se quer notificações."),
    ("Como apago um estudo?",
     "Em Ajustes, cada pasta tem Arquivar, que a tira do Learn sem apagar os arquivos, e Excluir, que apaga de vez os arquivos, as lições, os estudos e os cards dela. A exclusão pede confirmação e não tem volta."),
    ("Meu áudio fica guardado?",
     "Por padrão, não: o áudio da sua resposta é apagado depois de transcrito. A opção de guardá-lo fica nos Ajustes do Learn."),
])

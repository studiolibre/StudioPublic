"""Perguntas frequentes do serviço News, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('news', 'News', [
    ("De onde vêm as notícias?",
     "De fontes que você escolhe. Em Ajustes, na subaba Fontes, você adiciona uma fonte com o nome, o endereço do feed e a categoria, e remove a que não quer mais (a remoção pede confirmação). O resumo de cada notícia é gerado por inteligência artificial e deve ser conferido na fonte original."),
    ("Como leio no iPhone?",
     "Copie o endereço do feed RSS da fonte e assine no seu leitor de RSS."),
])

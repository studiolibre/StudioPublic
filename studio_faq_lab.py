"""Perguntas frequentes do serviço Lab, registradas no Core (studio_ajuda). Linguagem de produto: clara, objetiva e neutra."""
import studio_ajuda

studio_ajuda.registrar_servico('lab', 'Lab', [
    ("O que é o Lab?",
     "Um ambiente de estudo de AWS que usa um emulador no Mac do dono: S3, Lambda, Glue, Athena e um console geral. Nada é criado na AWS real nem gera custo."),
    ("O emulador não responde. O que faço?",
     "O emulador sobe sob demanda. Quem administra o StudioLibre o liga no Controls, na aba Serviços; depois, recarregue a página."),
])

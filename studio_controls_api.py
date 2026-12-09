#!/usr/bin/env python3
"""API do app Controls (iPhone): administração do StudioLibre pelo celular, com papéis.

Hoje só existe o papel de dono, que pode tudo o que a API oferece. A estrutura já aceita outros papéis (administrador, suporte, leitor): cada
papel recebe uma lista de permissões, o app monta as telas só com o que a pessoa pode usar e o servidor confere a permissão em cada pedido.
Adicionar um papel é acrescentar uma linha em PAPEIS e criar o token com esse papel; nada no app muda.

O terminal (permissão "terminal") é só do dono: nenhum outro papel o recebe, por mais que seja ampliado, porque executa comandos no Mac.
O token de app vale só para o Controls (studio_app_api, serviço "controls") e o servidor guarda só o hash dele.
"""
import json
import os
from pathlib import Path

import studio_app_api as app_api
import studio_avisos_servicos as avisos_servicos

SERVICO_TOKEN = "controls"

# permissão -> o que ela libera. "*" é tudo (dono).
PERMISSOES = {
    "resumo": "Ver a situação geral dos serviços",
    "servicos.ler": "Ver cada serviço",
    "servicos.alternar": "Ligar e desligar serviços",
    "usuarios.ler": "Ver donos e convidados",
    "suporte.ler": "Ler as mensagens de suporte",
    "suporte.responder": "Responder às mensagens de suporte",
    "usuarios.alterar": "Criar, alterar e remover convidados e aplicar no Cloudflare (só o dono)",
    "variaveis": "Ver e alterar as variáveis de configuração (só o dono)",
    "nuvem.ler": "Ver a continuidade na nuvem, os gastos e o consumo de IA (só o dono)",
    "nuvem.alterar": "Ligar e desligar a continuidade e enviar cópia (só o dono)",
    "manutencao": "Subir, parar, atualizar e reiniciar o StudioLibre e ver logs (só o dono)",
    "terminal": "Executar comandos no Mac (só o dono)",
}

# Permissões que só o dono recebe, por mais que um papel seja ampliado: mexem em acesso, segredos ou comandos no Mac.
SOMENTE_DONO = {"usuarios.alterar", "variaveis", "nuvem.ler", "nuvem.alterar", "manutencao", "terminal"}

PAPEIS = {
    "dono": {"nome": "Dono", "permissoes": {"*"}},
    "administrador": {"nome": "Administrador", "permissoes": {"resumo", "servicos.ler", "servicos.alternar", "usuarios.ler", "suporte.ler", "suporte.responder"}},
    "suporte": {"nome": "Suporte", "permissoes": {"resumo", "suporte.ler", "suporte.responder"}},
    "leitor": {"nome": "Leitor", "permissoes": {"resumo", "servicos.ler"}},
}

# Telas do app, na ordem. Cada uma exige uma permissão; o app mostra só as permitidas (no máximo 5 abas, regra do design).
TELAS = [
    {"chave": "resumo", "titulo": "Resumo", "permissao": "resumo"},
    {"chave": "servicos", "titulo": "Serviços", "permissao": "servicos.ler"},
    {"chave": "usuarios", "titulo": "Usuários", "permissao": "usuarios.ler"},
    {"chave": "suporte", "titulo": "Suporte", "permissao": "suporte.ler"},
    {"chave": "terminal", "titulo": "Terminal", "permissao": "terminal"},
]


def papel_do_registro(reg: dict) -> str:
    """Papel gravado no token; token do dono sem papel gravado vale como dono. Papel desconhecido não tem permissão nenhuma."""
    papel = (reg.get("papel") or ("dono" if reg.get("pessoa") == "dono" else "")).strip()
    return papel if papel in PAPEIS else ""


def permitido(papel: str, permissao: str) -> bool:
    p = PAPEIS.get(papel, {}).get("permissoes", set())
    if permissao in SOMENTE_DONO:       # nunca por lista: só o dono
        return papel == "dono" and "*" in p
    return "*" in p or permissao in p


def telas_do_papel(papel: str) -> list:
    return [t for t in TELAS if permitido(papel, t["permissao"])]


def conta(reg: dict) -> dict:
    papel = papel_do_registro(reg)
    nome = app_api.nome_da_conta(reg)[0] or PAPEIS.get(papel, {}).get("nome", "")
    return {"nome": nome, "email": reg.get("email", ""), "papel": papel, "papel_nome": PAPEIS.get(papel, {}).get("nome", ""),
            "telas": [{"chave": t["chave"], "titulo": t["titulo"]} for t in telas_do_papel(papel)],
            "acoes": [k for k in PERMISSOES if permitido(papel, k) and (k.endswith((".alternar", ".alterar", ".responder")) or k in SOMENTE_DONO)]}


def descricao_do_servico(sv: dict, no_ar: bool, desligado: bool, kuma_status: str = "") -> dict:
    """Um serviço como o app mostra: nome, grupo (produto ou serviço), se está no ar, se foi desligado de propósito e se a queda gera aviso, sem porta nem caminho."""
    if no_ar:
        situacao = "No ar"
    elif desligado:
        situacao = "Desligado de propósito"
    else:
        situacao = "Fora do ar"
    return {"id": sv["id"], "nome": sv["nome"], "no_ar": bool(no_ar), "desligado": bool(desligado), "situacao": situacao, "monitor": kuma_status,
            "grupo": avisos_servicos.grupo(sv["id"]), "avisar": avisos_servicos.avisar(sv["id"])}


def resumo_de(servicos_lista: list) -> dict:
    total = len(servicos_lista)
    no_ar = sum(1 for s in servicos_lista if s["no_ar"])
    fora = [s["nome"] for s in servicos_lista if not s["no_ar"] and not s["desligado"]]
    desligados = [s["nome"] for s in servicos_lista if s["desligado"]]
    if fora:
        texto = f"{len(fora)} fora do ar: " + ", ".join(fora) + "."
    else:
        texto = "Tudo no ar." if not desligados else "Tudo o que deveria estar ligado está no ar."
    return {"total": total, "no_ar": no_ar, "fora_do_ar": fora, "desligados": desligados, "texto": texto}


def mensagens_de_suporte(registros: list, servicos_nomes: dict, assuntos: dict, limite: int = 50) -> list:
    """Mensagens recebidas, da mais nova para a mais antiga, sem dados além do que o suporte já vê no painel."""
    saida = []
    for r in list(reversed(registros))[:limite]:
        saida.append({"protocolo": r.get("protocolo", ""), "data": r.get("data", ""), "nome": r.get("nome") or "", "email": r.get("email", ""),
                      "servico": servicos_nomes.get(r.get("servico"), r.get("servico", "")), "assunto": assuntos.get(r.get("assunto"), r.get("assunto", "")),
                      "estado": r.get("estado", ""), "mensagem": r.get("mensagem", ""),
                      "respostas": [{"data": x.get("data", ""), "texto": x.get("texto", "")} for x in r.get("respostas", [])]})
    return saida


def usuarios_de(situacao: dict, nomes_servicos: dict, opcoes: list = None) -> dict:
    """Donos e convidados. "servicos" traz os nomes (para ler) e "ids" as chaves (para editar); "opcoes" são os serviços que um convidado pode receber."""
    nomes = situacao.get("nomes", {})
    return {"donos": list(situacao.get("donos", [])),
            "donos_nomes": [{"email": e, "nome": nomes.get(e, "")} for e in situacao.get("donos", [])],
            "convidados": [{"email": e, "nome": nomes.get(e, ""), "servicos": [nomes_servicos.get(s, s) for s in sv], "ids": list(sv)} for e, sv in sorted(situacao.get("convidados", {}).items())],
            "opcoes": [{"id": k, "nome": n} for k, n in (opcoes or [])]}


def criar_token(pessoa: str, email: str, aparelho: str, papel: str = "dono") -> str:
    return app_api.criar(pessoa, aparelho, "", email, servico=SERVICO_TOKEN, papel=papel)


def main(argv: list) -> int:
    """python3 studio_controls_api.py --papeis   lista os papéis e as permissões de cada um."""
    if argv and argv[0] == "--papeis":
        for k, v in PAPEIS.items():
            print(f"{k}: {', '.join(sorted(v['permissoes']))}")
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))

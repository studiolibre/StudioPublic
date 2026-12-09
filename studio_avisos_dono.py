#!/usr/bin/env python3
"""Avisos do painel do dono (app Controls): serviço fora do ar, mensagem de suporte, convite aceito e mudanças de usuários.

O aviso vai ao aparelho do dono registrado no app Controls (APNs); sem aparelho, a conta principal recebe pelo Bark.
Cada aviso leva `destino` (tela do app que o toque abre). Nunca levanta erro: aviso é um extra e não pode derrubar quem o chamou.
Interruptor: STUDIO_AVISOS_DONO=0 desliga todos.
Aviso de queda só para produto e para o Account (que os apps usam); infraestrutura e serviços do dono (Docling, AWS Emulator, Lab, Chat, modelos, MCP, n8n)
continuam vigiados e religados, mas não geram notificação. STUDIO_AVISOS_SERVICOS acrescenta ids à lista (separados por vírgula).
"""
import os
import sys
import threading

import studio_notificar as notificar
import studio_pessoas as pessoas

FALHAS_PARA_AVISAR = 2   # verificações seguidas fora do ar (a cada 30 s) antes de avisar, para não acusar uma reinicialização rápida
AVISAR = {"finance", "jogos", "saude", "memory", "learn", "miner", "news", "trading", "account"}   # ids do catálogo (studio_servicos.catalogo)
_estado = {}             # id do serviço -> {"falhas": n, "avisado": bool}
_trava = threading.Lock()


def deve_avisar(sid: str) -> bool:
    extras = {x.strip() for x in os.environ.get("STUDIO_AVISOS_SERVICOS", "").split(",") if x.strip()}
    return sid in AVISAR or sid in extras


def ativo() -> bool:
    return os.environ.get("STUDIO_AVISOS_DONO", "1") != "0"


def avisar(titulo: str, corpo: str, destino: str, grupo: str = "controls", nivel: str = "active") -> bool:
    """Envia um aviso ao dono pelo app Controls. Devolve True se algum canal confirmou."""
    if not ativo():
        return False
    try:
        return notificar.enviar({"title": titulo, "body": corpo, "destino": destino, "group": grupo, "level": nivel}, pessoas.DONO, "controls")
    except Exception as ex:  # noqa: BLE001
        sys.stderr.write(f"aviso do dono: {type(ex).__name__}\n")
        return False


def transicoes(estado: dict, atuais: dict, desligados: set) -> list:
    """Atualiza `estado` com a verificação atual e devolve os avisos a enviar: [("caiu"|"voltou", nome)].
    `atuais`: {id: (nome, no_ar)}. Serviço desligado de propósito nunca é aviso; aviso de queda só depois de FALHAS_PARA_AVISAR verificações seguidas."""
    saida = []
    for sid, (nome, no_ar) in atuais.items():
        e = estado.setdefault(sid, {"falhas": 0, "avisado": False})
        if sid in desligados:
            e["falhas"], e["avisado"] = 0, False
            continue
        if no_ar:
            if e["avisado"]:
                saida.append(("voltou", nome))
            e["falhas"], e["avisado"] = 0, False
        else:
            e["falhas"] += 1
            if e["falhas"] >= FALHAS_PARA_AVISAR and not e["avisado"]:
                e["avisado"] = True
                saida.append(("caiu", nome))
    for sid in [k for k in estado if k not in atuais]:
        del estado[sid]
    return saida


def vigiar_servicos(catalogo: list, desligados: set, no_ar) -> list:
    """Uma rodada do vigia: confere cada serviço, avisa quedas e voltas. Devolve as transições (para teste)."""
    atuais = {s["id"]: (s["nome"], bool(no_ar(s))) for s in catalogo if deve_avisar(s["id"])}
    with _trava:
        mudancas = transicoes(_estado, atuais, set(desligados))
    for tipo, nome in mudancas:
        if tipo == "caiu":
            avisar("Serviço fora do ar", f"{nome} deixou de responder.", "servicos", "servicos", "timeSensitive")
        else:
            avisar("Serviço de volta", f"{nome} voltou a responder.", "servicos", "servicos", "passive")
    return mudancas


def suporte_novo(assunto: str, servico: str) -> bool:
    return avisar("Nova mensagem de suporte", f"Assunto: {assunto}. Serviço: {servico}.", "suporte", "suporte")


def usuario(evento: str, email: str) -> bool:
    """evento: criado, alterado, removido, convite_aceito, saiu."""
    texto = {"criado": ("Convidado adicionado", "O convite foi enviado a {e}."),
             "alterado": ("Acesso de convidado alterado", "Os serviços liberados de {e} mudaram."),
             "removido": ("Convidado removido", "{e} perdeu o acesso."),
             "convite_aceito": ("Convite aceito", "{e} entrou pela primeira vez."),
             "saiu": ("Convidado saiu do app", "{e} desconectou o aparelho.")}.get(evento)
    return bool(texto) and avisar(texto[0], texto[1].format(e=email or "Um convidado"), "usuarios", "usuarios")

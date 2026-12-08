#!/usr/bin/env python3
"""Vazamentos de dados, na área Identidade do Studio Miner.

A pessoa informa os próprios e-mails (até 3) e confirma que são dela. O Miner consulta o XposedOrNot (serviço público e gratuito de vazamentos conhecidos),
uma vez por dia, e avisa cada vazamento novo em que o endereço aparece, com a orientação de proteção. O endereço é enviado ao serviço apenas para a consulta;
no aviso ele aparece mascarado. Não consulta endereços de terceiros.
"""
import html
import re
import sys
import urllib.parse
from datetime import timedelta

import studio_cidadania as cid
import studio_miner_dados as dados

CHAVE, ROTULO, INTERVALO = "vazamentos", "Vazamentos de dados", timedelta(hours=20)
URL = "https://api.xposedornot.com/v1/check-email/"
MAX_EMAILS = 3
MAX_ALERTAS = 30


def _e(t) -> str:
    return html.escape(str(t), quote=True)


def configurado(c: dict) -> bool:
    return bool(c.get("emails")) and bool(c.get("confirmado"))


def _valido(email: str) -> bool:
    return bool(re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,200}\.[a-z]{2,}", email))


def mascara(email: str) -> str:
    local, _, dom = email.partition("@")
    return (local[:1] + "***@" + dom) if local else email


def salvar(campos: dict) -> str:
    c = cid.cfg(CHAVE)
    original = dict(campos)
    campos, aviso = cid.editar(campos, {"emails": "\n".join(c.get("emails", []))}, {"emails": lambda x: x.get("email", "").strip().lower()})
    if original.get("acao"):
        campos["confirmo"] = "1" if (original.get("confirmo") == "1" or c.get("confirmado")) else ""
    emails = cid.lista(campos.get("emails", ""), minimo=5, maximo_item=254, maximo=MAX_EMAILS, o_que="e-mails")
    emails = [x.lower() for x in emails]
    if any(not _valido(x) for x in emails):
        raise dados.ErroMiner("Informe endereços de e-mail válidos, como nome@exemplo.com.")
    if emails and campos.get("confirmo") != "1":
        raise dados.ErroMiner("Marque a confirmação de que os endereços são seus.")
    cid.salvar_cfg(CHAVE, {"emails": emails, "confirmado": bool(emails)})
    return aviso or ("E-mails salvos." if emails else "Consulta de vazamentos desligada.")


def vazamentos_do_email(email: str, c) -> list:
    """Nomes dos vazamentos em que o endereço aparece ([] quando não consta)."""
    try:
        r = cid.json_de(URL + urllib.parse.quote(email, safe="@"), urlopen=c.urlopen, dormir=c.dormir, nome="O XposedOrNot")
    except cid.ErroFonte as ex:
        if ex.codigo == 404:
            return []
        raise
    nomes = []

    def achatar(x):
        if isinstance(x, str):
            nomes.append(x)
        elif isinstance(x, (list, tuple)):
            for y in x:
                achatar(y)

    achatar(r.get("breaches") or [])
    return [n for n in dict.fromkeys(nomes) if n.strip()]


def alerta_vazamento(email: str, nome: str) -> dict:
    return {"id": f"vazamento:{cid.hash_curto(email, nome)}", "titulo": f"Vazamento envolvendo {mascara(email)}: {cid.limpo(nome, 40)}", "nivel": "alto", "fonte": "vazamentos",
            "resumo": f"O endereço {mascara(email)} aparece no vazamento conhecido «{cid.limpo(nome, 60)}». O que significa: o cadastro nesse serviço foi exposto, e a senha usada nele "
                      "pode estar em listas de criminosos, que a testam em outros serviços. O que fazer: troque a senha do serviço e de qualquer outro onde você usou a mesma, "
                      "ative a verificação em duas etapas e desconfie de mensagens que citem esse serviço."}


def executar(c) -> dict:
    conf = cid.cfg(CHAVE)
    novos, erros = 0, []
    for em in conf.get("emails", []):
        try:
            for nome in vazamentos_do_email(em, c)[:MAX_ALERTAS]:
                novos += c.avisar(alerta_vazamento(em, nome))
        except cid.ErroFonte as ex:
            erros.append(str(ex))
            break
    return {"novos": novos, "erros": erros, "resumo": f"{len(conf.get('emails', []))} e-mail(s)"}


def formulario(csrf: str) -> str:
    from studiolibre_design_system import forms
    c = cid.cfg(CHAVE)
    est = cid.estado(sys.modules[__name__])
    try:   # o endereço já conectado em E-mails vem preenchido (o usuário só confirma); sem conta, o campo fica vazio
        import studio_correio
        ja = [x["usuario"] for x in studio_correio.contas() if "@" in x.get("usuario", "") and x["usuario"] not in c.get("emails", [])]
    except Exception:  # noqa: BLE001
        ja = []
    nova = (forms.hidden(acao="adicionar", lista="emails")
            + forms.field("vemail", "Seu e-mail", "email", kind="email", required=True, autocomplete="email", value=ja[0] if ja else "",
                          help=f"Até {MAX_EMAILS} endereços. Cada endereço é enviado ao serviço público XposedOrNot só para a consulta.")
            + '<p><input id="vconf" type="checkbox" name="confirmo" value="1" required> <label for="vconf">Confirmo que o endereço é meu.</label></p>')
    return ('<h2 id="h-vazamentos">Vazamentos de dados</h2>'
            + cid.ui_lista(CHAVE, csrf, "emails", c.get("emails", []), "Nenhum e-mail. Adicione o seu para consultar vazamentos conhecidos.")
            + forms.form(f"/ajustes/fontes/{CHAVE}", csrf, nova, "Adicionar e-mail")
            + (f'<p class="meta" role="status">{_e(est)}</p>' if est else ""))

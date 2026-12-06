#!/usr/bin/env python3
"""Convite por e-mail para quem foi liberado como convidado (Controls): diz quais produtos a pessoa pode testar, que o e-mail precisa ser uma conta
Microsoft com verificação em duas etapas (Microsoft Authenticator) e ensina o passo a passo. Sai de convite@studiolibre.io, com nome Equipe StudioLibre e
resposta para ajuda@studiolibre.io, pelo mesmo envio de e-mail da Ajuda. O texto não leva senha, chave nem link de acesso pessoal."""
import html as _html
import re

import studio_ajuda as ajuda
import studio_apk as apk
import studio_usuarios as usuarios

DOMINIO = "studiolibre.io"
ASSUNTO = "Você foi convidado para testar o StudioLibre"


def _produtos(chaves: list) -> list:
    """[(nome do produto, endereço)] na ordem alfabética, só dos produtos liberáveis a convidados."""
    r = []
    for k in chaves:
        item = usuarios.SERVICOS.get(k)
        if item and item[3]:
            r.append((f"Studio {item[0]}", f"https://{item[2]}.{DOMINIO}"))
    return sorted(r)


def _passos() -> list:
    """Passo a passo (título, [linhas]) igual no texto e no HTML."""
    return [
        ("1. Crie uma conta Microsoft com este e-mail", [
            "O acesso é feito com uma conta Microsoft. Se este e-mail já é de uma conta Microsoft, vá para o passo 2.",
            "Abra account.microsoft.com no navegador e escolha Entrar, depois Criar uma.",
            "Informe este mesmo e-mail (pode ser Gmail, Outlook ou outro) e escolha uma senha.",
            "Confirme o código que a Microsoft enviar para o e-mail e conclua o cadastro.",
        ]),
        ("2. Instale o Microsoft Authenticator", [
            "iPhone: abra a App Store, procure por Microsoft Authenticator e toque em Obter.",
            "Android: abra a Google Play, procure por Microsoft Authenticator e toque em Instalar.",
        ]),
        ("3. Ative a verificação em duas etapas", [
            "No Authenticator, toque em Adicionar conta, escolha Conta pessoal e entre com a conta Microsoft do passo 1.",
            "No navegador, abra account.microsoft.com/security, entre e escolha Opções avançadas de segurança.",
            "Em Verificação em duas etapas, ative e escolha o aplicativo Authenticator como método.",
            "Guarde o código de recuperação que a Microsoft mostrar, em um lugar seguro.",
        ]),
        ("4. Acesse os produtos", [
            "Abra o endereço de cada produto, escolha entrar com a Microsoft, informe o e-mail convidado e aprove a entrada no Authenticator.",
            "O acesso vale por algumas horas; depois disso o Authenticator pede nova aprovação.",
        ]),
    ]


def _instalar(chaves: list) -> tuple:
    """Passo de instalação do app: iPhone pelo convite do TestFlight e, havendo APK de teste para os produtos, o link de download para Android."""
    linhas = ["iPhone: a Apple envia, para este mesmo e-mail, o convite do TestFlight. Instale o aplicativo TestFlight pela App Store, abra o convite e toque em Instalar."]
    if apk.disponivel_para(chaves):
        linhas.append(f"Android: abra o link a seguir no celular, entre com a conta Microsoft convidada, baixe o arquivo APK e abra-o para instalar: {apk.link()}")
        linhas.append("No Android, o sistema pode pedir para permitir a instalação de aplicativos desta origem; permita só para o navegador usado no download.")
    return ("5. Instale o aplicativo de teste", linhas)


def montar(nome: str, email: str, chaves: list) -> tuple:
    """(assunto, texto, html) do convite. Sem nome, a saudação é genérica."""
    prod = _produtos(chaves)
    ola = f"Olá, {nome.strip()}!" if (nome or "").strip() else "Olá!"
    intro = "Você foi convidado para testar " + ("o aplicativo a seguir:" if len(prod) == 1 else "os aplicativos a seguir:")
    aviso = (f"O e-mail convidado é {email}. Ele precisa ser o e-mail de uma conta Microsoft com verificação em duas etapas, "
             "feita pelo aplicativo Microsoft Authenticator. Sem isso, o acesso não é liberado. Veja abaixo como preparar.")
    fim = [f"Em caso de dúvida, responda a este e-mail ou escreva para {ajuda.EMAIL_AJUDA}.", "Equipe StudioLibre"]
    t = [ola, "", intro, ""] + [f"- {n}: {u}" for n, u in prod] + ["", aviso, ""]
    for tit, linhas in _passos() + [_instalar(chaves)]:
        t += [tit] + [f"   - {x}" for x in linhas] + [""]
    t += fim
    e = _html.escape
    h = [f"<p>{e(ola)}</p>", f"<p>{e(intro)}</p>", "<ul>" + "".join(f'<li><strong>{e(n)}</strong>: <a href="{e(u)}">{e(u)}</a></li>' for n, u in prod) + "</ul>",
         f"<p>{e(aviso)}</p>"]
    for tit, linhas in _passos() + [_instalar(chaves)]:
        h.append(f"<h2>{e(tit)}</h2><ul>" + "".join("<li>" + re.sub(r"(https://[^\s<]+)", r'<a href="\1">\1</a>', e(x)) + "</li>" for x in linhas) + "</ul>")
    h += [f"<p>{e(fim[0])}</p>", f"<p>{e(fim[1])}</p>"]
    corpo_html = '<!DOCTYPE html><html lang="pt-BR"><body style="font-family:-apple-system,Helvetica,Arial,sans-serif;line-height:1.5;color:#1b1f3b;max-width:640px">' + "".join(h) + "</body></html>"
    return ASSUNTO, "\n".join(t), corpo_html


def enviar(email: str, quem: dict = None) -> tuple:
    """Envia o convite ao convidado já cadastrado. Devolve (ok, mensagem)."""
    email = (email or "").strip().lower()
    st = usuarios.situacao()
    if email not in st["convidados"]:
        return False, "Este e-mail não está na lista de convidados."
    c = ajuda._conf()
    if not ajuda.envio_configurado(c):
        return False, "O envio de e-mail não está configurado neste servidor."
    assunto, texto, corpo = montar(st["nomes"].get(email, ""), email, st["convidados"][email])
    ok, motivo = ajuda._enviar_cf(c, email, assunto, texto, ajuda.EMAIL_AJUDA, corpo, "convite")
    return (True, f"Convite enviado para {email}.") if ok else (False, "Não foi possível enviar: " + motivo)

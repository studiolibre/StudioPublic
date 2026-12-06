#!/usr/bin/env python3
"""Teste de studio_convite.py: texto do convite (saudação, produtos, passo a passo da conta Microsoft e do Authenticator) e envio só a convidados cadastrados."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import tempfile
from pathlib import Path

import studio_ajuda as ajuda
import studio_config as hcf
import studio_convite as cv

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f"\n     {extra}"))
    falhas += 0 if ok else 1


assunto, texto, html = cv.montar("Ana Souza", "ana@x.com", ["saude", "finance", "chat", "lab"])
confere("saudação com o nome e lista só dos produtos liberáveis, em ordem", texto.startswith("Olá, Ana Souza!") and "- Studio Finance: https://finance.studiolibre.io" in texto
        and "- Studio Health: https://health.studiolibre.io" in texto and "Studio Chat" not in texto and "Studio Lab" not in texto and texto.index("Finance") < texto.index("Health"), texto[:300])
confere("o passo a passo cobre conta Microsoft, Authenticator no iPhone e no Android e verificação em duas etapas",
        "account.microsoft.com" in texto and "App Store" in texto and "Google Play" in texto and "Verificação em duas etapas" in texto and "ana@x.com" in texto)
# instalação: iPhone pelo TestFlight; Android com o link do APK só para quem tem produto com app Android
import studio_apk as _apk
_, t_saude, h_saude = cv.montar("Ana", "a@x.com", ["saude"])
_, t_news, h_news = cv.montar("Ana", "a@x.com", ["news"])
confere("convite com Health: passo de instalação com TestFlight e link do APK (texto e HTML)", "TestFlight" in t_saude and _apk.link() in t_saude and f'href="{_apk.link()}"' in h_saude and "Android" in t_saude, t_saude[-600:])
confere("convite sem produto Android: só o iPhone, sem link de APK", "TestFlight" in t_news and "/baixar/android" not in t_news and "/baixar/android" not in h_news)

confere("sem nome a saudação é genérica e um produto usa o singular", cv.montar("", "a@x.com", ["jogos"])[1].startswith("Olá!\n\nVocê foi convidado para testar o aplicativo a seguir:"))
confere("o HTML escapa o nome e traz os links", "<script>" not in cv.montar("<script>", "a@x.com", ["news"])[2] and 'href="https://news.studiolibre.io"' in cv.montar("A", "a@x.com", ["news"])[2])
confere("o texto não leva senha nem chave", "senha:" not in texto.lower() and "token" not in texto.lower())

hcf.ARQUIVO = Path(tempfile.mkdtemp()) / ".env"
hcf.ARQUIVO.write_text("STUDIO_CFACCESS_EMAILS='dono@x.com'\nSTUDIO_CFACCESS_CONVIDADOS='ana@x.com=saude+finance'\nSTUDIO_CFACCESS_NOMES='ana@x.com=Ana Souza'\n", encoding="utf-8")
enviados = []
ajuda._conf = lambda: {"STUDIO_SUPORTE_EMAIL": "1", "STUDIO_SUPORTE_DE": "suporte@studiolibre.io", "TOKEN_ENVIO": "t", "CLOUDFLARE_ACCOUNT_ID": "a" * 32}
ajuda._enviar_cf = lambda c, para, assunto, texto, responder_para="", html="", finalidade="ajuda": (enviados.append((para, assunto, responder_para, bool(html), finalidade)) or True, "")
ok, msg = cv.enviar("ANA@x.com")
confere("convidado cadastrado recebe o convite, com resposta para ajuda@, HTML e remetente convite@", ok and enviados == [("ana@x.com", cv.ASSUNTO, ajuda.EMAIL_AJUDA, True, "convite")], (ok, msg, enviados))
ok, msg = cv.enviar("outra@x.com")
confere("quem não é convidado não recebe", not ok and len(enviados) == 1 and "convidados" in msg)
ajuda._conf = lambda: {}
ok, msg = cv.enviar("ana@x.com")
confere("sem envio configurado, diz o motivo", not ok and "não está configurado" in msg)
print("falhas: %d" % falhas)
raise SystemExit(1 if falhas else 0)

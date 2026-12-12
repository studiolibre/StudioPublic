#!/usr/bin/env python3
"""Teste do aviso por e-mail a cada compilação nova do Android (studio_apk.verificar): conteúdo (novidades, versão, compilação, link), só convidados com
o produto, cada compilação uma vez por pessoa, nova tentativa de quem falhou e envio desligado. GitHub e e-mail são simulados."""
import os as _os, tempfile as _tf
_os.environ.setdefault("STUDIO_HOME", _tf.mkdtemp(prefix="studio_home_test_"))   # nunca grava nos dados reais, nem rodando o teste direto
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import json
import tempfile
from pathlib import Path

import studio_ajuda as ajuda
import studio_apk as apk

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f"\n     {extra}"))
    falhas += 0 if ok else 1


apk.PASTA = Path(tempfile.mkdtemp(prefix="apk_"))
apk.usuarios.situacao = lambda: {"donos": ["dono@x.com"], "convidados": {"ana@x.com": ["saude", "finance"], "bia@x.com": ["finance"], "caio@x.com": ["saude"]}, "nomes": {"ana@x.com": "Ana Souza"}}
apk.atualizar = lambda: ""
ENTRADAS = [{"id": 1, "data": "2026-12-07", "titulo": "Primeira versão de teste", "itens": ["Coleta pelo Health Connect."], "tipo": "recurso"},
            {"id": 2, "data": "2026-12-08", "titulo": "Widget do Painel de Saúde", "itens": ["Três tamanhos."], "tipo": "recurso"}]
publicado = {"v": {"versao": "1.2.0", "compilacao": 7, "entradas": ENTRADAS[:1]}}
apk._baixar_aviso = lambda: publicado["v"]
enviados, falham = [], set()
ajuda._conf = lambda: {"x": 1}
ajuda.envio_configurado = lambda c=None: True


def _enviar(c, para, assunto, texto, responder="", html="", finalidade="ajuda"):
    if para in falham:
        return False, "falha simulada"
    enviados.append((para, assunto, texto, html, finalidade))
    return True, ""


ajuda._enviar_cf = _enviar

confere("destinatários: só convidados com o produto do Android, sem o dono", set(apk.destinatarios()) == {"ana@x.com", "caio@x.com"}, apk.destinatarios())
r = apk.verificar(forcar=True)
confere("primeira compilação avisa os dois convidados", {e[0] for e in enviados} == {"ana@x.com", "caio@x.com"} and "2 e-mail" in r, (r, enviados))
para, assunto, texto, html, fin = next(e for e in enviados if e[0] == "ana@x.com")
confere("e-mail com versão, compilação, novidades e link, de convite@", "versão 1.2.0, compilação 7" in assunto and "Compilação: 7" in texto and "Versão: 1.2.0" in texto
        and "Primeira versão de teste" in texto and "Coleta pelo Health Connect." in texto and apk.link() in texto and texto.startswith("Olá, Ana Souza!") and fin == "convite", texto)
confere("HTML com o link clicável e o idioma", f'<a href="{apk.link()}">' in html and 'lang="pt-BR"' in html, html[:300])
confere("sem nome, saudação genérica", next(e for e in enviados if e[0] == "caio@x.com")[2].startswith("Olá!\n"))
n = len(enviados)
r = apk.verificar(forcar=True)
confere("a mesma compilação não é avisada de novo", len(enviados) == n and r == "sem compilação nova", r)
r = apk.verificar()
confere("dentro do intervalo não consulta o GitHub", r == "aguardando", r)

publicado["v"] = {"versao": "1.3.0", "compilacao": 8, "entradas": ENTRADAS}
falham.add("caio@x.com")
n = len(enviados)
apk.verificar(forcar=True)
nova = [e for e in enviados[n:]]
confere("compilação nova: só as novidades que ainda não tinham sido avisadas", len(nova) == 1 and "Widget do Painel de Saúde" in nova[0][2] and "Primeira versão de teste" not in nova[0][2], nova)
falham.clear()
n = len(enviados)
r = apk.verificar(forcar=True)
confere("quem falhou é tentado de novo, e só ele", [e[0] for e in enviados[n:]] == ["caio@x.com"] and "1 e-mail" in r, (r, enviados[n:]))
n = len(enviados)
apk.verificar(forcar=True)
confere("depois de entregue a todos, nada mais é enviado", len(enviados) == n)

publicado["v"] = {"versao": "1.3.1", "compilacao": 9, "entradas": ENTRADAS}
ajuda.envio_configurado = lambda c=None: False
n = len(enviados)
r = apk.verificar(forcar=True)
confere("envio desligado: nada sai e a compilação fica pendente", len(enviados) == n and "desligado" in r, r)
ajuda.envio_configurado = lambda c=None: True
apk.verificar(forcar=True)
confere("ao religar o envio, a compilação pendente é avisada", {e[0] for e in enviados[n:]} == {"ana@x.com", "caio@x.com"} and "Melhorias gerais" in enviados[n][2], enviados[n:])

apk._baixar_aviso = lambda: None
confere("sem arquivo de aviso publicado, não faz nada", apk.verificar(forcar=True) == "sem aviso publicado")
estado = json.loads((apk.PASTA / "avisos.json").read_text(encoding="utf-8"))
confere("o estado guarda só a compilação e o último aviso, sem e-mail de ninguém depois de concluir", estado.get("compilacao") == 9 and "pendente" not in estado and "ana@x.com" not in json.dumps(estado))
print("falhas:", falhas)
_sys.exit(1 if falhas else 0)

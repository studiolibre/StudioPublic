#!/usr/bin/env python3
"""Monitor de páginas, na área Rotina do Studio Miner.

A pessoa informa endereços https de páginas públicas (vagas de agendamento, avisos de um órgão, regras de um programa, página de uma loja ou de um prazo) e,
opcionalmente, um termo. Sem termo, o Miner avisa quando o texto da página muda; com termo, avisa quando o trecho em volta do termo aparece ou muda.
A primeira leitura só registra a referência. Respeita o robots.txt, não faz login e não resolve captcha; páginas com relógio, contador ou anúncios mudam a
cada leitura e geram avisos repetidos: nesses casos use um termo.
"""
import html
import re
import sys
import urllib.parse
from datetime import timedelta

import studio_cidadania as cid
import studio_miner_dados as dados

CHAVE, ROTULO, INTERVALO = "monitor", "Monitor de páginas", timedelta(hours=6)
MAX_PAGINAS = 10


def _e(t) -> str:
    return html.escape(str(t), quote=True)


def configurado(c: dict) -> bool:
    return bool(c.get("paginas"))


def _normal(texto: str) -> str:
    return re.sub(r"\s+", " ", texto or "").strip().lower()


def assinatura(texto: str, termo: str = "") -> tuple:
    """(hash, amostra): do texto inteiro ou, com termo, do trecho em volta dele ("" quando o termo não aparece)."""
    if termo:
        if not cid.contem(texto, termo):
            return "", ""
        tr = cid.trecho(texto, termo, 200)
        return cid.hash_curto(_normal(tr)), tr
    return cid.hash_curto(_normal(texto)), ""


def _base(c: dict) -> dict:
    return {"paginas": "\n".join(i["url"] + (f" | {i['termo']}" if i.get("termo") else "") for i in c.get("paginas", []))}


def _compor(campos: dict) -> str:
    url = cid.validar_url(campos.get("url", "").strip())
    termo = cid.limpo(campos.get("termo", ""), 60)
    return url + (f" | {termo}" if termo else "")


def salvar(campos: dict) -> str:
    campos, aviso = cid.editar(campos, _base(cid.cfg(CHAVE)), {"paginas": _compor})
    antigos = {i["url"] + "|" + i.get("termo", ""): i for i in cid.cfg(CHAVE).get("paginas", [])}
    paginas = []
    for linha in cid.lista(campos.get("paginas", ""), minimo=12, maximo_item=400, maximo=MAX_PAGINAS, o_que="páginas"):
        url, _, termo = linha.partition("|")
        url, termo = cid.validar_url(url.strip()), cid.limpo(termo, 60)
        paginas.append(antigos.get(url + "|" + termo) or {"url": url, "termo": termo, "hash": "", "visto": False})
    cid.salvar_cfg(CHAVE, {"paginas": paginas})
    return aviso or "Páginas salvas. A primeira leitura registra a referência; os avisos vêm das mudanças seguintes."


def alerta_mudanca(item: dict, novo: str, amostra: str) -> dict:
    host = urllib.parse.urlsplit(item["url"]).netloc
    termo = item.get("termo")
    if termo:
        if not novo:
            titulo, o_que = f"{host}: o termo «{termo[:30]}» saiu da página", f"o termo {termo} deixou de aparecer em {host}"
        elif not item.get("hash"):
            titulo, o_que = f"{host}: o termo «{termo[:30]}» apareceu", f"o termo {termo} passou a aparecer em {host}"
        else:
            titulo, o_que = f"{host}: mudou o trecho sobre «{termo[:30]}»", f"o trecho em volta de {termo} mudou em {host}"
    else:
        titulo, o_que = f"{host}: a página mudou", f"o texto da página {host} mudou desde a última leitura"
    return {"id": f"monitor:{cid.hash_curto(item['url'], termo, novo)}", "titulo": titulo, "nivel": "medio", "fonte": "monitor",
            "resumo": f"{o_que[0].upper() + o_que[1:]}. O que significa: o conteúdo que você acompanha foi alterado; pode ser uma novidade, um prazo, uma vaga ou apenas uma "
                      "mudança de layout. O que fazer: abra a página no navegador e confira o que mudou." + (f" Trecho: {amostra[:300]}" if amostra else "")}


def executar(c) -> dict:
    conf = cid.cfg(CHAVE)
    novos, erros = 0, []
    for it in conf.get("paginas", []):
        try:
            texto = cid.texto_da_pagina(it["url"], c.urlopen, nome=f"A página {urllib.parse.urlsplit(it['url']).netloc}")
        except cid.ErroFonte as ex:
            erros.append(str(ex))
            continue
        novo, amostra = assinatura(texto, it.get("termo", ""))
        if it.get("visto") and novo != it.get("hash", ""):
            novos += c.avisar(alerta_mudanca(it, novo, amostra))
        it["hash"], it["visto"] = novo, True
    cid.salvar_cfg(CHAVE, conf)
    return {"novos": novos, "erros": erros, "resumo": f"{len(conf.get('paginas', []))} página(s)"}


def formulario(csrf: str) -> str:
    from studiolibre_design_system import forms
    c = cid.cfg(CHAVE)
    est = cid.estado(sys.modules[__name__])

    def pag(linha):
        url, _, termo = linha.partition("|")
        return url.strip(), (f"Avisa quando aparecer: {termo.strip()}" if termo.strip() else "Avisa quando a página mudar")
    nova = (forms.hidden(acao="adicionar", lista="paginas")
            + forms.field("murl", "Endereço da página", "url", kind="url", help="Começa com https://", required=True)
            + forms.field("mtermo", "Termo a procurar (opcional)", "termo", help="Se preencher, o aviso vem quando o termo aparecer; se não, quando a página mudar"))
    return ('<h2 id="h-monitor">Monitor de páginas</h2>'
            + cid.ui_lista(CHAVE, csrf, "paginas", [x for x in _base(c)["paginas"].splitlines() if x], f"Nenhuma página. Adicione até {MAX_PAGINAS}.", pag)
            + forms.form(f"/ajustes/fontes/{CHAVE}", csrf, nova, "Adicionar página")
            + (f'<p class="meta" role="status">{_e(est)}</p>' if est else ""))

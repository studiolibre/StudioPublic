#!/usr/bin/env python3
"""Carreira no Studio Miner: concursos, editais, bolsas e processos seletivos.

A pessoa informa os termos que acompanha (cargo, área, instituição) e os endereços de páginas ou feeds (RSS) onde as oportunidades são publicadas: página de concursos
de um órgão, de uma banca, de uma universidade ou de uma agência de fomento. Todo dia o Miner lê cada endereço (respeitando o robots.txt, sem login e sem captcha)
e avisa os trechos com os termos. Os editais de contratação pública também chegam pela fonte Licitações, e as publicações oficiais pelo Diário Oficial.
"""
import html
import sys
from datetime import timedelta

import studio_cidadania as cid
import studio_diarios as diarios
import studio_miner_dados as dados

CHAVE, ROTULO, INTERVALO = "carreira", "Concursos, editais e bolsas", timedelta(hours=20)
MAX_PAGINAS = 10


def _e(t) -> str:
    return html.escape(str(t), quote=True)


def configurado(c: dict) -> bool:
    return bool(c.get("palavras")) and bool(c.get("paginas"))


def _base(c: dict) -> dict:
    return {"palavras": "\n".join(c.get("palavras", [])), "paginas": "\n".join(c.get("paginas", []))}


def salvar(campos: dict) -> str:
    campos, aviso = cid.editar(campos, _base(cid.cfg(CHAVE)), {"paginas": lambda x: cid.validar_url(x.get("url", "").strip()),
                                                             "palavras": lambda x: cid.limpo(x.get("termo", ""), 80)})
    c = {"palavras": cid.lista(campos.get("palavras", "")), "paginas": []}
    for t in cid.lista(campos.get("paginas", ""), minimo=12, maximo_item=300, maximo=MAX_PAGINAS, o_que="páginas ou feeds"):
        c["paginas"].append(cid.validar_url(t))
    cid.salvar_cfg(CHAVE, c)
    return aviso or "Concursos, editais e bolsas salvos."


def executar(c) -> dict:
    conf = cid.cfg(CHAVE)
    novos, erros = diarios.vigiar(conf.get("paginas", []), conf.get("palavras", []), c, fonte="carreira", rotulo="Oportunidade em")
    return {"novos": novos, "erros": erros, "resumo": f"{len(conf.get('paginas', []))} página(s)"}


def formulario(csrf: str) -> str:
    from studiolibre_design_system import forms
    c = cid.cfg(CHAVE)
    est = cid.estado(sys.modules[__name__])
    acao = f"/ajustes/fontes/{CHAVE}"
    termo = forms.hidden(acao="adicionar", lista="palavras") + forms.field("ktermo", "Termo a procurar", "termo", required=True, help="Por exemplo, o nome de um cargo, edital ou bolsa")
    pagina = forms.hidden(acao="adicionar", lista="paginas") + forms.field("kurl", "Endereço da página ou feed", "url", kind="url", required=True, help="Começa com https://")
    return ('<h2 id="h-carreira">Termos</h2>'
            + cid.ui_lista(CHAVE, csrf, "palavras", c.get("palavras", []), "Nenhum termo. Adicione palavras para procurar nas oportunidades.")
            + forms.form(acao, csrf, termo, "Adicionar termo")
            + "<h2>Páginas e feeds</h2>"
            + cid.ui_lista(CHAVE, csrf, "paginas", c.get("paginas", []), f"Nenhuma página. Adicione até {MAX_PAGINAS}.")
            + forms.form(acao, csrf, pagina, "Adicionar página")
            + (f'<p class="meta" role="status">{_e(est)}</p>' if est else ""))

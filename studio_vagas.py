#!/usr/bin/env python3
"""Vagas de emprego, na área Carreira do Studio Miner.

A pessoa informa até 5 cargos ou termos (por exemplo "engenheiro de dados") e liga as fontes: as páginas públicas de vagas do Vagas.com.br e do portal de vagas da Gupy
(que reúne as páginas de carreira de muitas empresas). Todo dia o Miner lê essas páginas, respeitando o robots.txt, sem login e sem captcha, e avisa cada vaga nova.
A primeira leitura só registra as vagas que já existem.
Vagas para pessoas com deficiência (PcD): opcional, com ou sem termos próprios; vêm das páginas de vagas PcD do Vagas.com.br (filtradas pelos termos, quando houver)
, da Gupy, onde cada vaga traz a marca de vaga afirmativa, e do Inclui PCD (plataforma só de vagas PcD, páginas públicas lidas até a 3ª página da busca, filtradas
pelos termos). A Inklua monta a lista no navegador e não dá para lê-la sem rodar o site: para ela vale o alerta por e-mail.
Alertas por e-mail: LinkedIn, Catho e outros sites não permitem leitura automática (o LinkedIn exige login e proíbe automação; a Catho bloqueia leitores automáticos).
Para eles vale o alerta de vagas que o próprio site envia por e-mail: com uma conta em E-mails conectada, o Miner lê só as mensagens de remetentes de vagas conhecidos (mais os
que a pessoa acrescentar) com a autenticação confirmada pelo provedor e avisa o que chegou, sem seguir links.
"""
import html
import json
import re
import sys
import unicodedata
import urllib.parse
from datetime import timedelta

import studio_cidadania as cid
import studio_miner_dados as dados

CHAVE, ROTULO, INTERVALO = "vagas", "Vagas de emprego", timedelta(hours=12)
MAX_TERMOS = 5
MAX_AVISOS = 15
MAX_VISTAS = 600
FONTES = {"vagas_com": "Vagas.com.br", "gupy": "Gupy"}
PAGINAS_PCD = ("https://www.vagas.com.br/vagas-de-pcd", "https://www.vagas.com.br/vagas-de-pessoa-com-deficiencia")
REMETENTES_ALERTA = ("inklua.com", "incluipcd.com.br", "linkedin.com", "catho.com.br", "vagas.com.br", "gupy.io", "infojobs.com.br", "glassdoor.com", "indeed.com", "trabalhabrasil.com.br")
MAX_REMETENTES = 10


def _e(t) -> str:
    return html.escape(str(t), quote=True)


def configurado(c: dict) -> bool:
    return (bool(c.get("termos")) and bool(c.get("fontes"))) or bool(c.get("email"))


def _slug(t: str) -> str:
    s = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


SIMPLES = tuple(FONTES) + ("remoto", "pcd", "email")


def _base(c: dict) -> dict:
    b = {"termos": "\n".join(c.get("termos", [])), "pcd_termos": "\n".join(c.get("pcd_termos", [])), "remetentes": "\n".join(c.get("remetentes", []))}
    for k in FONTES:
        b[k] = "1" if k in c.get("fontes", []) else ""
    b.update({"remoto": "1" if c.get("remoto") else "", "pcd": "1" if c.get("pcd") else "", "email": "1" if c.get("email") else ""})
    return b


def salvar(campos: dict) -> str:
    c = cid.cfg(CHAVE)
    campos, aviso = cid.editar(campos, _base(c), {k: (lambda x: cid.limpo(x.get("termo", ""), 100)) for k in ("termos", "pcd_termos", "remetentes")}, SIMPLES)
    termos = cid.lista(campos.get("termos", ""), minimo=3, maximo_item=60, maximo=MAX_TERMOS, o_que="cargos")
    pcd_termos = cid.lista(campos.get("pcd_termos", ""), minimo=3, maximo_item=60, maximo=MAX_TERMOS, o_que="termos de vagas PcD")
    fontes = [k for k in FONTES if campos.get(k) == "1"]
    if termos and not fontes:
        raise dados.ErroMiner("Escolha pelo menos uma fonte de vagas.")
    remetentes = [r.lower() for r in cid.lista(campos.get("remetentes", ""), minimo=4, maximo_item=100, maximo=MAX_REMETENTES, o_que="remetentes")]
    if any(not re.fullmatch(r"([\w.+-]+@)?[a-z0-9.-]+\.[a-z]{2,}", r) for r in remetentes):
        raise dados.ErroMiner("Informe remetentes como domínio (empresa.com.br) ou endereço (vagas@empresa.com.br).")
    c.update({"termos": termos, "fontes": fontes, "remoto": campos.get("remoto") == "1", "pcd": campos.get("pcd") == "1", "pcd_termos": pcd_termos,
              "email": campos.get("email") == "1", "remetentes": remetentes})
    c.setdefault("vistas", [])
    cid.salvar_cfg(CHAVE, c)
    return aviso or "Vagas salvas. A primeira leitura registra as vagas existentes; os avisos vêm das vagas novas."


def _pagina(url: str, c, nome: str) -> str:
    if not cid.robots_permite(url, c.urlopen):
        raise cid.ErroFonte(f"{nome} não permite a leitura automática (robots.txt).")
    _, corpo, _ = cid.http(url, {"Accept": "text/html"}, urlopen=c.urlopen, dormir=c.dormir, nome=nome, limite=3_000_000)
    return corpo.decode("utf-8", "replace")


def _palavras(termo: str) -> list:
    return [p for p in re.split(r"\W+", cid.sem_acento(termo)) if len(p) > 2 and p not in ("para", "com", "dos", "das")]


def vagas_com(termo: str, c, url: str = "", pcd: bool = False) -> list:
    pg = _pagina(url or f"https://www.vagas.com.br/vagas-de-{_slug(termo)}", c, "O Vagas.com.br")
    vagas, vistos = [], set()
    for m in re.finditer(r'<a[^>]+href="(/vagas/v(\d+)/[^"]+)"[^>]*>(.*?)</a>', pg, re.S):
        ident = "vc" + m.group(2)
        titulo = cid.limpo(re.sub(r"<[^>]+>", " ", html.unescape(m.group(3))), 120)
        if ident in vistos or not titulo:
            continue
        if termo and not all(p in cid.sem_acento(titulo) for p in _palavras(termo)):
            continue   # a página por cargo traz também vagas parecidas: só vale a que cita todas as palavras do termo
        vistos.add(ident)
        vagas.append({"id": ident, "titulo": titulo, "empresa": "", "onde": "", "url": "https://www.vagas.com.br" + m.group(1), "fonte": "Vagas.com.br", "pcd": pcd})
    return vagas


def gupy(termo: str, c) -> list:
    pg = _pagina("https://portal.gupy.io/job-search/term=" + urllib.parse.quote(termo), c, "A Gupy")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', pg, re.S)
    if not m:
        raise cid.ErroFonte("A Gupy respondeu num formato inesperado.")
    try:
        itens = json.loads(m.group(1))["props"]["pageProps"]["initialJobList"]["data"]
    except (ValueError, KeyError, TypeError):
        raise cid.ErroFonte("A Gupy respondeu num formato inesperado.") from None
    vagas = []
    for j in itens if isinstance(itens, list) else []:
        if not isinstance(j, dict) or not j.get("id") or not str(j.get("jobUrl", "")).startswith("https://"):
            continue
        onde = "remoto" if j.get("workplaceType") == "remote" else ", ".join(x for x in (j.get("city"), j.get("state")) if x)
        vagas.append({"id": "gp" + str(j["id"]), "titulo": cid.limpo(j.get("name"), 120), "empresa": cid.limpo(j.get("careerPageName"), 60), "onde": onde,
                      "url": j["jobUrl"], "fonte": "Gupy", "remoto": j.get("workplaceType") == "remote", "pcd": j.get("disabilities") is True})
    return vagas


def inclui_pcd(c, paginas: int = 3) -> list:
    """Vagas da plataforma Inclui PCD (só vagas PcD): páginas 1 a 3 da busca pública, da mais nova para a mais antiga."""
    vagas, vistos = [], set()
    for n in range(1, paginas + 1):
        pg = _pagina("https://incluipcd.com.br/busca-de-vagas" + (f"?page={n}" if n > 1 else ""), c, "O Inclui PCD")
        for m in re.finditer(r'<a[^>]+href="(/vaga-pcd/[^"]+/(\d+))"[^>]*>(.*?)</a>', pg, re.S):
            ident = "ip" + m.group(2)
            texto = cid.limpo(re.sub(r"<[^>]+>", " ", html.unescape(m.group(3))), 200)
            texto = re.sub(r"^#\s*\d+\s*", "", texto)
            texto = re.split(r"\s+Vaga PCD\b", texto)[0].strip()
            if ident in vistos or not texto:
                continue
            vistos.add(ident)
            vagas.append({"id": ident, "titulo": texto, "empresa": "", "onde": "", "url": "https://incluipcd.com.br" + m.group(1), "fonte": "Inclui PCD", "pcd": True})
    return vagas


def alerta_vaga(v: dict, termo: str) -> dict:
    quem = f" na empresa {v['empresa']}" if v.get("empresa") else ""
    onde = (f" Local: {v['onde']}." if v.get("onde") else "") + (" Vaga para pessoa com deficiência." if v.get("pcd") else "")
    return {"id": f"vaga:{v['id']}", "titulo": f"Vaga nova: {v['titulo'][:70]}", "nivel": "medio", "fonte": "carreira",
            "resumo": f"{v['fonte']} publicou a vaga {v['titulo']}{quem}, que combina com o termo {termo}.{onde} O que significa: é uma vaga aberta agora; as primeiras candidaturas "
                      f"costumam ter mais chance. O que fazer: abra a vaga no site de origem, confira requisitos e prazo e candidate-se se fizer sentido. Endereço: {v['url']}"}


def _coletar(conf: dict, c, erros: list) -> list:
    """(vaga, termo): vagas dos termos e, se ligado, as vagas para PcD."""
    saida = []
    fontes = conf.get("fontes", [])
    for termo in conf.get("termos", []):
        for fonte in fontes:
            try:
                saida += [(v, termo) for v in {"vagas_com": vagas_com, "gupy": gupy}[fonte](termo, c)]
            except cid.ErroFonte as ex:
                erros.append(str(ex))
    if conf.get("pcd"):
        termos = conf.get("pcd_termos", [])
        if "vagas_com" in fontes:
            for url in PAGINAS_PCD:
                try:
                    achadas = vagas_com("", c, url=url, pcd=True)
                except cid.ErroFonte as ex:
                    erros.append(str(ex))
                    continue
                saida += [(v, "vagas PcD") for v in achadas if not termos or any(cid.contem(v["titulo"], t) for t in termos)]
        try:
            achadas = inclui_pcd(c)
            saida += [(v, "vagas PcD") for v in achadas if not termos or any(cid.contem(v["titulo"], t) for t in termos)]
        except cid.ErroFonte as ex:
            erros.append(str(ex))
        if "gupy" in fontes:
            for t in termos or [""]:
                try:
                    achadas = gupy((t + " pcd").strip(), c)
                except cid.ErroFonte as ex:
                    erros.append(str(ex))
                    continue
                saida += [(v, t or "vagas PcD") for v in achadas if v.get("pcd")]
    return saida


def executar(c) -> dict:
    conf = cid.cfg(CHAVE)
    if not ((conf.get("termos") and conf.get("fontes")) or conf.get("pcd")):
        return {"novos": 0, "erros": [], "resumo": "alertas por e-mail"}
    vistas = list(conf.get("vistas", []))
    primeira = not conf.get("iniciado")
    novos, erros = 0, []
    achadas = _coletar(conf, c, erros)
    for v, termo in achadas:
        if conf.get("remoto") and v.get("remoto") is False:
            continue
        if v["id"] in vistas:
            continue
        vistas.append(v["id"])
        if not primeira and novos < MAX_AVISOS:
            novos += c.avisar(alerta_vaga(v, termo))
    if achadas or not erros:
        conf["iniciado"] = True
    conf["vistas"] = vistas[-MAX_VISTAS:]
    cid.salvar_cfg(CHAVE, conf)
    return {"novos": novos, "erros": erros, "resumo": f"{len(conf.get('termos', []))} termo(s)"}


# ---------- alertas de vagas por e-mail (E-mails) ----------

def _remetente_de_vagas(m, extras: list) -> bool:
    d, e = m.dominio, m.endereco
    return any(d == r or d.endswith("." + r) for r in REMETENTES_ALERTA) or any(e == r or d == r or d.endswith("." + r) for r in extras)


def alerta_email(m):
    if m.auth.get("dmarc") != "pass":
        return None   # alerta de vaga imitado é isca comum de golpe: só vale com o remetente confirmado pelo provedor
    corpo = cid.limpo(re.sub(r"https?://\S+", " ", m.corpo), 300)
    return {"id": f"vagas-email:{cid.hash_curto(m.mid, m.uid)}", "titulo": f"Alerta de vagas recebido: {cid.limpo(m.assunto, 70)}", "nivel": "medio", "fonte": "carreira",
            "resumo": f"Chegou um alerta de vagas de {m.dominio}. Assunto: {cid.limpo(m.assunto, 120)}. Trecho: {corpo} O que significa: o site encontrou vagas novas para o alerta "
                      "que você criou lá. O que fazer: abra o app ou o site de vagas por conta própria, sem usar links do e-mail, e confira as vagas."}


def regras(Regra) -> list:
    conf = cid.cfg(CHAVE)
    if not conf.get("email"):
        return []
    extras = list(conf.get("remetentes", []))
    return [Regra("carreira", lambda m: _remetente_de_vagas(m, extras), alerta_email, "Alertas de vagas")]


def formulario(csrf: str) -> str:
    from studiolibre_design_system import forms
    c = cid.cfg(CHAVE)
    est = cid.estado(sys.modules[__name__])
    acao = f"/ajustes/fontes/{CHAVE}"

    def novo(lista, id_, rotulo, ajuda, botao):
        return forms.form(acao, csrf, forms.hidden(acao="adicionar", lista=lista) + forms.field(id_, rotulo, "termo", required=True, help=ajuda), botao)

    def caixa(id_, nome, rotulo, marcado):
        return f'<p><input id="{id_}" type="checkbox" name="{nome}" value="1"{" checked" if marcado else ""}> <label for="{id_}">{_e(rotulo)}</label></p>'
    marcas = "".join(caixa(f"vg-{k}", k, v, k in c.get("fontes", [])) for k, v in FONTES.items())
    prefs = (forms.hidden(acao="preferencias") + "<fieldset><legend>Onde procurar</legend>" + marcas + "</fieldset>"
             + "<fieldset><legend>Filtros</legend>"
             + caixa("vg-r", "remoto", "Só vagas remotas (vale para a Gupy)", c.get("remoto"))
             + caixa("vg-p", "pcd", "Incluir vagas para pessoas com deficiência (PcD), também do Inclui PCD", c.get("pcd"))
             + caixa("vg-e", "email", "Ler os alertas de vagas que chegam por e-mail (LinkedIn, Catho e outros; exige uma conta em E-mails)", c.get("email"))
             + "</fieldset>")
    return ('<h2 id="h-vagas">Cargos e termos</h2>'
            + cid.ui_lista(CHAVE, csrf, "termos", c.get("termos", []), f"Nenhum cargo. Adicione até {MAX_TERMOS}.")
            + novo("termos", "vgt", "Cargo ou termo", "Por exemplo, engenheiro de dados", "Adicionar cargo")
            + "<h2>Vagas para pessoas com deficiência</h2>"
            + cid.ui_lista(CHAVE, csrf, "pcd_termos", c.get("pcd_termos", []), "Nenhum termo. Sem termos, todas as vagas PcD geram aviso.")
            + novo("pcd_termos", "vgp", "Termo de vaga PcD", "Opcional", "Adicionar termo PcD")
            + "<h2>Remetentes de alertas</h2>"
            + cid.ui_lista(CHAVE, csrf, "remetentes", c.get("remetentes", []), "Nenhum remetente extra.")
            + novo("remetentes", "vgr", "Remetente", "Domínio (empresa.com.br) ou endereço (vagas@empresa.com.br)", "Adicionar remetente")
            + forms.form(acao, csrf, prefs, "Salvar preferências", legend="Preferências")
            + (f'<p class="meta" role="status">{_e(est)}</p>' if est else ""))

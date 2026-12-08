#!/usr/bin/env python3
"""Patrimônio no Studio Miner: vencimento de domínios e preço de veículos.

1. Domínios: a pessoa lista os domínios (exemplo.com.br, exemplo.com); o Miner consulta o RDAP (protocolo público de registro de domínios, pelo rdap.org, que leva ao
   registro certo) e avisa quando faltam 60, 30, 15, 7 dias e no dia do vencimento, e depois de vencido. O aviso traz "Prazo: dd/mm/aaaa" e, ao aceitar, vira evento.
2. Veículos: a pessoa informa o código Fipe, o tipo (carro, moto ou caminhão) e o código do ano (por exemplo 2002-1, em que o 1 é gasolina); uma vez por dia o Miner
   consulta a tabela Fipe e avisa quando o preço varia 2% ou mais desde o último valor visto. A tabela Fipe muda uma vez por mês.
"""
import html
import re
import sys
import urllib.parse
from datetime import date, timedelta

import studio_cidadania as cid
import studio_miner_dados as dados

CHAVE, ROTULO, INTERVALO = "patrimonio", "Domínios e veículos", timedelta(hours=20)
RDAP = "https://rdap.org/domain/"
FIPE = "https://fipe.parallelum.com.br/api/v2/"
MARCOS = (60, 30, 15, 7, 0)
MAX_DOMINIOS, MAX_VEICULOS = 10, 5
LIMIAR_PCT = 2.0
TIPOS = {"carro": "cars", "moto": "motorcycles", "caminhao": "trucks"}
_DOMINIO = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


def _e(t) -> str:
    return html.escape(str(t), quote=True)


def configurado(c: dict) -> bool:
    return bool(c.get("dominios") or c.get("veiculos"))


def preco(texto: str):
    """'R$ 80.000,00' -> 80000.0 (None se não entender)."""
    t = re.sub(r"[^\d,]", "", str(texto or "")).replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _compor_veiculo(campos: dict) -> str:
    tipo, codigo, ano, comb = (campos.get(k, "").strip() for k in ("tipo", "codigo", "ano", "combustivel"))
    if tipo.lower() not in TIPOS:
        raise dados.ErroMiner("Escolha o tipo do veículo.")
    if not re.fullmatch(r"\d{6}-\d", codigo):
        raise dados.ErroMiner("Informe o código Fipe com seis dígitos, um hífen e um dígito, por exemplo 004001-0.")
    if not re.fullmatch(r"\d{4}", ano):
        raise dados.ErroMiner("Informe o ano do modelo com quatro dígitos, por exemplo 2002.")
    return f"{tipo.lower()} | {codigo} | {ano}-{comb or '1'}"


def _base(c: dict) -> dict:
    return {"dominios": "\n".join(c.get("dominios", [])), "veiculos": "\n".join(f"{v['tipo']} | {v['codigo']} | {v['ano']}" for v in c.get("veiculos", []))}


def salvar(campos: dict) -> str:
    c = cid.cfg(CHAVE)
    campos, aviso = cid.editar(campos, _base(c), {"dominios": lambda x: x.get("dominio", "").lower().strip(". "), "veiculos": _compor_veiculo})
    doms = [d.lower().strip(". ") for d in cid.lista(campos.get("dominios", ""), minimo=4, maximo_item=253, maximo=MAX_DOMINIOS, o_que="domínios")]
    if any(not _DOMINIO.match(d) for d in doms):
        raise dados.ErroMiner("Informe domínios válidos, como exemplo.com.br.")
    antigos = {(v["tipo"], v["codigo"], v["ano"]): v for v in c.get("veiculos", [])}
    veics = []
    for linha in cid.lista(campos.get("veiculos", ""), minimo=8, maximo_item=60, maximo=MAX_VEICULOS, o_que="veículos"):
        partes = [p.strip() for p in linha.split("|")]
        if len(partes) != 3 or partes[0].lower() not in TIPOS or not re.fullmatch(r"\d{6}-\d", partes[1]) or not re.fullmatch(r"\d{4}-\d", partes[2]):
            raise dados.ErroMiner("Informe cada veículo como tipo | código Fipe | ano-combustível, por exemplo: carro | 004001-0 | 2002-1.")
        chave = (partes[0].lower(), partes[1], partes[2])
        veics.append(antigos.get(chave) or {"tipo": chave[0], "codigo": chave[1], "ano": chave[2], "ultimo": 0})
    cid.salvar_cfg(CHAVE, {"dominios": doms, "veiculos": veics})
    return aviso or "Domínios e veículos salvos."


def vencimento(dominio: str, c):
    r = cid.json_de(RDAP + urllib.parse.quote(dominio), urlopen=c.urlopen, dormir=c.dormir, nome="O registro de domínios")
    for ev in r.get("events") or []:
        if isinstance(ev, dict) and ev.get("eventAction") == "expiration":
            try:
                return date.fromisoformat(str(ev.get("eventDate", ""))[:10])
            except ValueError:
                return None
    return None


def alerta_dominio(dom: str, fim: date, dias: int, marco: int = 0) -> dict:
    if dias < 0:
        return {"id": f"dominio:{dom}:vencido:{fim}", "titulo": f"Domínio vencido: {dom}", "nivel": "critico", "fonte": "patrimonio",
                "resumo": f"O domínio {dom} venceu em {cid.data_br(fim)}. O que significa: o site e os e-mails desse domínio podem sair do ar, e o nome pode ser liberado para outra pessoa. "
                          f"O que fazer: renove no site do registrador onde o domínio foi contratado o quanto antes. Prazo: {cid.data_br(fim)}"}
    quando = "vence hoje" if dias == 0 else f"vence em {dias} dia(s)"
    return {"id": f"dominio:{dom}:{fim}:{marco}", "titulo": f"Domínio {quando}: {dom}", "nivel": "critico" if dias <= 7 else "alto" if dias <= 30 else "medio", "fonte": "patrimonio",
            "resumo": f"O domínio {dom} {quando}, em {cid.data_br(fim)}. O que significa: sem renovação, o site e os e-mails do domínio deixam de funcionar. "
                      f"O que fazer: renove no site do registrador onde o domínio foi contratado. Prazo: {cid.data_br(fim)}"}


def consulta_fipe(v: dict, c) -> dict:
    try:
        return cid.json_de(f"{FIPE}{TIPOS[v['tipo']]}/{v['codigo']}/years/{v['ano']}", urlopen=c.urlopen, dormir=c.dormir, nome="A tabela Fipe")
    except cid.ErroFonte as ex:
        if ex.codigo == 404:
            raise cid.ErroFonte(f"A tabela Fipe não tem o código {v['codigo']} com o ano {v['ano']}. Confira o código e o ano-combustível.") from None
        raise


def alerta_fipe(v: dict, r: dict, antes: float, agora: float) -> dict:
    pct = (agora - antes) / antes * 100
    sentido = "subiu" if pct > 0 else "caiu"
    nome = cid.limpo(f"{r.get('brand', '')} {r.get('model', '')} {r.get('modelYear', '')}", 80)
    ref = cid.limpo(r.get("referenceMonth", ""), 30)
    return {"id": f"fipe:{v['codigo']}:{v['ano']}:{ref}:{int(agora)}", "titulo": f"Fipe: {nome} {sentido} {abs(pct):.1f}%", "nivel": "medio", "fonte": "patrimonio",
            "resumo": f"O preço Fipe de {nome} {sentido} de {reais(antes)} para {reais(agora)} ({pct:+.1f}%) na referência {ref}. O que significa: a tabela Fipe é a referência de mercado "
                      "usada em seguro, financiamento e venda. O que fazer: se for vender, comprar ou renovar o seguro, use o valor novo como base de conversa."}


def executar(c) -> dict:
    conf = cid.cfg(CHAVE)
    novos, erros = 0, []
    for dom in conf.get("dominios", []):
        try:
            fim = vencimento(dom, c)
        except cid.ErroFonte as ex:
            erros.append(f"{dom}: {ex}" if ex.codigo == 404 else str(ex))
            if ex.codigo == 404:
                continue
            break
        if not fim:
            continue
        dias = (fim - c.hoje).days
        if dias < 0:
            novos += c.avisar(alerta_dominio(dom, fim, dias))
        elif dias <= max(MARCOS):
            novos += c.avisar(alerta_dominio(dom, fim, dias, min(m for m in MARCOS if dias <= m)))
    for v in conf.get("veiculos", []):
        try:
            r = consulta_fipe(v, c)
        except cid.ErroFonte as ex:
            erros.append(str(ex))
            if ex.codigo == 404:
                continue
            break
        agora = preco(r.get("price"))
        if agora is None:
            continue
        antes = float(v.get("ultimo") or 0)
        if antes and abs(agora - antes) / antes * 100 >= LIMIAR_PCT:
            novos += c.avisar(alerta_fipe(v, r, antes, agora))
        v["ultimo"] = agora
    cid.salvar_cfg(CHAVE, conf)
    return {"novos": novos, "erros": erros, "resumo": f"{len(conf.get('dominios', []))} domínio(s), {len(conf.get('veiculos', []))} veículo(s)"}


def formulario(csrf: str) -> str:
    from studiolibre_design_system import forms
    c = cid.cfg(CHAVE)
    est = cid.estado(sys.modules[__name__])
    acao = f"/ajustes/fontes/{CHAVE}"
    base = _base(c)
    nomes = {"carro": "Carro", "moto": "Moto", "caminhao": "Caminhão"}

    def veic(linha):
        t, cod, ano = (x.strip() for x in linha.split("|"))
        return f"{nomes.get(t, t)} {cod}", f"Ano e combustível {ano}"
    dom = forms.hidden(acao="adicionar", lista="dominios") + forms.field("pdom", "Domínio", "dominio", help="Por exemplo, exemplo.com.br")
    vei = (forms.hidden(acao="adicionar", lista="veiculos")
           + forms.select("ptipo", "Tipo de veículo", "tipo", list(nomes.items()))
           + forms.field("pcod", "Código Fipe", "codigo", help="Seis dígitos, hífen e um dígito, como 004001-0")
           + forms.field("pano", "Ano do modelo", "ano", help="Quatro dígitos, como 2002")
           + forms.select("pcomb", "Combustível", "combustivel", [("1", "Gasolina (inclui flex)"), ("2", "Álcool"), ("3", "Diesel")]))
    return ('<h2 id="h-patrimonio">Domínios</h2>'
            + cid.ui_lista(CHAVE, csrf, "dominios", [x for x in base["dominios"].splitlines() if x], f"Nenhum domínio. Adicione até {MAX_DOMINIOS} para acompanhar o vencimento.")
            + forms.form(acao, csrf, dom, "Adicionar domínio")
            + "<h2>Veículos</h2>"
            + cid.ui_lista(CHAVE, csrf, "veiculos", [x for x in base["veiculos"].splitlines() if x], f"Nenhum veículo. Adicione até {MAX_VEICULOS} para acompanhar o preço na tabela Fipe.", veic)
            + forms.form(acao, csrf, vei, "Adicionar veículo")
            + (f'<p class="meta" role="status">{_e(est)}</p>' if est else ""))

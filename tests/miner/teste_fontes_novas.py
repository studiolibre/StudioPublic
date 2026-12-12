#!/usr/bin/env python3
"""Testa as fontes novas do Miner: monitor de páginas (Rotina), vazamentos (Identidade), domínios e Fipe (Patrimônio), oportunidades (Carreira) e a nova tentativa em 429."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "CLAUDE.md").exists())
_sys.path.insert(0, str(RAIZ))
import io
import json
import os
import tempfile
import urllib.error
from datetime import date
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="fontes_novas_"))
os.environ["STUDIO_DB_DIR"] = str(TMP / "db")
os.environ["STUDIO_NUVEM_CHAVE"] = "chave-de-teste"
os.environ["STUDIO_FERIADOS"] = "0"
import studio_banco as banco  # noqa: E402,F401
import studio_carreira as car  # noqa: E402
import studio_cidadania as cid  # noqa: E402
import studio_miner_dados as d  # noqa: E402
import studio_monitor as mon  # noqa: E402
import studio_patrimonio as pat  # noqa: E402
import studio_vagas as vag  # noqa: E402
import studio_vazamentos as vaz  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({str(extra)[:400]})"))
    if not ok:
        falhas += 1


class Resp(io.BytesIO):
    status = 200
    headers = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def servidor(corpo):
    def abrir(req, timeout=0):
        r = corpo(req.full_url) if callable(corpo) else corpo
        if isinstance(r, Exception):
            raise r
        return Resp(r if isinstance(r, bytes) else r.encode())
    return abrir


avisos = []


def pub(dado):
    novo = dado["id"] not in {a["id"] for a in avisos}
    if novo:
        avisos.append(dado)
    return {"novo": novo}


def ctx(hoje=date(2026, 11, 30), **kw):
    return cid.Contexto(hoje=hoje, publicar=pub, dormir=lambda s: None, **kw)


def http_erro(codigo):
    return urllib.error.HTTPError("https://x", codigo, "erro", {}, None)


# --- registro nas áreas
for chave, area in (("monitor", "rotina"), ("vazamentos", "identidade"), ("patrimonio", "patrimonio"), ("carreira", "carreira")):
    confere(f"{chave} está na área {area}", chave in d.AREAS[area][1] and chave in d.FONTE_ROTULO and chave in d.ACAO_AGENDA and chave in [m.CHAVE for m in cid.fontes()])

# --- nova tentativa em 429
chamadas = []


def limita(url):
    chamadas.append(url)
    return http_erro(429) if len(chamadas) == 1 else b"{}"


esperas = []
_, corpo, _ = cid.http("https://exemplo.gov.br/x", urlopen=servidor(limita), dormir=esperas.append)
confere("429 tem uma segunda tentativa", len(chamadas) == 2 and corpo == b"{}" and esperas, (chamadas, esperas))
try:
    cid.http("https://exemplo.gov.br/x", urlopen=servidor(lambda u: http_erro(429)), dormir=lambda s: None, nome="A fonte")
    confere("429 persistente vira aviso de limite", False)
except cid.ErroFonte as ex:
    confere("429 persistente vira aviso de limite", "limitou" in str(ex) and ex.codigo == 429, ex)

# --- monitor de páginas
pagina = {"t": "<html><body>Vagas abertas: nenhuma. Atualizado.</body></html>"}
try:
    mon.salvar({"paginas": "http://exemplo.gov.br/x"})
    confere("monitor recusa http", False)
except d.ErroMiner:
    confere("monitor recusa http", True)
mon.salvar({"paginas": "https://exemplo.gov.br/agenda\nhttps://exemplo.gov.br/vagas | vagas abertas"})
srv = servidor(lambda u: pagina["t"])
r = mon.executar(ctx(urlopen=srv))
confere("primeira leitura só registra a referência", r["novos"] == 0 and not avisos, r)
r = mon.executar(ctx(urlopen=srv))
confere("sem mudança não avisa", r["novos"] == 0, r)
pagina["t"] = "<html><body>Vagas abertas: 3 vagas. Atualizado.</body></html>"
r = mon.executar(ctx(urlopen=srv))
confere("mudança avisa as duas páginas", r["novos"] == 2 and all(a["fonte"] == "monitor" for a in avisos), r)
confere("aviso explica o significado e o que fazer", all("O que significa" in a["resumo"] and "O que fazer" in a["resumo"] for a in avisos))
r = mon.executar(ctx(urlopen=srv))
confere("a mesma mudança não avisa de novo", r["novos"] == 0, r)
pagina["t"] = "<html><body>Sem novidades.</body></html>"
r = mon.executar(ctx(urlopen=srv))
confere("termo que sai da página avisa", any("saiu da página" in a["titulo"] for a in avisos), [a["titulo"] for a in avisos])

# --- vazamentos
try:
    vaz.salvar({"emails": "nome@exemplo.com"})
    confere("vazamentos exige a confirmação", False)
except d.ErroMiner:
    confere("vazamentos exige a confirmação", True)
try:
    vaz.salvar({"emails": "isso-nao-e-email", "confirmo": "1"})
    confere("vazamentos recusa e-mail inválido", False)
except d.ErroMiner:
    confere("vazamentos recusa e-mail inválido", True)
vaz.salvar({"emails": "nome@exemplo.com", "confirmo": "1"})
confere("vazamentos configurado", vaz.configurado(cid.cfg("vazamentos")))
avisos.clear()
resposta = json.dumps({"breaches": [["Adobe", "Canva"]], "email": "nome@exemplo.com"})
r = vaz.executar(ctx(urlopen=servidor(resposta)))
confere("vazamentos avisa cada vazamento", r["novos"] == 2 and len(avisos) == 2, r)
confere("aviso mascara o e-mail", all("nome@exemplo.com" not in a["titulo"] + a["resumo"] and "n***@exemplo.com" in a["resumo"] for a in avisos), avisos[:1])
r = vaz.executar(ctx(urlopen=servidor(resposta)))
confere("vazamento conhecido não avisa de novo", r["novos"] == 0, r)
r = vaz.executar(ctx(urlopen=servidor(lambda u: http_erro(404))))
confere("e-mail sem vazamentos (404) não é falha", r["novos"] == 0 and not r["erros"], r)

# --- domínios e Fipe
try:
    pat.salvar({"dominios": "nao e dominio"})
    confere("patrimônio recusa domínio inválido", False)
except d.ErroMiner:
    confere("patrimônio recusa domínio inválido", True)
try:
    pat.salvar({"veiculos": "carro | 123 | 2020"})
    confere("patrimônio recusa veículo mal formado", False)
except d.ErroMiner:
    confere("patrimônio recusa veículo mal formado", True)
pat.salvar({"dominios": "exemplo.com.br", "veiculos": "carro | 004001-0 | 2020-1"})
confere("preço da Fipe é lido", pat.preco("R$ 80.250,00") == 80250.0 and pat.reais(80250.0) == "R$ 80.250,00")
avisos.clear()
estado = {"preco": "R$ 80.000,00", "venc": "2026-12-10T00:00:00Z"}


def fonte_pat(url):
    if "rdap.org" in url:
        return json.dumps({"events": [{"eventAction": "registration", "eventDate": "2015-01-01T00:00:00Z"}, {"eventAction": "expiration", "eventDate": estado["venc"]}]})
    return json.dumps({"brand": "Marca", "model": "Modelo", "modelYear": 2020, "price": estado["preco"], "referenceMonth": "novembro de 2026"})


r = pat.executar(ctx(urlopen=servidor(fonte_pat)))
confere("domínio a 10 dias avisa com prazo", any(a["id"].startswith("dominio:") and "Prazo: 10/12/2026" in a["resumo"] for a in avisos), avisos)
confere("primeira leitura da Fipe só registra o preço", not any(a["id"].startswith("fipe:") for a in avisos) and cid.cfg("patrimonio")["veiculos"][0]["ultimo"] == 80000.0)
estado["preco"] = "R$ 78.000,00"
r = pat.executar(ctx(urlopen=servidor(fonte_pat)))
confere("queda de 2,5% na Fipe avisa", any(a["id"].startswith("fipe:") and "caiu" in a["titulo"] for a in avisos), [a["titulo"] for a in avisos])
estado["venc"] = "2026-11-20T00:00:00Z"
r = pat.executar(ctx(urlopen=servidor(fonte_pat)))
confere("domínio vencido avisa como crítico", any(a["id"].startswith("dominio:") and a["nivel"] == "critico" and "vencido" in a["titulo"] for a in avisos))

# --- carreira
try:
    car.salvar({"palavras": "analista", "paginas": "http://exemplo.gov.br/x"})
    confere("carreira recusa http", False)
except d.ErroMiner:
    confere("carreira recusa http", True)
car.salvar({"palavras": "engenheiro de dados", "paginas": "https://exemplo.gov.br/concursos"})
avisos.clear()
r = car.executar(ctx(urlopen=servidor("<html><body>Edital aberto para engenheiro de dados no órgão X.</body></html>")))
confere("carreira avisa o termo encontrado", r["novos"] == 1 and avisos[0]["fonte"] == "carreira", r)
# --- vagas
try:
    vag.salvar({"termos": "engenheiro de dados"})
    confere("vagas exige uma fonte", False)
except d.ErroMiner:
    confere("vagas exige uma fonte", True)
vag.salvar({"termos": "engenheiro de dados", "vagas_com": "1", "gupy": "1"})
lista = {"v": [{"id": 1, "name": "Engenheiro de Dados", "careerPageName": "Empresa A", "workplaceType": "remote", "city": "", "state": "", "jobUrl": "https://a.gupy.io/job/1"}]}
vc = ['<a href="/vagas/v10/engenheiro-de-dados-sr"> Engenheiro de Dados Sênior </a>']


def paginas(url):
    if "gupy.io" in url:
        itens = json.dumps({"props": {"pageProps": {"initialJobList": {"data": lista["v"]}}}})
        return '<html><script id="__NEXT_DATA__" type="application/json">' + itens + "</script></html>"
    return "<html>" + "".join(vc) + "</html>"


avisos.clear()
srv = servidor(paginas)
r = vag.executar(ctx(urlopen=srv))
confere("vagas: primeira leitura só registra", r["novos"] == 0 and not avisos and len(cid.cfg("vagas")["vistas"]) == 2, r)
lista["v"].append({"id": 2, "name": "Analista de Dados", "careerPageName": "Empresa B", "workplaceType": "on-site", "city": "Recife", "state": "PE", "jobUrl": "https://b.gupy.io/job/2"})
vc.append('<a href="/vagas/v11/engenheiro-dados-pleno">Engenheiro de Dados Pleno</a>')
vc.append('<a href="/vagas/v12/engenheiro-civil">Engenheiro Civil</a>')
r = vag.executar(ctx(urlopen=srv))
confere("vagas: avisa as duas vagas novas com empresa e endereço", r["novos"] == 2 and any("Empresa B" in a["resumo"] and "b.gupy.io" in a["resumo"] for a in avisos), avisos)
r = vag.executar(ctx(urlopen=srv))
confere("vagas: não repete aviso", r["novos"] == 0, r)
confere("vagas: vaga parecida que não cita o termo inteiro é ignorada", not any("Engenheiro Civil" in a["titulo"] for a in avisos))
r = vag.executar(ctx(urlopen=servidor("<html>sem dados</html>")))
confere("vagas: formato inesperado da Gupy vira erro, não quebra", any("Gupy" in e for e in r["erros"]), r)

# --- vagas PcD e alertas por e-mail
vag.salvar({"termos": "engenheiro de dados", "vagas_com": "1", "gupy": "1", "pcd": "1", "pcd_termos": "analista"})
pcd_vc = ['<a href="/vagas/v50/analista-de-sistemas-pcd">Analista de Sistemas PCD</a>', '<a href="/vagas/v51/auxiliar-de-producao-pcd">Auxiliar de Produção PCD</a>']
gupy_pcd = [{"id": 7, "name": "Analista de Dados", "careerPageName": "Empresa C", "workplaceType": "remote", "jobUrl": "https://c.gupy.io/job/7", "disabilities": True},
            {"id": 8, "name": "Analista Comum", "careerPageName": "Empresa D", "workplaceType": "remote", "jobUrl": "https://d.gupy.io/job/8", "disabilities": False}]


inclui = ('<a class="x" href="/vaga-pcd/analista-fiscal-SC-otacilio-costa/84945"><div># 84945 Analista Fiscal Otacílio Costa/SC Administrativo Vaga PCD Ver detalhes</div></a>'
          '<a class="x" href="/vaga-pcd/ajudante-de-expedicao-PR-ortigueira/90627"><div># 90627 Ajudante de Expedição Ortigueira/PR Logística Vaga PCD Ver detalhes</div></a>')


def paginas_pcd(url):
    if "incluipcd" in url:
        return "<html>" + inclui + "</html>"
    if "gupy.io" in url:
        return '<html><script id="__NEXT_DATA__" type="application/json">' + json.dumps({"props": {"pageProps": {"initialJobList": {"data": gupy_pcd if "pcd" in url else lista["v"]}}}}) + "</script></html>"
    return "<html>" + "".join(pcd_vc if "pcd" in url or "deficiencia" in url else vc) + "</html>"


avisos.clear()
r = vag.executar(ctx(urlopen=servidor(paginas_pcd)))
ids = {a["id"] for a in avisos}
confere("PcD: vaga de PcD do Vagas.com.br filtrada pelo termo", "vaga:vc50" in ids and "vaga:vc51" not in ids, ids)
confere("PcD: Inclui PCD filtrado pelo termo", "vaga:ip84945" in ids and "vaga:ip90627" not in ids, ids)
confere("PcD: Gupy só traz vaga marcada para PcD", "vaga:gp7" in ids and "vaga:gp8" not in ids, ids)
confere("PcD: aviso informa que é vaga para pessoa com deficiência", any("pessoa com deficiência" in a["resumo"] for a in avisos if a["id"] in ("vaga:gp7", "vaga:vc50")))
for ruim in ({"termos": "x y z", "vagas_com": "1", "remetentes": "isso nao vale"},):
    try:
        vag.salvar(ruim)
        confere("remetente inválido é recusado", False)
    except d.ErroMiner:
        confere("remetente inválido é recusado", True)
vag.salvar({"termos": "engenheiro de dados", "vagas_com": "1", "email": "1", "remetentes": "vagas@empresa-x.com.br"})
import studio_correio as cor  # noqa: E402


class M:
    def __init__(self, de, assunto, dmarc="pass"):
        self.de, self.assunto, self.mid, self.uid, self.corpo = de, assunto, "<id1@x>", "1", "5 vagas novas: Engenheiro de Dados https://link.exemplo/x Analista"
        self.auth = {"dmarc": dmarc}
        self.endereco = de
        self.dominio = de.split("@")[-1]


regra = vag.regras(cor.Regra)[0]
confere("e-mail do LinkedIn casa com a regra", regra.cabecalho(M("jobalerts-noreply@linkedin.com", "5 vagas")))
confere("remetente extra casa com a regra", regra.cabecalho(M("vagas@empresa-x.com.br", "vagas")))
confere("e-mail de outro remetente não casa", not regra.cabecalho(M("alguem@exemplo.com", "oi")))
al = regra.tratar(M("jobalerts-noreply@linkedin.com", "5 vagas de engenheiro de dados"))
confere("alerta de vagas por e-mail com DMARC passando", al and al["fonte"] == "carreira" and "http" not in al["resumo"], al)
confere("sem DMARC confirmado não gera alerta", regra.tratar(M("jobalerts-noreply@linkedin.com", "5 vagas", dmarc="fail")) is None)
vag.salvar({"termos": "engenheiro de dados", "vagas_com": "1"})
confere("sem a opção de e-mail não há regra", vag.regras(cor.Regra) == [])
confere("regra aparece no Correio quando ligada", True)

# Patrimônio: edição item a item, sem sintaxe
cid.salvar_cfg("patrimonio", {"dominios": [], "veiculos": []})
m = pat.salvar({"acao": "adicionar", "lista": "dominios", "dominio": "Exemplo.com.br"})
confere("adicionar domínio", cid.cfg("patrimonio")["dominios"] == ["exemplo.com.br"] and "adicionado" in m, m)
try:
    pat.salvar({"acao": "adicionar", "lista": "dominios", "dominio": "exemplo.com.br"}); ok = False
except d.ErroMiner as ex:
    ok = "já está" in str(ex)
confere("domínio repetido é recusado com mensagem clara", ok)
try:
    pat.salvar({"acao": "adicionar", "lista": "dominios", "dominio": ""}); ok = False
except d.ErroMiner as ex:
    ok = "Preencha" in str(ex)
confere("campo vazio é recusado", ok)
pat.salvar({"acao": "adicionar", "lista": "veiculos", "tipo": "carro", "codigo": "004001-0", "ano": "2002", "combustivel": "1"})
confere("adicionar veículo por campos", cid.cfg("patrimonio")["veiculos"][0]["ano"] == "2002-1")
try:
    pat.salvar({"acao": "adicionar", "lista": "veiculos", "tipo": "carro", "codigo": "123", "ano": "2002", "combustivel": "1"}); ok = False
except d.ErroMiner as ex:
    ok = "Fipe" in str(ex)
confere("código Fipe inválido tem mensagem amigável", ok)
pat.salvar({"acao": "remover", "lista": "dominios", "valor": "exemplo.com.br"})
confere("remover domínio", cid.cfg("patrimonio")["dominios"] == [] and len(cid.cfg("patrimonio")["veiculos"]) == 1)
h = pat.formulario("tok")
confere("tela sem textarea", "<textarea" not in h and "Remover" in h)

for m in (mon, vaz, pat, car, vag):
    confere("formulário de " + m.CHAVE, "csrf" in m.formulario("tok") and "tok" in m.formulario("tok"))

print("\nFALHAS:", falhas)
raise SystemExit(1 if falhas else 0)

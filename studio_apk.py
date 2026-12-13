#!/usr/bin/env python3
"""APK de teste do Android, para o convidado instalar sem loja. O arquivo é compilado no repositório privado (fica numa versão privada de lá, que o
convidado não alcança); este módulo o baixa para o Mac com o gh e o Account o entrega, só a quem entrou pelo Access e tem o produto liberado, em
/baixar/android. O link vai no e-mail do convite."""
import html as _html
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
import studio_home

import studio_usuarios as usuarios

AQUI = Path(__file__).resolve().parent
PASTA = studio_home.data_dir("db") / "apk"
NOME = "studio-health-android-beta.apk"
REPO = os.environ.get("STUDIO_APK_REPO", "studiolibre/StudioPrivate")   # o repositório que guarda a versão beta do Android; passa a ser o do Health ao fim do corte
TAG = "android-beta"
PRODUTOS = {"saude"}        # produtos que têm app Android de teste
IDADE_MAXIMA = 3600         # segundos: depois disso, tenta baixar uma versão nova
CAMINHO = "/baixar/android"


def link() -> str:
    return f"https://{usuarios.host_publico('account')}{CAMINHO}"


def disponivel_para(chaves) -> bool:
    return bool(PRODUTOS & set(chaves or []))


def atualizar() -> str:
    """Baixa o APK mais recente da versão privada. Devolve "" se deu certo ou o motivo."""
    PASTA.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(["gh", "release", "download", TAG, "-R", REPO, "-p", "*.apk", "-D", str(PASTA), "--clobber"], capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as ex:
        return f"{type(ex).__name__}"
    if r.returncode != 0:
        return (r.stderr or "falha ao baixar")[:200]
    return ""


def caminho() -> "Path | None":
    """O APK em disco, baixando de novo se não existir ou estiver velho; se o download falhar, usa o que já há."""
    f = next(iter(sorted(PASTA.glob("*.apk"))), None) if PASTA.is_dir() else None
    if f is None or time.time() - f.stat().st_mtime > IDADE_MAXIMA:
        atualizar()
        f = next(iter(sorted(PASTA.glob("*.apk"))), None) if PASTA.is_dir() else None
        if f is not None:
            f.touch()   # não tenta de novo antes de IDADE_MAXIMA, mesmo que a versão seja a mesma
    return f


# ---------------------------------------------------------------------------------------------------------------------------------------
# Aviso por e-mail a cada compilação nova (o fluxo de build publica, junto do APK, o android-beta.json com versão, compilação e novidades)
# ---------------------------------------------------------------------------------------------------------------------------------------
AVISO_NOME = "android-beta.json"
INTERVALO_VERIFICACAO = 600     # segundos entre uma conferência e outra da versão publicada
FINALIDADE = "convite"          # remetente: convite@studiolibre.io, Equipe StudioLibre


def _estado_arquivo() -> Path:
    return PASTA / "avisos.json"


def _estado() -> dict:
    try:
        return json.loads(_estado_arquivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar_estado(e: dict) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    _estado_arquivo().write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")


def _baixar_aviso() -> "dict | None":
    """Lê o android-beta.json da versão privada. None se ainda não existe (fluxo em andamento) ou se o download falhou."""
    with tempfile.TemporaryDirectory() as t:
        try:
            r = subprocess.run(["gh", "release", "download", TAG, "-R", REPO, "-p", AVISO_NOME, "-D", t, "--clobber"], capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                return None
            dados = json.loads((Path(t) / AVISO_NOME).read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    return dados if isinstance(dados.get("compilacao"), int) and isinstance(dados.get("entradas"), list) else None


def destinatarios() -> dict:
    """{e-mail: nome} dos convidados com acesso ao produto que tem app Android. O dono não recebe."""
    st = usuarios.situacao()
    return {e: st["nomes"].get(e, "") for e, chaves in st["convidados"].items() if disponivel_para(chaves)}


def montar_aviso(nome: str, aviso: dict, entradas: list) -> tuple:
    """(assunto, texto, html) do aviso de compilação nova. `entradas` são as novidades ainda não avisadas; sem nenhuma, diz que são melhorias gerais."""
    versao, comp = aviso.get("versao", ""), aviso["compilacao"]
    ola = f"Olá, {nome.strip()}!" if (nome or "").strip() else "Olá!"
    assunto = f"Nova compilação do Studio Health para Android: versão {versao}, compilação {comp}"
    abre = "Há uma nova compilação de teste do Studio Health para Android."
    blocos = [(e.get("titulo", ""), [str(i) for i in e.get("itens", [])]) for e in entradas] or [("Melhorias gerais e correções", [])]
    instalar = [f"Abra este link no celular, entre com a conta Microsoft convidada, baixe o arquivo APK e abra-o para instalar: {link()}",
                "O Android pode pedir para permitir a instalação de aplicativos desta origem; permita só para o navegador usado no download.",
                "Se o Android recusar a instalação por conflito com a versão anterior, desinstale o Studio Health e instale de novo; será preciso entrar outra vez."]
    fim = [f"Em caso de dúvida, responda a este e-mail ou escreva para {ajuda_email()}.", "Equipe StudioLibre"]
    t = [ola, "", abre, "", f"Versão: {versao}", f"Compilação: {comp}", "", "O que mudou:"]
    for tit, itens in blocos:
        t.append(f"- {tit}")
        t += [f"   - {i}" for i in itens]
    t += ["", "Como instalar:"] + [f"   - {x}" for x in instalar] + [""] + fim
    e = _html.escape
    h = [f"<p>{e(ola)}</p>", f"<p>{e(abre)}</p>", f"<p><strong>Versão:</strong> {e(str(versao))}<br><strong>Compilação:</strong> {comp}</p>", "<h2>O que mudou</h2><ul>"]
    for tit, itens in blocos:
        h.append(f"<li>{e(tit)}" + ("<ul>" + "".join(f"<li>{e(i)}</li>" for i in itens) + "</ul>" if itens else "") + "</li>")
    h.append("</ul><h2>Como instalar</h2><ul>")
    for x in instalar:
        h.append("<li>" + e(x).replace(e(link()), f'<a href="{e(link())}">{e(link())}</a>') + "</li>")
    h += ["</ul>", f"<p>{e(fim[0])}</p>", f"<p>{e(fim[1])}</p>"]
    corpo = '<!DOCTYPE html><html lang="pt-BR"><body style="font-family:-apple-system,Helvetica,Arial,sans-serif;line-height:1.5;color:#1b1f3b;max-width:640px">' + "".join(h) + "</body></html>"
    return assunto, "\n".join(t), corpo


def ajuda_email() -> str:
    import studio_ajuda as ajuda
    return ajuda.EMAIL_AJUDA


def verificar(forcar: bool = False) -> str:
    """Confere se há compilação nova do Android e avisa por e-mail cada convidado (novidades, número da compilação e link do APK).
    Chamada pelo vigia a cada poucos minutos; só consulta o GitHub a cada INTERVALO_VIGIA_S. Cada compilação é avisada uma vez por convidado:
    quem não recebeu (envio desligado ou falha) é tentado de novo na conferência seguinte. Devolve uma frase curta sobre o que aconteceu."""
    est = _estado()
    agora = time.time()
    if not forcar and agora - est.get("verificado", 0) < INTERVALO_VERIFICACAO:
        return "aguardando"
    est["verificado"] = agora
    pendente = est.get("pendente")
    if not pendente:
        aviso = _baixar_aviso()
        if aviso is None:
            _gravar_estado(est)
            return "sem aviso publicado"
        if aviso["compilacao"] <= est.get("compilacao", 0):
            _gravar_estado(est)
            return "sem compilação nova"
        atualizar()     # o link do aviso entrega este arquivo
        novas = [e for e in aviso["entradas"] if e.get("id", 0) > est.get("ultimo_id", 0)]
        pendente = est["pendente"] = {"aviso": aviso, "entradas": novas, "faltam": sorted(destinatarios())}
        est["compilacao"] = aviso["compilacao"]
    import studio_ajuda as ajuda
    c = ajuda._conf()
    if pendente["faltam"] and not ajuda.envio_configurado(c):
        _gravar_estado(est)
        return "envio de e-mail desligado ou incompleto"
    nomes = usuarios.situacao()["nomes"]
    ainda = []
    for email in pendente["faltam"]:
        assunto, texto, corpo = montar_aviso(nomes.get(email, ""), pendente["aviso"], pendente["entradas"])
        ok, _motivo = ajuda._enviar_cf(c, email, assunto, texto, ajuda.EMAIL_AJUDA, corpo, FINALIDADE)
        if not ok:
            ainda.append(email)
    enviados = len(pendente["faltam"]) - len(ainda)
    pendente["faltam"] = ainda
    if not ainda:
        est["ultimo_id"] = max([e.get("id", 0) for e in pendente["aviso"]["entradas"]] or [est.get("ultimo_id", 0)])
        est.pop("pendente", None)
    _gravar_estado(est)
    return f"compilação {pendente['aviso']['compilacao']}: {enviados} e-mail(s) enviado(s)" + (f", {len(ainda)} a tentar de novo" if ainda else "")

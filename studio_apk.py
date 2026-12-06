#!/usr/bin/env python3
"""APK de teste do Android, para o convidado instalar sem loja. O arquivo é compilado no repositório privado (fica numa versão privada de lá, que o
convidado não alcança); este módulo o baixa para o Mac com o gh e o Account o entrega, só a quem entrou pelo Access e tem o produto liberado, em
/baixar/android. O link vai no e-mail do convite."""
import subprocess
import time
from pathlib import Path

import studio_usuarios as usuarios

AQUI = Path(__file__).resolve().parent
PASTA = AQUI / "db" / "apk"
NOME = "studio-health-android-beta.apk"
REPO = "studiolibre/StudioPrivate"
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

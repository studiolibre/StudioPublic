#!/usr/bin/env python3
"""Senha e código de 6 dígitos de todos os serviços StudioLibre com login (Lab, Notas e News).

Os três usam o mesmo acesso, guardado no .env (a senha só como hash, nunca em texto). Aqui você troca o que precisar:

    python3 studio_acesso.py --tudo     nova senha e novo código de 6 dígitos
    python3 studio_acesso.py --senha    só troca a senha (o código de 6 dígitos continua o mesmo)
    python3 studio_acesso.py --codigo   só gera um novo código de 6 dígitos (perdeu o app, por exemplo)
    python3 studio_acesso.py --verificar confere, sem navegador, se a senha digitada e o código do app batem com o .env

Depois de trocar, reinicie para valer: ./subir.sh --reiniciar
Ao trocar a senha, o script oferece aplicar a mesma no Open WebUI (chat) e no Uptime Kuma (status); eles não têm o código de 6 dígitos.
A senha é digitada sem aparecer na tela. A chave do código aparece uma única vez, para você cadastrar no app Senhas.
"""
import argparse
import sys
import subprocess
import json
import getpass
import re
import time

import studio_home
import studio_web_base as nuvem


def _ler_env() -> dict:
    """Lê direto do .env (e não do ambiente do terminal, que pode guardar valores antigos)."""
    out = {}
    try:
        linhas = (studio_home.env_file()).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for l in linhas:
        l = l.strip()
        if l.startswith("export "):
            l = l[7:]
        if "=" in l and l.split("=", 1)[0].strip().startswith("STUDIO_LAB_"):
            k, v = l.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            out[k.strip()] = v
    return out


def verificar() -> None:
    env = _ler_env()
    h, seg = env.get("STUDIO_ACESSO_SENHA_HASH", ""), env.get("STUDIO_ACESSO_TOTP_SEGREDO", "")
    print("Senha gravada no .env:", "sim" if h.startswith("pbkdf2-sha256:") else "NÃO (ou em formato inválido): rode --tudo")
    print("Chave do código gravada no .env:", "sim" if seg else "NÃO: rode --codigo")
    if not h or not seg:
        return
    senha = getpass.getpass("Digite a senha como o Senhas a preenche (não aparece na tela): ")
    print("A senha digitada confere com a gravada:", "SIM" if nuvem.confere_senha(senha[:200], h) else "NÃO")
    if senha != senha.strip():
        print("Atenção: a senha digitada tem espaço no começo ou no fim.")
    chave = nuvem._chave_totp(seg)
    agora = time.time()
    atual = int(agora // 30)
    print("Código que o app Senhas deve mostrar agora:", nuvem._hotp(chave, atual), "(vale por mais %d segundos)" % (30 - int(agora % 30)))
    digitado = re.sub(r"\s", "", input("Digite o código que o app mostra neste momento (ou Enter para pular): "))
    if digitado:
        passo = nuvem.totp_contador(seg, digitado)
        if passo is None:
            print("O código do app NÃO confere: a chave cadastrada no Senhas não é a do .env (cadastre de novo com --codigo) ou o relógio do Mac está errado.")
        else:
            print("O código do app confere (diferença de %d passo(s) de 30 s em relação ao relógio do Mac)." % (passo - atual))
    print("Se tudo conferiu aqui e o site recusa, o serviço está com valores antigos: ./subir.sh --reiniciar e confira com ./subir.sh --log notas.")


def aplicar_no_webui(senha: str) -> None:
    """Oferece usar a mesma senha no Open WebUI (chat). Conversas e configurações de lá ficam como estão; o Open WebUI não tem o código de 6 dígitos."""
    script = nuvem.PROJECT_DIR / "scripts/trocar_senha_webui.sh"
    if not script.is_file():
        return
    if len(senha.encode("utf-8")) > 72:
        print("Open WebUI: a senha passa de 72 bytes (limite do bcrypt), então não apliquei lá. Para valer nos dois, use uma senha menor.")
        return
    if input("Aplicar a mesma senha no Open WebUI (chat)? Conversas e configurações são mantidas. [S/n] ").strip().lower() in ("n", "nao", "não"):
        return
    r = subprocess.run(["bash", str(script), "--stdin"], input=senha + "\n", text=True)
    if r.returncode != 0:
        print("Open WebUI: a troca não foi concluída (veja a mensagem acima). A senha dos serviços StudioLibre já foi gravada.")



def aplicar_no_kuma() -> None:
    """Oferece usar a mesma senha no Uptime Kuma (status). Usa o reset de senha do próprio Kuma, que pede a senha de novo (sem aparecer)."""
    try:
        rodando = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True, timeout=20).stdout.split()
        if "uptime-kuma" not in rodando:
            return
        cfg = subprocess.run(["docker", "exec", "uptime-kuma", "cat", "/app/data/db-config.json"], capture_output=True, text=True, timeout=20).stdout
        tipo = (json.loads(cfg).get("type") or "") if cfg.strip().startswith("{") else ""
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return
    if tipo != "sqlite":
        print(f"Uptime Kuma: o banco dele é '{tipo or 'desconhecido'}' e a ferramenta de troca de senha só é confiável com sqlite; troque pelo painel (Configurações, Segurança).")
        return
    if input("Aplicar a mesma senha no Uptime Kuma (status)? Você vai digitá-la de novo, sem aparecer. [S/n] ").strip().lower() in ("n", "nao", "não"):
        return
    r = subprocess.run(["docker", "exec", "-it", "uptime-kuma", "npm", "run", "reset-password"])
    if r.returncode != 0:
        print("Uptime Kuma: a troca não foi concluída. A senha dos serviços StudioLibre já foi gravada.")



def definir_acesso(modo: str) -> None:
    """Senha e código de 6 dígitos de todos os serviços StudioLibre com login (Lab, Notas e News). modo: tudo, senha ou codigo."""
    pares = {}
    if modo in ("tudo", "senha"):
        s1 = getpass.getpass("Nova senha do StudioLibre (mínimo 14 caracteres; não aparece na tela): ")
        if len(s1) < 14:
            sys.exit("Senha curta demais. Use pelo menos 14 caracteres (uma frase longa serve). Nada foi gravado.")
        if getpass.getpass("Repita a senha: ") != s1:
            sys.exit("As senhas não são iguais. Nada foi gravado.")
        pares["STUDIO_ACESSO_SENHA_HASH"] = nuvem.hash_senha(s1)
    segredo = ""
    if modo in ("tudo", "codigo"):
        segredo = nuvem.novo_segredo_totp()
        pares["STUDIO_ACESSO_TOTP_SEGREDO"] = segredo
    nuvem.env_gravar(pares)
    print("Gravado no .env (permissão 600)." + (" A senha fica guardada só como hash." if "STUDIO_ACESSO_SENHA_HASH" in pares else ""))
    if modo == "senha":
        print("O código de 6 dígitos continua o mesmo.")
    if segredo:
        nuvem.mostrar_segredo(segredo)
    print("\nA senha e o código valem para o Studio Lab e o Studio News. Para valer, reinicie tudo: ./subir.sh --reiniciar")
    if modo in ("tudo", "senha"):
        aplicar_no_webui(s1)
        aplicar_no_kuma()
        print("n8n (flows): troque pelo painel, em Configurações, Pessoal, Alterar senha (o n8n exige maiúscula e número, e no máximo 64 caracteres). Dozzle, SearXNG, Qdrant, Open Terminal e o agente não têm senha de login: usam chaves aleatórias, que não devem ser trocadas por esta.")



def definir_senha(so_codigo: bool) -> None:   # mantido por compatibilidade
    definir_acesso("codigo" if so_codigo else "tudo")


def main() -> None:
    ap = argparse.ArgumentParser(description="Senha e código de 6 dígitos dos serviços StudioLibre (Lab, Notas e News)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tudo", action="store_true", help="nova senha e novo código de 6 dígitos")
    g.add_argument("--senha", action="store_true", help="só troca a senha")
    g.add_argument("--codigo", action="store_true", help="só gera um novo código de 6 dígitos")
    g.add_argument("--verificar", action="store_true", help="confere senha e código com o .env")
    a = ap.parse_args()
    if a.verificar:
        verificar()
        return
    definir_acesso("tudo" if a.tudo else "senha" if a.senha else "codigo")


if __name__ == "__main__":
    main()

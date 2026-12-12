#!/usr/bin/env python3
"""Base web comum do StudioLibre (Core): sessões, login com senha e código TOTP, entrada pelo Cloudflare Access, cabeçalho de marca,
CSRF, leitura de formulários e a base dos servidores HTTP. Todo serviço web importa daqui.

Veio do studio_lab.py, que agora guarda só o painel do emulador de AWS (Lab).
Variáveis lidas: STUDIO_ACESSO_SENHA_HASH, STUDIO_ACESSO_TOTP_SEGREDO, STUDIO_ACESSO_SESSAO_HORAS e STUDIO_COOKIE_DOMINIO.
"""
import argparse
import base64
import getpass
import hashlib
import hmac
import html
import io
import json
import os
import re
import secrets
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from email import policy
from email.parser import BytesParser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import studio_home
from urllib.parse import parse_qs, quote, urlencode, urlparse

PROJECT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR))
import studiolibre_design_system as design  # noqa: E402  (padrão de interface: link lê, botão age)

SENHA_HASH = os.environ.get("STUDIO_ACESSO_SENHA_HASH", "")
TOTP_SEGREDO = os.environ.get("STUDIO_ACESSO_TOTP_SEGREDO", "")
SESSAO_SEG = int(float(os.environ.get("STUDIO_ACESSO_SESSAO_HORAS", "8")) * 3600)
OCIOSA_SEG = 2 * 3600  # sem usar por 2 horas, a sessão cai
ITERACOES = 600_000
COOKIE = "studio_sessao"  # o mesmo nome em todos os serviços
COOKIE_DOMINIO = os.environ.get("STUDIO_COOKIE_DOMINIO", "studiolibre.io").strip().lstrip(".").lower()

_lock = threading.Lock()


def hash_senha(senha: str, sal: bytes = None, iteracoes: int = ITERACOES) -> str:
    sal = sal or secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, iteracoes)
    return f"pbkdf2-sha256:{iteracoes}:{sal.hex()}:{h.hex()}"  # sem "$": o .env é lido pelo bash



def confere_senha(senha: str, guardado: str) -> bool:
    try:
        alg, it, sal, esperado = guardado.split(":")
        it, sal, esperado = int(it), bytes.fromhex(sal), bytes.fromhex(esperado)
        if alg != "pbkdf2-sha256" or not 100_000 <= it <= 5_000_000:
            raise ValueError
    except ValueError:
        hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), b"0" * 16, ITERACOES)  # mesmo tempo de uma conferência real
        return False
    calc = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, it)
    return hmac.compare_digest(calc, esperado)



def _chave_totp(segredo: str) -> bytes:
    s = re.sub(r"\s", "", segredo).upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))



def _hotp(chave: bytes, contador: int, digitos: int = 6) -> str:
    h = hmac.new(chave, struct.pack(">Q", contador), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    n = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digitos)
    return str(n).zfill(digitos)



_ultimo_contador = 0



def totp_contador(segredo: str, codigo: str, agora: float = None):
    """Passo (de 30 s) em que o código confere, ou None. Aceita o passo atual e os vizinhos (relógios levemente fora)."""
    codigo = re.sub(r"\s", "", codigo or "")
    if not re.fullmatch(r"\d{6}", codigo):
        return None
    try:
        chave = _chave_totp(segredo)
    except Exception:  # noqa: BLE001
        return None
    atual = int((agora if agora is not None else time.time()) // 30)
    achado = None
    for n in (atual - 1, atual, atual + 1):
        if hmac.compare_digest(_hotp(chave, n), codigo):
            achado = n
    return achado



def usar_contador(n: int) -> bool:
    """Marca o passo como usado; recusa reaproveitar um código (ou um mais antigo)."""
    global _ultimo_contador
    with _lock:
        if n <= _ultimo_contador:
            return False
        _ultimo_contador = n
        return True



def confere_totp(segredo: str, codigo: str, agora: float = None) -> bool:
    n = totp_contador(segredo, codigo, agora)
    return n is not None and usar_contador(n)



# ----------------------------------------------------------------------------------------
# Limite de tentativas e sessões (na memória: reiniciar o painel derruba todas as sessões)
# ----------------------------------------------------------------------------------------
JANELA = 15 * 60

MAX_POR_IP = 5

MAX_GLOBAL = 30

_falhas_ip = {}

_falhas_todas = []

_sessoes = {}



def _podar(lista: list, agora: float) -> list:
    return [t for t in lista if agora - t < JANELA]



def login_bloqueado(ip: str) -> bool:
    agora = time.time()
    with _lock:
        _falhas_ip[ip] = _podar(_falhas_ip.get(ip, []), agora)
        _falhas_todas[:] = _podar(_falhas_todas, agora)
        return len(_falhas_ip[ip]) >= MAX_POR_IP or len(_falhas_todas) >= MAX_GLOBAL



def registrar_falha(ip: str) -> None:
    agora = time.time()
    with _lock:
        _falhas_ip.setdefault(ip, []).append(agora)
        _falhas_todas.append(agora)
        if len(_falhas_ip) > 2000:  # memória limitada
            for k in [k for k, v in _falhas_ip.items() if not _podar(v, agora)]:
                _falhas_ip.pop(k, None)



def _chave_sessao() -> bytes:
    """Chave que assina as sessões. Sai da senha e da chave do código gravadas no .env: trocar qualquer uma derruba todas as sessões."""
    return hashlib.sha256(("heimdall-sessao-v1\0" + SENHA_HASH + "\0" + TOTP_SEGREDO).encode("utf-8")).digest()



def _assinar(texto: str) -> str:
    return hmac.new(_chave_sessao(), texto.encode("utf-8"), hashlib.sha256).hexdigest()



_revogadas = {}  # assinaturas de sessões encerradas neste processo (o cookie também é apagado no navegador)



def _escopo_do_token(token: str) -> str:
    """"*" (vale em todos os painéis) ou o nome de um serviço. O escopo vai dentro do sorteio, então a assinatura o protege."""
    partes = (token or "").split(".")
    return partes[2].split("~", 1)[0] if len(partes) == 4 and "~" in partes[2] else "*"



def _pessoa_do_token(token: str) -> str:
    """"dono" para a sessão de tudo; para convidado, o id da pessoa que foi assinado dentro do sorteio ("" se o token não traz)."""
    partes = (token or "").split(".")
    if len(partes) != 4 or "~" not in partes[2]:
        return "dono"
    segs = partes[2].split("~")
    return segs[2] if len(segs) == 3 else ""



def _dados_da_sessao(token: str, agora: float):
    """Valida um token assinado (v1.validade.escopo~sorteio.assinatura). Devolve a validade ou None."""
    partes = (token or "").split(".")
    if len(partes) != 4 or partes[0] != "v1" or not SENHA_HASH or not TOTP_SEGREDO:
        return None
    try:
        ate = int(partes[1])
    except ValueError:
        return None
    if agora > ate or not hmac.compare_digest(_assinar(".".join(partes[:3])), partes[3]):
        return None
    if partes[3] in _revogadas:
        return None
    return ate



def nova_sessao(escopo: str = "*", pessoa: str = "") -> tuple:
    """Sessão assinada, sem estado no servidor. Com escopo "*" (você) qualquer serviço a reconhece, pois o cookie vale para o domínio todo;
    com o nome de um serviço (um convidado do Cloudflare Access) só aquele serviço a aceita."""
    if escopo != "*" and not re.fullmatch(r"[a-z0-9]{1,20}", escopo):
        raise ValueError("escopo inválido")
    agora = time.time()
    ate = int(agora + SESSAO_SEG)
    if pessoa and (escopo == "*" or not re.fullmatch(r"p[0-9a-f]{12}", pessoa)):
        raise ValueError("pessoa inválida")
    sorteio = secrets.token_urlsafe(12).replace(".", "_").replace("~", "_")
    base = f"v1.{ate}.{escopo}~{sorteio}" + (f"~{pessoa}" if pessoa else "") if escopo != "*" else f"v1.{ate}.{sorteio}"
    token = f"{base}.{_assinar(base)}"
    return token, sessao_valida(token, escopo if escopo != "*" else None)



def sessao_valida(token: str, servico: str = None):
    """Sessão do token, ou None. Token com escopo de um serviço só vale quando o serviço pedido é esse mesmo."""
    agora = time.time()
    ate = _dados_da_sessao(token, agora)
    if ate is None:
        return None
    escopo = _escopo_do_token(token)
    if escopo != "*" and escopo != servico:
        return None
    pessoa = _pessoa_do_token(token)   # "" em sessão de convidado antiga, sem a pessoa dentro: os serviços que separam dados por pessoa a recusam
    with _lock:
        for t in [t for t, s in _sessoes.items() if agora > s["ate"]]:
            _sessoes.pop(t, None)
        s = _sessoes.get(token)
        if s is None:
            s = _sessoes[token] = {"csrf": _assinar("csrf\0" + token)[:32], "ate": ate, "ultimo": agora, "flash": None, "pessoa": pessoa}
        s["ultimo"] = agora
        return s



def encerrar_sessao(token: str) -> None:
    partes = (token or "").split(".")
    with _lock:
        _sessoes.pop(token, None)
        if len(partes) == 4:
            if len(_revogadas) > 5000:
                _revogadas.clear()
            _revogadas[partes[3]] = True



def entrada_por_access(cabecalhos, servico: str = None):
    """Sessão nova se o pedido trouxe um token válido do Cloudflare Access (aprovado no Microsoft Authenticator); senão None.
    Dono: sessão de todos os painéis. Convidado: sessão só do serviço liberado para ele.
    Desligado por padrão: só vale com STUDIO_CFACCESS_EQUIPE, _AUD e _EMAILS no .env (ver studio_cfaccess.py)."""
    try:
        import studio_cfaccess as cfa
        email, papel = cfa.identificar(cabecalhos, servico)
    except Exception:  # noqa: BLE001
        return None
    if not email:
        return None
    if papel == "dono":
        token, _ = nova_sessao("*")
    else:
        import studio_pessoas as pessoas
        token, _ = nova_sessao(servico, pessoas.id_da(email))
    sys.stderr.write(f"{time.strftime('%H:%M:%S')} login aceito pelo Cloudflare Access ({email}, {papel})\n")
    return token



def pagina_continuar(destino: str = "/") -> bytes:
    """Página de transição da entrada pelo Cloudflare Access: grava o cookie e só depois segue para o painel.
    Não dá para responder com redirecionamento (303): o caminho começa em outro site (Microsoft/Cloudflare) e o navegador
    não envia cookie SameSite=Strict nos redirecionamentos dessa cadeia, o painel nunca via a sessão e entrava em laço.
    A atualização feita pela própria página (meta refresh) já é uma navegação do mesmo site, e o cookie vai."""
    d = destino if destino.startswith("/") and not destino.startswith("//") else "/"
    return (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>Entrando</title>'
            f'<meta http-equiv="refresh" content="0;url={d}"></head><body><p>Entrando...</p>'
            f'{design.botao(d, "Continuar")}</body></html>').encode("utf-8")



def cabecalho_cookie(token: str, host: str, https: bool, apagar: bool = False) -> tuple:
    """Set-Cookie da sessão. Em *.studiolibre.io vale para todos os subdomínios; em localhost fica só naquele endereço."""
    v = f"{COOKIE}={'' if apagar else token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={0 if apagar else SESSAO_SEG}"
    h = (host or "").split(":")[0].strip().lower()
    if COOKIE_DOMINIO and (h == COOKIE_DOMINIO or h.endswith("." + COOKIE_DOMINIO)):
        v += f"; Domain={COOKIE_DOMINIO}"
    if https:
        v += "; Secure"
    return ("Set-Cookie", v)



# ----------------------------------------------------------------------------------------
# Acesso ao emulador
# ----------------------------------------------------------------------------------------



class ErroPainel(Exception):
    """Erro de validação com mensagem própria para o usuário."""



# ----------------------------------------------------------------------------------------
# HTML (semântico e simples, para leitor de tela)
# ----------------------------------------------------------------------------------------
e = html.escape


CSS = design.CSS  # tudo de aparência mora no studiolibre_design_system.py


# ----------------------------------------------------------------------------------------
# Marca (a mesma do site studiolibre.io: ponte de seis faixas com um olho dourado). Todos os sites com login usam estas peças.
# ----------------------------------------------------------------------------------------
_BANDAS = ("#bfe3fb", "#93d2fa", "#42a5f5", "#26c6da", "#1e88e5", "#ffc107")

SIMBOLO = ('<svg viewBox="0 -4 100 62" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false">'
           + "".join(f'<path d="M{50 - r} 46A{r} {r} 0 0 1 {50 + r} 46" fill="none" stroke="{c}" stroke-width="6"/>' for r, c in zip((45, 38.5, 32, 25.5, 19, 12.5), _BANDAS))
           + '<ellipse cx="50" cy="46" rx="17" ry="9" fill="var(--sclera,#fff)"/><circle cx="50" cy="46" r="6.6" fill="#ffc107"/>'
           + '<circle cx="50" cy="46" r="3.1" fill="var(--pupila,#0c1530)"/></svg>')

_FAVICON_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='#080d1f'/>"
                "<path d='M8 44a24 24 0 0 1 48 0' fill='none' stroke='#42a5f5' stroke-width='6'/><path d='M16 44a16 16 0 0 1 32 0' fill='none' stroke='#26c6da' stroke-width='5'/>"
                "<ellipse cx='32' cy='44' rx='11' ry='6' fill='#e9effc'/><circle cx='32' cy='44' r='4.2' fill='#ffc107'/></svg>")

ICONE = '<link rel="icon" href="data:image/svg+xml,' + __import__("urllib.parse", fromlist=["quote"]).quote(_FAVICON_SVG) + '">'



def cabecalho(nome: str, nav: str = "", sair_html: str = "", ajustes_html: str = "", busca_html: str = "") -> str:
    """Cabeçalho de marca: símbolo (decorativo, o nome ao lado já é lido) + nome do serviço + menu + faixa de seis cores.
    Antes dele vai o menu Conta (nome, e-mail e links dos serviços), quando se sabe quem entrou: pelo Access sempre; pela senha, se há menu (nav) = sessão aberta.
    `ajustes_html` (design.botao do Ajustes do serviço) é o botão Ajustes, no topo à direita, na mesma linha do menu Conta e depois dele: padrão de todo serviço que tem ajustes."""
    try:
        import studio_conta
        conta = studio_conta.menu(nome, logado_local=bool(nav or ajustes_html or busca_html), sair_html=sair_html)
    except Exception:  # noqa: BLE001
        conta = ""
    if ajustes_html or busca_html:
        conta = f'<div class="topo-conta">{conta}{busca_html}{ajustes_html}</div>'
    return f'{conta}<header><p class="marca">{SIMBOLO}<strong>{html.escape(nome)}</strong></p>{nav}</header>'



def csrf(sess: dict) -> str:
    return f'<input type="hidden" name="csrf" value="{e(sess["csrf"])}">'



# ----------------------------------------------------------------------------------------
# Servidor
# ----------------------------------------------------------------------------------------
def _formulario(corpo: bytes, tipo: str) -> tuple:
    """Devolve (campos, arquivos). Aceita application/x-www-form-urlencoded e multipart/form-data."""
    if tipo.startswith("multipart/form-data"):
        msg = BytesParser(policy=policy.HTTP).parsebytes(b"Content-Type: " + tipo.encode("latin-1", "replace") + b"\r\nMIME-Version: 1.0\r\n\r\n" + corpo)
        campos, arquivos = {}, {}
        for parte in msg.iter_parts():
            nome = parte.get_param("name", header="content-disposition")
            if not nome:
                continue
            arq = parte.get_filename()
            dados = parte.get_payload(decode=True) or b""
            if arq is not None:
                arquivos[nome] = (arq, dados)
            else:
                campos[nome] = dados.decode("utf-8", "replace")
        return campos, arquivos
    return {k: v[0] for k, v in parse_qs(corpo.decode("utf-8", "replace"), keep_blank_values=True).items()}, {}



class ManipuladorBase(BaseHTTPRequestHandler):
    """Base de todos os servidores: guarda os cabeçalhos do pedido em curso para o menu Conta saber quem entrou (por thread)."""

    def parse_request(self):
        ok = super().parse_request()
        try:
            import studio_conta
            studio_conta.contexto.cabecalhos = self.headers if ok else None
        except Exception:  # noqa: BLE001
            pass
        return ok



# ----------------------------------------------------------------------------------------
# Configuração pela linha de comando
# ----------------------------------------------------------------------------------------
def env_gravar(pares: dict) -> None:
    arq = studio_home.env_file()
    try:
        linhas = arq.read_text(encoding="utf-8").splitlines()
    except OSError:
        linhas = []
    manter = [l for l in linhas if not any(re.match(rf"^\s*(export\s+)?{re.escape(k)}\s*=", l) for k in pares)]
    manter += [f"{k}='{v}'" for k, v in pares.items()]
    tmp = arq.with_suffix(".tmp")
    tmp.write_text("\n".join(manter) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, arq)



def novo_segredo_totp() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")



def mostrar_segredo(segredo: str) -> None:
    grupos = " ".join(segredo[i:i + 4] for i in range(0, len(segredo), 4))
    print("\nCódigo de verificação de 6 dígitos (TOTP). Cadastre no app Senhas da Apple:")
    print("1. Abra o item que você usa para o login do StudioLibre (lab e news usam o mesmo código) e apague o código de verificação antigo.")
    print("2. Escolha adicionar código de verificação e depois inserir a chave de configuração (o nome exato do botão varia com a versão do sistema).")
    print("3. Digite a chave abaixo, que gera 6 dígitos, troca a cada 30 segundos e usa SHA-1:")
    print("   " + grupos)
    print("4. Guarde esta chave só aí. Ela não será mostrada de novo.")

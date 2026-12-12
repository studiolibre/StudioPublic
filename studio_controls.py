#!/usr/bin/env python3
"""Controls (controls.studiolibre.io): terminal completo e acessível e painel de serviços, para administrar o StudioLibre pelo navegador.

O terminal roda no Mac, com as permissões do seu usuário (studio_shell.py): a pasta e as variáveis continuam entre os comandos, programas que
perguntam algo recebem a resposta pelo campo "Resposta ao programa", e há botões para interromper e para copiar a última saída ou as últimas N saídas.
Isso é o recurso mais poderoso do StudioLibre: quem entra aqui manda no Mac. Por isso as camadas são as dos outros painéis e mais duas:
  1. Escuta só em 127.0.0.1. O acesso de fora vem do túnel Cloudflare.
  2. Entrada pelo Cloudflare Access (Microsoft Authenticator) ou pela senha e o código de 6 dígitos do Studio Lab.
  3. Só o dono entra: sessão de convidado (escopo de um serviço) é recusada aqui, mesmo que o Access a aceite.
  4. Em endereço público, com o Access ligado, todo pedido precisa trazer o token do Access de um dono (STUDIO_CONTROLS_EXIGE_ACCESS=0 desliga).
  5. Token anti-falsificação (CSRF) e conferência de Origin em todo pedido que age; cabeçalhos de segurança; script só com nonce.
  6. Cada comando é anotado em logs/controls_audit.log (data, endereço, comando; nunca a saída), arquivo só seu.
  7. Sem senha e sem código configurados, o painel não sobe.

Variáveis opcionais no .env: STUDIO_CONTROLS_PORT (8017), STUDIO_CONTROLS_HOST (127.0.0.1), STUDIO_CONTROLS_HOSTS
(controls.studiolibre.io,localhost,127.0.0.1), STUDIO_CONTROLS_SHELL (padrão: o seu shell), STUDIO_CONTROLS_EXIGE_ACCESS (1).
"""
import concurrent.futures
import html
import json
import os
import re
import secrets
import socket
import sys
import time
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import studio_home
from urllib.parse import parse_qs, urlparse

PROJECT_DIR = Path(__file__).resolve().parent


def carregar_env() -> None:
    """Do .env lê só as variáveis deste painel (as outras chaves não entram no processo; o shell herda só o que o processo tem)."""
    try:
        linhas = (studio_home.env_file()).read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for linha in linhas:
        linha = linha.strip()
        if linha.startswith("export "):
            linha = linha[7:]
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave, valor = chave.strip(), valor.strip()
        if not chave.startswith("STUDIO_CONTROLS_"):
            continue
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "'\"":
            valor = valor[1:-1]
        os.environ.setdefault(chave, valor)


carregar_env()

import studio_web_base as nuvem  # noqa: E402  (login, senha, código de 6 dígitos e sessões: o mesmo do painel Lab)
import studio_cfmonitor as cfmonitor  # noqa: E402
import studio_config as config  # noqa: E402
import studio_config_ajuda as ajuda  # noqa: E402
import studiolibre_design_system as design  # noqa: E402
import studio_kuma as kuma  # noqa: E402
import studio_nuvempainel as nuvempainel  # noqa: E402
import studio_servicos as servicos  # noqa: E402
import studio_avisos_servicos as avisos_servicos  # noqa: E402
import studio_app_api as app_api  # noqa: E402
import studio_controls_api as capi  # noqa: E402
import studio_shell as hshell  # noqa: E402
import studio_usuarios as usuarios
import studio_convite as convite
import studio_testflight as testflight
import studio_versoes as versoes  # noqa: E402

HOST = os.environ.get("STUDIO_CONTROLS_HOST", "127.0.0.1")
try:
    PORT = max(1, int(os.environ.get("STUDIO_CONTROLS_PORT", "8017")))
except ValueError:
    PORT = 8017
HOSTS_OK = {h.strip().lower() for h in os.environ.get("STUDIO_CONTROLS_HOSTS", "controls.studiolibre.io,localhost,127.0.0.1").split(",") if h.strip()}
HOSTS_OK |= __import__("studio_links").hosts_padrao("controls")   # domínio novo e antigo valem juntos durante a transição
LOCAIS = {"localhost", "127.0.0.1"}
EXIGE_ACCESS = os.environ.get("STUDIO_CONTROLS_EXIGE_ACCESS", "1") != "0"
COOKIE = nuvem.COOKIE
SERVICO = "controls"
AUDITORIA = studio_home.data_dir("logs") / "controls_audit.log"
MAX_CORPO = 300_000
MAX_EXIBIDO = 40_000      # caracteres da saída de UM comando mostrados na tela; a cópia traz tudo
try:
    # ao voltar ao campo com o cursor no começo (o Safari faz isso), espera este tempo, em ms, antes de levá-lo ao fim, para o VoiceOver
    # terminar de ler o nome do campo sem ser cortado. 0 desliga o salto. Aumente se o nome ainda for cortado; diminua se demorar.
    ATRASO_CURSOR_MS = max(0, int(os.environ.get("STUDIO_CONTROLS_ATRASO_CURSOR", "1800")))
except ValueError:
    ATRASO_CURSOR_MS = 1800
MAX_TRANSCRICAO = 400_000  # caracteres do campo do terminal no total (os comandos mais antigos saem da tela)
e = lambda t: html.escape(str(t), quote=True)  # noqa: E731

CSS = nuvem.CSS + """
.aviso{border:1px solid var(--linha);padding:.7rem;margin-top:1.5rem;color:var(--suave)}
"""

BUILTINS = ["cd", "pwd", "echo", "export", "unset", "alias", "unalias", "source", "type", "which", "where", "history", "jobs", "fg", "bg", "kill",
            "exit", "read", "set", "setopt", "unsetopt", "typeset", "print", "printf", "test", "true", "false", "eval", "exec", "wait", "umask",
            "ulimit", "pushd", "popd", "dirs", "rehash", "hash", "command", "builtin"]
_EXE = {"em": 0.0, "nomes": []}


def executaveis() -> list:
    """Nomes executáveis do PATH (guardados por 30 s: ler o PATH inteiro a cada Tab seria lento)."""
    if time.time() - _EXE["em"] < 30 and _EXE["nomes"]:
        return _EXE["nomes"]
    dirs = (os.environ.get("PATH", "") + ":/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/local/sbin").split(":")
    nomes = set()
    for d in dirs:
        try:
            with os.scandir(d) as it:
                for en in it:
                    if not en.name.startswith(".") and os.access(en.path, os.X_OK):
                        nomes.add(en.name)
        except OSError:
            continue
    _EXE["em"], _EXE["nomes"] = time.time(), sorted(nomes)
    return _EXE["nomes"]


_ESCAPAR = re.compile(r"([ \t\\'\"()&;|<>*?$`!#{}\[\]])")


def completar(pasta: str, linha: str) -> dict:
    """Tab: completa a última palavra da linha. Na primeira palavra (ou depois de ; | &), nomes de comandos; nas outras, arquivos e pastas
    a partir da pasta do shell. Devolve a palavra nova, o ponto onde ela começa e as opções (para o leitor de tela dizer)."""
    m = re.search(r"(?:\\.|[^\s;|&()<>])*$", linha)
    palavra, inicio = m.group(0), m.start()
    antes = linha[:inicio].rstrip()
    sem_esc = re.sub(r"\\(.)", r"\1", palavra)
    comando = antes == "" or antes[-1] in ";|&("
    itens = []                      # (nome, é pasta)
    if sem_esc == "~":
        return {"inicio": inicio, "palavra_nova": "~/", "opcoes": ["~/"]}
    if comando and "/" not in sem_esc and not sem_esc.startswith("."):
        itens = [(n, False) for n in sorted(set(executaveis()) | set(BUILTINS)) if n.startswith(sem_esc)]
        resto, d_tipado = sem_esc, ""
    else:
        cut = sem_esc.rfind("/")
        d, resto = (sem_esc[:cut + 1], sem_esc[cut + 1:]) if cut >= 0 else ("", sem_esc)
        d_tipado = palavra[:palavra.rfind("/") + 1] if "/" in palavra else ""
        try:
            with os.scandir(os.path.join(pasta, os.path.expanduser(d) or ".")) as it:
                for en in it:
                    if en.name.startswith(resto) and (resto.startswith(".") or not en.name.startswith(".")):
                        try:
                            itens.append((en.name, en.is_dir()))
                        except OSError:
                            itens.append((en.name, False))
        except OSError:
            itens = []
        itens.sort()
    if not comando and re.match(r"\s*(cd|pushd)\s*$", antes.split(";")[-1].split("|")[-1].split("&")[-1]):
        itens = [(n, d_) for n, d_ in itens if d_]                       # cd só aceita pastas
        if not itens and "/" not in sem_esc:                              # nada na pasta atual: tenta na pasta pessoal
            try:
                with os.scandir(os.path.expanduser("~")) as it:
                    outros = sorted((en.name, True) for en in it if en.name.startswith(sem_esc) and (sem_esc.startswith(".") or not en.name.startswith(".")) and en.is_dir())
            except OSError:
                outros = []
            if outros:
                nomes = [n for n, _ in outros]
                novo = _ESCAPAR.sub(r"\\\1", nomes[0] if len(nomes) == 1 else os.path.commonprefix(nomes))
                return {"inicio": inicio, "palavra_nova": "~/" + novo + ("/" if len(nomes) == 1 else ""), "opcoes": [n + "/" for n in nomes]}
    itens = itens[:500]
    if not itens:
        return {"inicio": inicio, "palavra_nova": palavra, "opcoes": []}
    nomes = [n for n, _ in itens]
    if len(itens) == 1:
        n, eh_dir = itens[0]
        novo = _ESCAPAR.sub(r"\\\1", n) + ("/" if eh_dir else " ")
    else:
        novo = _ESCAPAR.sub(r"\\\1", os.path.commonprefix(nomes))
    return {"inicio": inicio, "palavra_nova": d_tipado + novo, "opcoes": [n + ("/" if e_ else "") for n, e_ in itens]}


SECOES = [("/", "Resumo"), ("/terminal", "Terminal"), ("/servicos", "Serviços"), ("/usuarios", "Usuários"), ("/nuvem", "Nuvem")]   # no máximo 5 abas (Design System)
# Abas com subabas: a rota de cada subaba aponta para a aba de cima a que pertence (lista de abas enxuta do Design System).
SUBABAS = {"/nuvem": [("/nuvem", "Continuidade"), ("/monitor", "Consumo de IA")],
           "/servicos": [("/servicos", "Ligar e desligar"), ("/manutencao", "Manutenção")]}
ABA_DE = {r: aba for aba, itens in SUBABAS.items() for r, _ in itens}
ABA_DE["/usuarios/novo"] = "/usuarios"
# Ajustes (botão no topo): as variáveis do .env e, por último, o Suporte (o dono recebe o suporte; a Ajuda é dos usuários, no Account). As variáveis têm script próprio: a subaba carrega a página inteira.
AJUSTES = [("/ajustes", "Variáveis"), ("/suporte", "Suporte")]

_shell = None


def obter_shell() -> hshell.Shell:
    """O shell único do painel; abre na primeira vez que alguém usa o terminal."""
    global _shell
    if _shell is None:
        qual = os.environ.get("STUDIO_CONTROLS_SHELL") or ("/bin/zsh" if os.path.exists("/bin/zsh") else os.environ.get("SHELL") or "/bin/bash")
        inicio = '[ -n "$ZSH_VERSION" ] && [ -f "$STUDIO_DIR/studio.zsh" ] && source "$STUDIO_DIR/studio.zsh"; true'
        _shell = hshell.Shell(pasta=str(PROJECT_DIR), comando_shell=qual, ambiente={"STUDIO_DIR": str(PROJECT_DIR)}, inicio=inicio,
                              carregar_rc=os.environ.get("STUDIO_CONTROLS_RC", "1") != "0")
    if not _shell.vivo():
        _shell.iniciar()
    return _shell


def auditar(ip: str, acao: str, detalhe: str = "") -> None:
    """Uma linha por ação que muda algo. Nunca grava a saída (pode ter segredo)."""
    try:
        AUDITORIA.parent.mkdir(parents=True, exist_ok=True)
        novo = not AUDITORIA.exists()
        with open(AUDITORIA, "a", encoding="utf-8") as f:
            f.write(json.dumps({"em": datetime.now().isoformat(timespec="seconds"), "ip": ip, "acao": acao, "detalhe": detalhe[:2000]}, ensure_ascii=False) + "\n")
        if novo:
            os.chmod(AUDITORIA, 0o600)
    except OSError as ex:
        sys.stderr.write(f"auditoria falhou: {type(ex).__name__}\n")


# ----------------------------------------------------------------------------------------
# Páginas
# ----------------------------------------------------------------------------------------
def duracao(seg: float) -> str:
    seg = max(0.0, seg)
    """Número colado no s, para o leitor de tela ler certo: 0s, 12,3s, 37,21s (até duas casas, sem zeros sobrando; inteiro quando não há fração; minutos: 1min e 5s)."""
    def _s(x: float) -> str:
        return (f"{x:.2f}".rstrip("0").rstrip(".") or "0").replace(".", ",") + "s"
    if seg < 60:
        return _s(seg)
    m, resto = int(seg // 60), seg - int(seg // 60) * 60
    return f"{m}min" + (f" e {_s(resto)}" if round(resto, 2) > 0 else "")


def prompt_de(pasta: str) -> str:
    """O prompt mostrado no campo: só o nome da pasta, como o zsh faz (~ para a pasta pessoal)."""
    nome = "~" if pasta == str(Path.home()) else (os.path.basename(pasta.rstrip("/")) or "/")
    return f"{nome}%"   # sem espaço depois: o leitor de tela não lê "espaço" ao entrar no campo


def _situacao(b) -> str:
    if b.estado == "interrompido":
        return f"interrompido em {duracao(b.duracao())}"
    if b.estado == "encerrado":
        return "o shell foi encerrado durante este comando"
    return f"concluído em {duracao(b.duracao())}" if b.codigo == 0 else f"código {b.codigo}, em {duracao(b.duracao())}"   # o código só aparece quando é erro


def _saida_exibida(sh, b) -> tuple:
    """(texto da saída para a tela, aviso de corte). A cópia sempre leva o texto inteiro."""
    saida = sh.saida_parcial(b)
    if len(saida) > MAX_EXIBIDO:
        return saida[-MAX_EXIBIDO:], "[começo da saída omitido na tela; copiar leva tudo]\n"
    return saida, ""


def _texto_do_bloco(sh, b) -> tuple:
    """(texto do comando com prompt, saída e situação; posição onde a saída começa)."""
    cmd = b.comando if len(b.comando) <= 300 else b.comando[:300] + "..."
    cab = prompt_de(b.pasta) + " " + cmd + "\n"
    saida, corte = _saida_exibida(sh, b)
    corpo = corte + saida
    fim_ = b.estado != "rodando"
    if fim_ and corpo and not corpo.endswith("\n"):
        corpo += "\n"
    return cab + corpo + (f"[{_situacao(b)}]\n\n" if fim_ else ""), len(cab) + len(corte)


def transcricao(sh, com_historico: bool = True) -> dict:
    """O campo do terminal mostra só o ÚLTIMO comando (o leitor de tela lê só a saída dele, como depois de um clear).
    Os comandos anteriores vão num campo de histórico à parte, que fica logo acima. O texto do último comando só cresce no fim."""
    with sh._lock:
        n_hist = max(0, len(sh.blocos) - 1)
        if not sh.blocos:
            return {"texto": "", "inicio_ultima": -1, "ultimo_n": 0, "historico": "", "n_hist": 0}
        ultimo, inicio = _texto_do_bloco(sh, sh.blocos[-1])
        hist = ""
        if com_historico:
            partes = [_texto_do_bloco(sh, b)[0] for b in sh.blocos[:-1]]
            while len(partes) > 1 and sum(len(t) for t in partes) > MAX_TRANSCRICAO:
                partes.pop(0)
            hist = "".join(partes).rstrip("\n")        # sem linha em branco sobrando no fim
        return {"texto": ultimo, "inicio_ultima": inicio, "ultimo_n": sh.blocos[-1].n, "historico": hist, "n_hist": n_hist}


def aviso_do_bloco(sh, b) -> str:
    """O que o leitor de tela fala quando um comando termina: a situação e a saída inteira."""
    saida, _ = _saida_exibida(sh, b)
    linhas = saida.strip().splitlines()
    if not linhas:
        resumo = "Sem saída."
    else:
        resumo = "Saída: " + saida.strip()        # lê tudo, por maior que seja; Control interrompe a fala do VoiceOver
    sit = _situacao(b)
    return f"{sit[0].upper()}{sit[1:]}. {resumo}"


_cache_versoes = {"quando": 0.0, "itens": None}


def _bloco_versoes() -> str:
    """Tabela de versões (macOS, Docker, serviços). Guardada por 10 minutos; sem a rede, para a página abrir rápido."""
    import time as _t
    if _cache_versoes["itens"] is None or _t.time() - _cache_versoes["quando"] > 600:
        try:
            _cache_versoes.update(itens=versoes.coletar(atualizacoes=False), quando=_t.time())
        except Exception:
            _cache_versoes.update(itens=[], quando=_t.time())
    itens = _cache_versoes["itens"]
    if not itens:
        return ""
    linhas = "".join(f'<tr><th scope="row">{e(i["nome"])}</th><td>{e(i["versao"])}</td><td>{e(i["detalhe"])}</td></tr>' for i in itens)
    av = [a for a in versoes.avisos(itens) if "não informou" not in a]
    atencao = ('<p role="status">Atenção: ' + e(" ".join(av)) + "</p>") if av else ""
    return ('<h2>Versões instaladas</h2>' + atencao + '<table><caption>Versões do Mac, do Docker e dos serviços</caption><thead><tr><th scope="col">Item</th><th scope="col">Versão</th>'
            f'<th scope="col">Detalhe</th></tr></thead><tbody>{linhas}</tbody></table>'
            f'<p>A lista é atualizada a cada 10 minutos. A aba Terminal mostra a saída dos comandos na própria página.</p>')


def pg_inicio(q: dict, sess: dict) -> tuple:
    """Primeira aba: situação dos serviços numa frase, o que pede atenção e para que serve cada aba."""
    sh = obter_shell() if _shell is not None else None
    cat = servicos.catalogo()
    fora = [sv["nome"] for sv in cat if not servicos.no_ar(sv)]
    off = servicos.desligados()
    de_proposito = [sv["nome"] for sv in cat if sv["id"] in off]
    inesperados = [n for n in fora if n not in de_proposito]
    corpo = f"<h2>Situação agora</h2><p>{len(cat) - len(fora)} de {len(cat)} serviços no ar.</p>"
    if inesperados:
        corpo += f'<p role="status">Fora do ar sem você ter desligado: {e(", ".join(inesperados))}. Abra a aba <a href="/servicos">Serviços</a> para ligar ou, na Manutenção, rode o Diagnóstico.</p>'
    elif fora:
        corpo += f"<p>Desligados de propósito: {e(', '.join(de_proposito))}.</p>"
    else:
        corpo += "<p>Nenhum serviço fora do ar.</p>"
    if sh and sh.vivo():
        corpo += f"<p>O terminal está aberto, na pasta {e(sh.pasta)}.</p>"
    corpo += _bloco_versoes()
    corpo += ("<h2>Para que serve cada aba</h2><ol>"
              '<li><a href="/terminal">Terminal</a>: um shell completo no Mac. A pasta e as variáveis continuam de um comando para o outro, e há atalhos para copiar as últimas saídas.</li>'
              '<li><a href="/servicos">Serviços</a>: uma chave por serviço, para ligar e desligar (o que você desliga continua desligado depois de atualizar e reiniciar), e a subaba <a href="/manutencao">Manutenção</a>, com Start, Stop, Update, Restart, status, diagnóstico e logs.</li>'
              '<li><a href="/usuarios">Usuários</a>: quem pode entrar em cada serviço. Adiciona e remove convidados, guarda a lista e sincroniza com o Cloudflare Access.</li>'
              '<li><a href="/nuvem">Nuvem</a>: continuidade quando o Mac fica fora do ar, cópia dos dados, limites de gasto e, na subaba <a href="/monitor">Consumo de IA</a>, as requisições, os tokens e o custo estimado dos modelos na nuvem.</li></ol>'
              '<p>O botão <a href="/ajustes">Ajustes</a>, no topo, traz todas as variáveis do .env, com explicação, para ver e mudar. Salvar grava na hora; o serviço só lê o valor novo ao reiniciar, e o botão Recarregar StudioLibre, no fim da página, faz isso.</p>')
    corpo += ('<p class="aviso">Quem entra aqui manda no Mac. Cada comando e cada mudança ficam anotados em logs/controls_audit.log, sem a saída nem os valores. '
              'Programas de tela cheia, como vim e top, não funcionam no Terminal: use cat, sed e ps.</p>')
    return "Resumo", corpo


def pg_terminal(q: dict, sess: dict) -> tuple:
    sh = obter_shell()
    t = transcricao(sh)
    inicial = t["texto"] + ("" if sh.rodando() else prompt_de(sh.pasta))
    hist = t["historico"]
    corpo = (
        '<p id="estado" role="alert" aria-live="assertive" aria-atomic="true"></p>'
        f'<input type="hidden" id="csrf" value="{e(sess["csrf"])}">'
        '<p>O foco já vem no campo Terminal. Digite o comando na última linha e aperte Enter. A saída aparece no próprio campo, logo abaixo do comando. '
        'Se um programa estiver perguntando algo, o que você digitar vai para ele. O campo Terminal mostra só o último comando; os anteriores ficam no campo Histórico, logo acima, com o cursor no fim (do mais novo para o mais antigo, subindo com a seta). '
        'Ctrl+I completa comandos e nomes de arquivos. Option+Shift+H leva à lista de atalhos.</p>'
        '<div><label for="historico">Histórico</label>'
        f'<textarea class="terminal historico" id="historico" aria-readonly="true" inputmode="none" spellcheck="false" data-n="{t["n_hist"]}">{e(hist)}</textarea></div>'
        '<div><label for="terminal">Terminal</label>'
        f'<textarea class="terminal" id="terminal" spellcheck="false" autofocus autocomplete="off" autocapitalize="off" autocorrect="off" data-versao="{sh.versao}" data-atraso="{ATRASO_CURSOR_MS}">{e(inicial)}</textarea></div>'
        '<section aria-labelledby="h-ac"><h2 id="h-ac">Ações</h2><div class="linha-acoes">'
        '<div>'+design.botao_js("bt-copiar-ultima","Copiar a última saída (Option+Shift+C)")+'</div>'
        '<div><label for="qtd">Quantas últimas saídas</label><input id="qtd" type="number" min="1" max="300" value="3" inputmode="numeric">'
        ''+design.botao_js("bt-copiar-n","Copiar as últimas saídas")+'</div>'
        '<div><label><input type="checkbox" id="com-comando" checked> Incluir o comando</label></div></div>'
        '<div class="linha-acoes">'+design.botao_js("bt-int","Interromper (Ctrl+C)")+''
        ''+design.botao_js("bt-inicio","Ir ao início da última saída (Option+Shift+U)")+''
        ''+design.botao_js("bt-ler","Ler o começo da última saída (Option+Shift+O)")+''
        ''+design.botao_js("bt-limpar","Limpar as saídas (Ctrl+L)")+''
        ''+design.botao_js("bt-reiniciar","Reiniciar o shell (Option+Shift+R)")+'</div>'
        '<p>Reiniciar o shell fecha o atual e abre outro limpo, na pasta do StudioLibre.</p>'
        '<div id="area-copia" hidden><label for="texto-copia">Se o navegador não deixar copiar sozinho, selecione tudo neste campo (Command+A no Mac, Ctrl+A no Windows e no Linux) e copie (Command+C no Mac, Ctrl+C no Windows e no Linux)</label>'
        '<textarea id="texto-copia" readonly></textarea></div></section>'
        '<section aria-labelledby="h-atalhos"><h2 id="h-atalhos" tabindex="-1">Atalhos de teclado</h2>'
        '<p>Funcionam em qualquer ponto desta página. No Windows e no Linux, use Alt no lugar de Option e Ctrl no lugar de Control ou Command; a lista completa está em Atalhos e dispositivos, na Ajuda.</p><ol>'
        '<li>Enter: executa o comando digitado na última linha, ou envia a resposta ao programa que está perguntando. Shift+Enter: nova linha dentro do comando.</li>'
        '<li>Ctrl+I: completa o nome de um comando (na primeira palavra) ou de um arquivo ou pasta. Se houver vários, completa o que for igual em todos e o leitor de tela diz as opções. Ctrl+I completa (é o Tab do terminal de verdade). O Tab fica livre para mover o foco pela página. Depois de cd ou pushd, completa só pastas e, se não houver na pasta atual, procura na pasta pessoal (cd heim vira cd ~/StudioPublic/).</li>'
        '<li>Ctrl+C ou Option+Shift+I: interrompe o programa em execução. Sem programa rodando, Ctrl+C apaga a linha digitada.</li>'
        '<li>Option+Shift+C: copia a última saída. Control+Shift+1 até 9: copia as últimas 1 a 9 saídas. Control+Shift+0: copia todas. A caixa Incluir o comando vale para todas.</li>'
        '<li>Option+Shift+U: leva o cursor ao início da última saída; depois leia com a leitura contínua do leitor de tela (VO+A no VoiceOver) ou desça com a seta. Option+Shift+O: o leitor de tela lê o começo da última saída.</li>'
        '<li>Option+Shift+P e Option+Shift+N: comando anterior e seguinte do histórico.</li>'
        '<li>Ctrl+L ou Option+Shift+L: limpa as saídas. Option+Shift+R: reinicia o shell.</li>'
        '<li>Option+Shift+T: volta ao campo do terminal. Option+Shift+H: vem para esta lista.</li></ol></section>'
        '<noscript><p class="aviso">Sem JavaScript o terminal não funciona. Use o botão Atualizar a página para ver o resultado.</p></noscript>'
        + design.botao("/terminal", "Atualizar a página"))
    return "Terminal", corpo


LOGS_OK = {"mcp": "MCP Mac", "mcp_public": "MCP public", "mcp_dados": "MCP data", "agente": "Mac Agent", "lab": "Lab", "learn": "Learn", "trading": "Trading", "miner": "Miner", "memory": "Memory", "news": "News",
           "saude_painel": "Health", "jogos": "Games", "finance": "Finance", "controls": "Controls", "ingest": "Ingest"}
# ação -> (rótulo, comando, o que faz). Só estas viram botão; o texto livre vai pelo terminal. Start e Stop têm código próprio.
ACOES = {
    "update": ("Update", "studio update", "Baixa a versão nova, sem reiniciar."),
    "update_restart": ("Update e restart", "studio update --restart", "Baixa a versão nova e reinicia tudo."),
    "restart": ("Restart", "studio restart", "Reinicia todos os serviços."),
    "status": ("Status", "studio status", "Mostra o que está no ar."),
    "doctor": ("Diagnóstico", "studio doctor", "Verifica memória, disco, Docker e Ollama."),
}


def _situacao_servico(sv: dict, ar: bool, off: bool, mon) -> str:
    partes = [f"porta {sv['porta']}", "no ar" if ar else "fora do ar"]
    if off:
        partes.append("desligado de propósito")
    if mon:
        partes.append("Kuma: " + mon["status"])
    return ", ".join(partes)


def pg_servicos(q: dict, sess: dict) -> tuple:
    """Produtos e serviços em grupos. Cada um tem duas chaves (role=switch): ligar ou desligar na hora e Avisar se sair do ar."""
    mons, erro_kuma = kuma.monitores()
    off = servicos.desligados()
    grupos = {"produto": [], "servico": []}
    for sv in servicos.catalogo():
        ar = servicos.no_ar(sv)
        mon = kuma.achar(mons, sv["nome"], *sv.get("apelidos", [])) if sv.get("kuma", True) else None
        sid = sv["id"]
        av = avisos_servicos.avisar(sid)
        grupos[avisos_servicos.grupo(sid)].append(
            f'<li><button type="button" role="switch" id="sw-{sid}" data-servico="{sid}" aria-checked="{"true" if ar else "false"}" aria-describedby="est-{sid}">{e(sv["nome"])}</button>'
            f'<span id="est-{sid}">{"Ligado" if ar else "Desligado"}: {e(_situacao_servico(sv, ar, sid in off, mon))}</span>'
            f' <button type="button" role="switch" id="av-{sid}" data-aviso="{sid}" aria-checked="{"true" if av else "false"}" aria-label="Avisar se sair do ar: {e(sv["nome"])}">Avisar se sair do ar</button></li>')
    if erro_kuma:
        aviso_kuma = f'<p class="nota">Kuma: {e(erro_kuma)}. A situação vem da porta de cada serviço.</p>'
    elif os.environ.get("STUDIO_KUMA_USUARIO"):
        aviso_kuma = '<p class="nota">Kuma consultado. Ao desligar ou ligar, o monitor do serviço no Kuma é pausado ou retomado.</p>'
    else:
        aviso_kuma = '<p class="nota">Kuma consultado só para leitura. Para pausar e retomar monitores por aqui, ponha STUDIO_KUMA_USUARIO e STUDIO_KUMA_SENHA no .env ou desligue o login do Kuma (Settings, Security, Disable Auth); com o login desligado não precisa de senha.</p>'
    corpo = ("<p>Cada serviço tem duas chaves: Espaço ou Enter liga ou desliga na hora (o que você desliga continua desligado depois de atualizar e reiniciar) e a chave Avisar se sair do ar escolhe se a queda gera notificação.</p>"
             + aviso_kuma + '<p id="resultado-servicos" role="status"></p>'
             + f'<div id="servicos" data-csrf="{e(sess["csrf"])}">'
             + '<fieldset><legend>Produtos</legend><ul class="chaves">' + "".join(grupos["produto"]) + "</ul></fieldset>"
             + '<fieldset><legend>Serviços</legend><ul class="chaves">' + "".join(grupos["servico"]) + "</ul></fieldset></div>")
    return "Serviços", corpo


def _linha_config(i: int, nome: str, valor: str, padrao: str = "", definida: bool = True) -> str:
    if definida:
        dica = ""
    elif padrao:
        dica = ' <span class="nota">Valor padrão do código, ainda não gravado no .env.</span>'
    else:
        dica = ' <span class="nota">Sem valor padrão fixo no código.</span>'
    botoes = ('<button type="submit" name="acao" value="salvar">Salvar</button><button type="submit" name="acao" value="remover" data-confirma="Remover esta variável? O serviço volta ao valor padrão.">Remover</button>' if definida
              else '<button type="submit" name="acao" value="salvar">Definir</button>')
    desc = ajuda.descricao(nome)
    p_desc = f'<span class="nota" id="desc-{i}">{e(desc)}</span> ' if desc else ""
    ref = f' aria-describedby="desc-{i}"' if desc else ""
    inicial = valor if definida else padrao
    if config.e_segredo(nome):
        campo = (f'<span class="campo-segredo"><input type="password" id="cfg-{i}" name="valor" value="{e(inicial)}"{ref} autocomplete="new-password" autocapitalize="off" spellcheck="false">'
                 f'<button type="button" data-mostrar="cfg-{i}" aria-pressed="false">Mostrar</button></span>')
    else:
        campo = f'<input type="text" id="cfg-{i}" name="valor" value="{e(inicial)}"{ref} autocomplete="off" autocapitalize="off" spellcheck="false">'
    return (f'<li data-nome="{e(nome.lower())}"><form class="linha" data-cfg><input type="hidden" name="nome" value="{e(nome)}">'
            f'<label for="cfg-{i}">{e(nome)}</label> {p_desc}{dica}{campo}{botoes}</form></li>')


# Variáveis que o prefixo não agrupa direito: nome sem HEIMDALL_ -> grupo
DESTINO = {"ANOMALIAS_LEMBRETE_H": "Health", "AGENDA_DETALHES": "Health", "RENOVACAO_DIAS": "Health", "APPS_FECHAR": "Mac Agent", "AWS_EMULATOR": "AWS Emulator",
           "AWS_EMULATOR_INICIO": "AWS Emulator", "LOCALSTACK_DOCKER": "AWS Emulator", "BARK_KEY": "Alertas", "COOKIE_DOMINIO": "Lab", "CODE_MODEL": "Modelos de IA", "FLOW_MODEL": "Modelos de IA",
           "EMBED_MODEL": "Modelos de IA", "SEGURANCA_MODELO": "Modelos de IA", "ESTUDO_AUDIO": "Voz", "GITHUB_TOKEN": "GitOps", "VAULT_DIR": "Board",
           "PASTAS_PROPRIAS": "Board", "SERVICOS_ESPERA_S": "Controls", "TERMINAL_HOST": "Controls", "BASE_DIR": "Gerais", "DATA_DIR": "Gerais", "DB_DIR": "Gerais",
           "KNOWLEDGE_DIR": "Gerais", "PROJECT_DIR": "Gerais", "TZ": "Gerais", "OAB": "Gerais", "BACKUP_DESTINO": "Backup na nuvem (R2)",
           "SUBIR_VOZ": "Voz", "SUBIR_VOZ_PPM": "Voz"}


CATEGORIAS = {"CLOUD": "Lab", "LAB": "Lab", "CONTROLS": "Controls", "NOTAS": "Board", "NEWS": "News", "SAUDE": "Health", "JOGOS": "Games", "FINANCE": "Finance", "AGENTE": "Mac Agent",
              "KUMA": "Uptime Kuma", "MCP": "MCP", "WEBUI": "Open WebUI", "N8N": "n8n", "R2": "Backup na nuvem (R2)", "BACKUP": "Backup na nuvem (R2)", "CFACCESS": "Cloudflare", "CLOUDFLARE": "Cloudflare", "CF": "Cloudflare",
              "TRIAGEM": "Triagem", "EMAIL": "Vigia de e-mails", "EMAILS": "Vigia de e-mails", "LITELLM": "LiteLLM", "OLLAMA": "Ollama", "GERAL": "Gerais", "ALERT": "Alertas", "EXAMES": "Exames", "GITOPS": "GitOps", "MONITOR": "Monitoramento", "PERGUNTAR": "Perguntar", "VOZ": "Voz", "ACCOUNT": "Account", "SUBIR": "Subida dos serviços"}


# Nome do grupo na tela: os produtos levam o nome que o usuário vê (Studio Health etc.); infraestrutura fica por assunto.
NOME_PRODUTO = {"Lab": "Studio Lab", "Health": "Studio Health", "Finance": "Studio Finance", "Games": "Studio Games", "News": "Studio News", "Board": "Studio Board"}


def _grupos_config() -> list:
    """[(grupo, [(i, nome, valor)], [(i, nome, padrão)])]: o .env por produto e por assunto, mais as opções do código ainda sem valor. Serve à página e ao app."""
    definidas = [d for d in config.ler() if d["nome"] not in config.OBSOLETAS]
    nomes = {d["nome"] for d in definidas}
    codigo = config.opcoes_do_codigo()
    faltam = sorted(n for n in codigo if n not in nomes)

    def rotulo(n: str) -> str:  # chaves diferentes com o mesmo rótulo (R2 e BACKUP) viram um grupo só
        g = config.grupo(n)
        r = DESTINO.get(n.removeprefix("STUDIO_").removeprefix("HEIMDALL_")) or CATEGORIAS.get(g, g.title())
        return NOME_PRODUTO.get(r, r)
    contagem: dict = {}
    for n in [d["nome"] for d in definidas] + faltam:
        contagem[rotulo(n)] = contagem.get(rotulo(n), 0) + 1

    def cat(n: str) -> str:  # grupo de um item só vai para "Outras"
        g, r = config.grupo(n), rotulo(n)
        return r if contagem.get(r, 0) > 1 or g in CATEGORIAS or n.removeprefix("STUDIO_").removeprefix("HEIMDALL_") in DESTINO else "Outras"

    def ordem(x: str) -> tuple:  # produtos primeiro, depois a infraestrutura por assunto, e por último Gerais e Outras
        return (2 if x == "Outras" else 1 if x == "Gerais" else 0 if x.startswith("Studio ") else 0.5, x.lower())
    grupos: dict = {}
    for i, d in enumerate(definidas):
        grupos.setdefault(cat(d["nome"]), {"def": [], "falta": []})["def"].append((i, d["nome"], d["valor"]))
    for i, n in enumerate(faltam):
        grupos.setdefault(cat(n), {"def": [], "falta": []})["falta"].append((10000 + i, n, codigo[n]))
    return [(nome, grupos[nome]["def"], grupos[nome]["falta"]) for nome in sorted(grupos, key=ordem)]


def pg_configuracoes(q: dict, sess: dict) -> tuple:
    """Tudo o que o .env guarda, em grupos que abrem e fecham (um por serviço), mais as opções que o código aceita e o .env ainda não define."""
    blocos = []
    for nome, d, f in _grupos_config():
        d = [_linha_config(i, n, v) for i, n, v in d]
        f = [_linha_config(i, n, "", pad, False) for i, n, pad in f]
        resumo = f"{nome}: " + (f"{len(d)} definidas" if d else "nenhuma definida") + (f", {len(f)} sem valor" if f else "")
        interno = ((f"<h3>Definidas</h3><ul class=\"chaves\">{''.join(d)}</ul>") if d else "") + ((f"<h3>Sem valor</h3><ul class=\"chaves\">{''.join(f)}</ul>") if f else "")
        blocos.append(f'<details class="grupo"><summary>{e(resumo)}</summary>{interno}</details>')
    corpo = ("<p>Configurações agrupadas por produto e por assunto: abra um grupo para ver as variáveis. Os valores aparecem por inteiro, inclusive senhas e chaves. "
             "Salvar grava na hora, mas cada serviço só lê o valor novo quando for reiniciado (aba Serviços). Antes de cada mudança o arquivo é copiado para .env.bak. "
             "Cuidado com STUDIO_ACESSO_SENHA_HASH e STUDIO_ACESSO_TOTP_SEGREDO: se errar, você perde o acesso a este painel.</p>"
             '<p><label for="filtro-cfg">Filtrar pelo nome (abre os grupos que têm o que você procura)</label> <input type="search" id="filtro-cfg" autocomplete="off"></p>'
             + '<p id="resultado-config" role="status"></p>'
             f'<div id="configuracoes" data-csrf="{e(sess["csrf"])}">'
             '<details class="grupo"><summary>Nova variável</summary><form class="linha" data-cfg><label for="nova-nome">Nome</label><input type="text" id="nova-nome" name="nome" autocomplete="off" autocapitalize="characters" spellcheck="false">'
             '<label for="nova-valor">Valor</label><input type="text" id="nova-valor" name="valor" autocomplete="off" spellcheck="false">'
             '<button type="submit" name="acao" value="salvar">Adicionar</button></form></details>'
             + "".join(blocos) + "</div>")
    return "Ajustes", corpo


def _acesso_automatico(email: str, novo: bool = False, convidar: bool = False) -> tuple:
    """Depois de mudar a lista de usuários: aplica o acesso na Cloudflare e, para convidado novo com o acesso aplicado, envia o convite por e-mail.
    Devolve (ok, mensagem) com uma linha por etapa."""
    linhas = usuarios.sincronizar()
    falhou = any(("NÃO deu" in x) or ("não alterado" in x) or ("Não consegui" in x) for x in linhas)
    ok = not falhou
    st = usuarios.situacao()
    if email in st.get("convidados", {}):   # inclui no TestFlight (idempotente); a falha dele não impede o convite por e-mail, mas aparece
        tf = testflight.adicionar(email, st.get("nomes", {}).get(email, ""), st["convidados"][email])
        linhas += tf
        ok = ok and not any("NÃO deu" in x for x in tf)
    elif email:
        linhas += testflight.retirar(email)
    if convidar:
        if falhou:
            linhas.append("Convite não enviado: o acesso na Cloudflare não foi aplicado. Corrija e use Enviar convite por e-mail.")
        else:
            okc, msg = convite.enviar(email)
            ok = ok and okc
            linhas.append(msg)
    return ok, "\n".join(linhas)


def _rotulo_usuario(em: str, nomes: dict) -> str:
    return f"{nomes[em]} ({em})" if nomes.get(em) else em


def pg_usuarios(q: dict, sess: dict) -> tuple:
    """Donos com nome, botão Adicionar usuário (tela própria), os acessos de cada convidado (marcar, desmarcar e remover) e o Cloudflare (plano e aplicar)."""
    st = usuarios.situacao()
    nomes = st.get("nomes", {})
    csrf = sess["csrf"]
    f = design.forms
    opcoes = [(k, v[0]) for k, v in usuarios.SERVICOS.items() if v[3]]
    donos = []
    for em in st["donos"]:
        donos.append(f.form("/usuarios/nome", csrf, f.hidden(email=em) + f.field(f"nome-{abs(hash(em)) % 10**6}", f"Nome de {em}", "nome", "text", nomes.get(em, ""), autocomplete="name"),
                            button="Salvar nome", accessible_name=f"Salvar nome de {em}", legend=f"Dono {em}"))
    donos_html = "".join(donos) or "<p>Nenhum dono cadastrado. Informe STUDIO_CFACCESS_EMAILS em Ajustes.</p>"
    convidados = []
    for em, sv in st["convidados"].items():
        campo_nome = f.field(f"nome-{abs(hash(em)) % 10**6}", f"Nome de {em}", "nome", "text", nomes.get(em, ""), autocomplete="name")
        salvar = f.form("/usuarios/salvar", csrf, f.hidden(email=em) + campo_nome + f.checks("servico", opcoes, sv), button="Salvar acessos",
                        accessible_name=f"Salvar acessos de {em}", legend=f"Acessos de {_rotulo_usuario(em, nomes)}")
        remover = design.botao_post("/usuarios/remover", "Remover", csrf, {"email": em},
                                    confirmar=f"Remover {_rotulo_usuario(em, nomes)}? A pessoa perde o acesso a todos os serviços.")
        convite = design.botao_post("/usuarios/convite", "Enviar convite por e-mail", csrf, {"email": em},
                                    confirmar=f"Enviar o convite por e-mail para {em}? A mensagem lista os produtos liberados e explica como criar a conta Microsoft e ativar o Authenticator.")
        convidados.append(salvar + convite + remover)
    lista = "".join(convidados) if convidados else '<p class="vazio">Nenhum convidado. Use Adicionar usuário para dar acesso a alguém.</p>'
    falta = usuarios.configurado()
    if falta:
        cf = f'<p class="nota">Cloudflare ainda não configurado: {e(falta)}. Sem isso a lista só vale no StudioLibre; o Access não é alterado.</p>'
    else:
        cf = ('<p>Ver o que vai mudar só consulta a Cloudflare e mostra o plano.</p>'
              + design.botao_post("/usuarios/cloudflare", "Ver o que vai mudar", csrf, {"acao": "ver"})
              + '<p>Aplicar repete o que acontece sozinho a cada mudança: cria ou atualiza as políticas e os aplicativos e revoga as sessões de quem saiu.</p>'
              + design.botao_post("/usuarios/cloudflare", "Aplicar no Cloudflare", csrf, {"acao": "aplicar"},
                                  confirmar="Aplicar no Cloudflare? Cria ou atualiza as políticas e os aplicativos e revoga as sessões de quem saiu da lista."))
    marca = '<span data-mudou hidden></span>' if sess.pop("_mudou_usuarios", False) else ""
    corpo = (marca + "<p>Os donos entram em todos os serviços. Convidados entram só nos serviços marcados, que são os produtos; Chat, Lab e os serviços de apoio são só de donos. "
             "Ao adicionar, remover ou mudar um usuário, o acesso na Cloudflare é aplicado na hora e o convite por e-mail sai ao adicionar. No StudioLibre, a lista vale depois de reiniciar (botão Recarregar StudioLibre, no fim da página).</p>"
             + design.botao("/usuarios/novo", "Adicionar usuário")
             + f.group("Donos", donos_html)
             + f.group("Convidados", lista)
             + f.group("Cloudflare Access", cf))
    return "Usuários", corpo


def pg_usuario_novo(q: dict, sess: dict) -> tuple:
    """Tela para adicionar um usuário: nome, e-mail e os produtos liberados."""
    f = design.forms
    opcoes = [(k, v[0]) for k, v in usuarios.SERVICOS.items() if v[3]]
    corpo = (f.form("/usuarios/salvar", sess["csrf"], f.hidden(novo="1")
                    + f.field("usr-nome", "Nome", "nome", "text", required=True, autocomplete="name")
                    + f.field("usr-email", "E-mail da conta Microsoft do convidado", "email", "email", required=True, autocomplete="email")
                    + f.checks("servico", opcoes), button="Adicionar e convidar", legend="Novo usuário")
             + '<p><a href="/usuarios">Voltar para Usuários</a></p>')
    return "Novo usuário", corpo


SITUACAO_LIMITE = {"below_limit": "abaixo do limite", "above_limit": "limite atingido"}


def pg_nuvem(q: dict, sess: dict) -> tuple:
    """Continuidade na nuvem: interruptor, última cópia dos dados, gastos contra o teto mensal e o endereço da página de controle na nuvem."""
    est = nuvempainel.estado()
    csrf = e(sess["csrf"])
    cp = est["copia"]
    if cp.get("ok"):
        quando = cp.get("quando", "")
        try:
            quando = datetime.fromisoformat(quando).astimezone().strftime("%d/%m/%Y às %H:%M")
        except ValueError:
            pass
        copia = f"Última cópia dos dados na nuvem: {e(quando)} ({len(cp.get('arquivos', []))} bancos)."
    else:
        copia = "Cópia dos dados: " + e(cp.get("erro", "ainda não enviada."))
    ligado = est["ligado"]
    sit = (f'<p role="status">Continuidade: <strong>{"ligada" if ligado else "desligada"}</strong>. ' + (
        "O Mac envia as cópias cifradas à nuvem e, se cair, os sites de dados passam a ser atendidos por lá, somente para leitura." if ligado
        else "Nada é enviado à nuvem e o StudioLibre só roda no Mac.") + f' {copia}</p>')

    def botao(acao, rotulo, desc):
        return (f'<li><form class="linha" method="post" action="/nuvem/acao"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="acao" value="{acao}">'
                f'<button type="submit" aria-describedby="d-{acao}">{e(rotulo)}</button></form> <span id="d-{acao}">{e(desc)}</span></li>')
    acoes = ('<h2>Ações</h2><ul class="acoes">'
             + botao("desligar" if ligado else "ligar", "Desligar a continuidade" if ligado else "Ligar a continuidade",
                     "Grava STUDIO_CONTINUIDADE no .env. Vale já para o envio das cópias; o failover da nuvem tem a sua própria pausa, na página de controle da nuvem abaixo.")
             + botao("enviar", "Enviar cópia agora", "Envia ao R2 os bancos que mudaram desde a última cópia (exige a continuidade ligada).") + "</ul>")
    g = est["gastos"]
    if g.get("ok") and g["itens"]:
        linhas = "".join(f'<tr><th scope="row">{e(i["produto"])}</th><td>{e(i["acao"])}</td><td>US$ {f"{i['limite']:.2f}".replace(".", ",")}</td><td>{e(SITUACAO_LIMITE.get(i["situacao"], i["situacao"] or "sem dado"))}</td></tr>' for i in g["itens"])
        gastos = ('<h2>Limites de gasto</h2><table><caption>Limites de gasto da Cloudflare para Workers e contêiner</caption><thead><tr><th scope="col">Produto</th><th scope="col">Tipo</th>'
                  f'<th scope="col">Limite</th><th scope="col">Situação</th></tr></thead><tbody>{linhas}</tbody></table>'
                  f'<p>O teto combinado do projeto é US$ {est["teto"]:.0f} por mês. O valor já gasto no mês está no painel de faturamento da Cloudflare; aqui aparece só a situação de cada limite.</p>')
    else:
        gastos = '<h2>Limites de gasto</h2><p role="status">' + e(g.get("erro", "Nenhum limite de gasto encontrado na Cloudflare.")) + "</p>"
    c = est.get("consumo", {})
    if c.get("ok"):
        usd = lambda v: "US$ " + f"{v:.2f}".replace(".", ",")  # noqa: E731
        lin = "".join(f'<tr><th scope="row">{e(i["servico"])}</th><td>{usd(i["custo"])}</td></tr>' for i in c["itens"])
        consumo = (f'<h2>Consumo do mês</h2><p role="status">Total no mês: <strong>{usd(c["total"])}</strong> de um teto de {usd(c["teto"])}'
                   + (". Atenção: perto do teto" if c["total"] >= c["teto"] * 0.8 else "") + ".</p>"
                   + (f'<table><caption>Consumo faturável do mês por serviço</caption><thead><tr><th scope="col">Serviço</th><th scope="col">Valor</th></tr></thead><tbody>{lin}</tbody></table>' if lin else "<p>Nenhum consumo faturável até agora.</p>"))
    else:
        consumo = '<h2>Consumo do mês</h2><p role="status">' + e(c.get("erro", "Consumo indisponível.")) + "</p>"
    av = est.get("avisos", {})
    if av.get("ok") and av["itens"]:
        def quando(iso):
            try:
                return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().strftime("%d/%m/%Y %H:%M")
            except ValueError:
                return iso
        lin = "".join(f'<tr><th scope="row">{e(quando(i["quando"]))}</th><td>{e(i["nome"])}</td><td>{e(i["texto"])}</td></tr>' for i in av["itens"])
        avisos = ('<h2>Avisos da Cloudflare</h2><table><caption>Últimos avisos enviados pela Cloudflare à conta</caption><thead><tr><th scope="col">Data</th><th scope="col">Aviso</th>'
                  f'<th scope="col">Mensagem</th></tr></thead><tbody>{lin}</tbody></table><p>A Cloudflare guarda o histórico por cerca de 30 dias nos planos Free, Pro e Business.</p>')
    elif av.get("ok"):
        avisos = '<h2>Avisos da Cloudflare</h2><p role="status">Nenhum aviso nos últimos dias.</p>'
    else:
        avisos = '<h2>Avisos da Cloudflare</h2><p role="status">' + e(av.get("erro", "Avisos indisponíveis.")) + "</p>"
    gastos = consumo + gastos + avisos
    nuvem_url = e(est["painel"])
    painel = (f'<h2>Página de controle na nuvem</h2><p>Quando o Mac cai, o endereço de controle mostra o estado da nuvem e permite pausar ou retomar o failover. '
              f'Ela também funciona com o Mac no ar, pelo endereço <a href="{nuvem_url}">{nuvem_url}</a>, e exige login pelo Cloudflare Access.</p>')
    return "Nuvem", sit + acoes + gastos + painel


def pg_manutencao(q: dict, sess: dict) -> tuple:
    csrf = e(sess["csrf"])

    def item(chave, rotulo, descricao):
        return (f'<li><form class="linha" method="post" action="/manutencao/acao"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="acao" value="{chave}">'
                f'<button type="submit" aria-describedby="d-{chave}">{e(rotulo)}</button></form> <span id="d-{chave}">{e(descricao)}</span></li>')
    ciclo = (item("start", "Start", "Sobe todos os serviços.")
             + item("stop", "Stop", "Para todos os serviços, menos este painel.")
             + "".join(item(k, r, d) for k, (r, _, d) in ACOES.items() if k in ("update", "update_restart", "restart")))
    info = "".join(item(k, r, d) for k, (r, _, d) in ACOES.items() if k in ("status", "doctor"))
    opcoes = "".join(f'<option value="{k}">{e(n)}</option>' for k, n in LOGS_OK.items())
    log = ('<form method="post" action="/manutencao/acao"><input type="hidden" name="csrf" value="' + csrf + '"><input type="hidden" name="acao" value="log">'
           '<label for="servico-log">Log do serviço</label><select id="servico-log" name="servico">' + opcoes + '</select><button type="submit">Exibir log</button></form>')
    corpo = ('<p>O resultado dos comandos aparece na aba Terminal. Update e restart e Restart também reiniciam este painel: depois, espere cerca de um minuto e recarregue a página.</p>'
             f'<h2>StudioLibre</h2><ul class="acoes">{ciclo}</ul><h2>Informações</h2><ul class="acoes">{info}</ul>{log}')
    return "Manutenção", corpo


def pg_monitor(q: dict, sess: dict) -> tuple:
    try:
        dias = int((q.get("dias") or ["30"])[0])
    except ValueError:
        dias = 30
    dias = dias if dias in (1, 7, 30) else 30
    r = cfmonitor.consultar(dias, usar_cache=True)
    ligada = cfmonitor.nuvem.ativo()
    estado = f"<p>Modelo grande na nuvem: <strong>{'ligado' if ligada else 'desligado'}</strong>. Para mudar, use Ajustes, variável STUDIO_NUVEM (1 liga e 0 desliga).</p>"
    filtro = "<p>Período: " + " ".join(
        (f'<strong aria-current="page">{n} dia{"s" if n > 1 else ""}</strong>' if n == dias else f'<a href="/monitor?dias={n}">{n} dia{"s" if n > 1 else ""}</a>') for n in (1, 7, 30)) + "</p>"
    if not r.get("ok"):
        return "Consumo de IA na nuvem", estado + f'<p role="alert">{e(r.get("erro", "Sem dados."))}</p>'
    t = r["total"]
    pct = t["custo"] / cfmonitor.TETO_GATEWAY * 100
    resumo = (f"<h2>Resumo dos últimos {dias} dia{'s' if dias > 1 else ''}</h2><ul>"
              f"<li>Requisições: {cfmonitor._n(t['requisicoes'])}, com {t['erros']} erro(s).</li>"
              f"<li>Tokens: {cfmonitor._n(t['tokens_in'])} de entrada e {cfmonitor._n(t['tokens_out'])} de saída.</li>"
              f"<li>Custo estimado: {cfmonitor._usd(t['custo'])}, {pct:.1f}% do teto de US$ {cfmonitor.TETO_GATEWAY:.2f} do gateway. O teto combinado da nuvem é de US$ {cfmonitor.TETO_TOTAL:.2f} por mês.</li></ul>")

    def tabela(cap, primeira, linhas, chave):
        if not linhas:
            return ""
        corpo = "".join(f'<tr><th scope="row">{e(l[chave])}</th><td>{cfmonitor._n(l["requisicoes"])}</td><td>{cfmonitor._n(l["tokens_in"] + l["tokens_out"])}</td><td>{cfmonitor._usd(l["custo"])}</td></tr>' for l in linhas)
        return (f'<table><caption>{e(cap)}</caption><thead><tr><th scope="col">{e(primeira)}</th><th scope="col">Requisições</th><th scope="col">Tokens</th><th scope="col">Custo estimado</th></tr></thead><tbody>{corpo}</tbody></table>')
    sem = "" if r["por_modelo"] else "<p>Ainda não há uso registrado nesse período.</p>"
    nota = ('<p>O custo é uma estimativa da Cloudflare a partir dos tokens; a fatura é a referência. No plano gratuito, a cota diária da Workers AI para sozinha em vez de cobrar. '
            'O gateway corta os pedidos ao passar de US$ 10 por mês.</p>')
    corpo = (estado + filtro + resumo + sem + tabela("Consumo por modelo", "Modelo", r["por_modelo"], "modelo")
             + tabela("Consumo por dia, do mais recente ao mais antigo", "Dia", r["por_dia"][:14], "dia") + nota)
    return "Consumo de IA na nuvem", corpo


ROTAS = {"/": pg_inicio, "/terminal": pg_terminal, "/servicos": pg_servicos, "/monitor": pg_monitor, "/usuarios": pg_usuarios, "/usuarios/novo": pg_usuario_novo, "/nuvem": pg_nuvem, "/ajustes": pg_configuracoes, "/manutencao": pg_manutencao,
         "/suporte": lambda q, sess: ("Suporte", __import__("studio_ajuda").ajuda_do_servico("controls", design.base_ajuda(), dono=True))}

SCRIPT = r"""
(function(){
'use strict';
var csrf = document.getElementById('csrf').value;
var ta = document.getElementById('terminal');
var estado = document.getElementById('estado');
var base = ta.value;                 // tudo o que o servidor mostra; o que vem depois é o que a pessoa está digitando
var rodando = false, ultimaVersao = parseInt(ta.dataset.versao || '0', 10), timer = null, vistos = {}, primeira = true;
var inicioUltima = -1, historico = [], hi = -1, pendente = false;
var hist = document.getElementById('historico'), nHist = parseInt(hist.dataset.n || '0', 10);
ta.spellcheck = false; ta.setAttribute('autocorrect', 'off'); ta.setAttribute('autocapitalize', 'off');
var alterna = false, enviado = null;
function dizer(t){ estado.textContent = ''; alterna = !alterna; setTimeout(function(){ estado.textContent = t + (alterna ? '\u200b' : ''); }, 120); }
function digitado(){ return ta.value.indexOf(base) === 0 ? ta.value.slice(base.length) : ''; }
function post(url, dados){
  var corpo = new URLSearchParams(dados || {}); corpo.set('csrf', csrf);
  return fetch(url, {method:'POST', credentials:'same-origin', headers:{'X-Studio-Ajax':'1','Content-Type':'application/x-www-form-urlencoded'}, body: corpo.toString()}).then(function(r){ return r.json(); });
}
function fimDoCampo(){ ta.setSelectionRange(ta.value.length, ta.value.length); }
// atualiza um campo sem mexer no cursor nem na rolagem de quem está lendo
function atualizarCampo(el, novo){
  var antigo = el.value; if (antigo === novo) { return; }
  var a = el.selectionStart, b = el.selectionEnd, desl = el.scrollTop;
  if (antigo.length > 0 && novo.indexOf(antigo) === 0) { el.setRangeText(novo.slice(antigo.length), antigo.length, antigo.length, 'preserve'); }
  else { el.value = novo; }
  var m = el.value.length; el.setSelectionRange(Math.min(a, m), Math.min(b, m)); el.scrollTop = desl;
  if (el === hist && a >= antigo.length) { histAoFim(); }       // o histórico acompanha o fim, de onde se lê do mais novo para o mais antigo
}
function aplicar(s){
  var novo = s.texto + (s.rodando ? '' : s.prompt);
  if (novo !== base) {
    var resto = digitado(), trocou = false; if (enviado !== null && resto === enviado) { resto = ''; trocou = true; } enviado = null;
    var a = ta.selectionStart, b = ta.selectionEnd, noFim = a >= base.length, desl = ta.scrollTop;
    var comeco = !trocou && novo.indexOf(base) === 0 && base.length > 0;
    if (trocou) { a = b = base.length; }
    if (comeco) { ta.setRangeText(novo.slice(base.length), base.length, base.length, 'preserve'); } else { ta.value = novo + resto; }
    if (noFim) { ta.setSelectionRange(novo.length + (a - base.length), novo.length + (b - base.length)); ta.scrollTop = ta.scrollHeight; }
    else { var m = ta.value.length; ta.setSelectionRange(Math.min(a, m), Math.min(b, m)); ta.scrollTop = comeco ? desl : ta.scrollHeight; }
    base = novo;
  }
  if (document.activeElement !== ta) { fimDoCampo(); }
  if (s.historico !== null && s.historico !== undefined) { atualizarCampo(hist, s.historico); }
  nHist = s.n_hist;
  inicioUltima = s.inicio_ultima; historico = s.comandos || historico; ultimaVersao = s.versao; rodando = s.rodando;
  (s.blocos || []).forEach(function(bl){
    if (!primeira && vistos[bl.n] === 'rodando' && bl.estado !== 'rodando' && bl.aviso) { dizer(bl.aviso); }
    vistos[bl.n] = bl.estado;
  });
  primeira = false;
}
function buscar(){
  fetch('/terminal/estado?desde=' + ultimaVersao + '&h=' + nHist, {credentials:'same-origin', headers:{'X-Studio-Ajax':'1'}}).then(function(r){ return r.json(); }).then(function(s){
    aplicar(s); if (s.rodando) { timer = setTimeout(buscar, 700); } else { timer = null; }
  }).catch(function(){ timer = setTimeout(buscar, 2000); });
}
function buscarAgora(){ if (timer) { clearTimeout(timer); timer = null; } buscar(); }
function enviar(){
  var t = digitado();
  if (rodando) {
    ta.value = base; ta.setSelectionRange(base.length, base.length);
    post('/terminal/entrada', {texto: t}).then(function(r){
      if (r.erro) { dizer(r.erro + ' Digite de novo.'); ta.value = base + t; ta.setSelectionRange(ta.value.length, ta.value.length); buscarAgora(); }
      else { dizer('Resposta enviada.'); buscarAgora(); }
    });
    return;
  }
  if (!t.trim() || enviado !== null) { return; }
  historico.push(t); hi = -1;
  enviado = t;                                           // a linha digitada fica até a saída chegar: o campo muda uma vez só, não duas
  post('/terminal/executar', {comando: t}).then(function(r){
    if (r.erro) { enviado = null; dizer(r.erro); return; }
    vistos[r.n] = 'rodando'; rodando = true; buscarAgora();
  });
}
function interromper(){
  post('/terminal/interromper', {}).then(function(r){ dizer(r.ok ? 'Interrompendo.' : 'Nada em execução.'); buscarAgora(); });
}
function limpar(){ post('/terminal/limpar', {}).then(function(){ dizer('Saídas limpas.'); buscarAgora(); }); }
function reiniciar(){ post('/terminal/reiniciar', {}).then(function(r){ dizer(r.erro ? r.erro : 'Shell reiniciado.'); buscarAgora(); }); }
function copiar(url){
  fetch(url, {credentials:'same-origin'}).then(function(r){ return r.text(); }).then(function(texto){
    if (!texto) { dizer('Não há saída para copiar.'); return; }
    var n = texto.length;
    var ok = function(){ document.getElementById('area-copia').hidden = true; dizer('Copiado: ' + n + ' caracteres.'); };
    var falha = function(){
      var area = document.getElementById('area-copia'); var campo = document.getElementById('texto-copia');
      area.hidden = false; campo.value = texto; campo.focus(); campo.select();
      try { if (document.execCommand('copy')) { ok(); return; } } catch(e) {}
      dizer('O navegador não deixou copiar sozinho. O texto está no campo de cópia, já selecionado: use Command+C.');
    };
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(texto).then(ok, falha); } else { falha(); }
  });
}
function qs(){ return '&comando=' + (document.getElementById('com-comando').checked ? '1' : '0'); }
function copiarUltimas(n){ copiar('/terminal/texto?ultimos=' + n + qs()); }
function irAoInicio(){
  if (inicioUltima < 0) { dizer('Ainda não há saída.'); return; }
  ta.focus(); ta.setSelectionRange(inicioUltima, inicioUltima);
  var linhas = ta.value.slice(0, inicioUltima).split('\n').length;
  ta.scrollTop = Math.max(0, (linhas - 2) * parseFloat(getComputedStyle(ta).lineHeight || '24'));
  dizer('Cursor no início da última saída. Leia com VO+A ou desça com a seta.');
}
function lerUltima(){
  fetch('/terminal/texto?ultimos=1&comando=0', {credentials:'same-origin'}).then(function(r){ return r.text(); }).then(function(t){
    t = t.trim(); if (!t) { dizer('Não há saída.'); return; }
    dizer(t);
  });
}
function historicoMover(d){
  if (!historico.length) { dizer('O histórico está vazio.'); return; }
  if (hi === -1) { hi = historico.length; }
  hi = Math.max(0, Math.min(historico.length, hi + d));
  var c = hi >= historico.length ? '' : historico[hi];
  if (hi >= historico.length) { hi = -1; }
  ta.value = base + c; ta.setSelectionRange(ta.value.length, ta.value.length); ta.focus();
  dizer(c ? 'Histórico: ' + c : 'Linha vazia.');
}
function completar(linha){
  pendente = true;
  var c = ta.selectionStart - base.length, pre = linha.slice(0, c), pos = linha.slice(c);
  fetch('/terminal/completar?linha=' + encodeURIComponent(pre), {credentials:'same-origin', headers:{'X-Studio-Ajax':'1'}}).then(function(r){ return r.json(); }).then(function(r){
    pendente = false;
    if (digitado() !== linha) { return; }            // a pessoa continuou digitando enquanto a resposta vinha
    var ops = r.opcoes || [], nova = r.palavra_nova === undefined ? pre : pre.slice(0, r.inicio) + r.palavra_nova;
    if (nova !== pre) { ta.value = base + nova + pos; ta.setSelectionRange(base.length + nova.length, base.length + nova.length); } 
    if (!ops.length) { dizer('Sem opções.'); }
    else if (ops.length === 1) { dizer(ops[0]); }
    else { dizer(ops.length + ' opções: ' + ops.slice(0, 25).join(', ') + (ops.length > 25 ? ' e mais ' + (ops.length - 25) : '') + '.'); }
  }).catch(function(){ pendente = false; dizer('Não consegui completar.'); });
}
function irAoCampo(){ fimDoCampo(); if (document.activeElement !== ta) { ta.focus(); } }
// só a última linha pode ser editada: o resto é a saída e fica protegido. Se o cursor estiver na saída, o que a pessoa digita vai para o fim, sem perder letra
ta.addEventListener('beforeinput', function(ev){
  var t = ev.inputType || '', a = ta.selectionStart, b = ta.selectionEnd;
  if (t === 'historyUndo' || t === 'historyRedo') { ev.preventDefault(); return; }
  if (a < base.length) {
    ev.preventDefault();
    if (t.indexOf('delete') === 0) { return; }
    var texto = ev.data || (ev.dataTransfer ? ev.dataTransfer.getData('text/plain') : '') || (t === 'insertLineBreak' ? '\n' : '');
    fimDoCampo();
    if (texto) { ta.setRangeText(texto, ta.value.length, ta.value.length, 'end'); }
    return;
  }
  if (t.indexOf('Backward') >= 0 && a === b && a <= base.length) { ev.preventDefault(); }
});
// o histórico é um campo normal (as setas e o cursor funcionam como em qualquer campo), mas nada pode ser alterado nele
hist.addEventListener('beforeinput', function(ev){ ev.preventDefault(); });
hist.spellcheck = false;
var histApontador = false;
function histAoFim(){ hist.setSelectionRange(hist.value.length, hist.value.length); hist.scrollTop = hist.scrollHeight; }
hist.addEventListener('mousedown', function(){ histApontador = true; });
hist.addEventListener('mouseup', function(){ histApontador = false; });
// Sem mexer no cursor na hora em que o campo recebe o foco (isso fazia o VoiceOver ler só o último caractere em vez do nome e da linha):
// fora do foco o cursor fica sempre no fim, então a entrada normal já cai no fim; se o Safari puser o cursor no começo, ele vai ao fim só
// depois do atraso (o mesmo do Terminal), e apenas se você ainda não digitou, clicou nem moveu o cursor.
var atrasoCursor = parseInt(ta.dataset.atraso || '1800', 10), histTocou = false, histEntrada = 0;
['keydown', 'mousedown', 'touchstart'].forEach(function(n){ hist.addEventListener(n, function(){ histTocou = true; }, true); });
function histFimFora(){ if (!histApontador && document.activeElement !== hist) { histAoFim(); } }
hist.addEventListener('blur', function(){ histApontador = false; histEntrada++; histFimFora(); [0, 60, 300].forEach(function(ms){ setTimeout(histFimFora, ms); }); });
hist.addEventListener('focus', function(){
  histTocou = false; var id = ++histEntrada;
  if (!(atrasoCursor > 0)) { return; }
  setTimeout(function(){
    if (id !== histEntrada || histTocou || histApontador || document.activeElement !== hist) { return; }
    if (hist.selectionStart !== 0 || hist.selectionEnd !== 0) { return; }
    histAoFim();
  }, atrasoCursor);
});
histAoFim();
function tentarCompletar(){
  var linha = digitado();
  if (ta.selectionStart < base.length) { fimDoCampo(); }
  if (rodando) { dizer('Há um programa em execução: Ctrl+I não completa.'); return; }
  if (!linha.length) { dizer('Nada digitado para completar.'); return; }
  if (pendente) { return; }                                                          // a resposta do Tab anterior ainda não chegou: espera
  completar(linha);
}
// Ctrl+I completa (no terminal de verdade Ctrl+I é o Tab). O Tab em si fica livre para mover o foco pela página, como em qualquer lugar.
window.addEventListener('keydown', function(ev){
  if (ev.isComposing || document.activeElement !== ta) { return; }
  if (ev.ctrlKey && !ev.altKey && !ev.metaKey && !ev.shiftKey && ev.code === 'KeyI') { ev.preventDefault(); ev.stopPropagation(); tentarCompletar(); }
}, true);
ta.addEventListener('keydown', function(ev){
  if (ev.isComposing) { return; }
  if (ev.key === 'Enter' && !ev.shiftKey && !ev.ctrlKey && !ev.altKey && !ev.metaKey) { ev.preventDefault(); enviar(); return; }
  if (ev.ctrlKey && !ev.altKey && !ev.metaKey && !ev.shiftKey && ev.code === 'KeyC') {
    ev.preventDefault();
    if (rodando || enviado !== null) { interromper(); } else { ta.value = base; ta.setSelectionRange(base.length, base.length); dizer('Linha apagada.'); }
    return;
  }
  if (ev.ctrlKey && !ev.altKey && !ev.metaKey && !ev.shiftKey && ev.code === 'KeyL') { ev.preventDefault(); limpar(); }
});
// Ao voltar ao campo (Tab, Shift+Tab) o Safari põe o cursor no começo. Nada é mexido na hora, para o VoiceOver ler o nome do campo inteiro;
// só depois do atraso (data-atraso, em ms) o cursor vai ao fim, e apenas se você ainda não digitou, clicou nem moveu o cursor.
// Se você digitar antes disso, a letra já vai para o fim (beforeinput). O carregamento da página, a volta à aba e Option+Shift+T põem o cursor no fim antes do foco.
var tocou = false, entrada = 0;
['keydown', 'mousedown', 'touchstart'].forEach(function(n){ ta.addEventListener(n, function(){ tocou = true; }, true); });
ta.addEventListener('blur', function(){ entrada++; });
ta.addEventListener('focus', function(){
  tocou = false; var id = ++entrada;
  if (!(atrasoCursor > 0)) { return; }
  setTimeout(function(){
    if (id !== entrada || tocou || document.activeElement !== ta) { return; }
    if (ta.selectionStart !== 0 || ta.selectionEnd !== 0) { return; }     // já está no fim ou você escolheu outro ponto: não mexe
    fimDoCampo();
  }, atrasoCursor);
});
window.addEventListener('focus', function(){ if (!document.activeElement || document.activeElement === document.body) { irAoCampo(); } });
window.addEventListener('pageshow', function(ev){ if (ev.persisted) { irAoCampo(); } });
document.addEventListener('keydown', function(ev){
  if (ev.isComposing || !ev.shiftKey || ev.metaKey) { return; }
  if (ev.ctrlKey && !ev.altKey && /^Digit[0-9]$/.test(ev.code)) {          // Ctrl+Shift+número: copia as últimas N saídas (Option+Shift+número troca de aba)
    var n = parseInt(ev.code.slice(5), 10); ev.preventDefault(); copiarUltimas(n === 0 ? 300 : n); return;
  }
  if (!ev.altKey || ev.ctrlKey) { return; }
  var c = ev.code, f = null;
  if (c === 'KeyC') { f = function(){ copiarUltimas(1); }; }
  else if (c === 'KeyU') { f = irAoInicio; }
  else if (c === 'KeyO') { f = lerUltima; }
  else if (c === 'KeyP') { f = function(){ historicoMover(-1); }; }
  else if (c === 'KeyN') { f = function(){ historicoMover(1); }; }
  else if (c === 'KeyL') { f = limpar; }
  else if (c === 'KeyR') { f = reiniciar; }
  else if (c === 'KeyI') { f = interromper; }
  else if (c === 'KeyT') { f = irAoCampo; }
  else if (c === 'KeyH') { f = function(){ document.getElementById('h-atalhos').focus(); }; }
  if (f) { ev.preventDefault(); f(); }
});
document.getElementById('bt-copiar-ultima').addEventListener('click', function(){ copiarUltimas(1); });
document.getElementById('bt-copiar-n').addEventListener('click', function(){
  var n = parseInt(document.getElementById('qtd').value, 10); if (!(n >= 1)) { n = 1; } copiarUltimas(n);
});
document.getElementById('bt-int').addEventListener('click', interromper);
document.getElementById('bt-inicio').addEventListener('click', irAoInicio);
document.getElementById('bt-ler').addEventListener('click', lerUltima);
document.getElementById('bt-limpar').addEventListener('click', limpar);
document.getElementById('bt-reiniciar').addEventListener('click', reiniciar);
irAoCampo();
buscarAgora();
})();
"""


# Chaves da aba Serviços. Delegado no documento, para continuar valendo quando a aba é trocada sem recarregar a página.
SCRIPT_SERVICOS = r"""
(function(){
var ocupado = false;
function dizer(t){ var r = document.getElementById('resultado-servicos'); if (r) { r.textContent = ''; setTimeout(function(){ r.textContent = t; }, 50); } }
document.addEventListener('click', function(ev){
  var a = ev.target.closest ? ev.target.closest('button[role=switch][data-aviso]') : null;
  if (a) {
    ev.preventDefault();
    if (ocupado || a.getAttribute('aria-disabled') === 'true') { return; }
    var l2 = document.getElementById('servicos'), quer2 = a.getAttribute('aria-checked') === 'true' ? 'off' : 'on';
    ocupado = true; a.setAttribute('aria-disabled', 'true');
    fetch('/servicos/avisar', {method: 'POST', credentials: 'same-origin', headers: {'X-Studio-Ajax': '1', 'Content-Type': 'application/x-www-form-urlencoded'}, body: new URLSearchParams({csrf: l2.getAttribute('data-csrf'), id: a.getAttribute('data-aviso'), avisar: quer2})})
      .then(function(r){ return r.json(); })
      .then(function(d){ if (d.erro) { dizer(d.erro); return; } a.setAttribute('aria-checked', d.avisar ? 'true' : 'false'); dizer(d.mensagem); })
      .catch(function(){ dizer('Não consegui falar com o painel. Recarregue a página.'); })
      .then(function(){ ocupado = false; a.removeAttribute('aria-disabled'); });
    return;
  }
  var b = ev.target.closest ? ev.target.closest('button[role=switch][data-servico]') : null; if (!b) { return; }
  ev.preventDefault();
  if (ocupado || b.getAttribute('aria-disabled') === 'true') { return; }
  var lista = document.getElementById('servicos'), nome = b.textContent, quer = b.getAttribute('aria-checked') === 'true' ? 'off' : 'on';
  var est = document.getElementById('est-' + b.getAttribute('data-servico'));
  ocupado = true; b.setAttribute('aria-disabled', 'true'); dizer((quer === 'on' ? 'Ligando ' : 'Desligando ') + nome + '. Pode levar alguns segundos.');
  var corpo = new URLSearchParams({csrf: lista.getAttribute('data-csrf'), id: b.getAttribute('data-servico'), estado: quer});
  fetch('/servicos/alternar', {method: 'POST', credentials: 'same-origin', headers: {'X-Studio-Ajax': '1', 'Content-Type': 'application/x-www-form-urlencoded'}, body: corpo})
    .then(function(r){ return r.json().then(function(d){ return {r: r, d: d}; }); })
    .then(function(x){
      if (x.d.erro) { dizer(nome + ': ' + x.d.erro); return; }
      b.setAttribute('aria-checked', x.d.ligado ? 'true' : 'false'); if (est) { est.textContent = x.d.situacao; }
      dizer(nome + ': ' + x.d.mensagem + ' Agora está ' + (x.d.ligado ? 'ligado' : 'desligado') + '.');
    })
    .catch(function(){ dizer(nome + ': não consegui falar com o painel. Recarregue a página.'); })
    .then(function(){ ocupado = false; b.removeAttribute('aria-disabled'); });
});
})();
"""


# Botão "Recarregar StudioLibre" do rodapé: desabilitado até uma configuração mudar (evento studio:mudou). Guarda o estado na sessão do navegador.
SCRIPT_RECARGA = r"""
(function(){
var b = function(){ return document.getElementById('recarregar'); };
function lido(){ try { return sessionStorage.getItem('studio-mudou') === '1'; } catch (e) { return false; } }
function ligar(){ var x = b(); if (x) { x.disabled = false; var d = document.getElementById('desc-recarregar'); if (d) { d.textContent = 'Há alterações. Reinicia todos os serviços, inclusive este painel, e espere cerca de um minuto.'; } } }
if (lido() || document.querySelector('[data-mudou]')) { try { sessionStorage.setItem('studio-mudou', '1'); } catch (e) {} ligar(); }
document.addEventListener('studio:mudou', function(){ try { sessionStorage.setItem('studio-mudou', '1'); } catch (e) {} ligar(); });
document.addEventListener('submit', function(ev){ if (ev.target.id === 'form-recarregar') { try { sessionStorage.removeItem('studio-mudou'); } catch (e) {} } });
})();
"""


# Aba Ajustes: salvar e remover sem recarregar, e filtro pelo nome. Delegado no documento (vale depois da troca de aba).
SCRIPT_CONFIG = r"""
(function(){
function dizer(t){ var r = document.getElementById('resultado-config'); if (r) { r.textContent = ''; setTimeout(function(){ r.textContent = t; }, 50); } }
document.addEventListener('submit', function(ev){
  var f = ev.target; if (!f.hasAttribute || !f.hasAttribute('data-cfg')) { return; }
  ev.preventDefault();
  var raiz = document.getElementById('configuracoes'), acao = (ev.submitter && ev.submitter.value) || 'salvar';
  var nome = f.elements['nome'].value.trim();
  if (!nome) { dizer('Escreva o nome da variável.'); f.elements['nome'].focus(); return; }
  var corpo = new URLSearchParams({csrf: raiz.getAttribute('data-csrf'), nome: nome, valor: f.elements['valor'].value, acao: acao});
  dizer((acao === 'remover' ? 'Removendo ' : 'Salvando ') + nome + '.');
  fetch('/ajustes/salvar', {method: 'POST', credentials: 'same-origin', headers: {'X-Studio-Ajax': '1', 'Content-Type': 'application/x-www-form-urlencoded'}, body: corpo})
    .then(function(r){ return r.json(); })
    .then(function(d){
      dizer(d.erro ? d.erro : (d.ok ? d.mensagem : 'Não gravei: ' + d.mensagem));
      if (d.ok) { document.dispatchEvent(new Event('studio:mudou')); }
      if (d.ok && f.querySelector('input[name=nome][type=text]')) { f.elements['nome'].value = ''; f.elements['valor'].value = ''; }
    })
    .catch(function(){ dizer('Não consegui falar com o painel. Recarregue a página.'); });
});
document.addEventListener('input', function(ev){
  if (ev.target.id !== 'filtro-cfg') { return; }
  var q = ev.target.value.trim().toLowerCase(), n = 0;
  document.querySelectorAll('#configuracoes li[data-nome]').forEach(function(li){ var ok = !q || li.getAttribute('data-nome').indexOf(q) >= 0; li.hidden = !ok; if (ok) { n++; } });
  document.querySelectorAll('#configuracoes details.grupo').forEach(function(d){
    if (d.querySelector('form[data-cfg] input[name=nome][type=text]')) { return; }  // "Nova variável" fica como está
    var tem = d.querySelectorAll('li[data-nome]:not([hidden])').length > 0; d.hidden = !tem; d.open = !!q && tem;
  });
  var r = document.getElementById('resultado-config'); if (r) { r.textContent = n + (n === 1 ? ' variável encontrada.' : ' variáveis encontradas.'); }
});
})();
"""


def pagina(titulo: str, corpo: str, sess: dict = None, atual: str = "", nonce: str = "", script: str = "", flash=None) -> bytes:
    nav = sair = ajustes_html = ""
    if sess:
        sair = (f'<form class="linha" method="post" action="/sair"><input type="hidden" name="csrf" value="{e(sess["csrf"])}"><button type="submit">Sair</button></form>')
        em_ajustes = atual in dict(AJUSTES)   # Ajustes é botão no topo, à direita, e não aba (padrão do Design System)
        ajustes_html = design.botao("/ajustes", "Ajustes", atual=em_ajustes)
        if em_ajustes:
            nav = " "
            corpo = (design.com_subabas(AJUSTES, atual, f"<h1>{e(titulo)}</h1>{{aviso}}{corpo}", "Seções dos Ajustes", completas=("/ajustes",)))
        else:
            aba = ABA_DE.get(atual, atual)
            nav = '<nav aria-label="Principal">' + design.abas(SECOES, aba, completas=("/terminal",)) + '</nav>'
            interno = f"<h1>{e(titulo)}</h1>{{aviso}}{corpo}"
            if aba in SUBABAS:   # subabas: a aba de cima não é parada do Tab, a subaba é a primeira parada do painel
                rotulo = "Seções de " + dict(SECOES)[aba]
                corpo = design.painel_da_aba(SECOES, aba, design.com_subabas(SUBABAS[aba], atual, interno, rotulo), foco=False)
            else:
                corpo = design.painel_da_aba(SECOES, aba, interno)
    else:
        corpo = f"<h1>{e(titulo)}</h1>{{aviso}}{corpo}"
    aviso = ""
    if flash:
        tipo, texto = flash if isinstance(flash, tuple) else ("erro", flash)
        linhas = [l for l in str(texto).split("\n") if l.strip()]
        lista = f"<ul>{''.join('<li>' + e(l) + '</li>' for l in linhas)}</ul>" if len(linhas) > 1 else e(linhas[0] if linhas else "")
        aviso = design.aviso_flash(tipo, lista, "div")
    corpo = corpo.replace("{aviso}", aviso, 1)
    extra = ""
    if sess:
        extra = (f'<form class="linha" id="form-recarregar" method="post" action="/manutencao/acao"><input type="hidden" name="csrf" value="{e(sess["csrf"])}"><input type="hidden" name="acao" value="restart">'
                 '<button type="submit" id="recarregar" aria-describedby="desc-recarregar" disabled>Recarregar StudioLibre</button> '
                 '<span class="nota" id="desc-recarregar">Sem alterações para carregar.</span></form>')
    rodape = design.rodape(extra, "controls")
    todo = ((design.SCRIPT_PADRAO + design.SCRIPT_SEGREDO + SCRIPT_RECARGA + SCRIPT_SERVICOS + SCRIPT_CONFIG) if sess else "") + script
    js = f'<script nonce="{nonce}">{todo}</script>' if todo and nonce else ""
    return (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="robots" content="noindex,nofollow"><title>{e(titulo)} - Controls</title>{nuvem.ICONE}<style>{CSS}</style></head><body><!--email_off-->'
            f'<div id="topo" tabindex="-1" role="group" aria-label="Início da página"></div><a class="pular" href="#principal">Pular para o conteúdo</a>{nuvem.cabecalho("Controls", nav, sair_html=sair, ajustes_html=ajustes_html)}'
            f'<main id="principal">{design.agrupar_formularios(corpo)}</main>{rodape}{js}<!--/email_off--></body></html>').encode("utf-8")


def pg_entrar(erro: str = "") -> bytes:
    msg = f'<p class="erro" role="alert">{e(erro)}</p>' if erro else ""
    corpo = (f'{msg}<form method="post" action="/entrar"><label for="senha">Senha</label>'
             '<input id="senha" name="senha" type="password" autocomplete="current-password" required>'
             '<label for="codigo">Código de verificação de 6 dígitos</label>'
             '<input id="codigo" name="codigo" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="7" required>'
             '<button type="submit">Entrar</button></form>')
    return pagina("Entrar", corpo)


# ----------------------------------------------------------------------------------------
# Servidor
# ----------------------------------------------------------------------------------------
class Painel(nuvem.ManipuladorBase):
    server_version = "StudioControls"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s %s\n" % (time.strftime("%H:%M:%S"), self.address_string(), (fmt % args).split("?")[0]))

    def _ip(self) -> str:
        return (self.headers.get("CF-Connecting-IP") or self.client_address[0]).strip()[:64]

    def _https(self) -> bool:
        return (self.headers.get("X-Forwarded-Proto", "").lower() == "https") or ("https" in self.headers.get("Cf-Visitor", ""))

    def _enviar(self, status: int, corpo: bytes, tipo: str = "text/html; charset=utf-8", extra: list = None, nonce: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        script = f"script-src 'nonce-{nonce}'; connect-src 'self'; " if nonce else ""
        self.send_header("Content-Security-Policy", f"default-src 'none'; {script}img-src data:; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def _json(self, status: int, dado: dict) -> None:
        self._enviar(status, json.dumps(dado, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _ir(self, destino: str, extra: list = None) -> None:
        self._enviar(303, b"", extra=[("Location", destino)] + (extra or []))

    def _sessao(self):
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie", ""))
        except Exception:  # noqa: BLE001
            return None, None
        m = c.get(COOKIE)
        token = m.value if m else ""
        sess = nuvem.sessao_valida(token, SERVICO)
        # Só o dono (sessão de escopo total): convidado do Access, mesmo liberado em "controls", não entra num terminal.
        if sess and nuvem._escopo_do_token(token) != "*":
            return token, None
        if sess:
            sess["_quem"] = self._quem()
        return token, sess

    def _quem(self) -> tuple:
        """(nome, como entrou). Pelo Cloudflare Access vem o e-mail; pela senha e código não há nome: é o dono do painel."""
        try:
            import studio_cfaccess as cfa
            email, papel = cfa.identificar(self.headers, SERVICO)
            if email and papel == "dono":
                return email, "Cloudflare Access"
        except Exception:  # noqa: BLE001
            pass
        return "Dono", "senha e código"

    def _cookie(self, token: str, apagar: bool = False) -> tuple:
        return nuvem.cabecalho_cookie(token, self.headers.get("Host", ""), self._https(), apagar)

    def _access_ok(self, host: str) -> bool:
        """Endereço público com o Cloudflare Access ligado: todo pedido precisa vir de um dono aprovado no Access."""
        if host in LOCAIS or not EXIGE_ACCESS:
            return True
        try:
            import studio_cfaccess as cfa
            if not cfa.ativo():
                return True
            email, papel = cfa.identificar(self.headers, SERVICO)
            return papel == "dono"
        except Exception:  # noqa: BLE001
            return False

    def _origem_ok(self) -> bool:
        """Origin ou Referer, o que vier, precisa ser um endereço do painel. Como o painel manda Referrer-Policy: no-referrer, o navegador
        envia "Origin: null" nos formulários comuns (Sair, Manutenção): "null" não diz nada, então vale o Sec-Fetch-Site (o próprio navegador
        diz se o pedido veio do mesmo site) e, sem ele, o token de segurança, que continua obrigatório."""
        for cab in ("Origin", "Referer"):
            v = (self.headers.get(cab) or "").strip()
            if v and v.lower() != "null":
                return (urlparse(v).hostname or "").lower() in HOSTS_OK
        return (self.headers.get("Sec-Fetch-Site") or "same-origin").lower() in ("same-origin", "none")

    def _corpo(self) -> dict:
        n = min(int(self.headers.get("Content-Length") or 0), MAX_CORPO)
        self._multi = parse_qs(self.rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True)  # com todos os valores (caixas de marcar)
        return {k: v[0] for k, v in self._multi.items()}

    def do_GET(self):  # noqa: N802
        self._despachar("GET")

    def do_POST(self):  # noqa: N802
        self._despachar("POST")

    def do_HEAD(self):  # noqa: N802
        self._despachar("GET")

    def _despachar(self, metodo: str) -> None:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        if host not in HOSTS_OK:
            self._enviar(421, b"Host nao permitido", "text/plain; charset=utf-8")
            return
        url = urlparse(self.path)
        rota, q = url.path, parse_qs(url.query)
        if rota == "/saude":
            self._enviar(200, b"ok", "text/plain; charset=utf-8")
            return
        if rota.startswith("/api/app/v1"):   # API do app: o token de app (só do Controls) e o limite de tentativas protegem; fica fora do Access
            self._api_app(metodo, rota)
            return
        if not self._access_ok(host):
            self._enviar(403, pagina("Acesso negado", "<p>Entre pelo Cloudflare Access com a conta de dono.</p>"))
            return
        if rota == "/app/entrar" and metodo == "GET":
            self._app_entrar()
            return
        sess = None
        ajax = self.headers.get("X-Studio-Ajax") == "1"
        try:
            if rota == "/entrar":
                self._entrar(metodo)
                return
            token, sess = self._sessao()
            if not sess:
                if ajax:
                    self._json(401, {"erro": "Sessão expirada. Recarregue a página e entre de novo."})
                else:
                    self._ir("/entrar")
                return
            if metodo == "POST":
                self._acao(rota, sess, token, ajax)
                return
            if rota == "/terminal/estado":
                self._estado(q)
                return
            if rota == "/terminal/texto":
                self._texto(q)
                return
            if rota == "/terminal/completar":
                sh = obter_shell()
                self._json(200, completar(sh.pasta, (q.get("linha") or [""])[0][:4000]) if not sh.rodando() else {"opcoes": []})
                return
            if rota == "/ajuda":   # rota antiga da subaba, hoje Suporte
                self._enviar(301, b"", extra=[("Location", "/suporte")])
                return
            funcao = ROTAS.get(rota)
            if not funcao:
                self._enviar(404, pagina(*design.erro_pagina(404, "/", "Ir à visão geral"), sess))
                return
            titulo, corpo = funcao(q, sess)
            nonce = secrets.token_urlsafe(16)
            flash = sess.get("flash") or None
            sess["flash"] = None
            self._enviar(200, pagina(titulo, corpo, sess, rota, nonce, SCRIPT if rota == "/terminal" else "", flash), nonce=nonce)
        except Exception as ex:  # noqa: BLE001
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} erro em {rota}: {type(ex).__name__}: {str(ex)[:200]}\n")
            if ajax:
                self._json(500, {"erro": "Erro interno."})
            else:
                self._enviar(500, pagina(*design.erro_pagina(500, "/", "Ir à visão geral", (sess or {}).get("atual") or self.path), sess))

    # ---------------------------------------------------------------- ações (POST)
    def _acao(self, rota: str, sess: dict, token: str, ajax: bool) -> None:
        campos = self._corpo()
        origem_ok = self._origem_ok()
        csrf_ok = secrets.compare_digest(campos.get("csrf", ""), sess["csrf"])
        if not origem_ok or not csrf_ok:
            motivo = "origem não permitida" if not origem_ok else "token de segurança não confere (a página pode estar velha)"
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} pedido recusado em {rota}: {motivo}; Origin={self.headers.get('Origin')!r} Referer={self.headers.get('Referer')!r} "
                             f"csrf_enviado={bool(campos.get('csrf'))} campos={sorted(campos)[:6]}\n")
            if ajax:
                self._json(403, {"erro": f"Pedido recusado: {motivo}. Recarregue a página."})
            else:
                self._enviar(403, pagina("Pedido recusado", f"<p>Pedido recusado: {e(motivo)}. Recarregue a página e tente de novo.</p>", sess))
            return
        ip = self._ip()
        if rota == "/sair":
            nuvem.encerrar_sessao(token)
            self._ir("/entrar", [self._cookie("", apagar=True)])
            return
        sh = obter_shell() if rota.startswith(("/terminal", "/manutencao")) else None
        try:
            if rota == "/terminal/executar":
                cmd = campos.get("comando", "")
                b = sh.executar(cmd)
                auditar(ip, "executar", cmd)
                if ajax:
                    self._json(200, {"n": b.n})
                else:
                    sh.esperar(20)
                    self._ir("/terminal")
                return
            if rota == "/terminal/entrada":
                sh.enviar_texto(campos.get("texto", ""))
                auditar(ip, "resposta ao programa", "(texto não gravado)")
            elif rota == "/terminal/interromper":
                ok = sh.interromper()
                auditar(ip, "interromper")
                if ajax:
                    self._json(200, {"ok": ok})
                    return
            elif rota == "/terminal/limpar":
                sh.limpar()
                auditar(ip, "limpar")
            elif rota == "/terminal/reiniciar":
                sh.reiniciar()
                auditar(ip, "reiniciar o shell")
            elif rota == "/ajustes/salvar":
                nome, acao = campos.get("nome", ""), campos.get("acao", "salvar")
                motivo = config.remover(nome) if acao == "remover" else config.salvar(nome, campos.get("valor", ""))
                auditar(ip, "ajustes: " + ("remover" if acao == "remover" else "salvar"), nome + ("" if not motivo else " (recusado)"))
                self._json(200, {"ok": not motivo, "mensagem": (motivo or (f"{nome} removida do .env." if acao == "remover" else f"{nome} salva.")
                           + " Vale quando o serviço que usa for reiniciado.")})
                return
            elif rota == "/usuarios/convite":
                ok, msg = convite.enviar(campos.get("email", ""))
                auditar(ip, "usuários: enviar convite", campos.get("email", "") + ("" if ok else " (falhou)"))
                sess["flash"] = ("ok" if ok else "erro", msg)
                self._ir("/usuarios")
                return
            elif rota == "/usuarios/nome":
                motivo = usuarios.nomear(campos.get("email", ""), campos.get("nome", ""))
                auditar(ip, "usuários: nomear", campos.get("email", "") + ("" if not motivo else " (recusado)"))
                sess["flash"] = ("erro", motivo) if motivo else ("ok", "Nome salvo.")
                self._ir("/usuarios")
                return
            elif rota == "/usuarios/salvar":
                novo = bool(campos.get("novo"))
                if novo and not campos.get("nome", "").strip():
                    motivo = "informe o nome"
                else:
                    motivo = usuarios.definir(campos.get("email", ""), getattr(self, "_multi", {}).get("servico", []))
                    if not motivo and "nome" in campos:
                        motivo = usuarios.nomear(campos.get("email", ""), campos.get("nome", ""))
                auditar(ip, "usuários: salvar convidado", campos.get("email", "") + ("" if not motivo else " (recusado)"))
                if motivo:
                    sess["flash"] = ("erro", motivo)
                else:
                    ok, msg = _acesso_automatico(campos.get("email", "").strip().lower(), novo, convidar=novo)
                    auditar(ip, "usuários: acesso aplicado", campos.get("email", "") + ("" if ok else " (com falha)"))
                    sess["flash"] = ("ok" if ok else "erro", f"{campos.get('email', '').strip().lower()} salvo.\n{msg}\nNo StudioLibre, o acesso vale depois de Recarregar StudioLibre.")
                sess["_mudou_usuarios"] = not motivo
                self._ir("/usuarios/novo" if (motivo and novo) else "/usuarios")
                return
            elif rota == "/usuarios/remover":
                motivo = usuarios.remover(campos.get("email", ""), (sess.get("_quem") or ("", ""))[0])
                auditar(ip, "usuários: remover convidado", campos.get("email", "") + ("" if not motivo else " (recusado)"))
                if motivo:
                    sess["flash"] = ("erro", motivo)
                else:
                    ok, msg = _acesso_automatico(campos.get("email", ""))
                    sess["flash"] = ("ok" if ok else "erro", "Removido da lista.\n" + msg)
                sess["_mudou_usuarios"] = not motivo
                self._ir("/usuarios")
                return
            elif rota == "/usuarios/cloudflare":
                acao = campos.get("acao", "ver")
                try:
                    pl = usuarios.plano()
                    if acao == "aplicar":
                        auditar(ip, "usuários: aplicar no Cloudflare")
                        sess["flash"] = ("ok", "\n".join(usuarios.aplicar(pl)))
                    else:
                        sess["flash"] = ("ok", "Plano (nada foi mudado):\n" + "\n".join(i["texto"] for i in pl))
                except usuarios.ErroCloudflare as ex:
                    sess["flash"] = ("erro", str(ex))
                self._ir("/usuarios")
                return
            elif rota == "/nuvem/acao":
                acao = campos.get("acao", "")
                if acao in ("ligar", "desligar"):
                    motivo = nuvempainel.ligar(acao == "ligar")
                    auditar(ip, "nuvem: " + acao, "" if not motivo else "(recusado)")
                    sess["flash"] = ("erro", motivo) if motivo else ("ok", "Continuidade " + ("ligada" if acao == "ligar" else "desligada") + ". Vale para o envio das cópias já na próxima execução.")
                elif acao == "enviar":
                    r = nuvempainel.enviar_agora()
                    auditar(ip, "nuvem: enviar cópia", "" if r.get("ok") else "(falhou)")
                    sess["flash"] = (("ok", r.get("aviso") or f"Cópia enviada: {len(r.get('enviados', []))} bancos novos ou alterados, {len(r.get('iguais', []))} iguais.") if r.get("ok") else ("erro", r.get("erro", "Falhou.")))
                self._ir("/nuvem")
                return
            elif rota == "/servicos/alternar":
                self._json(200, self._alternar_servico(campos, ip))
                return
            elif rota == "/servicos/avisar":
                self._json(200, self._avisar_servico({"id": campos.get("id", ""), "avisar": campos.get("avisar") == "on"}, ip))
                return
            elif rota == "/manutencao/acao" and campos.get("acao") == "stop":
                auditar(ip, "manutenção: stop")
                res = servicos.parar_tudo()
                falhou = [n for n, ok, _ in res if not ok]
                sess["flash"] = ("ok" if not falhou else "erro", "Tudo parado, menos este painel. Para subir de novo, aperte Start." if not falhou else "Parei o que deu. Não consegui parar: " + ", ".join(falhou) + ".")
                self._ir("/manutencao")
                return
            elif rota == "/manutencao/acao" and campos.get("acao") == "start":
                auditar(ip, "manutenção: start")
                ok, msg = servicos.iniciar_tudo()
                sess["flash"] = ("ok" if ok else "erro", ("Subida iniciada. Acompanhe na aba Serviços." if ok else msg))
                self._ir("/manutencao")
                return
            elif rota == "/manutencao/acao":
                acao = campos.get("acao", "")
                if acao == "log" and campos.get("servico") in LOGS_OK:
                    cmd = f"./subir.sh --log {campos['servico']}"
                elif acao in ACOES:
                    cmd = ACOES[acao][1]
                else:
                    raise ValueError("ação desconhecida")
                sh.executar(cmd)
                auditar(ip, "manutenção: " + acao, cmd)
                self._ir("/terminal")
                return
            else:
                self._enviar(405, pagina("Não permitido", "<p>Pedido desconhecido.</p>", sess))
                return
        except (RuntimeError, ValueError) as ex:
            if ajax:
                self._json(409, {"erro": str(ex)})
                return
            sess["flash"] = ("erro", str(ex))
            self._ir("/terminal" if rota.startswith("/terminal") else rota.rsplit("/", 1)[0] or "/")
            return
        if ajax:
            self._json(200, {"ok": True})
        else:
            self._ir("/terminal")

    def _alternar_servico(self, campos: dict, ip: str) -> dict:
        """Liga ou desliga um serviço e pausa ou retoma o monitor dele no Kuma. Devolve o estado de verdade depois da mudança."""
        sv = servicos.por_id(campos.get("id", ""))
        if not sv or campos.get("estado") not in ("on", "off"):
            raise ValueError("serviço desconhecido")
        ligar = campos["estado"] == "on"
        ok, msg = servicos.aplicar(sv["id"], ligar)
        extra = ""
        mons, _ = kuma.monitores()
        mon = kuma.achar(mons, sv["nome"], *sv.get("apelidos", [])) if sv.get("kuma", True) else None
        if mon and ok:
            motivo = kuma.pausar_ou_retomar(mon["id"], pausar=not ligar)
            extra = (" Monitor do Kuma " + ("retomado." if ligar else "pausado.")) if not motivo else f" Kuma não mexido: {motivo}."
        auditar(ip, "serviços: " + ("ligar" if ligar else "desligar"), sv["id"] + ("" if ok else " (falhou)"))
        ar = servicos.no_ar(sv)
        mons, _ = kuma.monitores()
        mon = kuma.achar(mons, sv["nome"], *sv.get("apelidos", [])) if sv.get("kuma", True) else None
        sit = ("Ligado" if ar else "Desligado") + ": " + _situacao_servico(sv, ar, sv["id"] in servicos.desligados(), mon)
        return {"ok": ok, "ligado": ar, "mensagem": ("" if ok else "Não deu. ") + msg + extra, "situacao": sit}

    def _avisar_servico(self, campos: dict, ip: str) -> dict:
        """Liga ou desliga o aviso de queda de um serviço (a chave Avisar se sair do ar do painel e do app)."""
        sv = servicos.por_id(campos.get("id", ""))
        if not sv:
            return {"ok": False, "mensagem": "Serviço desconhecido."}
        avisos_servicos.definir(sv["id"], bool(campos.get("avisar")))
        auditar(ip, "serviços: aviso " + ("ligado" if campos.get("avisar") else "desligado"), sv["id"])
        return {"ok": True, "avisar": avisos_servicos.avisar(sv["id"]),
                "mensagem": f"{sv['nome']}: " + ("você será avisado se sair do ar." if campos.get("avisar") else "sem aviso se sair do ar.")}

    # ---------------------------------------------------------------- leitura do terminal
    def _estado(self, q: dict) -> None:
        sh = obter_shell()
        try:
            desde = int((q.get("desde") or ["0"])[0])
        except ValueError:
            desde = 0
        with sh._lock:
            mudados = [b for b in sh.blocos if b.versao > desde or b.estado == "rodando"]
            rod = sh.rodando()
            try:
                h_cliente = int((q.get("h") or ["-1"])[0])
            except ValueError:
                h_cliente = -1
            n_hist = max(0, len(sh.blocos) - 1)
            t = transcricao(sh, com_historico=(h_cliente != n_hist))
            blocos = []
            for b in mudados:
                fim_ = b.estado != "rodando"
                blocos.append({"n": b.n, "estado": b.estado, "codigo": b.codigo, "comando": b.comando,
                               "saida": _saida_exibida(sh, b)[0] if fim_ else "", "aviso": aviso_do_bloco(sh, b) if fim_ else ""})
            dado = {"versao": sh.versao, "rodando": rod, "pasta": sh.pasta, "prompt": prompt_de(sh.pasta),
                    "texto": t["texto"], "inicio_ultima": t["inicio_ultima"], "historico": t["historico"] if h_cliente != n_hist else None, "n_hist": n_hist,
                    "comandos": [b.comando for b in sh.blocos][-100:], "blocos": blocos}
        self._json(200, dado)

    def _texto(self, q: dict) -> None:
        sh = obter_shell()
        com = (q.get("comando") or ["1"])[0] != "0"
        try:
            if q.get("bloco"):
                t = sh.texto_para_copiar(so_bloco=int(q["bloco"][0]), com_comando=com)
            else:
                t = sh.texto_para_copiar(ultimos=int((q.get("ultimos") or ["1"])[0]), com_comando=com)
        except ValueError:
            t = ""
        self._enviar(200, t.encode("utf-8"), "text/plain; charset=utf-8")


    # ---------------------------------------------------------------- app do iPhone (Controls)
    def _app_entrar(self) -> None:
        """Entrada do app pela aprovação no Cloudflare Access: devolve ao app um código de uso único (só dono, por enquanto)."""
        if not app_api.ativa():
            self._enviar(404, b"indisponivel", "text/plain; charset=utf-8")
            return
        import studio_cfaccess as cfa
        email, papel = cfa.identificar(self.headers, SERVICO)
        if not email or papel not in capi.PAPEIS:
            self._enviar(403, "Este acesso não está liberado para o Controls.".encode("utf-8"), "text/plain; charset=utf-8")
            return
        import studio_conta
        codigo = app_api.codigo_de_entrada("dono" if papel == "dono" else email, email, servico=capi.SERVICO_TOKEN, papel=papel,
                                           nome=studio_conta.pessoa(cabecalhos=self.headers).get("nome", ""))
        auditar(self._ip(), "app: entrada aprovada pelo Access", papel)
        self.send_response(302)
        self.send_header("Location", "studiolibre://entrada?codigo=" + codigo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _api_corpo(self) -> dict:
        n = min(int(self.headers.get("Content-Length") or 0), 4096)
        d = json.loads(self.rfile.read(n).decode("utf-8", "replace") or "{}") if n else {}
        if not isinstance(d, dict):
            raise ValueError("pedido inválido")
        return d

    def _api_app(self, metodo: str, rota: str) -> None:
        if not app_api.ativa():
            self._enviar(404, b"indisponivel", "text/plain; charset=utf-8")
            return
        ip = self._ip()
        sub = rota[len("/api/app/v1"):].strip("/")
        try:
            if sub == "trocar" and metodo == "POST":
                if nuvem.login_bloqueado(ip):
                    self._json(429, {"ok": False, "motivo": "tentativas demais"})
                    return
                c = self._api_corpo()
                aparelho = re.sub(r"[^\w .-]", "", str(c.get("aparelho", "iPhone")))[:40] or "iPhone"
                token = app_api.trocar_codigo(str(c.get("codigo", ""))[:100], aparelho)
                reg = app_api.registro(token, capi.SERVICO_TOKEN) if token else None
                if not reg:   # código inválido, ou código de outro serviço (o token trocado não vale para o Controls)
                    if token:
                        app_api.revogar_token(token)
                    nuvem.registrar_falha(ip)
                    self._json(401, {"ok": False, "motivo": "código inválido ou vencido"})
                    return
                auditar(ip, "app: aparelho conectado", aparelho)
                self._json(200, {"ok": True, "token": token})
                return
            if nuvem.login_bloqueado(ip):
                self._json(429, {"ok": False, "motivo": "tentativas demais"})
                return
            token = app_api.token_do_cabecalho(self.headers)
            reg = app_api.registro(token, capi.SERVICO_TOKEN)
            papel = capi.papel_do_registro(reg) if reg else ""
            if not reg or not papel:
                if token:   # consulta sem token (como a do vigia) não é tentativa de adivinhar
                    nuvem.registrar_falha(ip)
                self._json(401, {"ok": False, "motivo": "token inválido"})
                return
            self._api_rota(metodo, sub, reg, papel, token, ip)
        except ValueError as ex:
            self._json(400, {"ok": False, "motivo": str(ex)[:200]})
        except Exception as ex:  # noqa: BLE001
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} erro na API do app {sub}: {type(ex).__name__}: {str(ex)[:200]}\n")
            self._json(500, {"ok": False, "motivo": "erro interno"})

    def _lista_de_servicos(self) -> list:
        off = servicos.desligados()
        mons, _ = kuma.monitores()
        saida = []
        for sv in servicos.catalogo():
            mon = kuma.achar(mons, sv["nome"], *sv.get("apelidos", [])) if sv.get("kuma", True) else None
            saida.append(capi.descricao_do_servico(sv, servicos.no_ar(sv), sv["id"] in off, (mon or {}).get("status", "")))
        return saida

    def _api_rota(self, metodo: str, sub: str, reg: dict, papel: str, token: str, ip: str) -> None:
        def exige(permissao: str) -> bool:
            if capi.permitido(papel, permissao):
                return True
            auditar(ip, "app: acesso negado", f"{papel} {permissao}")
            self._json(403, {"ok": False, "motivo": "sem permissão"})
            return False
        if sub == "sair" and metodo == "POST":
            app_api.revogar_token(token)
            auditar(ip, "app: aparelho desconectado")
            self._json(200, {"ok": True})
        elif sub == "aparelho" and metodo == "POST":
            import studio_notificar as notificar
            c = self._api_corpo()
            pessoa = reg.get("pessoa", "")
            if c.get("acao") == "remover":
                notificar.remover(pessoa, str(c.get("token", "")))
                self._json(200, {"ok": True})
            elif notificar.registrar(pessoa, str(c.get("token", "")), str(c.get("ambiente", "producao")), "controls"):
                self._json(200, {"ok": True, "envio": notificar.configurado()})
            else:
                self._json(400, {"ok": False, "motivo": "token de notificação inválido"})
        elif sub == "conta" and metodo == "GET":
            self._json(200, {"ok": True, **capi.conta(reg)})
        elif sub == "conta/avisos" and metodo == "GET":
            import studio_app_conta
            self._json(200, {"ok": True, "avisos": studio_app_conta.listar_avisos(reg.get("pessoa", ""), "controls")})
        elif sub == "conta/ajuda" and metodo == "GET":
            import studio_app_conta
            self._json(200, {"ok": True, **studio_app_conta.ajuda("controls")})
        elif sub == "conta/ajuda" and metodo == "POST":
            import studio_app_conta
            import studio_ajuda
            c = self._api_corpo()
            try:
                self._json(200, {"ok": True, **studio_app_conta.enviar_mensagem(reg, "controls", str(c.get("assunto", "")), str(c.get("mensagem", "")))})
            except studio_ajuda.ErroSuporte as ex:
                self._json(400, {"ok": False, "motivo": str(ex)[:200]})
        elif sub == "conta/perfil" and metodo == "GET":
            self._json(200, {"ok": True, **app_api.perfil_comum(reg)})
        elif sub == "conta/perfil" and metodo == "POST":
            import studio_perfil
            c = self._api_corpo()
            try:
                self._json(200, {"ok": True, **app_api.definir_perfil_comum(reg, str(c.get("campo", "")), c.get("valor"))})
            except studio_perfil.ErroPerfil as ex:
                self._json(400, {"ok": False, "motivo": str(ex)[:160]})
        elif sub == "resumo" and metodo == "GET":
            if exige("resumo"):
                self._json(200, {"ok": True, **capi.resumo_de(self._lista_de_servicos())})
        elif sub == "servicos" and metodo == "GET":
            if exige("servicos.ler"):
                self._json(200, {"ok": True, "servicos": self._lista_de_servicos()})
        elif sub == "servicos/alternar" and metodo == "POST":
            if exige("servicos.alternar"):
                c = self._api_corpo()
                r = self._alternar_servico({"id": str(c.get("id", ""))[:40], "estado": "on" if c.get("ligado") else "off"}, ip)
                self._json(200, {"ok": r["ok"], "ligado": r["ligado"], "mensagem": r["mensagem"]})
        elif sub == "servicos/avisar" and metodo == "POST":
            if exige("servicos.alternar"):
                c = self._api_corpo()
                r = self._avisar_servico({"id": str(c.get("id", ""))[:40], "avisar": bool(c.get("avisar"))}, ip)
                self._json(200 if r["ok"] else 400, r)
        elif sub == "usuarios" and metodo == "GET":
            if exige("usuarios.ler"):
                nomes = {sv["id"]: sv["nome"] for sv in servicos.catalogo()}
                opcoes = [(k, v[0]) for k, v in usuarios.SERVICOS.items() if v[3]]
                self._json(200, {"ok": True, **capi.usuarios_de(usuarios.situacao(), nomes, opcoes), "cloudflare_pendente": usuarios.configurado()})
        elif sub == "suporte" and metodo == "GET":
            if exige("suporte.ler"):
                import studio_ajuda as ajuda_prod
                self._json(200, {"ok": True, "mensagens": capi.mensagens_de_suporte(ajuda_prod._ler_registros(), ajuda_prod.SERVICOS, ajuda_prod.ASSUNTOS)})
        elif sub == "suporte/responder" and metodo == "POST":
            if exige("suporte.responder"):
                import studio_ajuda as ajuda_prod
                c = self._api_corpo()
                ok, msg = ajuda_prod.responder(str(c.get("protocolo", ""))[:40], str(c.get("texto", ""))[:5000], str(c.get("para", ""))[:200])
                auditar(ip, "app: suporte responder", str(c.get("protocolo", ""))[:40] + ("" if ok else " (falhou)"))
                self._json(200 if ok else 400, {"ok": bool(ok), "mensagem": str(msg)[:300]})
        elif sub.startswith("terminal"):
            if exige("terminal"):
                self._api_terminal(metodo, sub, ip)
        elif sub in ("usuarios/salvar", "usuarios/remover", "usuarios/cloudflare", "usuarios/nome", "usuarios/convite") and metodo == "POST":
            if exige("usuarios.alterar"):
                self._api_usuarios(sub, reg, ip)
        elif sub.startswith("variaveis"):
            if exige("variaveis"):
                self._api_variaveis(metodo, sub, ip)
        elif sub == "nuvem" and metodo == "GET":
            if exige("nuvem.ler"):
                self._json(200, {"ok": True, **self._api_nuvem_estado()})
        elif sub == "nuvem/acao" and metodo == "POST":
            if exige("nuvem.alterar"):
                self._api_nuvem_acao(ip)
        elif sub == "nuvem/consumo" and metodo == "GET":
            if exige("nuvem.ler"):
                self._api_consumo_ia()
        elif sub.startswith("manutencao"):
            if exige("manutencao"):
                self._api_manutencao(metodo, sub, ip)
        else:
            self._json(404, {"ok": False, "motivo": "rota desconhecida"})

    def _api_terminal(self, metodo: str, sub: str, ip: str) -> None:
        """Terminal do dono no app: o mesmo shell do painel web. Cada pedido já passou por token e permissão; ações ficam na auditoria (sem a saída)."""
        sh = obter_shell()
        if sub == "terminal" and metodo == "GET":
            with sh._lock:
                blocos = []
                for b in sh.blocos[-20:]:
                    fim_ = b.estado != "rodando"
                    blocos.append({"n": b.n, "comando": b.comando[:2000], "rodando": not fim_, "situacao": _situacao(b) if fim_ else "em execução",
                                   "saida": (_saida_exibida(sh, b)[0] if fim_ else sh.saida_parcial(b)[-MAX_EXIBIDO:])})
                self._json(200, {"ok": True, "versao": sh.versao, "rodando": sh.rodando(), "pasta": prompt_de(sh.pasta), "blocos": blocos})
        elif sub == "terminal/executar" and metodo == "POST":
            cmd = str(self._api_corpo().get("comando", ""))[:20000]
            try:
                b = sh.executar(cmd)
            except (ValueError, RuntimeError) as ex:
                self._json(409, {"ok": False, "motivo": str(ex)[:200]})
                return
            auditar(ip, "app: terminal executar", cmd)
            self._json(200, {"ok": True, "n": b.n})
        elif sub == "terminal/entrada" and metodo == "POST":
            try:
                sh.enviar_texto(str(self._api_corpo().get("texto", ""))[:2000])
            except RuntimeError as ex:
                self._json(409, {"ok": False, "motivo": str(ex)[:200]})
                return
            auditar(ip, "app: terminal resposta ao programa", "(texto não gravado)")
            self._json(200, {"ok": True})
        elif sub == "terminal/interromper" and metodo == "POST":
            ok = sh.interromper()
            auditar(ip, "app: terminal interromper")
            self._json(200, {"ok": ok})
        elif sub == "terminal/limpar" and metodo == "POST":
            sh.limpar()
            auditar(ip, "app: terminal limpar")
            self._json(200, {"ok": True})
        elif sub == "terminal/reiniciar" and metodo == "POST":
            sh.reiniciar()
            auditar(ip, "app: terminal reiniciar")
            self._json(200, {"ok": True})
        else:
            self._json(404, {"ok": False, "motivo": "rota desconhecida"})

    # ---- funções administrativas do app (cada uma já passou por token e permissão; ações ficam na auditoria)
    def _api_usuarios(self, sub: str, reg: dict, ip: str) -> None:
        c = self._api_corpo()
        email = str(c.get("email", ""))[:200]
        if sub == "usuarios/convite":
            ok, msg = convite.enviar(email)
            auditar(ip, "app: usuários enviar convite", email + ("" if ok else " (falhou)"))
            self._json(200 if ok else 400, {"ok": ok, "mensagem": msg})
        elif sub == "usuarios/nome":
            motivo = usuarios.nomear(email, str(c.get("nome", ""))[:200])
            auditar(ip, "app: usuários nomear", email + ("" if not motivo else " (recusado)"))
            self._json(200 if not motivo else 400, {"ok": not motivo, "mensagem": motivo or "Nome salvo."})
        elif sub == "usuarios/salvar":
            ids = [str(x)[:40] for x in (c.get("servicos") or []) if isinstance(x, str)]
            nome = str(c.get("nome", ""))[:200]
            if c.get("novo") and not nome.strip():
                self._json(400, {"ok": False, "mensagem": "informe o nome"})
                return
            motivo = usuarios.definir(email, ids)
            if not motivo and "nome" in c:
                motivo = usuarios.nomear(email, nome)
            auditar(ip, "app: usuários salvar convidado", email + ("" if not motivo else " (recusado)"))
            if motivo:
                self._json(400, {"ok": False, "mensagem": motivo})
                return
            ok, msg = _acesso_automatico(email.strip().lower(), bool(c.get("novo")), convidar=bool(c.get("novo")))
            auditar(ip, "app: usuários acesso aplicado", email + ("" if ok else " (com falha)"))
            self._json(200, {"ok": ok, "mensagem": "Convidado salvo.\n" + msg + "\nNo StudioLibre, o acesso vale depois de reiniciar em Manutenção."})
        elif sub == "usuarios/remover":
            motivo = usuarios.remover(email, reg.get("email", ""))
            auditar(ip, "app: usuários remover convidado", email + ("" if not motivo else " (recusado)"))
            if motivo:
                self._json(400, {"ok": False, "mensagem": motivo})
                return
            ok, msg = _acesso_automatico(email)
            self._json(200, {"ok": ok, "mensagem": "Removido da lista.\n" + msg})
        else:
            aplicar = c.get("acao") == "aplicar"
            try:
                pl = usuarios.plano()
                if aplicar:
                    auditar(ip, "app: usuários aplicar no Cloudflare")
                    linhas = usuarios.aplicar(pl)
                else:
                    linhas = [i["texto"] for i in pl]
                self._json(200, {"ok": True, "aplicado": aplicar, "linhas": linhas})
            except usuarios.ErroCloudflare as ex:
                self._json(200, {"ok": False, "mensagem": str(ex)[:300], "linhas": []})

    def _api_variaveis(self, metodo: str, sub: str, ip: str) -> None:
        if sub == "variaveis" and metodo == "GET":
            grupos = []
            for nome, d, f in _grupos_config():
                grupos.append({"grupo": nome,
                               "definidas": [{"nome": n, "valor": v, "segredo": config.e_segredo(n), "descricao": ajuda.descricao(n) or ""} for _, n, v in d],
                               "faltam": [{"nome": n, "padrao": pad, "segredo": config.e_segredo(n), "descricao": ajuda.descricao(n) or ""} for _, n, pad in f]})
            self._json(200, {"ok": True, "grupos": grupos})
        elif sub in ("variaveis/salvar", "variaveis/remover") and metodo == "POST":
            c = self._api_corpo()
            nome = str(c.get("nome", ""))[:120]
            remover = sub.endswith("remover")
            motivo = config.remover(nome) if remover else config.salvar(nome, str(c.get("valor", ""))[:4000])
            auditar(ip, "app: variáveis " + ("remover" if remover else "salvar"), nome + ("" if not motivo else " (recusado)"))
            self._json(200 if not motivo else 400, {"ok": not motivo, "mensagem": motivo or (f"{nome} removida." if remover else f"{nome} salva.") + " Vale quando o serviço que usa for reiniciado."})
        else:
            self._json(404, {"ok": False, "motivo": "rota desconhecida"})

    def _api_nuvem_estado(self) -> dict:
        est = nuvempainel.estado()
        cp, g, co, av = est["copia"], est["gastos"], est.get("consumo", {}), est.get("avisos", {})
        copia = f"Última cópia: {cp.get('quando', '')} ({len(cp.get('arquivos', []))} bancos)." if cp.get("ok") else "Cópia dos dados: " + str(cp.get("erro", "ainda não enviada."))
        return {"ligado": bool(est["ligado"]), "copia": copia, "teto": est["teto"],
                "limites": [{"produto": i["produto"], "tipo": i["acao"], "limite": i["limite"], "situacao": SITUACAO_LIMITE.get(i["situacao"], i["situacao"] or "sem dado")} for i in g.get("itens", [])] if g.get("ok") else [],
                "limites_erro": "" if g.get("ok") else str(g.get("erro", "")),
                "consumo_total": co.get("total") if co.get("ok") else None,
                "consumo": [{"servico": i["servico"], "custo": i["custo"]} for i in co.get("itens", [])] if co.get("ok") else [],
                "consumo_erro": "" if co.get("ok") else str(co.get("erro", "")),
                "avisos": [{"quando": i["quando"], "nome": i["nome"], "texto": i["texto"]} for i in av.get("itens", [])] if av.get("ok") else [],
                "avisos_erro": "" if av.get("ok") else str(av.get("erro", ""))}

    def _api_nuvem_acao(self, ip: str) -> None:
        acao = str(self._api_corpo().get("acao", ""))
        if acao in ("ligar", "desligar"):
            motivo = nuvempainel.ligar(acao == "ligar")
            auditar(ip, "app: nuvem " + acao, "" if not motivo else "(recusado)")
            self._json(200 if not motivo else 400, {"ok": not motivo, "mensagem": motivo or "Continuidade " + ("ligada" if acao == "ligar" else "desligada") + "."})
        elif acao == "enviar":
            r = nuvempainel.enviar_agora()
            auditar(ip, "app: nuvem enviar cópia", "" if r.get("ok") else "(falhou)")
            self._json(200, {"ok": bool(r.get("ok")), "mensagem": (r.get("aviso") or f"Cópia enviada: {len(r.get('enviados', []))} bancos novos ou alterados.") if r.get("ok") else r.get("erro", "Falhou.")})
        else:
            self._json(400, {"ok": False, "mensagem": "ação desconhecida"})

    def _api_consumo_ia(self) -> None:
        r = cfmonitor.consultar(30, usar_cache=True)
        if not r.get("ok"):
            self._json(200, {"ok": False, "mensagem": str(r.get("erro", "Sem dados."))})
            return
        t = r["total"]
        self._json(200, {"ok": True, "resumo": f"Últimos 30 dias: {t['requisicoes']} requisições, {t['erros']} erro(s), custo estimado {cfmonitor._usd(t['custo'])} de um teto de US$ {cfmonitor.TETO_GATEWAY:.2f} no gateway.",
                         "modelos": [{"modelo": m["modelo"], "requisicoes": m["requisicoes"], "custo": cfmonitor._usd(m["custo"])} for m in r["por_modelo"]]})

    def _api_manutencao(self, metodo: str, sub: str, ip: str) -> None:
        if sub == "manutencao" and metodo == "GET":
            acoes = [{"chave": "start", "rotulo": "Start", "descricao": "Sobe todos os serviços."}, {"chave": "stop", "rotulo": "Stop", "descricao": "Para todos os serviços, menos este painel."}]
            acoes += [{"chave": k, "rotulo": r, "descricao": d} for k, (r, _, d) in ACOES.items()]
            self._json(200, {"ok": True, "acoes": acoes, "logs": [{"chave": k, "nome": n} for k, n in LOGS_OK.items()]})
        elif sub == "manutencao/acao" and metodo == "POST":
            c = self._api_corpo()
            acao = str(c.get("acao", ""))
            if acao == "stop":
                auditar(ip, "app: manutenção stop")
                falhou = [n for n, ok, _ in servicos.parar_tudo() if not ok]
                self._json(200, {"ok": not falhou, "mensagem": "Tudo parado, menos este painel." if not falhou else "Não consegui parar: " + ", ".join(falhou) + "."})
            elif acao == "start":
                auditar(ip, "app: manutenção start")
                ok, msg = servicos.iniciar_tudo()
                self._json(200, {"ok": ok, "mensagem": "Subida iniciada. Acompanhe em Serviços." if ok else msg})
            else:
                if acao == "log" and c.get("servico") in LOGS_OK:
                    cmd = f"./subir.sh --log {c['servico']}"
                elif acao in ACOES:
                    cmd = ACOES[acao][1]
                else:
                    self._json(400, {"ok": False, "mensagem": "ação desconhecida"})
                    return
                try:
                    obter_shell().executar(cmd)
                except (RuntimeError, ValueError) as ex:
                    self._json(409, {"ok": False, "mensagem": str(ex)[:200]})
                    return
                auditar(ip, "app: manutenção " + acao, cmd)
                self._json(200, {"ok": True, "mensagem": "Comando iniciado. O resultado aparece na aba Terminal."})
        else:
            self._json(404, {"ok": False, "motivo": "rota desconhecida"})

    # ---------------------------------------------------------------- entrada
    def _entrar(self, metodo: str) -> None:
        if metodo == "GET":
            via = self._entrada_access()
            if via:
                self._enviar(200, nuvem.pagina_continuar(), extra=[self._cookie(via)])
                return
            self._enviar(200, pg_entrar())
            return
        ip = self._ip()
        if nuvem.login_bloqueado(ip):
            self._enviar(429, pg_entrar("Tentativas demais. Aguarde 15 minutos e tente de novo."), extra=[("Retry-After", "900")])
            return
        campos = self._corpo()
        senha_ok = nuvem.confere_senha(campos.get("senha", "")[:200], nuvem.SENHA_HASH)
        passo = nuvem.totp_contador(nuvem.TOTP_SEGREDO, campos.get("codigo", ""))
        if not (senha_ok and passo is not None and nuvem.usar_contador(passo)):
            nuvem.registrar_falha(ip)
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} login recusado de {ip}\n")
            auditar(ip, "login recusado")
            self._enviar(401, pg_entrar("Senha ou código incorretos."))
            return
        token, _ = nuvem.nova_sessao()
        auditar(ip, "login aceito (senha e código)")
        self._ir("/", [self._cookie(token)])

    def _entrada_access(self):
        """Sessão nova só se o Access aprovou um DONO (convidado nunca entra aqui)."""
        try:
            import studio_cfaccess as cfa
            email, papel = cfa.identificar(self.headers, SERVICO)
        except Exception:  # noqa: BLE001
            return None
        if papel != "dono":
            return None
        token, _ = nuvem.nova_sessao("*")
        auditar(self._ip(), "login aceito (Cloudflare Access)", email)
        return token


def main() -> None:
    if not nuvem.SENHA_HASH or not nuvem.TOTP_SEGREDO:
        sys.exit("Sem senha e código configurados o Controls não sobe. Rode: python3 studio_acesso.py --tudo")
    servicos.iniciar_vigia()
    srv = ThreadingHTTPServer((HOST, PORT), Painel)
    srv.daemon_threads = True
    sys.stderr.write(f"{time.strftime('%H:%M:%S')} Controls em http://{HOST}:{PORT} (sites permitidos: {', '.join(sorted(HOSTS_OK))})\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if _shell is not None:
            _shell.encerrar()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""API de leitura do Studio Health para o app do iPhone (Swift nativo).

Reaproveita as análises do studio_saude.py: devolve, em JSON, o mesmo texto dos relatórios que o painel mostra, para o app
exibi-lo em telas nativas. Somente leitura.

Acesso: token de app por pessoa (cabeçalho Authorization: Bearer ...). O servidor guarda só o hash (SHA-256) do token; o token
aparece uma vez, ao ser criado. Cada pessoa lê só o banco dela. Desligada por padrão: só responde com STUDIO_APP_API=1 no .env.

Uso:  python3 studio_app_api.py --criar [pessoa [nome [e-mail]]]   cria um token (padrão: o dono) e o mostra uma única vez
      python3 studio_app_api.py --listar           mostra quem tem token (sem os tokens)
      python3 studio_app_api.py --revogar <início do hash>
"""
import hashlib
import re
import json
import os
import secrets
import sys
import time
from pathlib import Path
import studio_home

PROJECT_DIR = Path(__file__).resolve().parent
CHAVES_VALIDAS = ("hoje", "semana", "tendencias", "sono", "atividade", "recuperacao", "coracao", "treinos", "oxigenio", "registro", "medicamentos", "atestados", "alertas", "exames", "consultas", "receitas", "documentos")


def ativa() -> bool:
    return os.environ.get("STUDIO_APP_API", "0").strip() == "1"


def _arquivo() -> Path:
    base = Path(os.environ.get("STUDIO_DB_DIR") or (studio_home.data_dir("db")))
    return base / "app_tokens.json"


def _ler() -> dict:
    try:
        return json.loads(_arquivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(d: dict) -> None:
    arq = _arquivo()
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(arq)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def criar(pessoa: str = "dono", nome: str = "iPhone", quem: str = "", email: str = "", servico: str = "health", papel: str = "") -> str:
    """Cria um token novo e devolve o texto dele (só aqui; o arquivo guarda o hash). `quem` e `email` aparecem no menu Conta do app.
    O token vale só para o serviço em que foi criado (um token do Health nunca abre o Controls); `papel` é o papel dentro do serviço (Controls)."""
    token = "sa_" + secrets.token_urlsafe(32)
    d = _ler()
    d[_hash(token)] = {"pessoa": pessoa, "nome": nome[:40], "quem": quem[:80], "email": email[:120], "criado": int(time.time()), "servico": servico, "papel": papel[:20]}
    _gravar(d)
    return token


def registro(token: str, servico: str = "health"):
    """Registro do token para o serviço pedido, ou None. Token antigo, sem serviço gravado, é do Health."""
    token = (token or "").strip()
    if not (16 <= len(token) <= 200):
        return None
    reg = _ler().get(_hash(token))
    if not reg and servico == "controls" and token.startswith("sa_") and _puxar_da_nuvem():
        reg = _ler().get(_hash(token))   # aparelho criado pela nuvem há pouco
    if not reg or reg.get("servico", "health") != servico:
        return None
    return reg


_ULTIMA_PUXADA = [0.0]


def _puxar_da_nuvem() -> bool:
    """Token do Controls desconhecido aqui: consulta a nuvem (no máximo a cada 10 s) antes de recusar. True se algo novo entrou."""
    if not os.environ.get("STUDIO_CONTINUIDADE_SENHA") or time.time() - _ULTIMA_PUXADA[0] < 10:
        return False
    _ULTIMA_PUXADA[0] = time.time()
    try:
        import studio_continuidade as cont
        r = cont.puxar_tokens()
        return bool(r.get("ok") and r.get("novos"))
    except Exception:  # noqa: BLE001 - sem rede, vale a recusa normal
        return False


def validar(token: str, servico: str = "health"):
    """Pessoa dona do token, ou None."""
    reg = registro(token, servico)
    return reg.get("pessoa") if reg else None


CAMPOS_PERFIL_COMUM = ("nome", "sexo", "genero", "nascimento")


def _nome_preferido(pessoa: str) -> str:
    """Nome que a pessoa prefere ser chamada (Perfil comum a todos os apps), ou ""."""
    try:
        import studio_banco as banco
        import studio_perfil as perfil
        with banco.da_pessoa(pessoa or "dono"):
            return str(perfil.ler().get("nome") or "")
    except Exception:  # noqa: BLE001 - o nome preferido é um extra: sem ele vale o nome da conta
        return ""


def nome_da_conta(reg: dict) -> tuple:
    """(nome exibido, nome da conta). O nome preferido do Perfil vence o nome da conta Microsoft guardado na entrada; sem nenhum dos dois, o dono usa o do .env."""
    dono = reg.get("pessoa") == "dono"
    da_conta = reg.get("quem") or (os.environ.get("STUDIO_DONO_NOME", "").strip()[:80] if dono else "") or ("Dono" if dono else "")
    return (_nome_preferido(reg.get("pessoa", "")) or da_conta), da_conta


def conta(token: str) -> dict:
    """Dados do menu Conta do app: quem é a pessoa, o papel e os serviços a que ela tem acesso (nome real de cada um)."""
    reg = _ler().get(_hash((token or "").strip())) or {}
    dono = reg.get("pessoa") == "dono"
    nome, nome_conta = nome_da_conta(reg)
    p = {"papel": "dono" if dono else "convidado", "email": reg.get("email", "")}
    try:
        import studio_conta
        servicos = [{"chave": k, "nome": n} for k, n, _ in studio_conta.servicos_da(p)]
    except Exception:  # noqa: BLE001
        servicos = []
    return {"nome": nome, "nome_conta": nome_conta, "email": reg.get("email", ""), "papel": p["papel"], "servicos": servicos}


def perfil_comum(reg: dict) -> dict:
    """Perfil mínimo de todos os apps (nome preferido, sexo biológico, identidade de gênero e nascimento), com as opções de cada lista.
    Vive no banco da pessoa e vale para todos os apps e para iPhone e Android. As informações próprias de cada produto ficam no produto."""
    import studio_banco as banco
    import studio_perfil as perfil
    with banco.da_pessoa(reg.get("pessoa", "") or "dono"):
        banco.iniciar()   # quem ainda não usou outro serviço não tem as tabelas
        p = perfil.ler()
    nome, nome_conta = nome_da_conta(reg)
    return {"nome": p["nome"], "nome_exibido": nome, "nome_conta": nome_conta, "sexo": p["sexo"], "genero": p["genero"], "nascimento": p["nascimento"],
            "opcoes": {"sexos": [{"valor": v, "rotulo": r} for v, r in perfil.SEXOS], "generos": [{"valor": v, "rotulo": r} for v, r in perfil.GENEROS]}}


def definir_perfil_comum(reg: dict, campo: str, valor) -> dict:
    """Grava um campo do perfil comum. Levanta studio_perfil.ErroPerfil quando o valor não é aceito."""
    import studio_banco as banco
    import studio_perfil as perfil
    if campo not in CAMPOS_PERFIL_COMUM:
        raise perfil.ErroPerfil("Campo desconhecido.")
    with banco.da_pessoa(reg.get("pessoa", "") or "dono"):
        banco.iniciar()
        perfil.definir(campo, valor)
    return perfil_comum(reg)


_CODIGOS = {}          # código de uso único da entrada pelo Cloudflare Access: {código: (pessoa, e-mail, validade, serviço, papel, nome da conta)}
_VALIDADE_CODIGO = 120


def codigo_de_entrada(pessoa: str, email: str, servico: str = "health", papel: str = "", nome: str = "") -> str:
    """Código de uso único (2 minutos) entregue ao app depois da aprovação no autenticador; o app o troca por um token."""
    agora = time.time()
    for k in [k for k, v in _CODIGOS.items() if v[2] < agora]:
        del _CODIGOS[k]
    codigo = secrets.token_urlsafe(24)
    _CODIGOS[codigo] = (pessoa, email, agora + _VALIDADE_CODIGO, servico, papel, (nome or "")[:80])
    return codigo


def _avisar_dono(evento: str, email: str) -> None:
    try:
        import studio_avisos_dono as avisos_dono
        avisos_dono.usuario(evento, email)
    except Exception:  # noqa: BLE001 - aviso é um extra
        pass


def trocar_codigo(codigo: str, aparelho: str = "iPhone"):
    """Token de app novo para quem aprovou a entrada, ou None se o código for desconhecido, usado ou vencido."""
    reg = _CODIGOS.pop((codigo or "").strip(), None)
    if not reg or reg[2] < time.time():
        return None
    primeira = not any(r.get("pessoa") == reg[0] for r in _ler().values())
    token = criar(reg[0], aparelho, reg[5], reg[1], servico=reg[3], papel=reg[4])
    if reg[0] != "dono" and primeira:
        _avisar_dono("convite_aceito", reg[1])
    return token


def sincronizar_da_nuvem(tokens: dict, revogados: list) -> dict:
    """Aceita no Mac os aparelhos do Controls criados pela nuvem (só hashes) e apaga os revogados lá. Devolve {novos, removidos}."""
    d = _ler()
    novos = removidos = 0
    for h in revogados or []:
        if h in d and d[h].get("nuvem"):
            del d[h]
            removidos += 1
    for h, r in (tokens or {}).items():
        if h in d or not isinstance(r, dict) or r.get("servico") not in ("controls", "health") or not re.fullmatch(r"[0-9a-f]{64}", str(h)):
            continue
        d[h] = {"pessoa": str(r.get("pessoa") or "dono")[:40], "nome": str(r.get("nome") or "iPhone")[:40], "quem": str(r.get("quem") or "")[:80], "email": str(r.get("email") or "")[:120],
                "criado": int(r.get("criado") or time.time()), "servico": r.get("servico"), "papel": str(r.get("papel") or "dono")[:20], "nuvem": True}
        novos += 1
    if novos or removidos:
        _gravar(d)
    return {"novos": novos, "removidos": removidos}


def revogar_token(token: str) -> bool:
    """Revoga o token apresentado (saída do aparelho)."""
    d = _ler()
    h = _hash((token or "").strip())
    if h in d:
        saindo = d[h]
        del d[h]
        _gravar(d)
        if saindo.get("pessoa") != "dono" and not any(r.get("pessoa") == saindo.get("pessoa") for r in d.values()):
            _avisar_dono("saiu", saindo.get("email", ""))
        return True
    return False


def revogar(inicio_hash: str) -> int:
    d = _ler()
    alvo = [h for h in d if inicio_hash and h.startswith(inicio_hash)]
    for h in alvo:
        del d[h]
    if alvo:
        _gravar(d)
    return len(alvo)


def token_do_cabecalho(cabecalhos) -> str:
    v = cabecalhos.get("Authorization") or ""
    return v[7:].strip() if v.lower().startswith("bearer ") else ""


def _relatorios():
    import studio_saude as saude
    return {
        "hoje": ("Hoje", lambda d: (saude.relatorio_estado_atual() + "\n\n" + saude.relatorio_hoje()).strip()),
        "semana": ("Semana", lambda d: saude.relatorio_semanal()["audio"].replace(saude.AVISO, "").strip()),
        "tendencias": ("Tendências", lambda d: saude.relatorio_tendencias(d)),
        "sono": ("Sono", lambda d: saude.relatorio_sono(d)),
        "atividade": ("Atividade", lambda d: (saude.relatorio_atividade(d) + "\n\n" + saude.relatorio_treinos(d)).strip()),
        "recuperacao": ("Recuperação", lambda d: saude.relatorio_recuperacao(max(d, 30))),
        "coracao": ("Coração", lambda d: saude.relatorio_fc(d)),
        "treinos": ("Treinos", lambda d: saude.relatorio_treinos(d)),
        "oxigenio": ("Oxigênio", lambda d: saude.relatorio_oxigenio(d)),
        "registro": ("Registro diário", lambda d: saude.relatorio_eventos(d)),
        "medicamentos": ("Medicamentos", lambda d: __import__("studio_remedios").relatorio_medicamentos(d)),
        "atestados": ("Atestados", lambda d: _juntar("encaminhamentos", "atestados", "laudos")),
        "alertas": ("Alertas", lambda d: __import__("studio_anomalias").relatorio()),
        "exames": ("Exames", lambda d: __import__("studio_exames").relatorio_exames(730)),
        "consultas": ("Consultas", lambda d: _juntar("consultas", "pedidos")),
        "receitas": ("Receitas", lambda d: _juntar("receitas")),
        "documentos": ("Documentos", lambda d: _documentos()),
    }


def _juntar(*nomes: str) -> str:
    """Junta relatórios de documentos clínicos em um texto só, uma linha por item."""
    import studio_exames as ex
    return "\n\n".join(t for t in (getattr(ex, "relatorio_" + n)() for n in nomes) if t and t.strip())


def _documentos() -> str:
    import studio_exames as ex
    linhas = []
    pend = ex.pendentes()
    if pend:
        linhas.append(f"{len(pend)} documento(s) aguardam a sua conferência.")
    for d in ex.listar_documentos(30):
        linhas.append(f"{d['id']}: {ex._TIPO_PT.get(d['tipo'], d['tipo'])}, {ex._br(d['dia'])}, {d['estado']}.")
    return "\n".join(linhas)


def indice() -> dict:
    return {"secoes": [{"chave": c, "titulo": t} for c, (t, _) in ((k, _relatorios()[k]) for k in CHAVES_VALIDAS)]}


def relatorio(chave: str, dias: int = 30):
    """{'chave','titulo','texto','gerado'} do relatório pedido, ou None se a chave não existe. Deve rodar dentro de banco.da_pessoa."""
    rel = _relatorios().get(chave)
    if not rel:
        return None
    dias = max(1, min(int(dias), 365))
    try:
        texto = (rel[1](dias) or "").strip()
    except Exception:  # noqa: BLE001 - um relatório quebrado não derruba o app
        texto = ""
    return {"chave": chave, "titulo": rel[0], "texto": texto or "Ainda não há dados suficientes para este relatório.",
            "gerado": time.strftime("%Y-%m-%d %H:%M:%S %z")}


def main(argv: list) -> int:
    if len(argv) >= 2 and argv[1] == "--criar":
        pessoa = argv[2] if len(argv) > 2 else "dono"
        quem = argv[3] if len(argv) > 3 else ""
        email = argv[4] if len(argv) > 4 else ""
        print("Token do app (aparece só agora; cole no app em Ajustes):")
        print(criar(pessoa, quem=quem, email=email))
        return 0
    if len(argv) >= 2 and argv[1] == "--listar":
        for h, r in _ler().items():
            print(f"{h[:10]}  {r.get('pessoa')}  {r.get('nome')}  {time.strftime('%Y-%m-%d', time.localtime(r.get('criado', 0)))}")
        return 0
    if len(argv) >= 3 and argv[1] == "--revogar":
        print(f"{revogar(argv[2])} token(s) revogado(s).")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))


import sys as _sys  # noqa: E402
import studio_registro as _registro  # noqa: E402
_registro.registrar("app_api", _sys.modules[__name__])   # o Core consulta este módulo pelo registro

#!/usr/bin/env python3
"""Nomes das pastas de dados do StudioLibre e a migração dos nomes antigos para os novos (padrão: nome em inglês, igual ao do serviço).

Padrão: pasta com nome em inglês e de uma palavra só. Nomes antigos que migram sozinhos: dados_financas para finance, banco para db, cerebro para brain
e, dentro do finance, entrada para inbox e entrada_planilhas para sheets (qdrant_storage para qdrant é feito pelo start_studio.sh, por causa do Docker).
Pasta de dados do Finance: era dados_financas/, agora é finance/. Na primeira vez que qualquer serviço pede a pasta, se só a antiga existir,
ela é renomeada (os dados não são copiados nem apagados: o mesmo diretório muda de nome). Se não der para renomear, continua valendo a antiga.
STUDIO_FINANCE_DIR no .env, quando existe, manda mais que tudo isto.
Subpastas: db/copias para db/copies, db/caixa_recebidos para db/mailbox, db/avisos_mac para db/alerts, db/pessoas para db/people;
finance/inbox/importados para imported e revisar para review; os documentos de saúde saíram de db/documentos para a pasta própria health/
(entrada para inbox, arquivados para archive, revisar para review).
"""
import os
import shutil
import sys
from pathlib import Path

import studio_home
AQUI = studio_home.home()   # pasta de dados (STUDIO_HOME), nunca a do código


def migrar(raiz: Path, antigo: str, novo: str) -> Path:
    """Devolve raiz/novo; se só raiz/antigo existir, renomeia antes. Nunca falha: na dúvida, devolve a pasta antiga."""
    a, n = Path(raiz) / antigo, Path(raiz) / novo
    if a.exists() and not n.exists():
        try:
            os.rename(a, n)
        except OSError:
            return a
    return n


def finance(raiz: Path = AQUI) -> Path:
    return migrar(raiz, "dados_financas", "finance")


def db(raiz: Path = AQUI) -> Path:
    """Banco pessoal (studiolibre.db, caixa_recebidos, documentos...). Era banco/."""
    return migrar(raiz, "banco", "db")


NOME_BANCO = "studiolibre.db"
_BANCOS_ANTIGOS = ("heimdall.db", "studio.db")   # nomes anteriores, do mais antigo ao mais recente
_COPIAS_ANTIGAS = ("heimdall-", "studio-")


def migrar_banco(pasta: Path) -> None:
    """Banco pessoal: heimdall.db ou studio.db vira studiolibre.db na mesma pasta (e as cópias diárias heimdall-AAAA-MM-DD.db ou
    studio-AAAA-MM-DD.db viram studiolibre-...). Antes de renomear, o conteúdo do log (WAL) é gravado no arquivo principal e fica uma
    cópia de segurança <nome antigo>.antes-do-studiolibre. Nada é sobrescrito nem apagado: se studiolibre.db já existe, o antigo fica onde está."""
    pasta = Path(pasta)
    novo = pasta / NOME_BANCO
    try:
        for nome in reversed(_BANCOS_ANTIGOS):   # o mais recente primeiro: é o que tem os dados atuais
            antigo = pasta / nome
            if not antigo.is_file() or novo.exists():
                continue
            import sqlite3
            try:
                con = sqlite3.connect(antigo, timeout=5)
                con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                con.close()
            except sqlite3.Error:
                pass
            seguranca = pasta / (nome + ".antes-do-studiolibre")
            if not seguranca.exists():
                shutil.copy2(antigo, seguranca)
            for sufixo in ("-wal", "-shm"):
                a = pasta / (nome + sufixo)
                if a.is_file() and not (pasta / (NOME_BANCO + sufixo)).exists():
                    os.replace(a, pasta / (NOME_BANCO + sufixo))
            os.replace(antigo, novo)
        copias = pasta / "copies"
        if copias.is_dir():
            for prefixo in _COPIAS_ANTIGAS:
                for c in copias.glob(prefixo + "*.db"):
                    destino = copias / ("studiolibre-" + c.name[len(prefixo):])
                    if not destino.exists():
                        os.replace(c, destino)
    except OSError as ex:
        sys.stderr.write(f"studio_pastas: não consegui migrar o banco em {pasta}: {ex}\n")


def migrar_bancos(raiz: Path) -> None:
    """O banco do dono (raiz) e o de cada pessoa (raiz/people/<id>)."""
    raiz = Path(raiz)
    migrar_banco(raiz)
    gente = raiz / "people"
    if gente.is_dir():
        for d in gente.iterdir():
            if d.is_dir():
                migrar_banco(d)


COFRE_RENOMEADAS = {"heimdall-privacidade": "monitor-de-privacidade", "heimdall-digest": "digest", "heimdall-cerebro": "second-brain"}


def migrar_cofre(cofre: Path) -> None:
    """Subpastas do cofre do Second Brain: heimdall-privacidade para monitor-de-privacidade, heimdall-digest para digest e
    heimdall-cerebro para second-brain (o nome do app Notas). O conteúdo é movido item por item, sem sobrescrever nem apagar nada."""
    for antigo, novo in COFRE_RENOMEADAS.items():
        a = Path(cofre) / antigo
        try:
            if a.is_dir():
                _juntar(a, Path(cofre) / novo)
        except OSError as ex:
            sys.stderr.write(f"studio_pastas: não consegui migrar {a}: {ex}\n")


def brain(raiz: Path = AQUI) -> Path:
    """Cofre do Second Brain (notas em Markdown e áudios). Era cerebro/."""
    return migrar(raiz, "cerebro", "brain")


def finance_inbox(base: Path) -> Path:
    """Pasta onde se soltam extratos e faturas, dentro da pasta de dados do Finance. Era entrada/."""
    return migrar(Path(base), "entrada", "inbox")


def finance_sheets(base: Path) -> Path:
    """Pasta onde se soltam planilhas, dentro da pasta de dados do Finance. Era entrada_planilhas/."""
    return migrar(Path(base), "entrada_planilhas", "sheets")


def finance_imported(inbox: Path) -> Path:
    """Arquivos do Finance já importados, dentro de finance/inbox. Era importados/."""
    return migrar(Path(inbox), "importados", "imported")


def finance_review(inbox: Path) -> Path:
    """Arquivos do Finance que pedem conferência, dentro de finance/inbox. Era revisar/."""
    return migrar(Path(inbox), "revisar", "review")


def db_copies(raiz: Path = AQUI) -> Path:
    """Cópia diária do banco (7 últimas). Era db/copias/."""
    return migrar(db(raiz), "copias", "copies")


def db_mailbox(raiz: Path = AQUI) -> Path:
    """Cópia local do que veio da caixa na nuvem. Era db/caixa_recebidos/."""
    return migrar(db(raiz), "caixa_recebidos", "mailbox")


def db_alerts(raiz: Path = AQUI) -> Path:
    """Avisos para o app do Mac. Era db/avisos_mac/."""
    return migrar(db(raiz), "avisos_mac", "alerts")


def _juntar(origem: Path, destino: Path) -> None:
    """Move para `destino` o que está em `origem` e ainda não existe lá, item por item. Nunca sobrescreve nem apaga:
    o que existir nos dois lugares fica em `origem`; a pasta só sai se ficar vazia."""
    destino.mkdir(parents=True, exist_ok=True)
    # Os arquivos auxiliares do SQLite (-wal, -shm, -journal) vão antes do banco: assim, quando o banco aparece no lugar novo,
    # as transações dele já estão lá. O que existir nos dois lugares fica na pasta antiga e é anotado no log, para conferência.
    auxiliar = lambda p: p.name.endswith(("-wal", "-shm", "-journal"))  # noqa: E731
    for item in sorted(origem.iterdir(), key=lambda p: (not auxiliar(p), p.name)):
        alvo = destino / item.name
        try:
            if item.is_symlink():
                continue
            if not alvo.exists():
                os.rename(item, alvo)
            elif item.is_dir() and alvo.is_dir():
                _juntar(item, alvo)
            else:
                sys.stderr.write(f"studio_pastas: {item} não foi movido porque {alvo} já existe; os dois foram mantidos\n")
        except OSError as ex:
            sys.stderr.write(f"studio_pastas: não consegui mover {item}: {ex}\n")
    try:
        origem.rmdir()   # só funciona se estiver vazia
    except OSError:
        pass


def people(base_db: Path) -> Path:
    """Pasta dos dados de cada pessoa, dentro da pasta de dados do dono: <base_db>/people/. Era <base_db>/pessoas/.
    Se só a antiga existir, é renomeada (a permissão 0700 vai junto). Se as duas existirem (o Learn gravava em pessoas/ e o banco em people/),
    o conteúdo da antiga é juntado ao da nova, pessoa por pessoa, sem sobrescrever nem apagar nada."""
    base_db = Path(base_db)
    n = migrar(base_db, "pessoas", "people")
    a = base_db / "pessoas"
    if n != a and a.is_dir() and not a.is_symlink():
        _juntar(a, n)
    try:
        os.chmod(n, 0o700) if n.is_dir() else None
    except OSError:
        pass
    return n


def db_people(raiz: Path = AQUI) -> Path:
    """Banco de cada pessoa (permissão 0700 preservada: é o mesmo diretório). Era db/pessoas/."""
    return people(db(raiz))


def health(raiz: Path = AQUI, db_dir: Path = None) -> Path:
    """Pasta própria da Saúde para soltar exames, receitas e encaminhamentos (inbox), com archive e review.
    Os documentos ficavam em db/documentos/: se só ela existir, é movida para health/ (mesmo diretório, nada é copiado nem apagado)."""
    raiz = Path(raiz)
    novo = raiz / "health"
    antigo = (Path(db_dir) if db_dir else db(raiz)) / "documentos"
    if antigo.exists() and not novo.exists():
        try:
            os.rename(antigo, novo)
        except OSError:
            return antigo
    return novo


def health_inbox(base: Path) -> Path:
    return migrar(Path(base), "entrada", "inbox")


def health_archive(base: Path) -> Path:
    return migrar(Path(base), "arquivados", "archive")


def health_review(base: Path) -> Path:
    return migrar(Path(base), "revisar", "review")

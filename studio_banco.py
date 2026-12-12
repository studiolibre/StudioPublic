#!/usr/bin/env python3
"""Banco de dados pessoal do StudioLibre (SQLite, só biblioteca padrão).

Guarda no Mac, fora do n8n e fora do Git, o histórico que hoje se perde ou fica preso nos fluxos:
saúde por dia, menções dos diários oficiais e análises do Second Brain. O agente (studio_agente.py)
expõe isto em /banco/*; o n8n grava, e o chat e os painéis futuros consultam.

Arquivo: STUDIO_DB_DIR/studiolibre.db (padrão: ./db/studiolibre.db). Cópia diária em db/copies (7 últimas).
Leitura livre só por SELECT (consulta_sql): conexão somente leitura + autorizador que recusa qualquer outra coisa.
"""
import contextlib
import contextvars
import studio_pastas
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
import studio_home

PROJECT_DIR = Path(__file__).resolve().parent
DB_DIR = Path(os.environ.get("STUDIO_DB_DIR", str(studio_pastas.db(studio_home.home())))).expanduser()
studio_pastas.migrar_bancos(DB_DIR)   # heimdall.db vira studiolibre.db (com cópia de segurança) antes de qualquer uso
DB_PATH = DB_DIR / studio_pastas.NOME_BANCO
_RAIZ = DB_DIR   # a pasta de base não muda, mesmo quando banco.pessoa() troca DB_DIR
_trava = threading.Lock()

ESQUEMA = """
CREATE TABLE IF NOT EXISTS saude_diaria (
    dia TEXT NOT NULL,              -- AAAA-MM-DD
    metrica TEXT NOT NULL,          -- passos, fc_repouso, hrv, sono_total, x:<nome> ...
    valor REAL NOT NULL,
    unidade TEXT NOT NULL DEFAULT '',
    atualizado TEXT NOT NULL,
    PRIMARY KEY (dia, metrica)
);
CREATE INDEX IF NOT EXISTS ix_saude_metrica ON saude_diaria (metrica, dia);

CREATE TABLE IF NOT EXISTS saude_resumos (
    dia TEXT PRIMARY KEY,
    titulo TEXT NOT NULL DEFAULT '',
    texto TEXT NOT NULL,
    atualizado TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS diarios (
    id TEXT PRIMARY KEY,            -- fonte|id-ou-url, em minúsculas
    fonte TEXT NOT NULL,            -- municipal, federal, estadual, justica
    data TEXT NOT NULL DEFAULT '',
    titulo TEXT NOT NULL DEFAULT '',
    nome TEXT NOT NULL DEFAULT '',  -- o termo pesquisado
    trecho TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    visto_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_diarios_data ON diarios (data);

CREATE TABLE IF NOT EXISTS emails (
    id TEXT PRIMARY KEY,            -- Message-ID
    data TEXT NOT NULL DEFAULT '',
    remetente TEXT NOT NULL DEFAULT '',
    dominio TEXT NOT NULL DEFAULT '',
    assunto TEXT NOT NULL DEFAULT '',
    classe TEXT NOT NULL DEFAULT '',        -- oficial, suspeito, nao_oficial
    servico TEXT NOT NULL DEFAULT '',
    motivo TEXT NOT NULL DEFAULT '',
    urgencia TEXT NOT NULL DEFAULT '',
    prazo TEXT NOT NULL DEFAULT '',
    visto_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_emails_classe ON emails (classe, visto_em);

CREATE TABLE IF NOT EXISTS estudos (
    id TEXT PRIMARY KEY,
    dia TEXT NOT NULL,
    hora TEXT NOT NULL DEFAULT '',
    tema TEXT NOT NULL DEFAULT '',
    livro TEXT NOT NULL DEFAULT '',
    conceito TEXT NOT NULL DEFAULT '',
    pergunta TEXT NOT NULL DEFAULT '',
    resposta TEXT NOT NULL DEFAULT '',
    artigos TEXT NOT NULL DEFAULT '[]',     -- JSON: [{titulo, url}]
    atualizado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_estudos_tema ON estudos (tema, dia);

CREATE TABLE IF NOT EXISTS privacidade (
    id TEXT PRIMARY KEY,
    data TEXT NOT NULL DEFAULT '',
    host TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    titulo TEXT NOT NULL DEFAULT '',
    tipo TEXT NOT NULL DEFAULT '',
    classe TEXT NOT NULL DEFAULT '',        -- confirmado, provavel
    risco TEXT NOT NULL DEFAULT '',         -- nenhum, baixo, medio, alto
    resumo TEXT NOT NULL DEFAULT '',
    dados TEXT NOT NULL DEFAULT '[]',       -- JSON: dados pessoais visíveis
    acao TEXT NOT NULL DEFAULT '',
    visto_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_privacidade_data ON privacidade (data);

CREATE TABLE IF NOT EXISTS avisos (
    id TEXT PRIMARY KEY,
    quando TEXT NOT NULL,
    slot TEXT NOT NULL DEFAULT '',          -- manha1, manha2, manha3, direto...
    titulo TEXT NOT NULL DEFAULT '',
    linha TEXT NOT NULL DEFAULT '',
    urgente INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_avisos_quando ON avisos (quando);

CREATE TABLE IF NOT EXISTS triagem (
    id TEXT PRIMARY KEY,            -- resumo legível + hash do identificador de origem
    criado TEXT NOT NULL,           -- AAAA-MM-DDTHH:MM:SSZ (UTC)
    fonte TEXT NOT NULL DEFAULT '', -- justica, saude, email, privacidade, diarios
    nivel TEXT NOT NULL DEFAULT 'alto',     -- critico, alto, medio (como o StudioLibre classificou)
    titulo TEXT NOT NULL DEFAULT '',
    resumo TEXT NOT NULL DEFAULT '',
    estado TEXT NOT NULL DEFAULT 'pendente',        -- pendente, concluida, descartada
    prioridade_usuario TEXT NOT NULL DEFAULT '',    -- alta, media, baixa, nenhuma, apagada: como você deixou o lembrete
    decidido_em TEXT NOT NULL DEFAULT '',
    adiado_ate TEXT NOT NULL DEFAULT '',
    lembrete INTEGER NOT NULL DEFAULT 1,            -- 1 = o lembrete já existe no app Lembretes; 0 = ainda falta criar
    avisos INTEGER NOT NULL DEFAULT 0,
    ultimo_aviso TEXT NOT NULL DEFAULT '',
    atualizado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_triagem_estado ON triagem (estado, criado);

CREATE TABLE IF NOT EXISTS miner_config (
    chave TEXT PRIMARY KEY,         -- ex.: inicio (área inicial do Studio Miner)
    valor TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS noticias (
    id TEXT PRIMARY KEY,            -- hash do link sem rastreadores
    fonte TEXT NOT NULL DEFAULT '',
    categoria TEXT NOT NULL DEFAULT '',
    idioma TEXT NOT NULL DEFAULT 'pt',
    titulo TEXT NOT NULL,           -- como aparece no site (em português; traduzido por IA se a fonte for em inglês)
    titulo_original TEXT NOT NULL DEFAULT '',
    titulo_traduzido INTEGER NOT NULL DEFAULT 0,
    link TEXT NOT NULL,
    publicado TEXT NOT NULL,        -- AAAA-MM-DDTHH:MM:SSZ (UTC)
    trecho TEXT NOT NULL DEFAULT '',        -- texto que veio no feed, sem HTML
    resumo TEXT NOT NULL DEFAULT '',        -- resumo feito por IA
    resumo_base TEXT NOT NULL DEFAULT '',   -- materia (leu a matéria), trecho (só o trecho do feed) ou vazio (ainda sem resumo)
    tentativas INTEGER NOT NULL DEFAULT 0,
    coletado TEXT NOT NULL          -- AAAA-MM-DDTHH:MM:SSZ (UTC)
);
CREATE INDEX IF NOT EXISTS ix_noticias_publicado ON noticias (publicado);
CREATE INDEX IF NOT EXISTS ix_noticias_categoria ON noticias (categoria, publicado);

CREATE TABLE IF NOT EXISTS analises (
    nota_id TEXT PRIMARY KEY,       -- id da nota no app Notas
    titulo TEXT NOT NULL,
    pasta TEXT NOT NULL DEFAULT '',
    resumo TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',        -- JSON
    conceitos TEXT NOT NULL DEFAULT '[]',   -- JSON
    entidades TEXT NOT NULL DEFAULT '[]',   -- JSON
    conexoes TEXT NOT NULL DEFAULT '[]',    -- JSON: [{titulo, tipo, motivo}]
    lacunas TEXT NOT NULL DEFAULT '[]',     -- JSON
    perguntas TEXT NOT NULL DEFAULT '[]',   -- JSON
    atualizado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS treinos (
    id TEXT PRIMARY KEY,            -- id do app (Health Auto Export) ou tipo|início quando vem do arquivo de exportação
    dia TEXT NOT NULL,              -- AAAA-MM-DD do início, no horário local do treino
    inicio TEXT NOT NULL,           -- data e hora com fuso
    fim TEXT NOT NULL DEFAULT '',
    tipo TEXT NOT NULL,             -- Corrida, Caminhada, Ciclismo, Natação, Musculação ...
    tipo_original TEXT NOT NULL DEFAULT '',
    duracao_min REAL,
    local TEXT NOT NULL DEFAULT '', -- interno, externo, piscina ou vazio
    distancia_km REAL,
    energia_kcal REAL,              -- energia ativa
    energia_total_kcal REAL,
    met REAL,
    fc_min REAL, fc_media REAL, fc_max REAL,
    fc_recuperacao REAL,            -- queda de bpm no primeiro minuto depois de parar (quando o relógio mediu)
    subida_m REAL,
    passos REAL,
    velocidade_kmh REAL,
    esforco REAL,                   -- pontuação de esforço da Apple (iOS 18)
    temperatura_c REAL,
    fc_serie TEXT NOT NULL DEFAULT '[]',   -- JSON [[segundos desde o início, bpm], ...] (até 600 pontos)
    rota TEXT NOT NULL DEFAULT '[]',       -- JSON [[lat, lon, altitude], ...] (até 400 pontos; STUDIO_SAUDE_ROTA=0 não guarda)
    fonte TEXT NOT NULL DEFAULT '',
    extra TEXT NOT NULL DEFAULT '{}',
    atualizado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_treinos_dia ON treinos (dia);

CREATE TABLE IF NOT EXISTS ecg (
    id TEXT PRIMARY KEY,
    dia TEXT NOT NULL,
    inicio TEXT NOT NULL,
    classificacao TEXT NOT NULL DEFAULT '',     -- como a Apple classificou, em português
    classificacao_original TEXT NOT NULL DEFAULT '',
    fc_media REAL,                              -- média que o relógio calculou
    freq_hz REAL,
    amostras INTEGER,                           -- quantas leituras de tensão tem a gravação
    duracao_s REAL,
    completo INTEGER NOT NULL DEFAULT 1,        -- 0 = a exportação trouxe só parte das leituras
    sintomas TEXT NOT NULL DEFAULT '',
    picos INTEGER, fc_forma_onda REAL,          -- análise do StudioLibre sobre a forma de onda (não é diagnóstico)
    rr_medio_ms REAL, sdnn_ms REAL, rmssd_ms REAL, pnn50 REAL, cv_rr REAL,
    qualidade TEXT NOT NULL DEFAULT '',         -- boa, regular ou ruim (confiança da detecção dos batimentos)
    fonte TEXT NOT NULL DEFAULT '',
    atualizado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ecg_dia ON ecg (dia);

CREATE TABLE IF NOT EXISTS ecg_ondas (
    ecg_id TEXT PRIMARY KEY,
    freq_hz REAL NOT NULL,
    amostras BLOB NOT NULL,         -- microvolts em inteiros de 16 bits (little-endian), comprimidos com zlib
    atualizado TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS fc_hora (
    dia TEXT NOT NULL,
    hora INTEGER NOT NULL,          -- 0 a 23, horário local
    fc_min REAL, fc_media REAL, fc_max REAL,
    leituras INTEGER NOT NULL DEFAULT 0,
    atualizado TEXT NOT NULL,
    PRIMARY KEY (dia, hora)
);

CREATE TABLE IF NOT EXISTS saude_eventos (
    id TEXT PRIMARY KEY,
    tipo TEXT NOT NULL,             -- sintoma, humor, medicamento, aviso_fc, ciclo
    dia TEXT NOT NULL,
    inicio TEXT NOT NULL,
    titulo TEXT NOT NULL DEFAULT '',
    valor REAL,                     -- humor: de -1 (muito desagradável) a 1 (muito agradável); medicamento: dose
    texto TEXT NOT NULL DEFAULT '', -- gravidade, situação, marcadores...
    extra TEXT NOT NULL DEFAULT '{}',
    atualizado TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_eventos_tipo ON saude_eventos (tipo, dia);

CREATE TABLE IF NOT EXISTS documentos_saude (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hash TEXT NOT NULL UNIQUE,      -- SHA-256 do arquivo: o mesmo documento nunca entra duas vezes
    tipo TEXT NOT NULL DEFAULT 'outro',     -- exame, receita, encaminhamento, outro
    arquivo TEXT NOT NULL DEFAULT '',       -- nome original do arquivo
    dia TEXT NOT NULL DEFAULT '',           -- data do documento (coleta do exame, receita ou encaminhamento)
    emissor TEXT NOT NULL DEFAULT '',       -- laboratório, clínica ou médico
    solicitante TEXT NOT NULL DEFAULT '',
    origem TEXT NOT NULL DEFAULT '',        -- pasta ou iphone
    estado TEXT NOT NULL DEFAULT 'pendente',        -- pendente (aguarda a sua conferência), confirmado, descartado
    extraido TEXT NOT NULL DEFAULT '{}',    -- JSON com o que foi lido; só enquanto pendente
    avisos TEXT NOT NULL DEFAULT '[]',      -- JSON: dúvidas da leitura
    criado TEXT NOT NULL,
    atualizado TEXT NOT NULL,
    confirmado_em TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_documentos_estado ON documentos_saude (estado, dia);

CREATE TABLE IF NOT EXISTS exames_resultados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL,              -- data da coleta
    chave TEXT NOT NULL,            -- nome canônico (vitamina_d, hemoglobina...); fora do catálogo vira o nome sem acento
    nome TEXT NOT NULL,             -- como o StudioLibre chama o exame
    nome_original TEXT NOT NULL DEFAULT '',     -- como aparece no documento
    grupo TEXT NOT NULL DEFAULT '', -- Hemograma, Vitaminas, Lipídios...
    valor REAL,
    valor_texto TEXT NOT NULL DEFAULT '',       -- exatamente como está no documento
    comparador TEXT NOT NULL DEFAULT '',        -- '<' ou '>' quando o laboratório informa "menor que" ou "maior que"
    unidade TEXT NOT NULL DEFAULT '',
    ref_texto TEXT NOT NULL DEFAULT '',         -- referência do laboratório, como está no documento
    ref_min REAL, ref_max REAL,                 -- só quando a referência tem uma única faixa clara
    sinal TEXT NOT NULL DEFAULT '', -- abaixo, dentro, acima ou vazio (sem faixa clara para comparar)
    catalogado INTEGER NOT NULL DEFAULT 0,      -- 1 = o nome está no catálogo do StudioLibre
    fonte TEXT NOT NULL DEFAULT '', -- regra, modelo ou ambos (quem leu a linha)
    ordem INTEGER NOT NULL DEFAULT 0,
    UNIQUE (documento_id, chave, ordem)
);
CREATE INDEX IF NOT EXISTS ix_exames_chave ON exames_resultados (chave, dia);
CREATE INDEX IF NOT EXISTS ix_exames_dia ON exames_resultados (dia);

CREATE TABLE IF NOT EXISTS receitas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',
    medicamento TEXT NOT NULL,
    dose TEXT NOT NULL DEFAULT '',
    posologia TEXT NOT NULL DEFAULT '',
    duracao TEXT NOT NULL DEFAULT '',
    prescritor TEXT NOT NULL DEFAULT '',
    validade TEXT NOT NULL DEFAULT '',          -- AAAA-MM-DD, quando a receita informa ou dá para calcular
    quantidade TEXT NOT NULL DEFAULT '',        -- como está na receita (2 embalagens de 30 comprimidos)
    UNIQUE (documento_id, medicamento, dose)
);
CREATE INDEX IF NOT EXISTS ix_receitas_dia ON receitas (dia);

CREATE TABLE IF NOT EXISTS encaminhamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',
    especialidade TEXT NOT NULL,
    motivo TEXT NOT NULL DEFAULT '',
    prescritor TEXT NOT NULL DEFAULT '',
    validade TEXT NOT NULL DEFAULT '',
    cid TEXT NOT NULL DEFAULT '',               -- CID-10 como está no documento, quando há
    UNIQUE (documento_id, especialidade)
);
CREATE INDEX IF NOT EXISTS ix_encaminhamentos_dia ON encaminhamentos (dia);

CREATE TABLE IF NOT EXISTS consultas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL DEFAULT 0,    -- 0 quando cadastrada à mão
    dia TEXT NOT NULL,
    hora TEXT NOT NULL DEFAULT '',              -- HH:MM
    medico TEXT NOT NULL DEFAULT '',
    especialidade TEXT NOT NULL DEFAULT '',
    local TEXT NOT NULL DEFAULT '',
    UNIQUE (dia, hora, medico, especialidade)
);
CREATE INDEX IF NOT EXISTS ix_consultas_dia ON consultas (dia);

CREATE TABLE IF NOT EXISTS atestados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',               -- data do atestado
    inicio TEXT NOT NULL DEFAULT '',            -- primeiro dia de afastamento, quando o documento informa
    fim TEXT NOT NULL DEFAULT '',               -- último dia (informado ou calculado a partir dos dias)
    dias INTEGER,                               -- dias de afastamento ou repouso
    cid TEXT NOT NULL DEFAULT '',               -- código CID-10 como está no documento (M23, F32.1...)
    cid_texto TEXT NOT NULL DEFAULT '',         -- descrição que o próprio documento traz junto do código, se houver
    medico TEXT NOT NULL DEFAULT '',
    observacao TEXT NOT NULL DEFAULT '',
    UNIQUE (documento_id, cid, inicio)
);
CREATE INDEX IF NOT EXISTS ix_atestados_dia ON atestados (dia);

CREATE TABLE IF NOT EXISTS laudos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',
    modalidade TEXT NOT NULL DEFAULT '',        -- ultrassonografia, ressonância magnética, radiografia, tomografia, ecocardiograma...
    titulo TEXT NOT NULL DEFAULT '',            -- nome do exame como está no laudo (por exemplo: Ressonância magnética do joelho direito)
    conclusao TEXT NOT NULL DEFAULT '',         -- conclusão ou impressão diagnóstica, copiada do laudo
    achados TEXT NOT NULL DEFAULT '',           -- a análise ou os achados, copiados do laudo (laudos sem conclusão escrita)
    medico TEXT NOT NULL DEFAULT '',
    UNIQUE (documento_id, titulo)
);
CREATE INDEX IF NOT EXISTS ix_laudos_dia ON laudos (dia);

CREATE TABLE IF NOT EXISTS pedidos_exame (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',
    exame TEXT NOT NULL,                        -- como está no pedido (Hemograma completo, Ferritina...)
    tuss TEXT NOT NULL DEFAULT '',              -- código TUSS do procedimento, quando o pedido traz
    medico TEXT NOT NULL DEFAULT '',
    UNIQUE (documento_id, exame)
);
CREATE INDEX IF NOT EXISTS ix_pedidos_dia ON pedidos_exame (dia);

CREATE TABLE IF NOT EXISTS perfil_clinico (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL,                         -- condicao, cirurgia, alergia, convenio, medico, outro
    texto TEXT NOT NULL,                        -- como o usuário escreveu
    desde TEXT NOT NULL DEFAULT '',             -- AAAA-MM-DD ou AAAA, quando o usuário informa
    fonte TEXT NOT NULL DEFAULT 'usuario',
    criado TEXT NOT NULL DEFAULT '',
    UNIQUE (tipo, texto)
);

CREATE TABLE IF NOT EXISTS perfil_ajustes (
    chave TEXT PRIMARY KEY,                     -- perfil_concluido (data em que a pessoa concluiu) ou perfil_adiado (data até a qual o convite não volta)
    valor TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS perguntas_saude (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pergunta TEXT NOT NULL,
    resposta TEXT NOT NULL DEFAULT '',
    avisos TEXT NOT NULL DEFAULT '',
    criado TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sugestoes_saude (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chave TEXT NOT NULL UNIQUE,                 -- a mesma sugestão nunca aparece duas vezes, nem depois de recusada
    tipo TEXT NOT NULL,                         -- consulta, exame, pergunta
    titulo TEXT NOT NULL,
    motivo TEXT NOT NULL DEFAULT '',
    quando TEXT NOT NULL DEFAULT '',            -- AAAA-MM-DD sugerido para agir
    base TEXT NOT NULL DEFAULT '[]',            -- ids dos documentos de onde veio
    origem TEXT NOT NULL DEFAULT 'regra',       -- regra ou modelo
    estado TEXT NOT NULL DEFAULT 'aberta',      -- aberta, aceita, recusada, adiada, respondida
    resposta TEXT NOT NULL DEFAULT '',
    criado TEXT NOT NULL DEFAULT '',
    atualizado TEXT NOT NULL DEFAULT '',
    compromisso TEXT NOT NULL DEFAULT '',       -- AAAA-MM-DD quando a sugestão é um compromisso de data fixa (vira evento no Calendário)
    acao TEXT NOT NULL DEFAULT ''               -- nome curto da ação, para o título da agenda (sem remédio nem CID)
);

CREATE TABLE IF NOT EXISTS alimentacao_diaria (
    dia TEXT NOT NULL,                          -- AAAA-MM-DD
    grupo TEXT NOT NULL,                        -- frutas, legumes, integrais, agua (ver studio_alimentacao.GRUPOS)
    porcoes INTEGER NOT NULL DEFAULT 0,         -- porções (copos de 250 mL no caso da água) que a própria pessoa registrou
    atualizado TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (dia, grupo)
);

CREATE TABLE IF NOT EXISTS ciclo_menstrual (
    dia TEXT PRIMARY KEY,                       -- AAAA-MM-DD com fluxo
    fluxo INTEGER NOT NULL DEFAULT 2,           -- 1 leve, 2 moderado, 3 intenso
    atualizado TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sintomas_registro (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dia TEXT NOT NULL,                          -- AAAA-MM-DD
    chave TEXT NOT NULL,
    sintoma TEXT NOT NULL,
    intensidade INTEGER NOT NULL DEFAULT 2,     -- 1 leve, 2 moderada, 3 forte
    atualizado TEXT NOT NULL DEFAULT '',
    UNIQUE (dia, chave)
);

CREATE TABLE IF NOT EXISTS remedios_manuais (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,                         -- remédio que a pessoa toma sem receita registrada, cadastrado por ela
    chave TEXT NOT NULL UNIQUE,
    criado TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS remedios_tomados (
    dia TEXT NOT NULL,                          -- AAAA-MM-DD
    chave TEXT NOT NULL,                        -- ver studio_remedios._chave
    nome TEXT NOT NULL DEFAULT '',
    atualizado TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (dia, chave)
);

CREATE TABLE IF NOT EXISTS remedios_doses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dia TEXT NOT NULL,                          -- AAAA-MM-DD
    chave TEXT NOT NULL,                        -- ver studio_remedios._chave
    nome TEXT NOT NULL DEFAULT '',
    hora TEXT NOT NULL DEFAULT '',              -- HH:MM em que a pessoa registrou a dose (vazio em registro de dia anterior)
    criado TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_remedios_doses_dia ON remedios_doses (dia, chave);

CREATE TABLE IF NOT EXISTS humor_diario (
    dia TEXT PRIMARY KEY,                       -- AAAA-MM-DD
    nivel INTEGER NOT NULL,                     -- 1 (muito baixo) a 5 (muito bom), registrado pela própria pessoa
    atualizado TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS humor_leituras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dia TEXT NOT NULL,                          -- AAAA-MM-DD
    nivel INTEGER NOT NULL,                     -- 1 a 5; um dia pode ter várias leituras (manhã, tarde, noite)
    criado TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_humor_leituras_dia ON humor_leituras (dia);

CREATE TABLE IF NOT EXISTS lembretes (
    tipo TEXT NOT NULL,                         -- remedio | humor (ver studio_lembretes.TIPOS)
    alvo TEXT NOT NULL DEFAULT '',              -- chave do remédio; vazio nos tipos gerais
    ativo INTEGER NOT NULL DEFAULT 0,
    horarios TEXT NOT NULL DEFAULT '',          -- HH:MM separados por vírgula
    dias TEXT NOT NULL DEFAULT '0123456',       -- dias da semana (0 segunda a 6 domingo)
    mostrar_nome INTEGER NOT NULL DEFAULT 1,    -- mostrar o nome do remédio na notificação
    atualizado TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (tipo, alvo)
);

CREATE TABLE IF NOT EXISTS agenda_saude (
    chave TEXT PRIMARY KEY,                     -- tipo|origem|dia: o mesmo item nunca vira dois eventos
    tipo TEXT NOT NULL,                         -- consulta, renovacao_receita (ver studio_agenda.DESTINOS)
    dia TEXT NOT NULL,
    titulo TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendente',    -- pendente (ainda não chegou ao Calendário) ou feito
    detalhe TEXT NOT NULL DEFAULT '',
    atualizado TEXT NOT NULL
);
"""

# tabela -> (colunas graváveis, chave primária). Nada fora desta lista é aceito.
TABELAS = {
    "saude_diaria": (["dia", "metrica", "valor", "unidade"], ["dia", "metrica"]),
    "saude_resumos": (["dia", "titulo", "texto"], ["dia"]),
    "diarios": (["id", "fonte", "data", "titulo", "nome", "trecho", "url"], ["id"]),
    "emails": (["id", "data", "remetente", "dominio", "assunto", "classe", "servico", "motivo", "urgencia", "prazo"], ["id"]),
    "estudos": (["id", "dia", "hora", "tema", "livro", "conceito", "pergunta", "resposta", "artigos"], ["id"]),
    "privacidade": (["id", "data", "host", "url", "titulo", "tipo", "classe", "risco", "resumo", "dados", "acao"], ["id"]),
    "avisos": (["id", "quando", "slot", "titulo", "linha", "urgente"], ["id"]),
    "analises": (["nota_id", "titulo", "pasta", "resumo", "tags", "conceitos", "entidades", "conexoes", "lacunas", "perguntas"], ["nota_id"]),
}
_JSON_COLS = {"tags", "conceitos", "entidades", "conexoes", "lacunas", "perguntas", "artigos", "dados"}
# coluna de data de gravação de cada tabela (None = a tabela já traz a sua). visto_em guarda a 1ª vez; atualizado, a última.
_CARIMBO = {"saude_diaria": "atualizado", "saude_resumos": "atualizado", "analises": "atualizado", "estudos": "atualizado",
            "diarios": "visto_em", "emails": "visto_em", "privacidade": "visto_em", "avisos": None}
_TEXTO_MAX = 8000
_DATA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


_NOME_PESSOA = re.compile(r"^[a-z0-9-]{1,32}$")
_troca = threading.RLock()


def nome_de_pessoa_valido(nome: str) -> bool:
    return bool(_NOME_PESSOA.match(nome or ""))


def pasta_pessoas() -> Path:
    """Pasta que guarda os bancos das pessoas (db/people/)."""
    return studio_pastas.people(_RAIZ)


def pasta_da_pessoa(nome: str) -> Path:
    """Pasta do banco de uma pessoa (db/people/<nome>/). Só a-z, 0-9 e hífen: nada de ../."""
    if not _NOME_PESSOA.match(nome or ""):
        raise ValueError("nome de pessoa inválido")
    return studio_pastas.people(_RAIZ) / nome


@contextlib.contextmanager
def pessoa(nome: str, padrao: str = ""):
    """Dentro do bloco, TODO o módulo (e quem usa banco.DB_PATH) trabalha no banco da pessoa: db/people/<nome>/studiolibre.db, com cópia diária própria.
    Se `nome` for o do dono (`padrao`) ou vazio, nada muda e vale o banco de sempre. Troca variáveis do módulo: use só em processo próprio
    (o studio mailbox pull), nunca dentro do agente, que atende vários pedidos ao mesmo tempo."""
    global DB_DIR, DB_PATH
    if not nome or nome == padrao:
        yield
        return
    destino = pasta_da_pessoa(nome)
    with _troca:
        antes = (DB_DIR, DB_PATH)
        destino.mkdir(parents=True, exist_ok=True)
        os.chmod(destino, 0o700)
        DB_DIR, DB_PATH = destino, destino / studio_pastas.NOME_BANCO
        try:
            yield
        finally:
            DB_DIR, DB_PATH = antes


_PESSOA_DIR = contextvars.ContextVar("studio_pessoa_dir", default=None)


def pasta_em_uso() -> Path:
    """Pasta do banco em uso: a da pessoa dentro de da_pessoa() (só neste pedido), senão DB_DIR."""
    return _PESSOA_DIR.get() or DB_DIR


def caminho() -> Path:
    """Arquivo do banco em uso (o da pessoa dentro de da_pessoa(), senão DB_PATH)."""
    d = _PESSOA_DIR.get()
    return (d / studio_pastas.NOME_BANCO) if d else DB_PATH


@contextlib.contextmanager
def da_pessoa(nome: str, padrao: str = "dono"):
    """Como pessoa(), mas seguro para servidor com vários pedidos ao mesmo tempo: a troca vale só para o pedido (thread) que a fez, sem mexer nas
    variáveis do módulo. Nome vazio, igual a `padrao` ou "dono" usa o banco do dono. Nome fora do padrão a-z, 0-9 e hífen levanta ValueError."""
    if not nome or nome in (padrao, "dono"):
        yield
        return
    destino = pasta_da_pessoa(nome)
    destino.mkdir(parents=True, exist_ok=True)
    os.chmod(destino, 0o700)
    marca = _PESSOA_DIR.set(destino)
    try:
        yield
    finally:
        _PESSOA_DIR.reset(marca)


def _agora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def conectar(somente_leitura: bool = False) -> sqlite3.Connection:
    if somente_leitura:
        con = sqlite3.connect(f"file:{caminho()}?mode=ro", uri=True, timeout=10)
    else:
        pasta_em_uso().mkdir(parents=True, exist_ok=True)
        studio_pastas.migrar_banco(pasta_em_uso())   # banco restaurado ou copiado com o nome antigo
        con = sqlite3.connect(caminho(), timeout=10)
        con.execute("PRAGMA journal_mode=WAL")
    con.row_factory = sqlite3.Row
    return con


def iniciar() -> None:
    """Cria o arquivo e as tabelas se faltarem; faz a cópia diária."""
    with _trava:
        con = conectar()
        try:
            con.executescript(ESQUEMA)
            for tabela, coluna in (("receitas", "quantidade"), ("encaminhamentos", "cid"), ("laudos", "achados"), ("sugestoes_saude", "compromisso"), ("sugestoes_saude", "acao")):     # bancos criados antes destas colunas
                if coluna not in [r[1] for r in con.execute(f"PRAGMA table_info({tabela})")]:
                    con.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} TEXT NOT NULL DEFAULT ''")
            for coluna in ("tipo", "dose", "frequencia"):     # remédio cadastrado à mão: tipo, dose e frequência
                if coluna not in [r[1] for r in con.execute("PRAGMA table_info(remedios_manuais)")]:
                    con.execute(f"ALTER TABLE remedios_manuais ADD COLUMN {coluna} TEXT NOT NULL DEFAULT ''")
            if "lembrete" not in [r[1] for r in con.execute("PRAGMA table_info(triagem)")]:   # bancos criados antes desta coluna
                con.execute("ALTER TABLE triagem ADD COLUMN lembrete INTEGER NOT NULL DEFAULT 1")
            con.commit()
        finally:
            con.close()
    _copia_diaria()


def _copia_diaria() -> None:
    destino = studio_pastas.migrar(pasta_em_uso(), "copias", "copies")
    try:
        destino.mkdir(parents=True, exist_ok=True)
        hoje = destino / f"studiolibre-{datetime.now():%Y-%m-%d}.db"
        if hoje.exists():
            return
        origem = conectar()
        try:
            copia = sqlite3.connect(hoje)
            try:
                origem.backup(copia)
            finally:
                copia.close()
        finally:
            origem.close()
        antigas = sorted(destino.glob("studiolibre-*.db"))[:-7]
        for a in antigas:
            a.unlink()
    except Exception:  # noqa: BLE001 - a cópia nunca pode derrubar o agente
        pass


def _limpa(col: str, v):
    if col in _JSON_COLS:
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                v = [v]
        return json.dumps(v if v is not None else [], ensure_ascii=False)[:_TEXTO_MAX]
    if col == "valor":
        f = float(v)
        if f != f or f in (float("inf"), float("-inf")):
            raise ValueError("valor inválido")
        return f
    s = "" if v is None else str(v)
    if col == "dia" and not _DATA_RE.match(s):
        raise ValueError(f"dia inválido: {s[:20]}")
    return s[:_TEXTO_MAX]


def gravar(tabela: str, registros: list) -> dict:
    """Insere ou atualiza (pela chave primária). Devolve quantos entraram e quantos foram recusados."""
    if tabela not in TABELAS:
        raise ValueError(f"tabela desconhecida: {tabela[:40]}")
    if not isinstance(registros, list):
        raise ValueError("registros deve ser uma lista")
    cols, chave = TABELAS[tabela]
    carimbo = _CARIMBO[tabela]
    todas = cols + ([carimbo] if carimbo else [])
    atualiza = [c for c in todas if c not in chave and c != "visto_em"]
    sql = (f"INSERT INTO {tabela} ({', '.join(todas)}) VALUES ({', '.join('?' * len(todas))}) "
           f"ON CONFLICT ({', '.join(chave)}) DO " + (f"UPDATE SET {', '.join(c + '=excluded.' + c for c in atualiza)}" if atualiza else "NOTHING"))
    linhas, recusados = [], 0
    for r in registros[:5000]:
        try:
            if not isinstance(r, dict) or any(r.get(k) in (None, "") for k in chave):
                raise ValueError("falta a chave")
            if tabela == "saude_diaria" and str(r.get("unidade", "")).strip().lower() in _UNIDADES_KJ:
                r = dict(r, valor=float(r["valor"]) / KJ_POR_KCAL, unidade="kcal")   # energia chega em kJ do Health Auto Export; o banco guarda sempre kcal
            vals = [_limpa(c, r.get(c, "")) if c != "valor" else _limpa(c, r["valor"]) for c in cols]
            linhas.append(vals + ([_agora()] if carimbo else []))
        except (ValueError, TypeError, KeyError):
            recusados += 1
    if not linhas:
        return {"gravados": 0, "recusados": recusados}
    with _trava:
        con = conectar()
        try:
            con.executemany(sql, linhas)
            con.commit()
        finally:
            con.close()
    return {"gravados": len(linhas), "recusados": recusados}


KJ_POR_KCAL = 4.184
_UNIDADES_KJ = ("kj", "kilojoule", "kilojoules")


def normalizar_energia() -> int:
    """Converte para kcal o que ficou gravado em kJ (a energia em repouso chegava em kJ e era lida como kcal). Idempotente: depois da conversão a unidade vira kcal."""
    if not caminho().exists():
        return 0
    with _trava:
        con = conectar()
        try:
            n = con.execute("UPDATE saude_diaria SET valor = valor / ?, unidade = 'kcal' WHERE lower(unidade) IN ('kj', 'kilojoule', 'kilojoules')", (KJ_POR_KCAL,)).rowcount
            con.commit()
            return n
        finally:
            con.close()


def _autorizador(acao, a1, a2, banco, gatilho):
    permitidas = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE)
    return sqlite3.SQLITE_OK if acao in permitidas else sqlite3.SQLITE_DENY


def sem_acento(texto) -> str:
    """Minúsculas e sem acento; também disponível dentro do SQL como sem_acento(coluna)."""
    return unicodedata.normalize("NFKD", "" if texto is None else str(texto).lower()).encode("ascii", "ignore").decode()


def consulta_sql(sql: str, limite: int = 200, params: tuple = ()) -> dict:
    """Roda um único SELECT em conexão somente leitura. Qualquer outra coisa é recusada."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", sql) or ";" in sql:
        raise PermissionError("só é permitido um único SELECT")
    limite = max(1, min(int(limite), 1000))
    if not caminho().exists():
        iniciar()
    con = conectar(somente_leitura=True)
    try:
        con.create_function("sem_acento", 1, sem_acento, deterministic=True)
        con.set_authorizer(_autorizador)
        # interrompe consultas lentas (ex.: produto cartesiano)
        t0 = time.time()
        con.set_progress_handler(lambda: 1 if time.time() - t0 > 5 else 0, 10000)
        cur = con.execute(sql, tuple(params))
        linhas = cur.fetchmany(limite + 1)
        colunas = [d[0] for d in cur.description or []]
        cortado = len(linhas) > limite
        return {"colunas": colunas, "linhas": [list(r) for r in linhas[:limite]], "cortado": cortado}
    except sqlite3.DatabaseError as e:
        raise ValueError("consulta recusada ou inválida: " + str(e)[:160]) from e
    finally:
        con.close()


def resumo() -> dict:
    """Contagens e período de cada tabela (para conferir se o banco está recebendo dados)."""
    if not caminho().exists():
        iniciar()
    con = conectar(somente_leitura=True)
    try:
        saida = {}
        saida["saude_diaria"] = dict(zip(("linhas", "dias", "de", "ate", "metricas"), con.execute(
            "SELECT COUNT(*), COUNT(DISTINCT dia), MIN(dia), MAX(dia), COUNT(DISTINCT metrica) FROM saude_diaria").fetchone()))
        saida["saude_resumos"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM saude_resumos").fetchone()))
        saida["diarios"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(data), MAX(data) FROM diarios").fetchone()))
        saida["emails"] = dict(zip(("linhas", "ate"), con.execute("SELECT COUNT(*), MAX(visto_em) FROM emails").fetchone()))
        saida["estudos"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM estudos").fetchone()))
        saida["privacidade"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(data), MAX(data) FROM privacidade").fetchone()))
        saida["avisos"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(quando), MAX(quando) FROM avisos").fetchone()))
        saida["triagem"] = dict(zip(("linhas", "pendentes", "ate"), con.execute(
            "SELECT COUNT(*), COALESCE(SUM(estado = 'pendente'), 0), MAX(criado) FROM triagem").fetchone()))
        saida["analises"] = dict(zip(("linhas", "ate"), con.execute("SELECT COUNT(*), MAX(atualizado) FROM analises").fetchone()))
        saida["noticias"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(publicado), MAX(publicado) FROM noticias").fetchone()))
        saida["treinos"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM treinos").fetchone()))
        saida["ecg"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM ecg").fetchone()))
        saida["fc_hora"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM fc_hora").fetchone()))
        saida["saude_eventos"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM saude_eventos").fetchone()))
        saida["documentos_saude"] = dict(zip(("linhas", "pendentes", "ate"), con.execute(
            "SELECT COUNT(*), COALESCE(SUM(estado = 'pendente'), 0), MAX(dia) FROM documentos_saude").fetchone()))
        saida["exames_resultados"] = dict(zip(("linhas", "exames", "de", "ate"), con.execute(
            "SELECT COUNT(*), COUNT(DISTINCT chave), MIN(dia), MAX(dia) FROM exames_resultados").fetchone()))
        saida["receitas"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM receitas").fetchone()))
        saida["consultas"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM consultas").fetchone()))
        saida["encaminhamentos"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM encaminhamentos").fetchone()))
        saida["atestados"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM atestados").fetchone()))
        saida["laudos"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM laudos").fetchone()))
        saida["perfil_clinico"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(criado), MAX(criado) FROM perfil_clinico").fetchone()))
        saida["sugestoes_saude"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(criado), MAX(criado) FROM sugestoes_saude").fetchone()))
        saida["pedidos_exame"] = dict(zip(("linhas", "de", "ate"), con.execute("SELECT COUNT(*), MIN(dia), MAX(dia) FROM pedidos_exame").fetchone()))
        return saida
    finally:
        con.close()


def tabelas_para_modelo() -> str:
    """Descrição curta do esquema, usada nas ferramentas do chat."""
    return (
        "saude_diaria(dia, metrica, valor, unidade): um valor por métrica por dia. Métricas: passos, energia, fc_repouso, hrv, resp, spo2, "
        "glicose, glicose_min, sono_total, sono_profundo, sono_rem, sono_cama e x:<nome> (qualquer outra métrica do Apple Saúde). "
        "Sono em minutos.\n"
        "saude_resumos(dia, titulo, texto): o resumo de saúde escrito de cada dia.\n"
        "diarios(id, fonte, data, titulo, nome, trecho, url, visto_em): menções ao seu nome nos diários oficiais; fonte: municipal, federal, estadual, justica.\n"
        "emails(id, data, remetente, dominio, assunto, classe, servico, motivo, urgencia, prazo, visto_em): e-mails de serviços públicos vistos pelo vigia (sem o corpo); "
        "classe: oficial, suspeito (possível golpe) ou nao_oficial.\n"
        "estudos(id, dia, hora, tema, livro, conceito, pergunta, resposta, artigos, atualizado): cada estudo dos livros (6h, 13h e 20h); artigos é JSON.\n"
        "privacidade(id, data, host, url, titulo, tipo, classe, risco, resumo, dados, acao, visto_em): achados do monitor de privacidade; risco: nenhum, baixo, medio, alto.\n"
        "avisos(id, quando, slot, titulo, linha, urgente): cada aviso de rotina que passou pelo resumo agrupado.\n"
        "analises(nota_id, titulo, pasta, resumo, tags, conceitos, entidades, conexoes, lacunas, perguntas, atualizado): análise do Second Brain de cada nota; "
        "as colunas de lista são JSON.\n"
        "noticias(id, fonte, categoria, idioma, titulo, titulo_original, titulo_traduzido, link, publicado, trecho, resumo, resumo_base, coletado): "
        "notícias dos últimos 30 dias coletadas de 30 em 30 minutos (publicado e coletado em UTC); resumo é feito por IA; resumo_base: materia, trecho ou vazio.\n"
        "treinos(id, dia, inicio, fim, tipo, duracao_min, local, distancia_km, energia_kcal, energia_total_kcal, met, fc_min, fc_media, fc_max, fc_recuperacao, "
        "subida_m, passos, velocidade_kmh, esforco, temperatura_c, fonte): cada treino do Apple Saúde (fc_serie e rota são JSON longos; evite pedir).\n"
        "ecg(id, dia, inicio, classificacao, fc_media, freq_hz, amostras, duracao_s, sintomas, picos, rr_medio_ms, sdnn_ms, rmssd_ms, pnn50, cv_rr, qualidade): "
        "cada ECG do Apple Watch; classificacao é a da Apple (ritmo sinusal, fibrilação atrial, inconclusivo...); as medidas de batimento são do StudioLibre, não diagnóstico.\n"
        "fc_hora(dia, hora, fc_min, fc_media, fc_max, leituras): frequência cardíaca por hora do dia.\n"
        "saude_eventos(id, tipo, dia, inicio, titulo, valor, texto): sintomas, humor (valor de -1 a 1), medicamentos, avisos de frequência cardíaca e ciclo.\n"
        "documentos_saude(id, tipo, arquivo, dia, emissor, solicitante, origem, estado, avisos): exames, receitas, encaminhamentos, atestados e laudos enviados pelo usuário; "
        "estado: pendente (aguarda conferência), confirmado ou descartado. Só os confirmados têm dados nas tabelas abaixo.\n"
        "exames_resultados(documento_id, dia, chave, nome, nome_original, grupo, valor, valor_texto, comparador, unidade, ref_texto, ref_min, ref_max, sinal, fonte): "
        "cada resultado de exame de sangue ou laboratório (chave canônica: vitamina_d, hemoglobina, glicemia_jejum...); sinal: abaixo, dentro, acima ou vazio; "
        "ref_texto é a referência do laboratório como está no documento.\n"
        "receitas(documento_id, dia, medicamento, dose, posologia, duracao, prescritor, validade): medicamentos das receitas confirmadas.\n"
        "encaminhamentos(documento_id, dia, especialidade, motivo, prescritor, validade, cid): encaminhamentos médicos confirmados.\n"
        "consultas(documento_id, dia, hora, medico, especialidade, local): consultas médicas marcadas.\n"
        "atestados(documento_id, dia, inicio, fim, dias, cid, cid_texto, medico, observacao): atestados e afastamentos confirmados, com o CID-10 como está no documento.\n"
        "laudos(documento_id, dia, modalidade, titulo, conclusao, achados, medico): laudos de imagem e de procedimentos (ultrassom, ressonância, radiografia, ecocardiograma...) confirmados.\n"
        "pedidos_exame(documento_id, dia, exame, tuss, medico): exames pedidos pelo médico (ainda sem resultado), com o código TUSS.\n"
        "perfil_clinico(tipo, texto, desde): informações básicas que o usuário registrou (condicao, cirurgia, alergia, convenio, medico, outro).\n"
        "sugestoes_saude(tipo, titulo, motivo, quando, estado, resposta): sugestões de acompanhamento (retorno, exame, hábito); só viram lembrete depois que o usuário aceita.\n"
        "Dentro do SQL, sem_acento(coluna) devolve o texto em minúsculas e sem acento (use em buscas: WHERE sem_acento(titulo) LIKE '%coracao%')."
    )


if __name__ == "__main__":
    import argparse
    import sys
    ap = argparse.ArgumentParser(description="Banco pessoal do StudioLibre")
    ap.add_argument("--sql", help="roda um SELECT e mostra o resultado em texto")
    a = ap.parse_args()
    iniciar()
    if a.sql:
        try:
            r = consulta_sql(a.sql)
        except (PermissionError, ValueError) as e:
            print("Erro:", e)
            sys.exit(1)
        print(" | ".join(r["colunas"]))
        for linha in r["linhas"]:
            print(" | ".join("" if v is None else str(v) for v in linha))
        if r["cortado"]:
            print("(resultado cortado)")
    else:
        print(json.dumps(resumo(), ensure_ascii=False, indent=2))

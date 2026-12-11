-- Documentos e acompanhamento do Studio Health guardados no aparelho (e no Worker): o mesmo esquema do Mac, com a pessoa na chave.

CREATE TABLE IF NOT EXISTS documentos_saude (
    pessoa TEXT NOT NULL,
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hash TEXT NOT NULL,      -- SHA-256 do arquivo: o mesmo documento nunca entra duas vezes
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
    confirmado_em TEXT NOT NULL DEFAULT '',
    UNIQUE (pessoa, hash)
);

CREATE INDEX IF NOT EXISTS ix_documentos_estado ON documentos_saude (pessoa, estado, dia);

CREATE TABLE IF NOT EXISTS exames_resultados (
    pessoa TEXT NOT NULL,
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
    UNIQUE (pessoa, documento_id, chave, ordem)
);

CREATE INDEX IF NOT EXISTS ix_exames_chave ON exames_resultados (pessoa, chave, dia);

CREATE INDEX IF NOT EXISTS ix_exames_dia ON exames_resultados (pessoa, dia);

CREATE TABLE IF NOT EXISTS encaminhamentos (
    pessoa TEXT NOT NULL,
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',
    especialidade TEXT NOT NULL,
    motivo TEXT NOT NULL DEFAULT '',
    prescritor TEXT NOT NULL DEFAULT '',
    validade TEXT NOT NULL DEFAULT '',
    cid TEXT NOT NULL DEFAULT '',               -- CID-10 como está no documento, quando há
    UNIQUE (pessoa, documento_id, especialidade)
);

CREATE INDEX IF NOT EXISTS ix_encaminhamentos_dia ON encaminhamentos (pessoa, dia);

CREATE TABLE IF NOT EXISTS consultas (
    pessoa TEXT NOT NULL,
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL DEFAULT 0,    -- 0 quando cadastrada à mão
    dia TEXT NOT NULL,
    hora TEXT NOT NULL DEFAULT '',              -- HH:MM
    medico TEXT NOT NULL DEFAULT '',
    especialidade TEXT NOT NULL DEFAULT '',
    local TEXT NOT NULL DEFAULT '',
    UNIQUE (pessoa, dia, hora, medico, especialidade)
);

CREATE INDEX IF NOT EXISTS ix_consultas_dia ON consultas (pessoa, dia);

CREATE TABLE IF NOT EXISTS atestados (
    pessoa TEXT NOT NULL,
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
    UNIQUE (pessoa, documento_id, cid, inicio)
);

CREATE INDEX IF NOT EXISTS ix_atestados_dia ON atestados (pessoa, dia);

CREATE TABLE IF NOT EXISTS laudos (
    pessoa TEXT NOT NULL,
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',
    modalidade TEXT NOT NULL DEFAULT '',        -- ultrassonografia, ressonância magnética, radiografia, tomografia, ecocardiograma...
    titulo TEXT NOT NULL DEFAULT '',            -- nome do exame como está no laudo (por exemplo: Ressonância magnética do joelho direito)
    conclusao TEXT NOT NULL DEFAULT '',         -- conclusão ou impressão diagnóstica, copiada do laudo
    achados TEXT NOT NULL DEFAULT '',           -- a análise ou os achados, copiados do laudo (laudos sem conclusão escrita)
    medico TEXT NOT NULL DEFAULT '',
    UNIQUE (pessoa, documento_id, titulo)
);

CREATE INDEX IF NOT EXISTS ix_laudos_dia ON laudos (pessoa, dia);

CREATE TABLE IF NOT EXISTS pedidos_exame (
    pessoa TEXT NOT NULL,
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    documento_id INTEGER NOT NULL,
    dia TEXT NOT NULL DEFAULT '',
    exame TEXT NOT NULL,                        -- como está no pedido (Hemograma completo, Ferritina...)
    tuss TEXT NOT NULL DEFAULT '',              -- código TUSS do procedimento, quando o pedido traz
    medico TEXT NOT NULL DEFAULT '',
    UNIQUE (pessoa, documento_id, exame)
);

CREATE INDEX IF NOT EXISTS ix_pedidos_dia ON pedidos_exame (pessoa, dia);

CREATE TABLE IF NOT EXISTS sugestoes_saude (
    pessoa TEXT NOT NULL,
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chave TEXT NOT NULL,                 -- a mesma sugestão nunca aparece duas vezes, nem depois de recusada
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
    acao TEXT NOT NULL DEFAULT '',   -- nome curto da ação, para o título da agenda (sem remédio nem CID)
    UNIQUE (pessoa, chave)
);

CREATE TABLE IF NOT EXISTS agenda_saude (
    pessoa TEXT NOT NULL,
    chave TEXT NOT NULL,                     -- tipo|origem|dia: o mesmo item nunca vira dois eventos
    tipo TEXT NOT NULL,                         -- consulta, renovacao_receita (ver studio_agenda.DESTINOS)
    dia TEXT NOT NULL,
    titulo TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendente',    -- pendente (ainda não chegou ao Calendário) ou feito
    detalhe TEXT NOT NULL DEFAULT '',
    atualizado TEXT NOT NULL,
    PRIMARY KEY (pessoa, chave)
);

CREATE TABLE IF NOT EXISTS perguntas_saude (
    pessoa TEXT NOT NULL,
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pergunta TEXT NOT NULL,
    resposta TEXT NOT NULL DEFAULT '',
    avisos TEXT NOT NULL DEFAULT '',
    criado TEXT NOT NULL DEFAULT ''
);

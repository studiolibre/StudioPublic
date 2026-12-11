-- Dados de saúde na nuvem (D1 studio-saude): o mesmo esquema do banco do Mac, com a pessoa na chave.
CREATE TABLE IF NOT EXISTS saude_diaria (
  pessoa TEXT NOT NULL,
  dia TEXT NOT NULL,
  metrica TEXT NOT NULL,
  valor REAL NOT NULL,
  unidade TEXT NOT NULL DEFAULT '',
  atualizado TEXT NOT NULL,
  PRIMARY KEY (pessoa, dia, metrica)
);
CREATE INDEX IF NOT EXISTS ix_saude_metrica ON saude_diaria (pessoa, metrica, dia);
-- Memória das horas já recebidas (métricas somadas chegam em partes): o total do dia é a soma das horas e nunca diminui.
CREATE TABLE IF NOT EXISTS saude_horas (
  pessoa TEXT NOT NULL,
  chave TEXT NOT NULL,          -- AAAA-MM-DD|metrica
  horas TEXT NOT NULL DEFAULT '{}',
  dia_total REAL NOT NULL DEFAULT 0,
  PRIMARY KEY (pessoa, chave)
);

-- Treinos, ECG, avisos do relógio, eventos e frequência por hora na nuvem: o mesmo esquema do banco do Mac, com a pessoa na chave.
CREATE TABLE IF NOT EXISTS treinos (
  pessoa TEXT NOT NULL, id TEXT NOT NULL, dia TEXT NOT NULL, inicio TEXT NOT NULL, fim TEXT NOT NULL DEFAULT '', tipo TEXT NOT NULL, tipo_original TEXT NOT NULL DEFAULT '',
  duracao_min REAL, local TEXT NOT NULL DEFAULT '', distancia_km REAL, energia_kcal REAL, energia_total_kcal REAL, met REAL, fc_min REAL, fc_media REAL, fc_max REAL,
  fc_recuperacao REAL, subida_m REAL, passos REAL, velocidade_kmh REAL, esforco REAL, temperatura_c REAL,
  fc_serie TEXT NOT NULL DEFAULT '[]', rota TEXT NOT NULL DEFAULT '[]', fonte TEXT NOT NULL DEFAULT '', extra TEXT NOT NULL DEFAULT '{}', atualizado TEXT NOT NULL,
  PRIMARY KEY (pessoa, id)
);
CREATE INDEX IF NOT EXISTS ix_treinos_dia ON treinos (pessoa, dia);
CREATE TABLE IF NOT EXISTS ecg (
  pessoa TEXT NOT NULL, id TEXT NOT NULL, dia TEXT NOT NULL, inicio TEXT NOT NULL, classificacao TEXT NOT NULL DEFAULT '', classificacao_original TEXT NOT NULL DEFAULT '',
  fc_media REAL, freq_hz REAL, amostras INTEGER, duracao_s REAL, completo INTEGER NOT NULL DEFAULT 1, sintomas TEXT NOT NULL DEFAULT '',
  picos INTEGER, fc_forma_onda REAL, rr_medio_ms REAL, sdnn_ms REAL, rmssd_ms REAL, pnn50 REAL, cv_rr REAL, qualidade TEXT NOT NULL DEFAULT '',
  fonte TEXT NOT NULL DEFAULT '', atualizado TEXT NOT NULL,
  PRIMARY KEY (pessoa, id)
);
CREATE INDEX IF NOT EXISTS ix_ecg_dia ON ecg (pessoa, dia);
CREATE TABLE IF NOT EXISTS ecg_ondas (
  pessoa TEXT NOT NULL, ecg_id TEXT NOT NULL, freq_hz REAL NOT NULL, amostras BLOB NOT NULL, atualizado TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (pessoa, ecg_id)
);
CREATE TABLE IF NOT EXISTS fc_hora (
  pessoa TEXT NOT NULL, dia TEXT NOT NULL, hora INTEGER NOT NULL, fc_min REAL, fc_media REAL, fc_max REAL, leituras INTEGER NOT NULL DEFAULT 0, atualizado TEXT NOT NULL,
  PRIMARY KEY (pessoa, dia, hora)
);
CREATE TABLE IF NOT EXISTS saude_eventos (
  pessoa TEXT NOT NULL, id TEXT NOT NULL, tipo TEXT NOT NULL, dia TEXT NOT NULL, inicio TEXT NOT NULL, titulo TEXT NOT NULL DEFAULT '', valor REAL,
  texto TEXT NOT NULL DEFAULT '', extra TEXT NOT NULL DEFAULT '{}', atualizado TEXT NOT NULL,
  PRIMARY KEY (pessoa, id)
);
CREATE INDEX IF NOT EXISTS ix_eventos_tipo ON saude_eventos (pessoa, tipo, dia);

-- Registros feitos pela própria pessoa no Studio Health (remédios, humor, sintomas, alimentação, ciclo, metas, lembretes, perfil): o mesmo esquema do Mac, com a pessoa na chave.
CREATE TABLE IF NOT EXISTS alimentacao_diaria (
  pessoa TEXT NOT NULL, dia TEXT NOT NULL, grupo TEXT NOT NULL, porcoes INTEGER NOT NULL DEFAULT 0, atualizado TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (pessoa, dia, grupo)
);
CREATE TABLE IF NOT EXISTS ciclo_menstrual (
  pessoa TEXT NOT NULL, dia TEXT NOT NULL, fluxo INTEGER NOT NULL DEFAULT 2, atualizado TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (pessoa, dia)
);
CREATE TABLE IF NOT EXISTS sintomas_registro (
  pessoa TEXT NOT NULL, id INTEGER PRIMARY KEY AUTOINCREMENT, dia TEXT NOT NULL, chave TEXT NOT NULL, sintoma TEXT NOT NULL, intensidade INTEGER NOT NULL DEFAULT 2, atualizado TEXT NOT NULL DEFAULT '',
  UNIQUE (pessoa, dia, chave)
);
CREATE TABLE IF NOT EXISTS remedios_manuais (
  pessoa TEXT NOT NULL, id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, chave TEXT NOT NULL, criado TEXT NOT NULL DEFAULT '',
  tipo TEXT NOT NULL DEFAULT 'medicamento', dose TEXT NOT NULL DEFAULT '', frequencia TEXT NOT NULL DEFAULT '',
  UNIQUE (pessoa, chave)
);
CREATE TABLE IF NOT EXISTS remedios_tomados (
  pessoa TEXT NOT NULL, dia TEXT NOT NULL, chave TEXT NOT NULL, nome TEXT NOT NULL DEFAULT '', atualizado TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (pessoa, dia, chave)
);
CREATE TABLE IF NOT EXISTS remedios_doses (
  pessoa TEXT NOT NULL, id INTEGER PRIMARY KEY AUTOINCREMENT, dia TEXT NOT NULL, chave TEXT NOT NULL, nome TEXT NOT NULL DEFAULT '', hora TEXT NOT NULL DEFAULT '', criado TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_remedios_doses_dia ON remedios_doses (pessoa, dia, chave);
CREATE TABLE IF NOT EXISTS humor_diario (
  pessoa TEXT NOT NULL, dia TEXT NOT NULL, nivel INTEGER NOT NULL, atualizado TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (pessoa, dia)
);
CREATE TABLE IF NOT EXISTS humor_leituras (
  pessoa TEXT NOT NULL, id INTEGER PRIMARY KEY AUTOINCREMENT, dia TEXT NOT NULL, nivel INTEGER NOT NULL, criado TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_humor_leituras_dia ON humor_leituras (pessoa, dia);
CREATE TABLE IF NOT EXISTS lembretes (
  pessoa TEXT NOT NULL, tipo TEXT NOT NULL, alvo TEXT NOT NULL DEFAULT '', ativo INTEGER NOT NULL DEFAULT 0, horarios TEXT NOT NULL DEFAULT '',
  dias TEXT NOT NULL DEFAULT '0123456', mostrar_nome INTEGER NOT NULL DEFAULT 1, atualizado TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (pessoa, tipo, alvo)
);
CREATE TABLE IF NOT EXISTS perfil_ajustes (
  pessoa TEXT NOT NULL, chave TEXT NOT NULL, valor TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (pessoa, chave)
);
CREATE TABLE IF NOT EXISTS perfil_clinico (
  pessoa TEXT NOT NULL, id INTEGER PRIMARY KEY AUTOINCREMENT, tipo TEXT NOT NULL, texto TEXT NOT NULL, desde TEXT NOT NULL DEFAULT '', fonte TEXT NOT NULL DEFAULT 'usuario', criado TEXT NOT NULL DEFAULT '',
  UNIQUE (pessoa, tipo, texto)
);
CREATE TABLE IF NOT EXISTS receitas (
  pessoa TEXT NOT NULL, id INTEGER PRIMARY KEY AUTOINCREMENT, documento_id INTEGER NOT NULL DEFAULT 0, dia TEXT NOT NULL DEFAULT '', medicamento TEXT NOT NULL, dose TEXT NOT NULL DEFAULT '',
  posologia TEXT NOT NULL DEFAULT '', duracao TEXT NOT NULL DEFAULT '', prescritor TEXT NOT NULL DEFAULT '', validade TEXT NOT NULL DEFAULT '', quantidade TEXT NOT NULL DEFAULT ''
);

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

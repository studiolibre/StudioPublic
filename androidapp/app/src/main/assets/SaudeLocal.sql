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

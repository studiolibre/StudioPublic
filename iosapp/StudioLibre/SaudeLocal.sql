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

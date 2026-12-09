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

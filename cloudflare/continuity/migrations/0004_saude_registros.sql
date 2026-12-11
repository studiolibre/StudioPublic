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

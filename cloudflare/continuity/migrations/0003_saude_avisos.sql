-- Avisos do Health pela nuvem: aparelhos que aceitam notificação (APNs) e o que já foi enviado a cada pessoa por dia.
CREATE TABLE IF NOT EXISTS aparelhos (
  pessoa TEXT NOT NULL,
  token TEXT NOT NULL,
  ambiente TEXT NOT NULL DEFAULT 'producao',
  em TEXT NOT NULL,
  PRIMARY KEY (token)
);
CREATE INDEX IF NOT EXISTS ix_aparelhos_pessoa ON aparelhos (pessoa);
CREATE TABLE IF NOT EXISTS avisos_saude (
  pessoa TEXT NOT NULL,
  tipo TEXT NOT NULL,
  dia TEXT NOT NULL,
  em TEXT NOT NULL,
  PRIMARY KEY (pessoa, tipo, dia)
);

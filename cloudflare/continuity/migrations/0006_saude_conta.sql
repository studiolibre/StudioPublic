-- Conta do Health pela nuvem: avisos já enviados ao aparelho (para a tela Notificações) e mensagens ao suporte (com protocolo).
CREATE TABLE IF NOT EXISTS avisos_app (
  pessoa TEXT NOT NULL,
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quando TEXT NOT NULL,
  titulo TEXT NOT NULL,
  texto TEXT NOT NULL DEFAULT '',
  destino TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_avisos_app_pessoa ON avisos_app (pessoa, id);
CREATE TABLE IF NOT EXISTS suporte_mensagens (
  protocolo TEXT PRIMARY KEY,
  pessoa TEXT NOT NULL,
  em TEXT NOT NULL,
  email TEXT NOT NULL DEFAULT '',
  nome TEXT NOT NULL DEFAULT '',
  assunto TEXT NOT NULL,
  servico TEXT NOT NULL,
  mensagem TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'recebida',
  motivo TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_suporte_pessoa ON suporte_mensagens (pessoa, em);

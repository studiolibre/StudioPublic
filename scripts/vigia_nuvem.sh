#!/usr/bin/env bash
# Implanta e configura o vigia da Cloudflare (Worker studiolibre-vigia): confere de fora de casa os serviços e avisa por e-mail e pelo app Controls.
# Lê os segredos do .env e do arquivo da chave da Apple; nunca os imprime.
# Uso: ./scripts/vigia_nuvem.sh implantar|segredos|testar|desligar|ligar
#   implantar  implanta o Worker (agendamento de 2 em 2 minutos), envia os segredos, grava STUDIO_VIGIA_* no .env e copia o token do aparelho
#   segredos   reenvia só os segredos (chave da Apple e senha da cópia)
#   testar     manda uma notificação de prova ao app Controls pelo Worker e mostra o código que a Apple devolveu (200 é entrega)
#   desligar   interruptor: reimplanta com AVISO_APP=0 (o aviso pelo app para; o e-mail continua)
#   ligar      reimplanta com AVISO_APP=1
cd "$(dirname "$0")/.." || exit 1
CONFIG=wrangler.jsonc   # relativo a cloudflare/vigia, onde o Wrangler roda (assim ele não lê o .env da raiz, que tem o CLOUDFLARE_API_TOKEN restrito)
lerenv() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- | sed -e "s/^['\"]//" -e "s/['\"]$//"; }
gravaenv() { umask 077; grep -v "^$1=" .env > .env.novo 2>/dev/null; echo "$1='$2'" >> .env.novo; mv .env.novo .env; chmod 600 .env; }
PY=venv/bin/python; [ -x "$PY" ] || PY=python3
# Wrangler 3: o Node do Mac (20) é velho para o Wrangler mais novo (exige 22.12).
wr() { ( cd cloudflare/vigia && env -u CLOUDFLARE_API_TOKEN -u CLOUDFLARE_API_KEY npx --yes wrangler@3 "$@" ); }
logado() { wr whoami 2>&1 | grep -qiE "not authenticated|not logged in" && { echo "O Wrangler não está logado. Rode: (cd ~ && env -u CLOUDFLARE_API_TOKEN npx wrangler login) (abre o navegador para você autorizar) e tente de novo."; return 1; }; return 0; }

variaveis() {
  KEYID="$(lerenv STUDIO_APNS_KEY_ID)"; TEAMID="$(lerenv STUDIO_APNS_TEAM_ID)"
  ARQUIVO="$(lerenv STUDIO_APNS_KEY_FILE)"; ARQUIVO="${ARQUIVO/#\~/$HOME}"
  [ -n "$KEYID" ] && [ -n "$TEAMID" ] && [ -f "$ARQUIVO" ] || { echo "Faltam STUDIO_APNS_KEY_ID, STUDIO_APNS_TEAM_ID ou o arquivo da chave (STUDIO_APNS_KEY_FILE) no .env."; return 1; }
}

segredos() {
  variaveis || return 1
  local seg; seg="$(lerenv STUDIO_VIGIA_SEGREDO)"
  if [ -z "$seg" ]; then seg="$(openssl rand -hex 32)"; gravaenv STUDIO_VIGIA_SEGREDO "$seg"; echo "senha da cópia criada e guardada no .env"; fi
  wr secret put APNS_KEY --config "$CONFIG" < "$ARQUIVO" >/dev/null 2>"${TMPDIR:-/tmp}/studio-vigia.err" || { echo "Não consegui gravar APNS_KEY. Detalhes em ${TMPDIR:-/tmp}/studio-vigia.err"; return 1; }
  echo "enviado: APNS_KEY"
  printf '%s' "$seg" | wr secret put SYNC_SEGREDO --config "$CONFIG" >/dev/null 2>>"${TMPDIR:-/tmp}/studio-vigia.err" || { echo "Não consegui gravar SYNC_SEGREDO."; return 1; }
  echo "enviado: SYNC_SEGREDO"
}

implantar() {
  variaveis || return 1
  local saida; saida="$(wr deploy --config "$CONFIG" --var "APNS_KEY_ID:$KEYID" --var "APNS_TEAM_ID:$TEAMID" "$@" 2>&1)" || { echo "$saida" | tail -15; return 1; }
  local url; url="$(echo "$saida" | grep -oE 'https://[A-Za-z0-9.-]+\.workers\.dev' | head -1)"
  [ -n "$url" ] && gravaenv STUDIO_VIGIA_URL "$url"
  echo "Worker implantado${url:+ em $url}."
}

testar() {
  local url seg; url="$(lerenv STUDIO_VIGIA_URL)"; seg="$(lerenv STUDIO_VIGIA_SEGREDO)"
  [ -n "$url" ] && [ -n "$seg" ] || { echo "Falta STUDIO_VIGIA_URL ou STUDIO_VIGIA_SEGREDO no .env. Rode: ./scripts/vigia_nuvem.sh implantar"; return 1; }
  echo "Copiando o token do aparelho..."
  STUDIO_VIGIA_NUVEM=1 STUDIO_VIGIA_URL="$url" STUDIO_VIGIA_SEGREDO="$seg" "$PY" -c "import studio_vigia_nuvem as v; print('copiado' if v.sincronizar() else 'NÃO copiou')"
  echo "Enviando a notificação de prova (a Apple devolve 200 quando entrega):"
  curl -sS -X POST -H "authorization: Bearer $seg" "$url/teste"; echo
}

case "$1" in
  implantar) logado || exit 1; implantar && segredos && gravaenv STUDIO_VIGIA_NUVEM 1 && echo "Pronto. Reinicie o painel para ele copiar o token: studio update --restart. Depois: ./scripts/vigia_nuvem.sh testar" ;;
  segredos) logado || exit 1; segredos ;;
  testar) testar ;;
  desligar) logado || exit 1; implantar --var AVISO_APP:0 ;;
  ligar) logado || exit 1; implantar --var AVISO_APP:1 ;;
  *) sed -n 2,9p "$0"; exit 2 ;;
esac

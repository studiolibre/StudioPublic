#!/bin/bash
# Roda os testes do projeto (tests/<serviço>/ e cloudflare/) e mostra um resumo com o motivo de cada falha.
#   ./rodar_testes.sh                    roda tudo
#   ./rodar_testes.sh finance health     roda só as pastas tests/finance e tests/health
#   ./rodar_testes.sh agenda banco       roda os testes cujo caminho contém o texto (agenda, banco)
#   ./rodar_testes.sh -l [ALVO...]       lista as pastas (ou os testes dos alvos)
#   -x, --stop       para no primeiro teste que falhar
#   -q, --quiet      não mostra os testes que passaram
#   -v, --verbose    mostra a saída completa de todos os testes
#   Cada teste roda em ambiente limpo (sem o .env exportado no terminal; nuvem desligada, motor interno, agente e modelos numa porta morta).
#   --here           roda na pasta real do projeto, com o seu .env e os seus dados (padrão: numa cópia só do código, sem .env nem dados)
#   --live           inclui os testes ao vivo (marcados com AO_VIVO: usam serviços ou a rede de verdade); sem isto são pulados
#   -t, --timeout N  segundos de limite por teste (padrão 120; o teste que passar disso falha com "tempo esgotado")
#   -n, --lines N    linhas finais da saída de cada falha (padrão 40; 0 mostra tudo)
# Alguns testes (test_mcp.py, test_models_tools.py) precisam dos serviços no ar; os demais não usam rede.
cd "$(dirname "$0")" || exit 1
# Caminhos já migrados para repositório próprio não podem mudar aqui (marcas em congelados.txt).
python3 scripts/conferir_congelados.py || exit 1
# O módulo de interface fica no repositório privado (StudioPrivate, ao lado deste); os testes rodam numa cópia, então o caminho vai por variável.
# O Core (repositório ao lado, ~/StudioLibre/Core) fornece o módulo de interface e os módulos comuns; sem ele, vale a busca antiga pelo StudioPrivate.
if [ -z "${STUDIO_CORE:-}" ]; then
  for d in "$HOME/StudioLibre/Core" ../Core; do
    [ -f "$d/python_modules.txt" ] && STUDIO_CORE="$(cd "$d" && pwd)" && break
  done
fi
export STUDIO_CORE
if [ -z "${STUDIO_PRIVADO:-}" ] && [ -z "${STUDIO_CORE:-}" ]; then
  for d in ../StudioPrivate ../studioprivate; do
    [ -f "$d/pacote/studiolibre_design_system.py" ] && STUDIO_PRIVADO="$(cd "$d" && pwd)" && break
  done
fi
export STUDIO_PRIVADO
PY="${PYTHON:-}"
[ -z "$PY" ] && [ -x venv/bin/python ] && PY="venv/bin/python"   # o mesmo Python dos serviços, com as dependências instaladas
[ -z "$PY" ] && PY="python3"
AQUI_REAL=0; LIMITE=120; VIVO=0; LISTAR=0; PARAR=0; QUIETO=0; VERBOSO=0; LINHAS=40; ALVOS=()
while [ $# -gt 0 ]; do
  case "$1" in
    -l|--list) LISTAR=1 ;;
    --live) VIVO=1 ;;
    -H|--here) AQUI_REAL=1 ;;
    -x|--stop) PARAR=1 ;;
    -q|--quiet) QUIETO=1 ;;
    -v|--verbose) VERBOSO=1 ;;
    -n|--lines) shift; LINHAS="${1:-40}" ;;
    -t|--timeout) shift; LIMITE="${1:-120}" ;;
    -h|--help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "Opção desconhecida: $1 (veja ./rodar_testes.sh --help)"; exit 2 ;;
    *) ALVOS+=("$1") ;;
  esac
  shift
done
case "$LINHAS" in ''|*[!0-9]*) echo "--lines pede um número."; exit 2 ;; esac

todos() {  # todos os arquivos de teste, em ordem
  ls tests/*/teste*.py tests/*/test_*.py tests/*/teste*.js tests/*/teste_silenciar_docker.sh cloudflare/teste*.mjs 2>/dev/null | grep -v "_util.py" | sort -u
}
SEL=()
if [ ${#ALVOS[@]} -eq 0 ]; then
  [ "$LISTAR" = 1 ] && { ls tests; exit 0; }
  while IFS= read -r f; do SEL+=("$f"); done < <(todos)
else
  for a in "${ALVOS[@]}"; do
    a="${a#tests/}"; a="${a%/}"
    ACHOU=0
    while IFS= read -r f; do
      if [ -d "tests/$a" ]; then case "$f" in tests/$a/*) ;; *) continue ;; esac
      else case "$f" in *"$a"*) ;; *) continue ;; esac; fi
      ACHOU=1; SEL+=("$f")
    done < <(todos)
    if [ "$ACHOU" = 0 ]; then echo "Nenhum teste combina com \"$a\". Pastas: $(ls tests | tr '\n' ' ')"; exit 2; fi
  done
  while IFS= read -r f; do UNI+=("$f"); done < <(printf '%s\n' "${SEL[@]}" | awk '!v[$0]++')
  SEL=("${UNI[@]}")
fi
if [ "$LISTAR" = 1 ]; then printf '%s\n' "${SEL[@]}"; exit 0; fi

MORTO=http://127.0.0.1:9
AMBIENTE=(STUDIO_NUVEM=0 STUDIO_BOARD_MOTOR=interno STUDIO_AGENTE_URL=$MORTO OLLAMA_URL=$MORTO STUDIO_PERGUNTAR_LLM_URL=$MORTO/v1/chat/completions STUDIO_SAUDE_LLM_URL=$MORTO/v1/chat/completions STUDIO_NEWS_LLM_URL=$MORTO/v1/chat/completions STUDIO_LITELLM_URL=$MORTO/v1/chat/completions)
FALSOS="$(mktemp -d)"   # open, xdg-open e docker de mentira: nenhum teste abre o navegador, nem fala com contêiner de verdade
for n in open xdg-open docker; do printf '#!/bin/sh\nexit 1\n' > "$FALSOS/$n"; chmod +x "$FALSOS/$n"; done
for v in PLAYWRIGHT_BROWSERS_PATH XDG_CACHE_HOME HOME PATH LANG LC_ALL TZ TMPDIR USER SHELL TERM SSL_CERT_FILE REQUESTS_CA_BUNDLE NODE_EXTRA_CA_CERTS ; do
  [ -n "${!v:-}" ] && AMBIENTE+=("$v=${!v}")
done
AMBIENTE+=("PATH=$FALSOS:$PATH")
[ -n "${STUDIO_PRIVADO:-}" ] && AMBIENTE+=("STUDIO_PRIVADO=$STUDIO_PRIVADO")   # onde está o módulo de interface (repositório privado)
if [ "$VIVO" = 1 ]; then   # testes ao vivo: usam a rede (e o proxy do ambiente, se houver)
  for v in HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY http_proxy https_proxy all_proxy no_proxy; do [ -n "${!v:-}" ] && AMBIENTE+=("$v=${!v}"); done
else   # sem rede: qualquer acesso externo que o teste esqueça de simular falha na hora (só 127.0.0.1 e localhost funcionam)
  AMBIENTE+=("HTTP_PROXY=$MORTO" "HTTPS_PROXY=$MORTO" "ALL_PROXY=$MORTO" "http_proxy=$MORTO" "https_proxy=$MORTO" "all_proxy=$MORTO" "NO_PROXY=127.0.0.1,localhost,::1" "no_proxy=127.0.0.1,localhost,::1")
fi   # vale o último PATH da lista
SAIDA="$(mktemp)"; COPIA=""
trap 'rm -f "$SAIDA"; rm -rf "$FALSOS"; [ -n "$COPIA" ] && rm -rf "$COPIA"; [ -n "${HOMETMP:-}" ] && rm -rf "$HOMETMP"' EXIT
# Cópia só do código (arquivos do git, sem .env, bancos nem dados): o teste nunca lê nem grava nos seus dados reais
if [ "$AQUI_REAL" = 0 ] && git rev-parse --git-dir >/dev/null 2>&1; then
  COPIA="$(mktemp -d)"
  HOMETMP="$(mktemp -d)"; : > "$HOMETMP/.env"; chmod 600 "$HOMETMP/.env"; AMBIENTE+=("STUDIO_HOME=$HOMETMP")   # pasta de dados do teste: vazia, separada do código e dos seus dados reais
  git ls-files -z --cached --others --exclude-standard | tar --null -T - -cf - 2>/dev/null | tar -xf - -C "$COPIA"
  if [ -n "${STUDIO_CORE:-}" ]; then   # os módulos do Core vêm do repositório Core (primeiro no caminho de importação), nunca da cópia deste repositório
    while IFS= read -r m; do rm -f "$COPIA/$m.py"; done < <(grep -v '^#' "$STUDIO_CORE/python_modules.txt" | grep -v '^$')
    AMBIENTE+=("PYTHONPATH=$STUDIO_CORE" "STUDIO_PRIVADO=")
  fi
  [ -d cloudflare/node_modules ] && ln -s "$PWD/cloudflare/node_modules" "$COPIA/cloudflare/node_modules"
  case "$PY" in /*) ;; */*) PY="$PWD/$PY" ;; esac   # o venv do projeto, por caminho completo
fi
FALHAS=(); N=0; PULADOS=0
for t in "${SEL[@]}"; do
  case "$t" in *.js|*.mjs) CMD=(node "$t") ;; *.sh) CMD=(bash "$t") ;; *) CMD=("$PY" "$t") ;; esac
  # ambiente limpo: o terminal pode ter o .env exportado (agente, nuvem, motor do Board), e o teste não pode falar com serviços reais
  CMD=(env -i "${AMBIENTE[@]}" "${CMD[@]}")
  if [ "$VIVO" = 0 ] && grep -q "^# AO_VIVO" "$t" 2>/dev/null; then PULADOS=$((PULADOS + 1)); continue; fi
  N=$((N + 1))
  ( sleep 30; echo "  ainda rodando: $t (mais de 30 s; o limite é de $LIMITE s)" ) & AVISO=$!
  if (cd "${COPIA:-.}" && timeout "$LIMITE" "${CMD[@]}") >"$SAIDA" 2>&1 </dev/null; then
    kill $AVISO 2>/dev/null; wait $AVISO 2>/dev/null
    [ "$QUIETO" = 0 ] && echo "ok      $t"
    [ "$VERBOSO" = 1 ] && cat "$SAIDA"
  else
    COD=$?; kill $AVISO 2>/dev/null; wait $AVISO 2>/dev/null; FALHAS+=("$t")
    echo "FALHOU  $t (código $COD$([ "$COD" = 124 ] && echo ', tempo esgotado'))"
    if [ "$LINHAS" = 0 ] || [ "$VERBOSO" = 1 ]; then sed 's/^/    | /' "$SAIDA"
    else
      # primeiro as linhas que dizem o que falhou (e a seguinte, com o detalhe); depois o final da saída
      if grep -q -i "FALHOU\|FAIL\|Error\|Traceback" "$SAIDA"; then
        echo "    Linhas com falha:"; grep -n -i -A1 "FALHOU\|FAIL\|Error" "$SAIDA" | grep -v "^--$" | head -n "$LINHAS" | cut -c1-300 | sed 's/^/    | /'
      fi
      echo "    Fim da saída:"; tail -n "$LINHAS" "$SAIDA" | cut -c1-300 | sed 's/^/    | /'
    fi
    [ "$PARAR" = 1 ] && break
  fi
done
echo; echo "$N testes rodados, ${#FALHAS[@]} com falha.$([ "$PULADOS" -gt 0 ] && echo " $PULADOS testes ao vivo pulados (use --live).")"
for f in "${FALHAS[@]}"; do echo "  falhou: $f"; done
[ ${#FALHAS[@]} -eq 0 ]

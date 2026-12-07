#!/bin/bash
# Obtém o token do aspirador Xiaomi pela conta Xiaomi e o copia para a área de transferência, sem mostrá-lo na tela.
# Uso: bash scripts/token_xiaomi.sh
# Pede o e-mail e a senha da conta Xiaomi (a senha não aparece ao digitar) e usa o pacote python-miio num ambiente isolado.
# O token fica só na área de transferência: no Jackbridge, aba Aspiradores, Adicionar, use o botão Colar token.
if [ "$(uname)" != "Darwin" ]; then echo "Este script usa a área de transferência do Mac."; exit 1; fi
AMB="$HOME/.studio/venv-miio"
if [ ! -x "$AMB/bin/miiocli" ]; then
  python3 -m venv "$AMB" && "$AMB/bin/pip" install -q python-miio || { echo "Falha ao instalar o python-miio."; exit 1; }
fi
SAIDA="$("$AMB/bin/miiocli" cloud list --locale all)" || { echo "Não foi possível entrar na conta Xiaomi. Confira o e-mail e a senha."; exit 1; }
printf '%s\n' "$SAIDA" | python3 -c '
import re, subprocess, sys
texto = sys.stdin.read()
blocos = re.split(r"(?m)^== ", texto)[1:]
achados = []
for b in blocos:
    nome = b.splitlines()[0].rsplit(" ==", 1)[0]
    modelo = re.search(r"Model: (\S+)", b); token = re.search(r"Token: (\S+)", b); ip = re.search(r"IP: (\S+)", b)
    if modelo and token and "vacuum" in modelo.group(1).lower():
        achados.append((nome, modelo.group(1), token.group(1), ip.group(1) if ip else "sem endereço"))
if not achados:
    print("Nenhum aspirador encontrado na conta. Aparelhos encontrados: %d." % len(blocos)); sys.exit(1)
for i, (nome, modelo, token, ip) in enumerate(achados, 1):
    print("%d. %s, modelo %s, endereço %s" % (i, nome, modelo, ip))
subprocess.run(["pbcopy"], input=achados[0][2].encode())
print("O token do aspirador 1 foi copiado. No Jackbridge, cole-o no campo do token e use o endereço acima.")
if len(achados) > 1: print("Há mais de um aspirador; rode de novo e peça o outro se precisar.")
'

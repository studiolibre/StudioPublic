#!/usr/bin/env python3
"""Copia as notas das pastas antigas do app Notas (Heimdall-ai e pastas soltas) para a raiz Studio Board.

Sem argumentos: só conta o que há para copiar (nada é alterado).
Com --peneirar: lê as notas soltas na raiz antiga (Heimdall-ai) e as classifica pelo título e pelo começo do texto; mostra para qual pasta do Studio Board
cada grupo iria e lista as que não foi possível classificar. Com --executar, MOVE as classificadas (as demais ficam onde estão).
Com --executar: COPIA as notas que ainda não existem no destino. Nada é movido nem apagado: as pastas antigas ficam
intactas e só o usuário as apaga, depois de conferir. Pode rodar de novo sem duplicar (notas com o mesmo título são puladas).
"""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_agente as ag  # noqa: E402

# Reaproveita o trecho do AppleScript que acha ou cria a pasta pelo caminho.
_src = ag.AS_GRAVAR
HANDLER = _src[_src.index("on partes(txt)"):_src.index("end achar_pasta\n") + len("end achar_pasta\n")]

AS_COPIAR = "-- heimdall:copiar\n" + HANDLER + r'''on buscar(caminho)
	tell application "Notes"
		tell default account
			set atual to missing value
			repeat with nm in my partes(caminho)
				set nome to contents of nm
				set achada to missing value
				if atual is missing value then
					set cand to every folder
				else
					set cand to every folder of atual
				end if
				repeat with f in cand
					if (name of f) is nome then
						set vale to true
						if atual is missing value then
							try
								set vale to ((class of (container of f)) is account)
							on error
								set vale to true
							end try
						end if
						if vale then
							set achada to contents of f
							exit repeat
						end if
					end if
				end repeat
				if achada is missing value then return missing value
				set atual to achada
			end repeat
			return atual
		end tell
	end tell
end buscar
on run argv
	set oldPath to item 1 of argv
	set newPath to item 2 of argv
	set modo to item 3 of argv
	tell application "Notes"
		tell default account
			set oldF to my buscar(oldPath)
			if oldF is missing value then return "ausente"
			set lista to every note of oldF
			if modo is not "copiar" then
				set newF to my buscar(newPath)
				if newF is missing value then return (count of lista) as string
				set jaTem to name of every note of newF
			else
				set newF to my achar_pasta(newPath)
				set jaTem to name of every note of newF
			end if
			set feitas to 0
			repeat with x in lista
				set t to name of x
				if jaTem does not contain t then
					if modo is "copiar" then make new note at newF with properties {body:(body of x)}
					set feitas to feitas + 1
				end if
			end repeat
			return feitas as string
		end tell
	end tell
end run
'''

RAIZ = ag.RAIZ_NOTAS or "Studio Board"
ANTIGA = ag.RAIZ_ANTIGA
MAPA = [
    # (origem no app Notas, destino). Subpastas da raiz antiga e pastas soltas de versões ainda mais antigas.
    (f"{ANTIGA}/Digest", f"{RAIZ}/Digest"),
    (f"{ANTIGA}/Monitor de Privacidade", f"{RAIZ}/Monitor de Privacidade"),
    (f"{ANTIGA}/Second Brain", f"{RAIZ}/Second Brain"),
    (f"{ANTIGA}/Saúde", f"{RAIZ}/Saúde"),
    (f"{ANTIGA}/Segurança", f"{RAIZ}/Segurança"),
    (f"{ANTIGA}/GitOps", f"{RAIZ}/GitOps"),
    ("Digest", f"{RAIZ}/Digest"),
    ("Monitor de Privacidade", f"{RAIZ}/Monitor de Privacidade"),
    ("Cérebro", f"{RAIZ}/Second Brain"),
    ("Heimdall Cérebro", f"{RAIZ}/Second Brain"),
    ("Heimdall Digest", f"{RAIZ}/Digest"),
    ("Heimdall Privacidade", f"{RAIZ}/Monitor de Privacidade"),
    ("Heimdall Finanças", f"{RAIZ}/Studio Finance"),
    ("Heimdall Notas", f"{RAIZ}/Catálogo"),
]
for tema in sorted(ag.temas_conhecimento()):
    MAPA.append((f"{ANTIGA}/Estudos/{tema}", f"{RAIZ}/Estudos/{tema}"))
    MAPA.append((tema, f"{RAIZ}/Estudos/{tema}"))


AS_LISTAR = r'''on run argv
	set caminho to item 1 of argv
	tell application "Notes"
		tell default account
			set f to missing value
			repeat with x in every folder
				if (name of x) is caminho then set f to contents of x
			end repeat
			if f is missing value then return ""
			set saida to ""
			repeat with n in every note of f
				set txt to plaintext of n
				if (length of txt) > 400 then set txt to text 1 thru 400 of txt
				set saida to saida & (id of n) & "\t" & (name of n) & "\t" & txt & "\n@@FIM@@\n"
			end repeat
			return saida
		end tell
	end tell
end run
'''

AS_MOVER = "-- heimdall:mover\n" + HANDLER + r'''on run argv
	set destino to item 1 of argv
	set feitas to 0
	tell application "Notes"
		tell default account
			set f to my achar_pasta(destino)
			repeat with i from 2 to (count of argv)
				try
					move (first note whose id is (item i of argv)) to f
					set feitas to feitas + 1
				end try
			end repeat
			return feitas as string
		end tell
	end tell
end run
'''


def classificar(titulo, texto):
    """Pasta de destino (dentro da raiz) para uma nota solta, ou None. Pelo título e pelo começo do texto."""
    t = titulo.strip()
    baixo = t.lower()
    corpo = texto.lower()
    if baixo.startswith("digest"):
        return "Digest"
    if baixo.startswith(("second brain", "cérebro", "cerebro")):
        return "Second Brain"
    if baixo.startswith(("commit ", "gitops")):
        return "GitOps"
    if baixo.startswith(("exposição do mac", "exposicao do mac", "logs de segurança", "segurança", "seguranca")):
        return "Segurança"
    if baixo.startswith(("diários oficiais", "diarios oficiais", "e-mail oficial", "e-mails oficiais")):
        return "Monitor de Privacidade"
    if "monitor de privacidade" in corpo or baixo.startswith("privacidade"):
        return "Monitor de Privacidade"
    if baixo.startswith(("saúde", "saude")):
        return "Saúde"
    m = re.search(r"tags:\s*([^\n.]+)", texto, re.I)
    if m:
        temas = ag.temas_conhecimento()
        for tag in (x.strip() for x in m.group(1).split(",")):
            if ag.tema_slug(tag) in temas and ag.tema_slug(tag) != "geral":
                return "Estudos/" + ag.tema_slug(tag)
    return None


def indice_cofre():
    """slug do título -> destino, pelo cofre em Markdown: cada nota gravada pelo agente tem um arquivo <slug>.md numa subpasta que diz de onde veio."""
    reverso = {v: k for k, v in ag.PASTA_DO_COFRE.items() if k != "Cérebro"}
    proprias = {ag.slug(x): x for x in ag.PASTAS_PROPRIAS if x != "Cérebro"}
    temas = ag.temas_conhecimento()
    indice = {}
    try:
        subs = [d for d in ag.VAULT.iterdir() if d.is_dir() and not d.name.startswith(".")]
    except OSError:
        return indice
    for d in subs:
        if d.name in reverso:
            destino = reverso[d.name]
        elif d.name in proprias:
            destino = proprias[d.name]
        elif d.name in temas:
            destino = "Estudos/" + d.name
        else:
            continue
        for arq in d.glob("*.md"):
            indice.setdefault(arq.stem, destino)
    return indice


def peneirar(executar):
    cofre = indice_cofre()
    bruto = ag.osascript(AS_LISTAR, ANTIGA, timeout=170)
    grupos, sobra = {}, []
    for bloco in bruto.split("@@FIM@@"):
        bloco = bloco.strip("\n")
        if not bloco.strip():
            continue
        partes = bloco.split("\t", 2)
        if len(partes) < 3:
            continue
        ident, titulo, texto = partes
        destino = classificar(titulo, texto) or cofre.get(ag.slug(titulo.strip()))
        if destino:
            grupos.setdefault(destino, []).append(ident)
        else:
            sobra.append(titulo)
    print("Modo:", "MOVER" if executar else "só contar (use --executar para mover)")
    for destino, ids in sorted(grupos.items()):
        if executar:
            n = ag.osascript(AS_MOVER, f"{RAIZ}/{destino}", *ids, timeout=170)
            print(f"  {destino}: {n} de {len(ids)} movida(s)")
        else:
            print(f"  {destino}: {len(ids)} nota(s)")
    print(f"Sem classificação (ficam em {ANTIGA}): {len(sobra)}")
    for t in sobra[:60]:
        print("   -", t[:90])
    if len(sobra) > 60:
        print(f"   ... e mais {len(sobra) - 60}")


def rodar(antiga, destino, modo):
    return ag.osascript(AS_COPIAR, antiga, destino, modo)


def main():
    executar = "--executar" in sys.argv
    if "--peneirar" in sys.argv:
        peneirar(executar)
        return
    print("Modo:", "COPIAR" if executar else "só contar (use --executar para copiar)")
    total = 0
    for antiga, destino in MAPA:
        try:
            r = rodar(antiga, destino, "copiar" if executar else "ver")
        except Exception as e:  # noqa: BLE001
            print(f"  {antiga}: ERRO {str(e)[:150]}")
            continue
        if r == "ausente":
            continue
        n = int(r or 0)
        total += n
        print(f"  {antiga} -> {destino}: {n} nota(s)")
    print(("Copiadas: " if executar else "Para copiar: ") + str(total))
    if executar:
        print("As pastas antigas continuam intactas. Confira o Studio Board no Notas e apague as antigas à mão, quando quiser.")


if __name__ == "__main__":
    main()

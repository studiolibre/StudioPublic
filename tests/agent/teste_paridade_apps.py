#!/usr/bin/env python3
"""Paridade entre o app do iPhone e o app Android (Health): o que existe de um lado precisa existir do outro.

    python3 tests/agent/teste_paridade_apps.py
Compara, pelo código: rotas resolvidas no aparelho, destinos de notificação, abas principais e tipos de aviso do app. Uma diferença só passa se estiver em
DIFERENCAS_ACEITAS com o motivo (limite da plataforma). Recurso novo que aparecer só de um lado faz este teste falhar.
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import re
import sys

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({extra})"))
    if not ok:
        falhas += 1


IOS = RAIZ / "iosapp" / "StudioLibre"
AND = RAIZ / "androidapp" / "app" / "src" / "main" / "java" / "io" / "studiolibre" / "app"
ios = {f.name: f.read_text(encoding="utf-8") for f in IOS.glob("*.swift")}
andr = {f.name: f.read_text(encoding="utf-8") for f in AND.glob("*.kt")}
todo_ios, todo_and = "\n".join(ios.values()), "\n".join(andr.values())

# Diferenças aceitas: (categoria, item) -> motivo. Cada uma é um limite da plataforma, com a alternativa.
DIFERENCAS_ACEITAS = {
    ("aviso", "Saúde: a coleta falhou"): "Android: a coleta em segundo plano do Health Connect pode falhar e avisa; o iPhone coleta pelo app Saúde sem esse modo de falha",
    ("aviso", "Saúde: coleta parada"): "Android: aviso de coleta parada do Health Connect; o iPhone tem a coleta contínua do HealthKit",
    ("destino", "ajustes"): "Android: o atalho do ícone e a ação do Assistente abrem essas telas; no iPhone a Siri responde sem abrir o app",
    ("destino", "perguntar"): "Android: o atalho do ícone e a ação do Assistente abrem essas telas; no iPhone a Siri responde sem abrir o app",
}


def norm_aviso(t):
    return re.sub(r"\\\(\w+\)|\$\{?\w+\}?", "N", t)


def aceitas(cat):
    return {i for (c, i) in DIFERENCAS_ACEITAS if c == cat}


def comparar(cat, so_ios, so_and):
    nao = (so_ios | so_and) - aceitas(cat)
    confere(f"{cat}: iguais nos dois apps", not nao, f"só iPhone {sorted(so_ios - aceitas(cat))}; só Android {sorted(so_and - aceitas(cat))}")


# 1. rotas resolvidas no aparelho (o mesmo conjunto)
r_ios = set(re.findall(r'"([a-z_]+)"', re.search(r"static let rotasLocais[^=]*=\s*\[(.*?)\]", todo_ios, re.S).group(1)))
r_and = set(re.findall(r'"([a-z_]+)"', re.search(r"val ROTAS_LOCAIS\s*=\s*setOf\((.*?)\)", todo_and, re.S).group(1)))
comparar("rota local", r_ios - r_and, r_and - r_ios)

# 2. destinos de notificação
bloco = re.search(r"private func abrirDestino\(\)(.*?)\n    }\n", ios["Telas.swift"], re.S).group(1)
d_ios = set(re.findall(r'case "([a-z]+)"', bloco)) | ({"sugestao:"} if 'hasPrefix("sugestao:")' in bloco else set())
bloco_a = re.search(r"private fun receber\(i: Intent\?\)(.*?)\n    }\n", andr["MainActivity.kt"], re.S).group(1)
d_and = set(re.findall(r'^\s*"([a-z]+)" ->', bloco_a, re.M)) | ({"sugestao:"} if "sugestaoId" in todo_and else set())
comparar("destino", d_ios - d_and, d_and - d_ios)

# 3. abas principais
a_ios = set(re.findall(r'\.tabItem \{ Label\("([^"]+)"', todo_ios))
abas_and = set(re.findall(r'"([^"]+)"', re.search(r"private val ABAS = listOf\((.*?)\)", andr["Raiz.kt"]).group(1)))   # o Android declara as abas por lista
principais = {"Resumo", "Medidas", "Acompanhamento", "Prontuário"}
confere("abas principais: as mesmas nos dois apps", (a_ios & principais) == abas_and == principais, f"iPhone {sorted(a_ios & principais)}; Android {sorted(abas_and)}")

# 4. tipos de aviso que o app gera
av_ios = {norm_aviso(x) for x in re.findall(r'"((?:Saúde|Studio Health): [^"]+)"', todo_ios)}
av_and = {norm_aviso(x) for x in re.findall(r'"((?:Saúde|Studio Health): [^"]+)"', todo_and)}
comparar("aviso", av_ios - av_and, av_and - av_ios)

# 5. toda diferença aceita ainda existe (limpeza: motivo que perdeu o sentido sai da lista)
vivas = {("aviso", x) for x in (av_ios ^ av_and)} | {("destino", x) for x in (d_ios ^ d_and)} | {("rota local", x) for x in (r_ios ^ r_and)}
mortas = set(DIFERENCAS_ACEITAS) - vivas
confere("nenhuma diferença aceita ficou velha", not mortas, str(sorted(mortas)))
print("Tudo certo." if not falhas else f"{falhas} falha(s).")
sys.exit(1 if falhas else 0)

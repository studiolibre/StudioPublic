#!/usr/bin/env python3
"""Gera cloudflare/fixtures_saude_anomalias.json: o banco sintético de cloudflare/fixtures_saude_relatorios.json mais cenários extras e o que o Python
(studio_anomalias, studio_saude_rotina) produz em vários dias, para o teste da porta em JS (cloudflare/teste_saude_anomalias.mjs).
Antes: python3 scripts/gerar_fixtures_saude_relatorios.py (gera o banco base). Uso: python3 scripts/gerar_fixtures_saude_anomalias.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["TZ"] = "America/Sao_Paulo"
os.environ["STUDIO_DB_DIR"] = tempfile.mkdtemp(prefix="fixano_")
import studio_banco as banco  # noqa: E402
import studio_saude as s  # noqa: E402
import studio_anomalias as an  # noqa: E402
import studio_saude_rotina as rot  # noqa: E402

base = json.loads((RAIZ / "cloudflare" / "fixtures_saude_relatorios.json").read_text(encoding="utf-8"))["banco"]
s._garantir_banco()
con = banco.conectar()


def ins(tabela, linha):
    linha = dict(linha)
    linha.setdefault("atualizado", "2026-12-09T14:00:00-03:00")
    cols = list(linha)
    con.execute(f"INSERT OR REPLACE INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [linha[c] for c in cols])


for t, linhas in base.items():
    for l in linhas:
        ins(t, {k: v for k, v in l.items() if k != "pessoa"})
HOJE = datetime(2026, 12, 9)
d = lambda n: (HOJE - timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731
# cenário extra: ruído alto, temperatura, distúrbios respiratórios e dados impossíveis (cobrem exposição, x:, suspeito)
for n in range(0, 45):
    ins("saude_diaria", {"dia": d(n), "metrica": "x:environmental_audio_exposure", "valor": 62.0 + (n % 5) * 0.6 + (14 if n == 0 else 0), "unidade": "dB"})
    ins("saude_diaria", {"dia": d(n), "metrica": "x:body_temperature", "valor": 36.4 + (n % 4) * 0.05 + (1.4 if n == 0 else 0), "unidade": "°C"})
    ins("saude_diaria", {"dia": d(n), "metrica": "x:breathing_disturbances", "valor": 9.0 + (n % 6) + (30 if n == 0 else 0), "unidade": ""})
    ins("saude_diaria", {"dia": d(n), "metrica": "x:weight_body_mass", "valor": 78.0 + (n % 3) * 0.2 if n != 0 else 612.0, "unidade": "kg"})
    ins("saude_diaria", {"dia": d(n), "metrica": "x:novo_exemplo_de_metrica", "valor": 10.0 + (n % 7) + (40 if n == 0 else 0), "unidade": ""})
for n in range(0, 12):   # métrica com pouco histórico
    ins("saude_diaria", {"dia": d(n), "metrica": "x:vo2_max_curto", "valor": 40.0 + n * 0.1, "unidade": ""})
ins("saude_diaria", {"dia": d(0), "metrica": "ruido_pico_hora", "valor": 19 * 60 + 5, "unidade": ""})
ins("saude_diaria", {"dia": d(0), "metrica": "spo2_min_hora", "valor": 3 * 60 + 12, "unidade": ""})
ins("saude_diaria", {"dia": d(1), "metrica": "spo2_min_hora", "valor": 4 * 60 + 40, "unidade": ""})
# cenário de estresse: o dia 5 depois de "hoje" (sem treino nos dois dias anteriores) sai do normal em vários sinais ao mesmo tempo; o dia 0 tem pulso alto explicado pelo treino
D5 = d(-5)
for m, v in {"fc_repouso": 78, "hrv": 22, "resp": 18.5, "spo2": 92.5, "spo2_min": 84, "sono_total": 250, "sono_profundo": 25, "sono_rem": 30, "fc_min": 66, "fc_media": 96,
             "x:breathing_disturbances": 40, "x:apple_sleeping_wrist_temperature": 1.2}.items():
    ins("saude_diaria", {"dia": D5, "metrica": m, "valor": v, "unidade": ""})
for dd, extra in ((D5, 28), (d(0), 22)):
    for h in range(0, 13):
        for m in con.execute("SELECT fc_min, fc_media, fc_max, leituras FROM fc_hora WHERE dia = ? AND hora = ?", (d(1), h)).fetchall():
            ins("fc_hora", {"dia": dd, "hora": h, "fc_min": m["fc_min"] + extra, "fc_media": m["fc_media"] + extra, "fc_max": m["fc_max"] + extra, "leituras": m["leituras"] or 5})
for n in range(1, 40):   # base do tempo "x:apple_sleeping_wrist_temperature"
    ins("saude_diaria", {"dia": d(n), "metrica": "x:apple_sleeping_wrist_temperature", "valor": 0.1 + (n % 5) * 0.05, "unidade": "°C"})
con.commit()
banco_dump = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t}")] for t in ["saude_diaria", "fc_hora", "treinos", "ecg", "saude_eventos"]}
con.close()

dias = [d(0), d(1), d(3), d(8), d(21), d(-1), d(-2), d(40), D5]
esperado = {}
for dia in dias:
    r = an.analisar(dia)
    esperado[dia] = {
        "relatorio": an.relatorio(dia),
        "resumo": rot.montar_resumo(dia),
        "achados": [[a["chave"], a["nivel"], a.get("tipo"), round(a["z"], 6)] for a in r["achados"]],
        "combos": [c["chave"] for c in r["combos"]],
        "analisadas": r["analisadas"],
    }
saida = {"banco": banco_dump, "dias": dias, "esperado": esperado}
(RAIZ / "cloudflare" / "fixtures_saude_anomalias.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("ok", {k: (len(v["achados"]), v["combos"], v["analisadas"]) for k, v in esperado.items()})

#!/usr/bin/env python3
"""Gera cloudflare/fixtures_saude_relatorios.json: banco sintético de saúde (data fixa 2026-12-09) e o texto que o Python (studio_saude) produz
para cada relatório, para o teste da porta em JS (cloudflare/teste_saude_relatorios.mjs).
Uso: python3 scripts/gerar_fixtures_saude_relatorios.py"""
import json
import os
import random
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["TZ"] = "America/Sao_Paulo"
os.environ["STUDIO_DB_DIR"] = tempfile.mkdtemp(prefix="fixrel_")
import studio_banco as banco  # noqa: E402
import studio_saude as s  # noqa: E402

AGORA = datetime(2026, 12, 9, 14, 30, 0)


class _DT(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(AGORA.year, AGORA.month, AGORA.day, AGORA.hour, AGORA.minute, AGORA.second, tzinfo=tz)


s.datetime = _DT
rnd = random.Random(7)
s._garantir_banco()
con = banco.conectar()
ATUAL = "2026-12-09T14:00:00-03:00"


def ins(tabela, linha):
    linha = dict(linha)
    linha.setdefault("atualizado", ATUAL)
    cols = list(linha)
    con.execute(f"INSERT OR REPLACE INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [linha[c] for c in cols])


def dia(n):
    return (AGORA - timedelta(days=n)).strftime("%Y-%m-%d")


for n in range(0, 160):
    d = dia(n)
    sem = (AGORA - timedelta(days=n)).weekday()
    if n % 11 == 5:
        continue   # dias sem dado
    sono = rnd.gauss(410, 55) - (30 if sem in (0, 1) else 0) + (25 if sem == 5 else 0)
    if n == 20:
        sono = 120   # noite incompleta
    v = {"fc_repouso": rnd.gauss(58, 2.5) + (4 if n < 6 else 0), "hrv": rnd.gauss(48, 7) - (8 if n < 6 else 0) + (sono - 410) * 0.05,
         "resp": rnd.gauss(14.5, 0.6), "spo2": rnd.gauss(96.5, 0.8), "spo2_min": rnd.gauss(92.5, 1.5), "sono_total": sono,
         "sono_profundo": sono * rnd.uniform(0.12, 0.2), "sono_rem": sono * rnd.uniform(0.16, 0.24), "sono_cama": sono + rnd.uniform(15, 45), "sono_inicio": rnd.gauss(660, 70), "sono_acordado": max(0, rnd.gauss(25, 15)), "sono_despertares": rnd.randint(0, 5),
         "passos": max(500, rnd.gauss(7800, 2800)) + (1500 if sem == 5 else 0), "energia": max(80, rnd.gauss(520, 130)),
         "x:apple_exercise_time": max(0, rnd.gauss(32, 18)), "x:vo2_max": rnd.gauss(41, 0.8), "x:walking_heart_rate_average": rnd.gauss(96, 4),
         "x:cardio_recovery": rnd.gauss(28, 4), "fc_min": rnd.gauss(52, 3), "fc_max": rnd.gauss(142, 12), "fc_media": rnd.gauss(74, 4)}
    if n == 0:
        for m in ("resp", "spo2", "spo2_min", "sono_profundo", "sono_rem", "sono_cama", "x:vo2_max", "x:cardio_recovery", "x:walking_heart_rate_average"):
            v.pop(m)
        v["passos"] = 3120.4
        v["energia"] = 210.7
        v["x:apple_exercise_time"] = 14
    if n == 1:
        v["spo2_min"] = 89.0
    for m, x in v.items():
        ins("saude_diaria", {"dia": d, "metrica": m, "valor": round(x, 2), "unidade": ""})

for n in range(0, 40):
    d = dia(n)
    for h in range(0, 24 if n else 13):
        if rnd.random() < 0.12:
            continue
        base = 55 if h <= 6 else 78
        base += 10 if (n == 0 and h <= 6) else 0
        mn, md = base - rnd.uniform(3, 9), base + rnd.uniform(-3, 6)
        mx = md + rnd.uniform(5, 70 if h > 7 else 12)
        ins("fc_hora", {"dia": d, "hora": h, "fc_min": round(mn, 1), "fc_media": round(md, 1), "fc_max": round(mx, 1), "leituras": rnd.randint(2, 30)})

for n, (tipo, dur, km, kcal, fm, rec) in enumerate([("Corrida", 32, 5.2, 310, 152, 31), ("Caminhada", 55, 4.1, 190, 108, None), ("Corrida", 41, 6.8, 400, 158, 26),
                                                  ("Força", 48, None, 220, 118, 22), ("Corrida", 28, 4.5, 280, 149, 30), ("Ciclismo", 75, 22.4, 520, 131, 24),
                                                  ("Caminhada", 40, 3.3, 150, 104, None), ("Corrida", 36, 5.9, 350, 155, 33)]):
    d = dia(n * 4 + 1)
    ins("treinos", {"id": f"T{n}", "dia": d, "inicio": d + "T07:00:00-03:00", "fim": d + "T08:00:00-03:00", "tipo": tipo, "tipo_original": tipo, "duracao_min": dur,
                    "distancia_km": km, "energia_kcal": kcal, "fc_media": fm, "fc_max": fm + 20, "fc_recuperacao": rec, "fc_serie": "[]", "rota": "[]", "extra": "{}"})
ins("treinos", {"id": "T99", "dia": dia(0), "inicio": dia(0) + "T06:30:00-03:00", "fim": dia(0) + "T07:10:00-03:00", "tipo": "Corrida", "tipo_original": "Running", "duracao_min": 40,
                "distancia_km": 6.1, "energia_kcal": 380, "fc_media": 154, "fc_max": 176, "fc_recuperacao": 29, "fc_serie": "[]", "rota": "[]", "extra": "{}"})

classes = ["Ritmo sinusal"] * 6 + ["Fibrilação atrial", "Inconclusivo (gravação ruim)", "Inconclusivo (frequência cardíaca alta)", "Ritmo sinusal"]
for n, c in enumerate(classes):
    d = dia(n * 9)
    ins("ecg", {"id": f"E{n}", "dia": d, "inicio": d + "T15:00:00-03:00", "classificacao": c, "classificacao_original": c, "fc_media": 70 + n, "picos": 35, "fc_forma_onda": 70 + n,
                "rr_medio_ms": 850.0 - n, "sdnn_ms": 40.0, "rmssd_ms": 35.5 + n, "pnn50": 12.0, "cv_rr": round(4.0 + n * 0.3, 2), "qualidade": "boa" if n != 7 else "ruim"})
ins("ecg", {"id": "E99", "dia": dia(0), "inicio": dia(0) + "T10:00:00-03:00", "classificacao": "Ritmo sinusal", "classificacao_original": "Sinus Rhythm", "fc_media": 66, "picos": 33,
            "fc_forma_onda": 66, "rr_medio_ms": 910.0, "sdnn_ms": 41.0, "rmssd_ms": 37.0, "pnn50": 14.0, "cv_rr": 4.4, "qualidade": "boa"})

for n, (tipo, dd, tit, val, txt) in enumerate([("sintoma", 0, "Dor de cabeça", None, "Leve"), ("sintoma", 2, "Dor de cabeça", None, "Leve"), ("sintoma", 3, "Cansaço", None, "Moderado"),
                                               ("humor", 1, "Humor do dia", 0.6, "Calmo"), ("humor", 4, "Humor do dia", -0.2, "Cansado"), ("medicamento", 0, "Remédio A", None, "Tomado 1 comprimido"),
                                               ("medicamento", 1, "Remédio A", None, "Tomado 1 comprimido"), ("medicamento", 2, "Remédio B", None, "Ignorado"),
                                               ("aviso_fc", 5, "Frequência alta", 125, "acima de 120 bpm"), ("aviso_fc", 12, "Ritmo irregular", None, "aviso do relógio")]):
    ins("saude_eventos", {"id": f"V{n}", "tipo": tipo, "dia": dia(dd), "inicio": dia(dd) + f"T0{n % 9}:00:00-03:00", "titulo": tit, "valor": val, "texto": txt, "extra": "{}"})
con.commit()

TABELAS = ["saude_diaria", "fc_hora", "treinos", "ecg", "saude_eventos"]
banco_dump = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t}")] for t in TABELAS}
con.close()


def rodar(f, *a):
    try:
        return f(*a)
    except Exception as e:   # o relatório de produção engole erro e mostra texto padrão
        return f"ERRO:{type(e).__name__}:{e}"


casos = {
    "hoje": ["relatorio_hoje", []], "estado": ["relatorio_estado_atual", []], "tendencias": ["relatorio_tendencias", [90]], "tendencias30": ["relatorio_tendencias", [30]],
    "sono": ["relatorio_sono", [90]], "atividade": ["relatorio_atividade", [90]], "recuperacao": ["relatorio_recuperacao", [180]], "coracao": ["relatorio_fc", [14]],
    "ecg": ["relatorio_ecg", [365]], "treinos": ["relatorio_treinos", [30]], "treinos_corrida": ["relatorio_treinos", [60, "corrida"]], "eventos": ["relatorio_eventos", [30]], "oxigenio": ["relatorio_oxigenio", [30]],
}
esperado = {k: rodar(getattr(s, f), *a) for k, (f, a) in casos.items()}
esperado["widget"] = s.resumo_widget()
esperado["widget"].pop("gerado", None)
# Séries para gráficos e resumo da última noite (studio_graficos e studio_sono usam date.today(): fixa em 2026-12-09)
import studio_graficos as graficos  # noqa: E402
import studio_sono as sono_mod  # noqa: E402
from datetime import date as _date  # noqa: E402


class _D(_date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 9)


graficos.date = _D
sono_mod.date = _D
series = {}
for met in list(graficos.METRICAS) + ["inexistente"]:
    for dias in (30, 90, 3):
        series[f"{met}|{dias}"] = graficos.serie(met, dias)
noites = {"hoje": sono_mod.ultima_noite()}
saida = {"banco": banco_dump, "casos": casos, "esperado": esperado, "series": series, "noite": noites["hoje"]}
(RAIZ / "cloudflare" / "fixtures_saude_relatorios.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("ok", {k: (len(v) if isinstance(v, str) else "obj") for k, v in esperado.items()})

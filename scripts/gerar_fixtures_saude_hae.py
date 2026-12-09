#!/usr/bin/env python3
"""Gera cloudflare/fixtures_saude_hae.json: entrada sintética e o resultado do Python (studio_saude), para o teste da porta em JS.
Uso: python3 scripts/gerar_fixtures_saude_hae.py"""
import json
import math
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("TZ", "America/Sao_Paulo")
import studio_saude as s  # noqa: E402


def onda(fs=512, seg=30, fc=72, jitter=True):
    n = fs * seg
    x = [120 * math.sin(2 * math.pi * 0.25 * i / fs) + 15 * math.sin(2 * math.pi * 3 * i / fs) for i in range(n)]
    t, k = 0.3, 0
    while t < seg - 0.3:
        c = int(t * fs)
        for d in range(-6, 7):
            x[c + d] += 900 * math.exp(-(d * d) / 6.0) - (250 if d in (-7, 7) else 0)
        k += 1
        t += 60.0 / fc + (0.05 * math.sin(k * 1.7) if jitter else 0)
    return [round(v + 8 * math.sin(i * 0.37), 3) for i, v in enumerate(x)]


ecg = {"start": "2026-12-09 15:53:07 -0300", "end": "2026-12-09 15:53:37 -0300", "classification": "Sinus Rhythm", "averageHeartRate": 72,
       "samplingFrequency": 512, "numberOfVoltageMeasurements": 15360, "source": "Apple Watch",
       "voltageMeasurements": [{"voltage": v} for v in onda()]}
ecg2 = {"start": "2026-12-09T19:10:00Z", "classification": "Atrial Fibrillation", "averageHeartRate": 110, "samplingFrequency": 512,
        "voltageMeasurements": [{"voltage": v} for v in onda(fc=110, jitter=True)[:6000]]}
treino = {"id": "W1", "name": "Running", "start": "2026-12-08 07:00:00 -0300", "end": "2026-12-08 07:30:00 -0300", "duration": 1800,
          "distance": {"qty": 3.1, "units": "mi"}, "activeEnergyBurned": {"qty": 1255.2, "units": "kJ"}, "totalEnergy": {"qty": 300, "units": "kcal"},
          "avgSpeed": {"qty": 6, "units": "mph"}, "elevationUp": {"qty": 33, "units": "ft"}, "temperature": {"qty": 77, "units": "degF"}, "location": "Outdoor",
          "heartRateData": [{"date": "2026-12-08 07:00:30 -0300", "Avg": 120, "Min": 118, "Max": 124}, {"date": "2026-12-08 07:15:00 -0300", "Avg": 150.55},
                            {"date": "2026-12-08 07:29:50 -0300", "Avg": 160, "Max": 171}],
          "heartRateRecovery": [{"date": "2026-12-08 07:31:00 -0300", "Avg": 130}], "stepCount": [{"qty": 1000}, {"qty": 2105}],
          "route": [{"latitude": -23.55052, "longitude": -46.633308, "altitude": 760.4}], "source": {"name": "Apple Watch"}}
dados = {"workouts": [treino, {"name": "Yoga", "start": "2026-12-07T10:00:00Z", "end": "2026-12-07T10:45:00Z", "heartRate": {"avg": {"qty": 80}}}, {"name": "x"}],
         "ecg": [ecg, ecg2],
         "heartRateNotifications": [{"start": "2026-12-09 10:00:00 -0300", "heartNotification": "high_heart_rate_notification", "threshold": 120,
                                     "heartRateData": [{"qty": 125}, {"qty": 131}]}, {"start": "2026-12-09 11:00:00 -0300", "heartNotification": "irregular_rhythm_notification"}],
         "symptoms": [{"name": "Dor de cabeça", "start": "2026-12-09 09:00:00 -0300", "severity": "Leve", "cycleStart": False}],
         "stateOfMind": [{"start": "2026-12-09 20:00:00 -0300", "kind": "Humor do dia", "labels": ["Calmo", "Feliz"], "associations": ["Trabalho"], "valence": 0.6, "valenceClassification": "Agradável"}],
         "medications": [{"displayText": "Remédio A", "start": "2026-12-09 08:00:00 -0300", "dosage": 1, "status": "Tomado", "units": "comprimido"}],
         "cycleTracking": [{"name": "Fluxo", "start": "2026-12-09 00:00:00 -0300", "value": "Médio"}],
         "metrics": [{"name": "heart_rate", "data": [
             {"date": "2026-12-09 08:05:00 -0300", "Avg": 70, "Min": 60, "Max": 90}, {"date": "2026-12-09 08:40:00 -0300", "Avg": 80, "Min": 65, "Max": 100},
             {"date": "2026-12-09 09:10:00 -0300", "Avg": 75.55}, {"date": "2026-12-09T23:30:00Z", "Avg": 66, "Min": 61, "Max": 71}]}]}
esperado_ecg = []
for e in dados["ecg"]:
    volts = [p["voltage"] for p in e["voltageMeasurements"]]
    esperado_ecg.append({"analise": s.analisar_onda(volts, e["samplingFrequency"], e.get("averageHeartRate")), "classificacao": s.classificacao_pt(e["classification"])})
ag = s.AgregadorFC()
for p in dados["metrics"][0]["data"]:
    d = s._dt(p["date"])
    loc = s._local(d)
    ag.add(loc.strftime("%Y-%m-%d"), loc.hour, p["Avg"], p.get("Min"), p.get("Max"))
fc = [{"dia": d, "hora": h, "fc_min": round(c[0], 1), "fc_media": round(c[2] / c[3], 1), "fc_max": round(c[1], 1), "leituras": c[3]} for (d, h), c in ag.h.items()]
treinos = [t for t in (s.treino_de_hae(w) for w in dados["workouts"]) if t]
for t in treinos:
    t["fc_serie"] = json.dumps(s._reduz(t["fc_serie"], 600), separators=(",", ":"))
    t["rota"] = json.dumps(s._reduz(t["rota"], 400), separators=(",", ":"))
    t["extra"] = json.dumps(t.get("extra") or {}, ensure_ascii=False)[:4000]
saida = {"dados": dados, "ecg": esperado_ecg, "eventos": s.eventos_de_hae(dados), "fc_hora": fc, "treinos": treinos,
         "datas": [{"entrada": x, "iso": s._iso(s._dt(x)), "dia": s._local(s._dt(x)).strftime("%Y-%m-%d"), "epoch": s._epoch(s._dt(x))}
                   for x in ("2026-12-09 15:53:07 -0300", "2026-12-09T19:10:00Z", "2026-12-09 01:00:00", "2026-12-09T23:30:00+00:00", "2026-12-07 10:00:00 +0100")]}
(RAIZ / "cloudflare" / "fixtures_saude_hae.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8")
print("ok", len(saida["eventos"]), "eventos", len(treinos), "treinos")

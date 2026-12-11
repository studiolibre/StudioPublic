#!/usr/bin/env python3
"""Testa a cópia de continuidade: envio só do que mudou, cifra no Mac, restauração conferida, interruptor e caminhos seguros (R2 simulado)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import io
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(RAIZ))
import studio_continuidade as hc  # noqa: E402

falhas = 0


def confere(nome, ok, detalhe=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome)
    if not ok:
        falhas += 1
        print("     " + str(detalhe)[:400])


class S3Falso:
    def __init__(self):
        self.o, self.puts = {}, 0

    def put_object(self, Bucket, Key, Body):
        self.o[Key] = bytes(Body)
        self.puts += 1

    def get_object(self, Bucket, Key):
        if Key not in self.o:
            raise KeyError(Key)
        return {"Body": io.BytesIO(self.o[Key])}


def banco(p, linhas):
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE IF NOT EXISTS t (v TEXT)")
    for l in linhas:
        con.execute("INSERT INTO t VALUES (?)", (l,))
    con.commit()
    con.close()


ENV = {"STUDIO_CONTINUIDADE": "1", "STUDIO_CONTINUIDADE_SENHA": "senha-de-teste", "STUDIO_R2_ENDPOINT": "https://x", "STUDIO_R2_BUCKET": "b",
       "STUDIO_R2_KEY_ID": "k", "STUDIO_R2_SECRET": "s"}
raiz = Path(tempfile.mkdtemp())
banco(raiz / "db" / "studiolibre.db", ["segredo-de-saude-123"])
banco(raiz / "finance" / "financas.db", ["saldo-9999"])
(raiz / "db" / "leia.txt").write_text("fora")
confere("arquivos da cópia: só bancos e configurações de avisos", hc.arquivos(raiz) == ["db/studiolibre.db", "finance/financas.db"], hc.arquivos(raiz))
raiz_p = Path(tempfile.mkdtemp())
banco(raiz_p / "db" / "studiolibre.db", ["dono"])
banco(raiz_p / "db" / "people" / "convidada-1" / "studiolibre.db", ["dado-da-convidada"])
banco(raiz_p / "db" / "people" / "convidada-1" / "copies" / "studiolibre-2026-11-25.db", ["copia-local"])
confere("o banco de cada pessoa entra na cópia; as cópias locais dela, não",
        hc.arquivos(raiz_p) == ["db/people/convidada-1/studiolibre.db", "db/studiolibre.db"], hc.arquivos(raiz_p))

(raiz_p / "health" / "archive").mkdir(parents=True)
(raiz_p / "health" / "archive" / "exame.pdf").write_bytes(b"pdf")
(raiz_p / "health" / "inbox").mkdir()
(raiz_p / "health" / "inbox" / "novo.pdf").write_bytes(b"pdf")
(raiz_p / "health" / "people" / "convidada-1" / "review").mkdir(parents=True)
(raiz_p / "health" / "people" / "convidada-1" / "review" / "receita.pdf").write_bytes(b"pdf")
confere("documentos já lidos ou em revisão entram na cópia; a entrada, não",
        "health/archive/exame.pdf" in hc.arquivos(raiz_p) and "health/people/convidada-1/review/receita.pdf" in hc.arquivos(raiz_p)
        and not any("inbox" in a for a in hc.arquivos(raiz_p)), hc.arquivos(raiz_p))
r = hc.enviar(raiz, dict(ENV, STUDIO_CONTINUIDADE="0"), S3Falso())
confere("interruptor desligado não envia nada", r.get("desligado") is True)
s3 = S3Falso()
r = hc.enviar(raiz, ENV, s3)
confere("primeiro envio manda os dois bancos e o manifesto", sorted(r["enviados"]) == ["db/studiolibre.db", "finance/financas.db"] and s3.puts == 3, (r, s3.puts))
confere("nada vai em texto claro para o R2", not any(b"segredo-de-saude-123" in v or b"saldo-9999" in v or b"SQLite format" in v for v in s3.o.values()))
puts = s3.puts
r = hc.enviar(raiz, ENV, s3)
confere("sem mudança não reenvia nada", r["enviados"] == [] and s3.puts == puts and len(r["iguais"]) == 2, (r, s3.puts))
banco(raiz / "finance" / "financas.db", ["novo-lancamento"])
r = hc.enviar(raiz, ENV, s3)
confere("só o banco que mudou é reenviado", r["enviados"] == ["finance/financas.db"], r)

# envio automático (agente do Mac)
s3a = S3Falso()
confere("envio automático desligado não faz nada", hc.uma_rodada(raiz, dict(ENV, STUDIO_CONTINUIDADE="0"), s3a) is None and s3a.puts == 0)
confere("dentro do contêiner de continuidade não envia", hc.uma_rodada(raiz, dict(ENV, STUDIO_CONTINUIDADE_MODO="1"), s3a) is None and s3a.puts == 0)
ra = hc.uma_rodada(raiz, ENV, s3a)
confere("envio automático manda o que mudou", ra["ok"] and sorted(ra["enviados"]) == ["db/studiolibre.db", "finance/financas.db"], ra)
confere("envio automático seguinte não reenvia o que não mudou", hc.uma_rodada(raiz, ENV, s3a)["enviados"] == [])
confere("falha no envio automático vira resultado, não exceção", hc.uma_rodada(raiz, dict(ENV, STUDIO_CONTINUIDADE_SENHA=""), s3a)["ok"] is False)
confere("intervalo: padrão 15 min, mínimo 5, máximo 1440, valor ruim volta ao padrão", hc.intervalo_s({}) == 900 and hc.intervalo_s({"STUDIO_CONTINUIDADE_INTERVALO_MIN": "1"}) == 300
        and hc.intervalo_s({"STUDIO_CONTINUIDADE_INTERVALO_MIN": "99999"}) == 86400 and hc.intervalo_s({"STUDIO_CONTINUIDADE_INTERVALO_MIN": "x"}) == 900)
_dormiu = []
_real = hc.uma_rodada
hc.uma_rodada = lambda *a, **k: None   # o laço do teste nunca envia nada de verdade
hc.vigiar(dormir=_dormiu.append, rodadas=2)
hc.uma_rodada = _real
confere("o laço dorme o intervalo entre as rodadas e termina quando pedido", len(_dormiu) == 2 and all(d >= 300 for d in _dormiu), _dormiu)

destino = Path(tempfile.mkdtemp())
rr = hc.restaurar(destino, ENV, s3)
con = sqlite3.connect(destino / "finance" / "financas.db")
linhas = [x[0] for x in con.execute("SELECT v FROM t ORDER BY rowid")]
con.close()
confere("restauração devolve os dados do Mac", rr["ok"] and linhas == ["saldo-9999", "novo-lancamento"] and (destino / "db" / "studiolibre.db").exists(), (rr, linhas))
confere("a cópia restaurada passa na integridade", sqlite3.connect(destino / "db" / "studiolibre.db").execute("PRAGMA integrity_check").fetchone()[0] == "ok")

try:
    hc.restaurar(Path(tempfile.mkdtemp()), dict(ENV, STUDIO_CONTINUIDADE_SENHA="outra"), s3)
    confere("senha errada não restaura", False)
except Exception:  # noqa: BLE001
    confere("senha errada não restaura", True)
chave = hc._chave_objeto("db/studiolibre.db")
s3.o[chave] = s3.o[hc._chave_objeto("finance/financas.db")]   # objeto trocado: a soma não confere
destino2 = Path(tempfile.mkdtemp())
try:
    hc.restaurar(destino2, ENV, s3)
    confere("cópia adulterada é recusada e não grava nada", False)
except Exception:  # noqa: BLE001
    confere("cópia adulterada é recusada e não grava nada", not any(destino2.rglob("*.db")))
try:
    hc.restaurar(Path(tempfile.mkdtemp()), ENV, S3Falso())
    confere("sem cópia no R2 dá erro claro", False)
except RuntimeError as ex:
    confere("sem cópia no R2 dá erro claro", "não há cópia" in str(ex))
st = hc.status(ENV, s3)
confere("status mostra a data e os arquivos", st["ok"] and st["quando"] and "finance/financas.db" in st["arquivos"], st)
try:
    hc.enviar(raiz, dict(ENV, STUDIO_CONTINUIDADE_SENHA=""), s3)
    confere("sem senha o envio falha", False)
except RuntimeError:
    confere("sem senha o envio falha", True)

# Hashes dos aparelhos do Controls seguem para a nuvem (só do Controls, sem datas, nunca o token).
import json
import tempfile as _tf
_d = Path(_tf.mkdtemp()); (_d / "db").mkdir()
(_d / "db" / "app_tokens.json").write_text(json.dumps({"h1": {"pessoa": "dono", "servico": "controls", "papel": "dono", "quem": "X", "email": "e", "criado": 1}, "h2": {"pessoa": "dono", "servico": "health"}}))
_vistos = []
os.environ["STUDIO_DB_DIR"] = str(_d / "db")
_r = hc.publicar_tokens(_d, {"STUDIO_CONTINUIDADE_SENHA": "s"}, post=lambda u, b, s: _vistos.append((u, json.loads(b), s)), buscar=lambda u, s: {"ok": True, "tokens": {}, "revogados": []})
confere("publica os hashes do Controls e do Health com o serviço, sem data de criação, com a senha", _r["ok"] and sorted(_vistos[0][1]["tokens"]) == ["h1", "h2"] and _vistos[0][1]["tokens"]["h1"]["servico"] == "controls" and _vistos[0][1]["tokens"]["h2"]["servico"] == "health" and "criado" not in _vistos[0][1]["tokens"]["h1"] and _vistos[0][2] == "s" and _vistos[0][0].endswith("/api/app/v1/nuvem/tokens"))
confere("sem senha não publica", not hc.publicar_tokens(_d, {})["ok"])

# Aparelhos criados pela nuvem: o Mac passa a aceitá-los (só o hash) e avisa a nuvem quando um é revogado aqui.
_h = "a" * 64
_r = hc.publicar_tokens(_d, {"STUDIO_CONTINUIDADE_SENHA": "s"}, post=lambda u, b, s: _vistos.append((u, json.loads(b), s)),
                        buscar=lambda u, s: {"ok": True, "tokens": {_h: {"pessoa": "dono", "servico": "controls", "papel": "dono", "nome": "iPhone", "quem": "", "email": "e"}, "xx": {"servico": "controls"}, "b" * 64: {"servico": "health"}}, "revogados": []})
_reg = json.loads((_d / "db" / "app_tokens.json").read_text())
confere("o Mac aceita o hash da nuvem (do Controls e do Health, com hash válido)", _h in _reg and _reg[_h]["nuvem"] is True and "xx" not in _reg and _reg["b" * 64]["servico"] == "health" and _reg[_h]["servico"] == "controls", list(_reg))
confere("o hash vindo da nuvem volta no envio sem ser revogado", _h in _vistos[-1][1]["tokens"] and _vistos[-1][1]["revogar"] == [])
del _reg[_h]
(_d / "db" / "app_tokens.json").write_text(json.dumps(_reg))
_r = hc.publicar_tokens(_d, {"STUDIO_CONTINUIDADE_SENHA": "s"}, post=lambda u, b, s: _vistos.append((u, json.loads(b), s)), buscar=lambda u, s: {"ok": True, "tokens": {}, "revogados": []})
confere("aparelho da nuvem apagado no Mac é avisado como revogado", _vistos[-1][1]["revogar"] == [_h] and _r["revogados"] == 1, _vistos[-1][1])
_r = hc.publicar_tokens(_d, {"STUDIO_CONTINUIDADE_SENHA": "s"}, post=lambda u, b, s: _vistos.append((u, json.loads(b), s)), buscar=lambda u, s: {"ok": True, "tokens": {}, "revogados": []})
confere("a revogação é avisada uma vez só", _vistos[-1][1]["revogar"] == [])
confere("falha ao falar com a nuvem devolve erro sem quebrar", not hc.publicar_tokens(_d, {"STUDIO_CONTINUIDADE_SENHA": "s"}, buscar=lambda u, s: (_ for _ in ()).throw(OSError("sem rede")))["ok"])

# Token do Controls desconhecido: o Mac consulta a nuvem antes de recusar.
import studio_app_api as _aa
_t = "sa_" + "m" * 40
_h2 = _aa._hash(_t)
_r = hc.puxar_tokens({"STUDIO_CONTINUIDADE_SENHA": "s"}, buscar=lambda u, s_: {"ok": True, "tokens": {_h2: {"pessoa": "dono", "servico": "controls", "papel": "dono"}}, "revogados": []})
confere("puxar_tokens aceita o aparelho novo da nuvem", _r["ok"] and _r["novos"] == 1 and _aa.registro(_t, "controls") is not None, _r)
confere("sem senha, puxar_tokens não consulta", not hc.puxar_tokens({})["ok"])

# Migração do histórico de saúde para o D1.
_md = Path(tempfile.mkdtemp())
os.environ["STUDIO_DB_DIR"] = str(_md)
import importlib, studio_banco as _bn
importlib.reload(_bn)
_bn.iniciar()
_bn.gravar("saude_diaria", [{"dia": "2026-12-01", "metrica": "passos", "valor": 1000, "unidade": "count"}])
(_md / "horas.json").write_text(json.dumps({"2026-12-01|passos": {"h": {"8": 500}, "dia": 500}}))
import studio_saude as _sd
_sd.processar_hae({"data": {"ecg": [{"start": "2026-12-09 15:53:07 -0300", "classification": "Sinus Rhythm", "samplingFrequency": 512,
                                      "voltageMeasurements": [{"voltage": float(i % 50)} for i in range(600)]}],
                            "symptoms": [{"name": "Cansaço", "start": "2026-12-09 09:00:00 -0300"}]}})
_corpos = []
_r = hc.migrar_saude({"STUDIO_CONTINUIDADE_SENHA": "s"}, post=lambda u, b, s_: (_corpos.append((u, json.loads(b), s_)), {"ok": True})[1])
confere("migrar_saude envia métricas e horas do dono", _r["ok"] and _r["pessoas"] == {"dono": 1} and _corpos[0][1]["pessoa"] == "dono" and _corpos[0][1]["diaria"][0]["metrica"] == "passos" and "2026-12-01|passos" in _corpos[1][1]["horas"], _corpos)
_hae = {t: v for c in _corpos for t, v in c[1].get("hae", {}).items()}
confere("migrar_saude leva ECG, ondas e eventos ao D1", len(_hae.get("ecg", [])) == 1 and len(_hae.get("saude_eventos", [])) == 1 and isinstance(_hae["ecg_ondas"][0]["amostras"], str) and _hae["ecg"][0]["id"].startswith("ecg|"), list(_hae))
confere("migrar_saude usa a rota e a senha da continuidade", _corpos[0][0].endswith("/api/app/v1/nuvem/saude") and _corpos[0][2] == "s")
confere("sem senha, migrar_saude não envia", not hc.migrar_saude({})["ok"])
confere("recusa da nuvem interrompe a migração", not hc.migrar_saude({"STUDIO_CONTINUIDADE_SENHA": "s"}, post=lambda u, b, s_: {"ok": False})["ok"])
print("\nFALHAS:", falhas)
sys.exit(1 if falhas else 0)

#!/usr/bin/env python3
"""Teste da central de notificações (app primeiro, Bark como reserva do dono) e do resumo diário de saúde por pessoa. Sem rede."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ["STUDIO_DB_DIR"] = str(TMP / "banco")

import studio_banco as banco  # noqa: E402
import studio_notificar as nt  # noqa: E402
import studio_pessoas as pes  # noqa: E402
import studio_saude_rotina as rot  # noqa: E402

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f"\n     {extra}"))
    falhas += 0 if ok else 1


A, B = pes.id_da("a@exemplo.test"), pes.id_da("b@exemplo.test")
T1, T2 = "ab" * 32, "cd" * 32
confere("token inválido é recusado", not nt.registrar(A, "xyz") and not nt.registrar("nao valida", T1) and not nt.registrar(A, "zz" * 32))
confere("aparelho registrado", nt.registrar(A, T1) and nt.tem_app(A) and not nt.tem_app(B))
nt.registrar(B, T1)
confere("o token passa para a conta nova e sai da anterior", nt.tem_app(B) and not nt.tem_app(A))
for i in range(7):
    nt.registrar(A, f"{i:02x}" * 32)
confere("no máximo 5 aparelhos por pessoa", len(nt.aparelhos(A)) == 5)
nt.remover(A, "00" * 32)
confere("aparelho removido", all(x["token"] != "00" * 32 for x in nt.aparelhos(A)))
confere("o arquivo de aparelhos é privado", (nt._arquivo().stat().st_mode & 0o077) == 0)

# envio
barks, apns = [], []
nt.bark.enviar_bark = lambda p: barks.append(p) or True
nt._enviar_apns = lambda ap, p: apns.append((ap["token"], p)) or 200
pay = {"title": "Studio Health: aviso novo", "body": "Abra a subaba Alertas.", "group": "saude", "level": "active", "url": "https://health.studiolibre.io/alertas"}
os.environ["STUDIO_BARK_SAUDE"] = "1"   # reserva do Bark ligada só para conferir o caminho antigo
confere("APNs desligado: o dono recebe pelo Bark", nt.enviar(pay, pes.DONO) and len(barks) == 1 and not apns)
confere("APNs desligado: convidado sem o app não recebe nada", not nt.enviar(pay, B) and len(barks) == 1)
chave = TMP / "k.p8"
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
chave.write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
os.environ.update({"STUDIO_APNS": "1", "STUDIO_APNS_KEY_ID": "ABC123DEFG", "STUDIO_APNS_TEAM_ID": "TEAM123456", "STUDIO_APNS_KEY_FILE": str(chave)})
confere("APNs configurado", nt.configurado())
confere("convidado com o app recebe pelo app, não pelo Bark", nt.enviar(pay, B) and apns and len(barks) == 1)
nt.registrar(pes.DONO, "ef" * 32)
apns.clear()
confere("o dono com o app recebe pelo app, sem Bark", nt.enviar(pay, pes.DONO) and len(apns) == 1 and len(barks) == 1)
nt._enviar_apns = lambda ap, p: 410
confere("token que a Apple recusa (410) é removido do cadastro", not nt.enviar(pay, B) and not nt.tem_app(B))
nt._enviar_apns = lambda ap, p: 0
confere("falha do APNs: o dono ainda recebe pelo Bark", nt.enviar(pay, pes.DONO) and len(barks) == 2)
del os.environ["STUDIO_BARK_SAUDE"]
antes = len(barks)
confere("padrão: aviso do Health nunca vai ao Bark, nem sem o app", not nt.enviar(pay, pes.DONO) and len(barks) == antes)
confere("o Bark continua valendo para o aviso de outro serviço", nt.enviar(dict(pay, group="miner"), pes.DONO) and len(barks) == antes + 1)
corpo = nt._corpo_apns(pay)
confere("corpo do APNs: título, texto, nível, grupo e link", corpo["aps"]["alert"]["title"] == pay["title"] and corpo["aps"]["thread-id"] == "saude" and corpo["url"] == pay["url"])
j = nt._jwt().split(".")
confere("assinatura ES256 no formato esperado (64 bytes)", len(j) == 3 and len(__import__("base64").urlsafe_b64decode(j[2] + "==")) == 64)

# resumo diário por pessoa
hoje = datetime.now().strftime("%Y-%m-%d")
ontem = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
with pes.definir(B), banco.da_pessoa(B):
    import studio_saude as saude  # noqa: E402
    saude._garantir_banco()
    banco.gravar("saude_diaria", [{"dia": hoje, "metrica": "sono_total", "valor": 440, "unidade": "min"}, {"dia": ontem, "metrica": "passos", "valor": 8123, "unidade": ""}])
    t = rot.montar_resumo(hoje)
    confere("o resumo traz sono, passos e o aviso de que não é diagnóstico", "7 h 20 min" in t and "8123" in t and "não é diagnóstico" in t, t)
    nt.registrar(B, T2)
    nt._enviar_apns = lambda ap, p: 200
    r = rot.resumo_do_dia(hoje)
    confere("resumo do dia gravado e avisado pelo app", r.get("feito") and r.get("app"), r)
    confere("o resumo só sai uma vez por dia", not rot.resumo_do_dia(hoje).get("feito"))
with pes.definir(A), banco.da_pessoa(A):
    saude._garantir_banco()
    confere("sem dados recentes, não há resumo", rot.resumo_do_dia(hoje).get("motivo") == "sem dados recentes")
manha = datetime.now().replace(hour=4, minute=0)
confere("antes das 7h ninguém recebe resumo", rot.rodar_convidados(manha) == {})
import studio_pastas  # noqa: E402
(Path(studio_pastas.people(banco._RAIZ)) / B).mkdir(parents=True, exist_ok=True)
(Path(studio_pastas.people(banco._RAIZ)) / A).mkdir(parents=True, exist_ok=True)
saida = rot.rodar_convidados(datetime.now().replace(hour=7, minute=5))
confere("a rotina percorre os convidados e nunca o dono", pes.DONO not in saida and B in saida, saida)
print("Tudo certo." if not falhas else f"{falhas} falha(s).")
sys.exit(1 if falhas else 0)

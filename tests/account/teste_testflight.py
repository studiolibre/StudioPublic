#!/usr/bin/env python3
"""Teste de studio_testflight.py com um App Store Connect de mentira: grupo Convidados, tester, build e retirada."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import os
import sys
import tempfile

import studio_testflight as tf

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f"\n     {extra}"))
    falhas += 0 if ok else 1


for k in ("STUDIO_ASC_KEY_ID", "STUDIO_ASC_ISSUER_ID", "STUDIO_ASC_KEY_PATH"):
    os.environ.pop(k, None)
tf.config.ler = lambda: []
confere("sem as variáveis, diz o que falta e não chama a Apple", "STUDIO_ASC_KEY_ID" in tf.configurado() and "não alterado" in tf.adicionar("a@x.com", "Ana", ["saude"])[0])

# chave de verdade, só para conferir o formato do token
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
chave = ec.generate_private_key(ec.SECP256R1())
arq = _Path(tempfile.mkdtemp()) / "AuthKey.p8"
arq.write_bytes(chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
os.environ.update({"STUDIO_ASC_KEY_ID": "KID123", "STUDIO_ASC_ISSUER_ID": "iss-1", "STUDIO_ASC_KEY_PATH": str(arq)})
confere("com as três variáveis e o arquivo, está configurado", tf.configurado() == "", tf.configurado())
t = tf._token().split(".")
import base64, json
cab = json.loads(base64.urlsafe_b64decode(t[0] + "=="))
cor = json.loads(base64.urlsafe_b64decode(t[1] + "=="))
confere("token ES256 com kid, emissor e audiência da Apple e 64 bytes de assinatura", cab == {"alg": "ES256", "kid": "KID123", "typ": "JWT"} and cor["iss"] == "iss-1" and cor["aud"] == "appstoreconnect-v1" and len(base64.urlsafe_b64decode(t[2] + "==")) == 64, (cab, cor))

chamadas, estado = [], {"testers": [], "grupos": [], "build": True}


def falsa(metodo, caminho, corpo=None):
    chamadas.append((metodo, caminho.split("?")[0]))
    if caminho.startswith("/v1/apps?"):
        return {"data": [{"id": "app1"}]}
    if caminho.startswith("/v1/apps/app1/betaGroups"):
        return {"data": [{"id": g, "attributes": {"name": "Convidados", "isInternalGroup": False}} for g in estado["grupos"]]}
    if metodo == "POST" and caminho == "/v1/betaGroups":
        estado["grupos"].append("g1")
        return {"data": {"id": "g1"}}
    if caminho.startswith("/v1/builds"):
        return {"data": [{"id": "b1"}] if estado["build"] else []}
    if caminho.startswith("/v1/betaTesters?"):
        return {"data": [{"id": "t1"}] if estado["testers"] else []}
    if metodo == "POST" and caminho == "/v1/betaTesters":
        estado["testers"].append(corpo["data"]["attributes"]["email"])
        estado["ultimo"] = corpo
        return {"data": {"id": "t1"}}
    if metodo == "POST" and caminho.endswith("/builds"):
        raise tf.ErroApple("a Apple recusou (409): já está no grupo")
    return {}


tf._api = falsa
l = tf.adicionar("ana@x.com", "Ana Souza", ["saude", "news"])
confere("adicionar: cria o grupo Convidados, põe o build e o testador com nome e sobrenome; um produto sem app é ignorado", len(l) == 1 and "incluído" in l[0] and estado["grupos"] == ["g1"] and estado["testers"] == ["ana@x.com"]
        and estado["ultimo"]["data"]["attributes"]["firstName"] == "Ana" and estado["ultimo"]["data"]["attributes"]["lastName"] == "Souza", (l, chamadas))
confere("build já no grupo (409) não é erro", "NÃO deu" not in l[0])
estado["build"] = False
l = tf.adicionar("ana@x.com", "Ana Souza", ["saude"])
confere("tester que já existe só entra no grupo; sem build processado, diz o que falta", "Ainda não há build" in l[0] and ("POST", "/v1/betaGroups/g1/relationships/betaTesters") in chamadas, (l, chamadas[-4:]))
confere("produto sem app para iPhone: mensagem clara", "nenhum dos produtos" in tf.adicionar("a@x.com", "A", ["news"])[0])
tf._api = lambda m, c, corpo=None: (_ for _ in ()).throw(tf.ErroApple("a Apple recusou (401)"))
confere("erro da Apple vira linha NÃO deu, sem levantar", "NÃO deu" in tf.adicionar("a@x.com", "A", ["saude"])[0] and "NÃO deu" in tf.retirar("a@x.com")[0])
tf._api = falsa
l = tf.retirar("ana@x.com")
confere("retirar apaga o testador", l == ["TestFlight: ana@x.com removido dos testadores."] and ("DELETE", "/v1/betaTesters/t1") in chamadas, (l, chamadas[-3:]))
print("\n" + ("TUDO OK" if not falhas else f"{falhas} FALHA(S)"))
sys.exit(1 if falhas else 0)

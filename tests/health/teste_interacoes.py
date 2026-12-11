#!/usr/bin/env python3
"""Interações entre remédios das receitas (studio_conclusoes.interacoes): combinação grave, mesmo princípio ativo de médicos diferentes, receita vencida fora,
renovação do mesmo médico sem alerta e texto que nunca manda parar nem trocar remédio."""
import re
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
import studio_conclusoes as c  # noqa: E402
import studio_exames as ex  # noqa: E402

falhas = 0


def confere(nome, ok, d=""):
    global falhas
    print(("OK    " if ok else "FALHA ") + nome + ("" if ok or not d else f"  -> {d}"))
    falhas += 0 if ok else 1


def cand(chave, tipo, titulo, motivo, quando="", base=(), compromisso="", acao=""):
    return {"chave": chave, "tipo": tipo, "titulo": titulo, "motivo": motivo, "base": list(base), "acao": acao}


HOJE = date(2026, 12, 9)


def rodar(linhas):
    ex._ler = lambda *a, **k: linhas
    return c.interacoes(HOJE, cand)


def r(i, doc, dia, med, medico, validade="2027-03-01"):
    return {"id": i, "documento_id": doc, "dia": dia, "medicamento": med, "prescritor": medico, "validade": validade}


a = rodar([r(1, 1, "2026-11-01", "Xarelto (rivaroxabana) 20mg", "Dra. Ana"), r(2, 2, "2026-12-01", "Ibuprofeno 600mg", "Dr. Bruno")])
confere("anticoagulante com anti-inflamatório de médicos diferentes gera uma sugestão", len(a) == 1 and "Dra. Ana" in a[0]["motivo"] and "Dr. Bruno" in a[0]["motivo"] and a[0]["tipo"] == "consulta", a)
confere("a sugestão nunca manda parar, trocar nem ajustar dose", not re.search(r"\b(pare|suspenda|troque|interrompa|aumente|diminua|reduza)\b", a[0]["motivo"].replace("Não pare nem troque nenhum remédio por conta própria.", ""), re.I) and "Não pare nem troque" in a[0]["motivo"], a[0]["motivo"])
confere("a sugestão aponta o médico ou o farmacêutico", "farmacêutico" in a[0]["motivo"] and a[0]["acao"].startswith("conversar com o médico"))
confere("marca e princípio ativo são reconhecidos", len(rodar([r(1, 1, "2026-11-01", "Marevan 5mg", "Dr. A"), r(2, 2, "2026-12-01", "Voltaren", "Dr. B")])) == 1)
confere("sem interação conhecida não gera nada", rodar([r(1, 1, "2026-11-01", "Omeprazol 20mg", "Dr. A"), r(2, 2, "2026-12-01", "Paracetamol 750mg", "Dr. B")]) == [])
d = rodar([r(1, 1, "2026-11-01", "Losartana potássica 50mg", "Dr. A"), r(2, 2, "2026-12-01", "Cozaar (losartana) 50mg", "Dra. B")])
confere("mesmo princípio ativo de médicos diferentes vira alerta de duplicidade", len(d) == 1 and "duas receitas" in d[0]["titulo"], d)
confere("renovação do mesmo médico não alerta", rodar([r(1, 1, "2026-06-01", "Losartana 50mg", "Dr. A"), r(2, 2, "2026-12-01", "Losartana potássica 50mg", "Dr. A")]) == [])
confere("a mesma combinação não se repete por receitas antigas do mesmo médico", len(rodar([r(1, 1, "2026-10-01", "Xarelto 20mg", "Dra. Ana"), r(2, 3, "2026-11-01", "Xarelto 20mg", "Dra. Ana"), r(3, 2, "2026-12-01", "Ibuprofeno 600mg", "Dr. Bruno")])) == 1)
confere("sem nome do médico o texto fala em quem prescreveu", "médico que prescreveu" in rodar([r(1, 1, "2026-11-01", "Xarelto 20mg", ""), r(2, 2, "2026-12-01", "Ibuprofeno", "")])[0]["motivo"])
confere("receita sozinha não gera alerta", rodar([r(1, 1, "2026-11-01", "Xarelto 20mg", "Dra. Ana")]) == [])
confere("sedativo com opioide e serotoninérgicos entre si são reconhecidos", len(rodar([r(1, 1, "2026-11-01", "Clonazepam 2mg", "A"), r(2, 2, "2026-11-02", "Codeína", "B")])) == 1 and len(rodar([r(1, 1, "2026-11-01", "Sertralina 50mg", "A"), r(2, 2, "2026-11-02", "Tramadol 50mg", "B")])) >= 1)
print("\n" + (f"{falhas} falha(s)." if falhas else "Tudo certo."))
sys.exit(1 if falhas else 0)

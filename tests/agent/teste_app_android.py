#!/usr/bin/env python3
"""Confere o app Android (Kotlin e Compose, nativo) sem compilar (aqui não há Android SDK): arquivos, regras de projeto e segurança.

    python3 tests/agent/teste_app_android.py
A compilação de verdade acontece no GitHub Actions (fluxo privado android-beta no StudioPrivate) ou no Android Studio.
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


APP = RAIZ / "androidapp"
FONTES = APP / "app" / "src" / "main" / "java" / "io" / "studiolibre" / "app"
fontes = {p.name: p.read_text(encoding="utf-8") for p in FONTES.glob("*.kt")}
todo = "\n".join(fontes.values())
manifesto = (APP / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
gradle = (APP / "app" / "build.gradle.kts").read_text(encoding="utf-8")
fluxo_privado = RAIZ.parent / "StudioPrivate" / ".github" / "workflows" / "android-beta.yml"
fluxo = fluxo_privado.read_text(encoding="utf-8") if fluxo_privado.exists() else None

confere("projeto Gradle completo", all((APP / f).exists() for f in ("settings.gradle.kts", "build.gradle.kts", "app/build.gradle.kts")))
confere("arquivos do app presentes", all(f in fontes for f in ("Api.kt", "Coleta.kt", "Agendador.kt", "Cores.kt", "Raiz.kt", "Resumo.kt", "Acompanhamento.kt", "Conta.kt")))
confere("cor só no módulo de cores (tokens iguais aos do iPhone)", all("Color(0x" not in t for n, t in fontes.items() if n != "Cores.kt") and "0xFF3949AB" in fontes["Cores.kt"] and "0xFF9FA8F5" in fontes["Cores.kt"])
confere("coleta pelo Health Connect só com leitura, no formato do Health Auto Export",
        "HealthConnectClient" in fontes["Coleta.kt"] and "READ_STEPS" in manifesto and "READ_SLEEP" in manifesto and not re.search(r"permission\.health\.WRITE", manifesto)
        and all(n in fontes["Coleta.kt"] for n in ('"step_count"', '"sleep_analysis"', '"heart_rate"', '"blood_pressure"', '"blood_glucose"', '"workouts"', "yyyy-MM-dd HH:mm:ss Z")))
confere("manifesto: política de privacidade do Health Connect e consulta ao pacote",
        "ACTION_SHOW_PERMISSIONS_RATIONALE" in manifesto and "VIEW_PERMISSION_USAGE" in manifesto and "com.google.android.apps.healthdata" in manifesto)
confere("entrada pela conta Microsoft (navegador e código de uso único), token guardado criptografado, nunca digitado",
        '"trocar"' in fontes["Api.kt"] and "/app/entrar" in fontes["Raiz.kt"] and "studiolibre" in manifesto and "PasswordVisualTransformation" not in todo and "EncryptedSharedPreferences" in fontes["Api.kt"] and "Bearer" in fontes["Api.kt"] and "token" not in fontes["Raiz.kt"].lower().replace("sessao.token", ""))
rotas = ("conta/avisos", "sugestoes", "habitos", "metas", "alimentacao", "humor", "sintomas", "remedios", "perfil", "ciclo", "agenda", "perguntar", "coletar", "conta")
confere("mesma API do iPhone (rotas de leitura e escrita)", all(f'"{r}' in fontes["Api.kt"] for r in rotas))
confere("paridade de telas: Resumo, Sugestões, Hábitos (remédios, sintomas, humor, alimentação), Ciclo condicionado, Perfil, Agenda, Perguntar",
        all(t in todo for t in ("Remédios de hoje", "Registrar sintoma", "Humor de hoje", "Alimentação e água de hoje", "fun PerfilTela", "Faça sua pergunta", "ciclo_ativo", "fun AgendaConteudo", "fun Sugestoes")))
confere("no máximo 5 abas de baixo", len(re.findall(r'"[^"]+"', re.search(r"val ABAS = listOf\(([^)]*)\)", fontes["Raiz.kt"]).group(1))) <= 5)
confere("sugestão: botões só depois de abrir; aceitar cria no calendário e conclui", "Abrir detalhes" in fontes["Acompanhamento.kt"] and "Agendador.criar" in fontes["Acompanhamento.kt"] and '"concluir"' in fontes["Acompanhamento.kt"])
confere("remoções pedem confirmação (sair da conta)", "AlertDialog" in fontes["Conta.kt"] and "Cancelar" in fontes["Conta.kt"])
confere("acessibilidade: títulos como heading e avisos em região viva", "heading()" in fontes["Componentes.kt"] and "liveRegion" in fontes["Componentes.kt"])
confere("guia de dispositivos Xiaomi e Zepp em texto de produto, sem comando", all(t in fontes["Resumo.kt"] for t in ("Mi Fitness", "Zepp Life", "Health Connect", "Amazfit")))
confere("texto de produto: coleta, nunca envio de dados do app Saúde, e sem variável ou caminho técnico", "enviar dados" not in todo.lower() and "STUDIO_" not in todo)
confere("o público não tem fluxo que publique o APK", not (RAIZ / ".github" / "workflows" / "android.yml").exists())
confere("tipo de compilação beta no Gradle", 'create("beta")' in (APP / "app" / "build.gradle.kts").read_text(encoding="utf-8"))
if fluxo is not None:
    confere("fluxo de build do APK beta fica só no repositório privado", "assembleBeta" in fluxo and "androidapp" in fluxo and "android-beta" in fluxo)
confere("versão e compilação do Android vêm do fluxo (histórico de novidades e contador de execuções)", "versaoCodigo" in gradle and "versaoNome" in gradle)
import json as _json
_nov = _json.loads((APP / "Novidades.json").read_text(encoding="utf-8"))
confere("novidades do Android: entradas com id, título, itens e tipo válido", all({"id", "titulo", "itens", "tipo"} <= set(e) and e["tipo"] in ("grande", "recurso", "correcao") for e in _nov) and len({e["id"] for e in _nov}) == len(_nov))
if fluxo is not None:
    confere("o fluxo publica o APK junto do android-beta.json com a compilação", "android-beta.json" in fluxo and "GITHUB_RUN_NUMBER" in fluxo and "versao_do_app.py Android" in fluxo)
confere("assinatura fixa da beta lida de propriedades do fluxo, com a chave de testes como reserva", "chaveArquivo" in gradle and "chaveSenha" in gradle and 'signingConfigs.findByName("beta")' in gradle)
if fluxo_privado.exists():
    _f = fluxo_privado.read_text(encoding="utf-8")
    confere("o fluxo decodifica a chave dos segredos do repositório privado e a passa ao Gradle", "ANDROID_KEYSTORE_BASE64" in _f and "ANDROID_KEYSTORE_PASSWORD" in _f and "-PchaveArquivo" in _f)
confere("sem segredo no projeto", not re.search(r"(?i)(api[_-]?key|secret|password)\s*=\s*\"[^\"]+\"", todo + gradle))
conta = fontes["Conta.kt"]
confere("menu Conta na ordem: Notificações, Perfil, Novidades e Ajuda, com nome, e-mail e papel; sair pede confirmação", conta.index('"Notificações"') < conta.index('"Perfil"') < conta.index('"Novidades"') < conta.index('"Ajuda"') and "Conectado como" in conta and "Sair deste aparelho?" in conta)
confere("Perfil traz a base comum (nome preferido, sexo biológico, identidade de gênero, nascimento) antes da saúde", all(x in conta for x in ("Nome pelo qual prefere ser chamado", "Sexo biológico", "Identidade de gênero", "Data de nascimento")) and conta.index("Sexo biológico") < conta.index("Atividade sexual"))
confere("Ajuda com perguntas frequentes e formulário; Novidades vem do Novidades.json empacotado", "Perguntas frequentes" in conta and "Enviar uma mensagem ao suporte" in conta and "Novidades.json" in conta and "copiarNovidades" in gradle)
manifesto = (APP / "app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
confere("Reforço de lembrete: chave por lembrete desligada por padrão, 5 minutos, janela sobre outros apps e respostas",
        'reforco_chaves' in fontes["Lembretes.kt"] and "REPETICAO_MS = 5 * 60_000L" in fontes["Lembretes.kt"] and "Lembrar em 5 minutos" in fontes["ReforcoActivity.kt"]
        and "Reforçar este lembrete" in fontes["Lembretes.kt"] and "SYSTEM_ALERT_WINDOW" in manifesto and ".ReforcoActivity" in manifesto and "USE_FULL_SCREEN_INTENT" in manifesto)
print("falhas:", falhas)
sys.exit(1 if falhas else 0)

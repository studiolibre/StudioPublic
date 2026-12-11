#!/usr/bin/env python3
"""Confere o app do iPhone (Swift nativo) sem compilar (aqui não há Swift): arquivos, regras de projeto e segurança.

    python3 tests/agent/teste_app_iphone.py
A compilação de verdade acontece no Mac: bash scripts/construir_app_iphone.sh.
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "studio_config.py").exists())
_sys.path.insert(0, str(RAIZ))
import re
import subprocess
import sys

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({extra})"))
    if not ok:
        falhas += 1


APP = RAIZ / "iosapp"
fontes = {p.name: p.read_text(encoding="utf-8") for p in (APP / "StudioLibre").glob("*.swift")}
todo = "\n".join(fontes.values())
yml = (APP / "project.yml").read_text(encoding="utf-8")
sh = (RAIZ / "scripts" / "construir_app_iphone.sh").read_text(encoding="utf-8")

confere("arquivos do app", {"StudioApp.swift", "Estado.swift", "Saude.swift", "Envio.swift", "Telas.swift", "Relatorios.swift", "Ajustes.swift", "Avisos.swift"} <= set(fontes), sorted(fontes))
for nome, texto in fontes.items():
    ab, fe = texto.count("{"), texto.count("}")
    confere(f"chaves balanceadas em {nome}", ab == fe, f"{ab} x {fe}")
    confere(f"parênteses balanceados em {nome}", texto.count("(") == texto.count(")"))
# identidade visual comum com a web: as cores vêm do catálogo gerado; nenhum arquivo define cor própria
confere("tema do app: Cores.swift e Tema.swift existem e o acento é aplicado na raiz", "Cores.swift" in fontes and "Tema.swift" in fontes and "tint(Cor.acento)" in fontes["StudioApp.swift"])
fora = {k: v for k, v in fontes.items() if k not in ("Cores.swift", "Tema.swift")}
confere("nenhuma tela define cor por código (só Cor.*)", not any(re.search(r"Color\(red|UIColor\(|Color\.(red|blue|green|orange|yellow|gray|black|white)\b|\.foregroundColor\(\.|\.foregroundStyle\(\.", v) for v in fora.values()), [k for k, v in fora.items() if re.search(r"Color\(red|UIColor\(|\.foregroundColor\(\.", v)])
n_cont = sum(len(re.findall(r"\b(?:List|Form)\s*\{", v)) for v in fora.values())
n_tema = sum(v.count(".temaStudio()") for v in fora.values())
confere("toda lista e formulário leva o tema (fundo da família)", n_cont == n_tema and n_cont > 0, f"{n_cont} x {n_tema}")
n_sec = sum(len(re.findall(r"\bSection\s*[\(\{]", v)) for v in fora.values())
n_grp = sum(v.count(".grupoStudio()") for v in fora.values())
confere("todo grupo (Section) leva superfície e borda", n_sec == n_grp and n_sec > 0, f"{n_sec} x {n_grp}")
confere("o texto de erro usa a cor de erro da família", ".foregroundColor(Cor.erro)" in todo and ".foregroundColor(.red)" not in todo)
confere("ações principais usam o botão do tema, e as destrutivas, a cor de erro", ".botaoStudio(.principal)" in todo and ".botaoStudio(.destrutivo)" in todo)
confere("o catálogo traz acento e cores semânticas nos dois temas", all((APP / "StudioLibre" / "Assets.xcassets" / f"{n}.colorset" / "Contents.json").exists() and "dark" in (APP / "StudioLibre" / "Assets.xcassets" / f"{n}.colorset" / "Contents.json").read_text(encoding="utf-8") for n in ("AccentColor", "Fundo", "Superficie", "Linha", "Erro", "SobreAcento")))
confere("Swift nativo, sem web", not re.search(r"WKWebView|SFSafariViewController|WebView|UIWebView", todo))
confere("sem link de pular nem de voltar ao início", "Pular para o conteúdo" not in todo and "Voltar ao início" not in todo)
confere("abas embaixo, no máximo 5", todo.count(".tabItem") <= 5 and "TabView" in todo)
confere("Ajustes é botão no topo, não aba", "BotaoAjustes" in todo and not re.search(r"Label\(\"Ajustes\", systemImage", todo))
confere("token no Keychain, nunca em UserDefaults", "kSecClassGenericPassword" in todo and not re.search(r'set\(.*token', todo, re.I))
confere("envio só por https", 'scheme == "https"' in todo)
confere("coleta pelo login do aparelho, sem cabeçalho de token digitado", "/api/app/v1/coletar" in fontes["Envio.swift"] and "X-Studio-Saude" not in todo and "Authorization" in fontes["Envio.swift"])
confere("remoção do token pede confirmação", "confirmationDialog" in todo and "Cancelar" in todo)
confere("app só lê o Saúde (sem escrita)", "toShare: []" in todo and "HKQuantitySample(" not in todo)
confere("entrega em segundo plano", "enableBackgroundDelivery" in todo and "HKObserverQuery" in todo)
confere("observadores já na abertura do app", "didFinishLaunchingWithOptions" in todo)
confere("formato Health Auto Export v2", '"metrics"' in todo and '"step_count"' in todo and '"sleep_analysis"' in todo)
confere("rodapé de direitos reservados", "Todos os direitos reservados" in todo)
confere("sem comando de terminal nas telas", not re.search(r"studio update|pbcopy|\.env\b|STUDIO_", fontes["Telas.swift"] + fontes["Ajustes.swift"] + fontes["Relatorios.swift"]))
confere("projeto: entitlements do Saúde", "com.apple.developer.healthkit" in yml and "background-delivery" in yml)
confere("projeto: texto de uso do Saúde", "NSHealthShareUsageDescription" in yml)
confere("script de construção", sh.startswith("#!/bin/bash") and "xcodegen" in sh and "xcodebuild" in sh and "STUDIO_APPLE_TEAM_ID" in sh)
r = subprocess.run(["bash", "-n", str(RAIZ / "scripts" / "construir_app_iphone.sh")], capture_output=True, text=True)
confere("sintaxe do script", r.returncode == 0, r.stderr)

tf = (RAIZ / "scripts" / "enviar_testflight_iphone.sh").read_text(encoding="utf-8")
confere("TestFlight: script com chave de API e exportação", "app-store-connect" in tf and "exportArchive" in tf)
confere("projeto: texto de gravação do Saúde (exigido pela Apple)", "NSHealthUpdateUsageDescription" in yml)
confere("TestFlight: ícone 1024 e criptografia declarada", (APP / "StudioLibre/Assets.xcassets/AppIcon.appiconset/icon-1024.png").exists() and "ITSAppUsesNonExemptEncryption" in yml)
r2 = subprocess.run(["bash", "-n", str(RAIZ / "scripts" / "enviar_testflight_iphone.sh")], capture_output=True, text=True)
confere("sintaxe do script do TestFlight", r2.returncode == 0, r2.stderr)

confere("projeto: número de compilação vem da variável (TestFlight)", "$(CURRENT_PROJECT_VERSION)" in yml and "CFBundleVersion" in yml)
confere("leitura de glicose, pressão e temperatura", all(x in todo for x in ('"blood_glucose"', '"blood_pressure"', '"body_temperature"', "bloodPressureSystolic")))
confere("treinos enviados no formato do Health Auto Export", "HKWorkout" in todo and '"workouts": treinos' in todo and "workoutType()" in todo)
confere("novos tipos de dado pedem permissão ao abrir", "pedirPermissao()" in fontes["Ajustes.swift"] and ".task {" in fontes["Ajustes.swift"])

confere("TestFlight: chave de API opcional para enviar com a tela bloqueada", "authenticationKeyPath" in tf and "STUDIO_ASC_KEY_ID" in tf)

confere("relatórios do painel em telas nativas (Medidas e Alertas)", "Painel.medidas" in todo and "RelatorioView" in todo and "/api/app/v1/" in todo)
confere("token do painel no Keychain, criado pelo login", "contaPainel" in todo and "Bearer" in todo)
confere("no máximo 5 abas e uma palavra em cada", len(re.findall(r"\.tabItem", fontes["Telas.swift"])) <= 5 and all(" " not in x for x in re.findall(r'tabItem \{ Label\("([^"]+)"', fontes["Telas.swift"])))

confere("subabas no topo de cada aba", "SubabasView" in fontes["Telas.swift"] and "GrupoView" in fontes["Telas.swift"] and "UISegmentedControl" in fontes["Telas.swift"])
confere("menu Conta à esquerda e Perguntar à direita, com Ajustes dentro de Conta", "BotaoConta" in fontes["Telas.swift"] and "navigationBarLeading" in fontes["Telas.swift"] and "BotaoPerguntar()" in fontes["Telas.swift"] and 'NavigationLink("Ajustes")' in fontes["Telas.swift"] and "/api/app/v1/conta" in todo)
confere("Sair da conta pede confirmação", "Sair deste aparelho" in fontes["Telas.swift"] and "confirmationDialog" in fontes["Telas.swift"])
confere("Ajustes com subabas Dados, Avisos e Lembretes; a Ajuda fica no menu Conta", '["Dados", "Avisos", "Lembretes"]' in fontes["Ajustes.swift"] and 'NavigationLink("Ajuda") { AjudaView() }' in fontes["Telas.swift"])
confere("nenhum campo de token digitado em Ajustes", "TokenGrupo" not in fontes["Ajustes.swift"] and "Token" not in fontes["Ajustes.swift"] and "ServidorGrupo" not in fontes["Ajustes.swift"])
confere("coleta, não envio, nos textos do app", "Coletar agora" in fontes["Ajustes.swift"] and "Enviar agora" not in todo and "Dados enviados" not in todo)
confere("Ajuda diz que os dados não são vendidos nem repassados", "não são vendidos" in fontes["MenuConta.swift"])
confere("app lê ruído, caminhada, peso e outras medidas do app Saúde", all(x in fontes["Saude.swift"] for x in ("environmental_audio_exposure", "walking_speed", "weight_body_mass", "basal_energy_burned", "vo2_max")))

confere("entrada por senha e código do autenticador, sem colar token", "LoginView" in fontes["Telas.swift"] and "oneTimeCode" in fontes["Telas.swift"] and "/api/app/v1/entrar" in todo and "/api/app/v1/sair" in todo)
confere("sem sessão, o app mostra a entrada", "temTokenPainel { abas }" in fontes["Telas.swift"].replace("\n", " "))
confere("domínio associado para preencher senha e código", "webcredentials:health.studiolibre.io" in yml)
confere("entrada pela aprovação no autenticador (Access)", "ASWebAuthenticationSession" in todo and "/app/entrar" in todo and "/api/app/v1/trocar" in todo and "studiolibre" in todo)
confere("subabas sem rótulo improvisado de posição (só nome e traço de selecionado)", not re.search(r"aba \\\(", todo) and "UISegmentedControl" in fontes["Telas.swift"])
confere("coleta volta até o último envio (3 a 30 dias) depois de um período sem envio", "diasParaEnviar" in fontes["Envio.swift"] and "min(30, max(3, desde + 2))" in fontes["Envio.swift"] and "dias: 3" not in fontes["Envio.swift"])
confere("envio automático não fala nem avisa na tela (só o manual)", "origem == .manual" in fontes["Envio.swift"] and fontes["Envio.swift"].count("origem == .manual") >= 2)
confere("relatório: uma linha por item, sem título repetido, e seletor sem texto cortado", 'separatedBy: "\\n")' in fontes["Relatorios.swift"] and "Section(titulo)" not in fontes["Relatorios.swift"] and "apportionsSegmentWidthsByContent" in fontes["Telas.swift"])
confere("Ajuda mostra a versão e a compilação", "CFBundleVersion" in fontes["MenuConta.swift"])
confere("documentos pelo app: câmera de digitalização, arquivo e envio autenticado", "VNDocumentCameraViewController" in fontes["Documentos.swift"] and "fileImporter" in fontes["Documentos.swift"] and "LeitorDocumento.texto" in todo and "NSCameraUsageDescription" in yml)
confere("documentos: vários arquivos de uma vez e aviso com o nome de cada documento recebido", "allowsMultipleSelection: true" in fontes["Documentos.swift"] and "Recebidos \\(recebidos.count) documentos" in fontes["Documentos.swift"] and "Recebido: \\(lista)" in fontes["Documentos.swift"])
confere("prontuário com Exames, Consultas, Receitas e Documentos, sem passar de 5 abas", "ProntuarioView" in fontes["Telas.swift"] and "Painel.prontuario" in fontes["Documentos.swift"])
confere("permissão de saúde fala em coletar, não em enviar", "para coletar" in yml and "para enviar ao seu" not in yml)
confere("conferência: descartados podem ser reabertos", "Descartados" in fontes["Documentos.swift"] and 'acao: "reabrir"' in fontes["Documentos.swift"] and "DocumentoDescartado" in fontes["Painel.swift"])
confere("documentos confirmados: só os recentes na lista e janela com filtro de mês e ano", "ConfirmadosView" in fontes["Documentos.swift"] and "Ver todos os confirmados" in fontes["Documentos.swift"] and "confirmados" in fontes["Painel.swift"] and "pickerStyle(.menu)" in fontes["Documentos.swift"])
confere("lista de documentos distingue cada um (detalhe do servidor) e atualiza ao voltar da conferência", "detalhe" in fontes["Painel.swift"] and "rotulo(d.tipo, d.dia, d.detalhe)" in fontes["Documentos.swift"] and "onChange(of: abrirConferir)" in fontes["Documentos.swift"])
confere("lista mostra o arquivo recebido como aguardando processamento e acompanha até a leitura terminar", "aguardando processamento" in fontes["Documentos.swift"] and "acompanhar()" in fontes["Documentos.swift"] and "DocumentoAguardando" in fontes["Painel.swift"])
confere("conferência vinda da lista fecha na hora e a lista mostra aguardando processamento até o servidor responder", "delegar" in fontes["Documentos.swift"] and "processando[id] = acao" in fontes["Documentos.swift"] and "aguardando processamento\\(acao ==" in fontes["Documentos.swift"] and "delegar?(d.id, acao, dia, sem)" in fontes["Documentos.swift"] and "dismiss()" in fontes["Documentos.swift"])
confere("conferência: repete uma vez se o servidor estiver ocupado, confere o estado antes de mostrar erro e diz que está guardando", "podeRepetir" in fontes["Painel.swift"] and "[502, 503, 504]" in fontes["Painel.swift"] and "Guardando, aguarde." in fontes["Documentos.swift"] and "!r.documentos.contains(where: { $0.id == doc.id })" in fontes["Documentos.swift"])
confere("conferência dentro do app: guardar com itens de fora e descartar com confirmação", "ConferirView" in fontes["Documentos.swift"] and 'chamar("conferir"' in todo and "confirmationDialog" in fontes["Documentos.swift"] and "Deixar de fora" in fontes["Documentos.swift"])
confere("conferência: editar à mão e deixar de fora cada item, sem campo de números", "EditarItemView" in fontes["Documentos.swift"] and 'Button("Editar")' in fontes["Documentos.swift"] and 'acao: "editar"' in fontes["Documentos.swift"] and "Itens a deixar de fora" not in fontes["Documentos.swift"])
ext_fonte = (APP / "StudioCompartilhar" / "ShareViewController.swift").read_text(encoding="utf-8")
yml_txt = (APP / "project.yml").read_text(encoding="utf-8")
confere("o nome curto do app (usado no cabeçalho das notificações) acompanha o nome de exibição", yml_txt.count("CFBundleName: Studio") >= 4)
av = (RAIZ / "iosapp/StudioLibre/Avisos.swift").read_text(encoding="utf-8") if "RAIZ" in globals() else ""
confere("falha de permissão do Saúde vira frase em português com atalho para o app Saúde", "explicarPermissao" in av and "x-apple-health://" in (RAIZ / "iosapp/StudioLibre/StudioApp.swift").read_text(encoding="utf-8"))
pm = (RAIZ / "iosapp/StudioLibre/Permissoes.swift").read_text(encoding="utf-8")
confere("Ajustes tem Permissões: confere a situação de cada uma e pede todas de uma vez", "statusForAuthorizationRequest" in pm and "pedirTodas" in pm and "SecaoPermissoes()" in (RAIZ / "iosapp/StudioLibre/Ajustes.swift").read_text(encoding="utf-8"))
pp = (RAIZ / "iosapp/StudioLibre/Perfil.swift").read_text(encoding="utf-8")
tl = (RAIZ / "iosapp/StudioLibre/Telas.swift").read_text(encoding="utf-8")
ps = (RAIZ / "iosapp/StudioLibre/PrimeirosPassos.swift").read_text(encoding="utf-8")
confere("Perfil: nome, data de nascimento em seletor salvo sozinho (sem botão que some) e atividade/fase vindas do servidor", 'TextField("Nome"' in pp and "DatePicker(" in pp and 'TextField("Data de nascimento' not in pp and 'Button("Salvar data de nascimento")' not in pp and "agendarGravacaoDaData" in pp and "fecharPendencias" in pp and pp.index("DatePicker(") < pp.index('Picker("Tipo sanguíneo"'))
confere("Perfil: condições, cirurgias e alergias se adicionam e removem no app, sem mandar para a web", "adicionarItemPerfil" in pp and "removerItemPerfil" in pp and "Studio Health na web" not in pp)
confere("menu Conta: nome do servidor (nome preferido do Perfil ou nome da conta) só para leitura, depois Notificações, Perfil, Novidades, Ajustes e Ajuda",
        "c.nome.isEmpty" in tl and tl.index('NavigationLink("Notificações")') < tl.index('NavigationLink("Perfil")') < tl.index('NavigationLink("Novidades")') < tl.index('NavigationLink("Ajustes")') < tl.index('NavigationLink("Ajuda")') and 'TextField("Seu nome"' not in tl and "nomeDaPessoa" not in tl)
confere("Notificações lista os avisos e o toque abre a tela de destino; Ajuda traz perguntas frequentes e o formulário ao suporte, com o perfil e a identidade de gênero no Perfil",
        "conta/avisos" in fontes["MenuConta.swift"] and "estado.destino = a.destino" in fontes["MenuConta.swift"] and "conta/ajuda" in fontes["MenuConta.swift"] and "Enviar mensagem" in fontes["MenuConta.swift"]
        and "Identidade de gênero" in fontes["Perfil.swift"] and "Sexo biológico" in fontes["Perfil.swift"])
confere("Primeira abertura: primeiros passos com permissões de saúde e perfil, antes das notificações", "primeirosPassosConcluidos" in tl and "fullScreenCover" in tl and "SecaoPermissoes()" in ps and "PerfilView()" in ps and "saudeEmOrdem" in ps)
confere("compartilhamento: a extensão recebe PDF e imagem e envia pela mesma rota do app", "com.apple.share-services" in yml_txt and "UTType.pdf" in ext_fonte and "UTType.image" in ext_fonte and "/api/app/v1/documento" in ext_fonte)
confere("compartilhamento: o token vem do cofre compartilhado, sem pedir senha, e a extensão não usa UIApplication", "keychain-access-groups" in yml_txt and yml_txt.count("$(AppIdentifierPrefix)io.studiolibre.studio") >= 2 and "UIApplication.shared" not in ext_fonte and "senha" not in ext_fonte.lower())
confere("compartilhamento: serviço, conta do token e endereço iguais aos do app", all(x in ext_fonte for x in ('"io.studiolibre.studio"', '"token-painel"', '"https://health.studiolibre.io"')) and "https://health.studiolibre.io" in fontes["Estado.swift"] and 'contaPainel = "token-painel"' in fontes["Estado.swift"])
confere("compartilhamento: o aplicativo embute a extensão e o nome dela é Studio Health", "target: StudioCompartilhar" in yml_txt and "CFBundleDisplayName: Studio Health" in yml_txt)
confere("compartilhamento: a tela diz o nome do que foi recebido e anuncia ao leitor de tela", "Recebido no Studio Health" in ext_fonte and "UIAccessibility.post" in ext_fonte)
confere("baixar o documento original pelo app", "BotaoOriginal" in fontes["Documentos.swift"] and "original?id=" in fontes["Documentos.swift"] and "UIActivityViewController" in fontes["Documentos.swift"])
confere("avisos do servidor pelo app: permissão, registro do aparelho e remoção ao sair", "aps-environment" in yml and "registerForRemoteNotifications" in todo and "didRegisterForRemoteNotificationsWithDeviceToken" in todo and "/api/app/v1/aparelho" in todo and "removerAparelho" in fontes["Painel.swift"] and "Receber os avisos do Studio Health neste aparelho" in fontes["Ajustes.swift"])
confere("agenda pelo app: Acompanhamento com Alertas, Agenda, Hábitos e Medicamentos, e EventKit só ao aceitar", "AcompanhamentoView" in fontes["Telas.swift"] and '["Alertas", "Agenda", "Hábitos", "Medicamentos"]' in fontes["Agenda.swift"] and "EKEventStore" in fontes["Agenda.swift"] and "Studio Events" in fontes["Agenda.swift"] and 'chamar("sugestoes"' in fontes["Agenda.swift"] and 'chamar("agenda"' in fontes["Agenda.swift"] and "/api/app/v1/" in fontes["Agenda.swift"])
confere("agenda: duas etapas (preparar, criar no aparelho, concluir) e confirmação ao recusar", 'acao: "concluir"' in fontes["Agenda.swift"] and "Agendador.compartilhado.criar" in fontes["Agenda.swift"] and "Recusar esta sugestão?" in fontes["Agenda.swift"])
confere("permissões de Calendário e Lembretes com texto de produto", all(k in yml for k in ("NSCalendarsFullAccessUsageDescription", "NSRemindersFullAccessUsageDescription", "NSCalendarsUsageDescription", "NSRemindersUsageDescription")))
confere("Perguntar no app: janela com histórico acima e campo Faça sua pergunta embaixo", "Faça sua pergunta" in fontes["Perguntar.swift"] and "PerguntarView" in fontes["Perguntar.swift"] and 'chamar("perguntar"' in fontes["Perguntar.swift"] and "safeAreaInset" in fontes["Perguntar.swift"])
confere("exames conferidos em categorias dinâmicas, com Outros e alteração primeiro vindos do servidor", "ExamesView" in fontes["Documentos.swift"] and "CategoriaExamesView" in fontes["Exames.swift"] and 'chamar("categorias"' in fontes["Exames.swift"] and "fora da referência" in fontes["Exames.swift"])
confere("gráficos nas medidas: Swift Charts, resumo em texto do servidor lido antes e sem cor própria", "import Charts" in fontes["Graficos.swift"] and 'chamar("serie"' in fontes["Graficos.swift"] and "GraficosDaSecao.carregar" in fontes["Relatorios.swift"] and "GraficoView(serie:" in fontes["Relatorios.swift"] and "Cor.acento" in fontes["Graficos.swift"] and not re.search(r"Color\(", fontes["Graficos.swift"]))
confere("Apple Intelligence opcional: só com o recurso disponível, ligado pela pessoa, com guarda de compilação e números conferidos", "canImport(FoundationModels)" in fontes["Redator.swift"] and "iOS 26.0" in fontes["Redator.swift"] and "numerosConferem" in fontes["Redator.swift"] and "redacaoIA" in fontes["Ajustes.swift"] and "TextoResumo" in fontes["Graficos.swift"])
confere("evolução de cada exame: gráfico com resumo e faixa de referência", "ExameDetalheView" in fontes["Exames.swift"] and "RuleMark" in fontes["Exames.swift"] and "import Charts" in fontes["Exames.swift"])
confere("exames: subgrupos e conferências da categoria, em texto e sem cor própria", "subgrupo" in fontes["Exames.swift"] and "notas" in fontes["Exames.swift"] and "blocos" in fontes["Exames.swift"])
confere("medicamentos: um item por remédio juntando receita, marcação e app Saúde, com Adicionar que abre tipo, nome, dose e frequência", "var id: String { chave }" in fontes["Agenda.swift"] and "idBanco" in fontes["Agenda.swift"] and "Receitas e registros" not in fontes["Agenda.swift"] and 'Picker("Tipo"' in fontes["Agenda.swift"] and 'TextField("Frequência"' in fontes["Agenda.swift"] and 'Button(adicionando ? "Fechar" : "Adicionar")' in fontes["Agenda.swift"])
confere("sugestões sem resposta por texto: toda ação tem efeito, e o app não conhece mais o tipo pergunta", "RespostaView" not in fontes["Agenda.swift"] and "Responder" not in fontes["Agenda.swift"] and '"pergunta"' not in fontes["Agenda.swift"] and "texto:" not in fontes["Agenda.swift"].split("static func agirSugestao")[1].split("\n")[0])
confere("avisos de resultado somem sozinhos e ao sair da tela (nunca ficam abaixo das abas)", "func avisoTemporario" in fontes["Telas.swift"] and fontes["Documentos.swift"].count(".avisoTemporario($aviso)") >= 2 and fontes["Agenda.swift"].count(".avisoTemporario($aviso)") >= 2)
confere("sugestões fora das abas: botão logo abaixo do título e acima das subabas em toda aba, abre uma janela, atualizado ao abrir o app", "sugestoesAbertas" in fontes["Estado.swift"] and "mostrarSugestoes" in fontes["Estado.swift"] and ".badge(estado.sugestoesAbertas)" not in fontes["Telas.swift"] and "estado.mostrarSugestoes = true" in fontes["Telas.swift"] and "comSugestoes: false" in fontes["Ajustes.swift"] and "SugestoesView()" in fontes["Telas.swift"] and "case 1: SugestoesView()" not in fontes["Agenda.swift"] and "scenePhase" in fontes["Telas.swift"] and "atualizarSugestoes" in fontes["Agenda.swift"])
confere("toque numa notificação de sugestão única abre a própria sugestão", "sugestaoParaAbrir" in fontes["Estado.swift"] and 'hasPrefix("sugestao:")' in fontes["Telas.swift"] and "abrirPedida" in fontes["Agenda.swift"])
confere("toque na notificação abre a tela da informação: delegado de notificações, destino e abas certas", "UNUserNotificationCenterDelegate" in fontes["StudioApp.swift"] and 'userInfo["destino"]' in fontes["StudioApp.swift"] and "willPresent" in fontes["StudioApp.swift"] and "abrirDestino" in fontes["Telas.swift"] and all(f'case "{d}"' in fontes["Telas.swift"] for d in ("resumo", "alertas", "sugestoes", "agenda", "documentos")) and "var destino" in fontes["Estado.swift"])
confere("sugestões: a lista só tem Ver sugestão e os botões ficam na tela da sugestão, com o porquê e a origem",
        "SugestaoDetalheView" in fontes["Agenda.swift"] and 'Button("Ver sugestão")' in fontes["Agenda.swift"] and 'Section("Por quê e para quê")' in fontes["Agenda.swift"] and 'Sugerido em' in fontes["Agenda.swift"] and 'Para: ' not in fontes["Agenda.swift"] and 'accessibilityLabel("Recusar: ' not in fontes["Agenda.swift"] and 'accessibilityLabel("Aceitar: ' not in fontes["Agenda.swift"] and 'Section("Com base em")' in fontes["Agenda.swift"]
        and "navigationDestination(item" not in fontes["Agenda.swift"])
confere("remédio tomado no app: lista de receitas e manuais, cadastro sem receita e remoção com confirmação, pela API do app", "Tomado hoje" in fontes["Agenda.swift"] and "adicionarRemedio" in fontes["Agenda.swift"] and 'chamar("remedios"' in fontes["Agenda.swift"] and "Remover este item da lista?" in fontes["Agenda.swift"])
confere("sintomas, perfil de saúde e ciclo no app: telas, ficha do aparelho e subaba condicionada", 'Section("Registrar sintoma")' in fontes["Agenda.swift"] and "struct PerfilView" in fontes["Perfil.swift"] and "struct CicloView" in fontes["Perfil.swift"] and "biologicalSex" in fontes["Perfil.swift"] and "estado.cicloAtivo ? [\"Ciclo\"]" in fontes["Agenda.swift"] and "PerfilView()" in fontes["Telas.swift"])
confere("humor do dia no app: seletor em Hábitos, com a semana, pela API do app", "registrarHumor" in fontes["Agenda.swift"] and 'Section("Humor de hoje")' in fontes["Agenda.swift"] and 'chamar("humor"' in fontes["Agenda.swift"])
confere("água do app Saúde é lida e a alimentação tem registro simples no app, com a descrição de permissão atualizada",
        "DietaryWater" in fontes["Saude.swift"] and '"dietary_water"' in fontes["Saude.swift"] and "struct HabitosView" in fontes["Agenda.swift"] and "registrarAlimentacao" in fontes["Agenda.swift"] and 'chamar("habitos")' in fontes["Agenda.swift"] and 'chamar("metas"' in fontes["Agenda.swift"] and 'case "habitos": subAcompanhamento = 2' in fontes["Telas.swift"]
        and "água" in yml.split("NSHealthShareUsageDescription")[1].split("\n")[0])
confere("lembretes do Studio Health no app: notificações locais agendadas do servidor, botões Tomei e Adiar em segundo plano, tela em Ajustes (a Ajuda fica no menu Conta)",
        "struct LembretesView" in fontes["Lembretes.swift"] and "UNCalendarNotificationTrigger" in fontes["Lembretes.swift"] and 'chamar("lembretes"' in fontes["Lembretes.swift"] and 'identifier: "tomei"' in fontes["Lembretes.swift"] and 'identifier: "adiar"' in fontes["Lembretes.swift"]
        and "beginBackgroundTask" in fontes["StudioApp.swift"] and "Lembretes.registrarCategorias()" in fontes["StudioApp.swift"] and 'titulos = ["Dados", "Avisos", "Lembretes"]' in fontes["Ajustes.swift"]
        and "Lembretes.reagendar()" in fontes["Agenda.swift"] and "Lembretes.reagendar()" in fontes["Telas.swift"] and "Incluir no Lembretes" not in todo)
confere("Reforço de lembrete: chave por lembrete desligada por padrão, 5 minutos, respostas e entitlement de urgência",
        "enum Reforco" in fontes["Reforco.swift"] and "reforco_remedio" in fontes["Lembretes.swift"] and "intervalo: TimeInterval = 5 * 60" in fontes["Reforco.swift"] and "static func ligado(_ tipo" in fontes["Reforco.swift"] and "Reforçar este lembrete" in fontes["Lembretes.swift"]
        and "Lembrar em 5 minutos" in fontes["Reforco.swift"] and "usernotifications.time-sensitive" in yml and ".reforcoDeLembrete()" in fontes["Telas.swift"] and "adiar5" in fontes["StudioApp.swift"])
wid = (RAIZ / "iosapp/Widgets/PainelWidget.swift").read_text(encoding="utf-8")
yml = (RAIZ / "iosapp/project.yml").read_text(encoding="utf-8")
confere("widgets do Painel de Saúde: pequeno, médio e grande, dados do servidor e token do mesmo Keychain do app",
        all(x in wid for x in (".systemSmall", ".systemMedium", ".systemLarge", "/api/app/v1/widget", "token-painel", "Cor.")) and "StudioWidgets" in yml and "io.studiolibre.studio.widgets" in yml and "keychain-access-groups" in yml)
confere("widgets: sem cor própria no código, texto lido pelo leitor de tela e fundo do iOS 17", "Color(red" not in wid and ".accessibilityLabel(" in wid and "containerBackground" in wid)
confere("a coleta traz ECG e avisos do relógio no formato que o servidor já lê, sem quebrar se o tipo faltar",
        "func ecgs(" in fontes["Saude.swift"] and "electrocardiogramType()" in fontes["Saude.swift"] and "func avisosDoRelogio(" in fontes["Saude.swift"]
        and 'conteudo["ecg"]' in fontes["Envio.swift"] and 'conteudo["heartRateNotifications"]' in fontes["Envio.swift"] and "try? await Saude.compartilhado.ecgs" in fontes["Envio.swift"])
confere("app coleta sintomas, ânimo, ciclo e medicamentos do app Saúde", all(x in fontes["Saude.swift"] for x in ("func registrosDiarios(", "stateOfMindType()", "medicationDoseEventType()", "cicloLido", "sintomasLidos"))
        and 'conteudo[chave] = linhas' in fontes["Envio.swift"] and "sexualActivity" not in fontes["Saude.swift"].lower().replace("sexualactivity", "sexualActivity") + "")
print("falhas:", falhas)
sys.exit(1 if falhas else 0)

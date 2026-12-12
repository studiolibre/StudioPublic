#!/usr/bin/env python3
"""Confere o app Jackbridge do iPhone sem compilar: alvo, entitlement, permissão de uso, cores e regras de interface.

    python3 tests/agent/teste_app_jackbridge.py
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = next(p for p in _Path(__file__).resolve().parents if (p / "CLAUDE.md").exists())
_sys.path.insert(0, str(RAIZ))
import re

falhas = 0


def confere(nome, ok, extra=""):
    global falhas
    print(("ok   " if ok else "FALHOU ") + nome + ("" if ok else f" ({extra})"))
    if not ok:
        falhas += 1


APP = RAIZ / "iosapp"
J = APP / "Jackbridge"
projeto = (APP / "project.yml").read_text(encoding="utf-8")
confere("o projeto tem o alvo Jackbridge com o identificador registrado", "Jackbridge:" in projeto and "io.studiolibre.jackbridge" in projeto)
confere("o alvo declara a capacidade HomeKit e o motivo do uso", "com.apple.developer.homekit: true" in projeto and "NSHomeKitUsageDescription" in projeto)
confere("o alvo é só iPhone", 'TARGETED_DEVICE_FAMILY: "1"' in projeto)
for nome in ("JackbridgeApp.swift", "Casa.swift", "Telas.swift", "Cores.swift"):
    confere(f"existe {nome}", (J / nome).exists())
codigo = "\n".join(p.read_text(encoding="utf-8") for p in J.glob("*.swift"))
confere("usa a Apple Casa pelo próprio aparelho", "HMHomeManager" in codigo)
confere("adiciona aparelho pelo fluxo da Apple", "HMAccessorySetupManager" in codigo)
confere("não define cor por código (só Cor.*)", not re.search(r"UIColor\(|Color\(red|Color\(\.|Color\.(red|green|blue|gray)", codigo.replace('Color("', "")), "")
confere("controle de brilho tem rótulo e valor para o VoiceOver", "accessibilityLabel" in codigo and "accessibilityValue" in codigo)
import re as _re
codigo_sem_nuvem = "\n".join(p.read_text(encoding="utf-8") for p in J.glob("*.swift") if p.name not in ("XiaomiNuvem.swift", "TelasXiaomi.swift"))
externos = [u for u in _re.findall(r"(?:https?|wss?)://[^\s\"]+", codigo_sem_nuvem) if not u.startswith(("http://\\(ip)", "wss://\\(d.ip)"))]
confere("fora da entrada na conta Xiaomi e do servidor da conta StudioLibre, o app só fala com a rede local (nenhum outro endereço externo)", not [u for u in externos if not u.startswith("https://account.studiolibre.io")], str(externos))
confere("o token da TV fica no Keychain, não em UserDefaults", "Cofre.gravar(\"tv.token\"" in codigo and "UserDefaults.standard.set(t" not in codigo)
confere("permissões de rede local e câmera declaradas", "NSLocalNetworkUsageDescription" in projeto and "NSCameraUsageDescription" in projeto)
confere("a TV Samsung tem controle, leitura da tela por câmera e confirmação ao esquecer", all((J / n).exists() for n in ("Televisao.swift", "LeitorDeTela.swift", "TelasTV.swift")) and "confirmationDialog" in codigo)
confere("não há link Pular para o conteúdo nem Voltar ao início (app nativo)", "Pular para o conteúdo" not in codigo and "Voltar ao início" not in codigo)
leitor = (J / "LeitorDeTela.swift").read_text(encoding="utf-8")
confere("a leitura da câmera é contínua e espera o leitor de tela terminar cada fala", "announcementDidFinishNotification" in leitor and "didUpdate" in leitor and "NarradorDaTela" in leitor)
confere("a leitura tem Pausar e Ler tudo de novo, sem guardar imagem", "Pausar a leitura" in leitor and "Ler tudo de novo" in leitor and "capturePhoto" not in leitor)
tuya = (J / "Tuya.swift").read_text(encoding="utf-8")
telas_tuya = (J / "TelasTuya.swift").read_text(encoding="utf-8")
projeto_txt = (APP / "project.yml").read_text(encoding="utf-8")
podfile = (APP / "Podfile").read_text(encoding="utf-8")
confere("as chaves de aparelhos vêm do Info.plist na compilação, nunca escritas no código nem no projeto", "TuyaAppKey" in tuya and "$(TUYA_APPKEY)" in projeto_txt and not re.search(r"[a-z0-9]{20}", tuya.replace("TuyaAppSecret", "")) and "jackbridge-tuya.env" not in tuya)
confere("o Podfile só integra o alvo Jackbridge e a parte privada do SDK fica fora do repositório", "target 'Jackbridge'" in podfile and "STUDIO_TUYA_SDK" in podfile and "target 'StudioLibre'" not in podfile)
confere("lâmpadas Wi-Fi: conta, pareamento em 2,4 GHz, controle e remoção com confirmação", all(x in tuya + telas_tuya for x in ("register(byEmail", "startConfigWiFi", "publishDps", "confirmationDialog", "Cancelar pareamento")))
confere("a senha só aparece em SecureField na conta e na rede, e a da rede vai só para o Keychain", telas_tuya.count("SecureField") == 4 and "UserDefaults.standard.set(senha" not in tuya and 'Cofre.gravar("wifi.senha"' in tuya)
confere("a rede tem tela própria: rede atual já identificada, opção de usar outra, senha e Guardar rede; o pareamento só mostra a rede guardada e Alterar rede", all(x in telas_tuya for x in ("RedeDoPareamentoView", "Rede atual:", "Usar outra rede", "Guardar rede", "Alterar rede", 'Cofre.ler("wifi.rede")')) and "redeGuardada" not in telas_tuya)
confere("a busca da lâmpada termina sozinha e avisa o que conferir", "scheduledTimer(withTimeInterval: 120" in tuya and "encerrarPareamento" in tuya)
confere("o Jackbridge não usa o app Atalhos da Apple", not (J / "Atalhos.swift").exists() and all("shortcuts" not in f.read_text(encoding="utf-8") and "Atalho" not in f.read_text(encoding="utf-8") for f in J.glob("*.swift")))
confere("lâmpadas Tuya: lista compacta, tela por lâmpada, cor por nome em português e Ligar todas", "DetalheDaLampadaTuya" in telas_tuya and "CoresDaLampada" in tuya and "ligarTodas" in telas_tuya and (J / "CoresDaLampada.swift").is_file() and "Branco quente" in (J / "CoresDaLampada.swift").read_text(encoding="utf-8") and "colour_data_v2" in tuya and "accessibilityAction" in telas_tuya)
confere("modo música: opcional por lâmpada, microfone só com o modo ligado e desligado ao ir para segundo plano", "NSMicrophoneUsageDescription" in projeto_txt and "music_data" in tuya and "pararTudo" in (J / "JackbridgeApp.swift").read_text(encoding="utf-8") and "Desligado por padrão" in telas_tuya)
confere("nome personalizado em todos os tipos de aparelho (Apple, Google, TV e aspirador)", all(x in (J / a).read_text(encoding="utf-8") for x, a in (("renomeavel", "Telas.swift"), ("renomeavel", "TelasGoogle.swift"), ("BotaoRenomear", "TelasXiaomi.swift"), ("BotaoRenomear", "TelasTV.swift"))) and (J / "Apelidos.swift").is_file())
confere("diagnóstico da lâmpada e música nativa quando a lâmpada oferece", "DiagnosticoDaLampadaView" in telas_tuya and "func diagnostico" in tuya and "musicaNativa" in tuya)
confere("a conta fecha sozinha ao entrar e o formulário é de um modo só", "dismiss" in telas_tuya and "EscolhaDeContaTuya" in telas_tuya and "Picker" not in telas_tuya.split("struct SecaoDeLampadasTuya")[0])
confere("o pareamento sugere a rede atual do iPhone", "NEHotspotNetwork.fetchCurrent" in open(RAIZ / "iosapp" / "Jackbridge" / "RedeWifi.swift", encoding="utf-8").read() and "wifi-info" in open(RAIZ / "iosapp" / "project.yml", encoding="utf-8").read())
confere("o Info.plist explica o uso do Bluetooth exigido pelo SDK dos aparelhos", "NSBluetoothAlwaysUsageDescription" in open(RAIZ / "iosapp" / "project.yml", encoding="utf-8").read())
xi = (J / "Xiaomi.swift").read_text(encoding="utf-8")
txi = (J / "TelasXiaomi.swift").read_text(encoding="utf-8")
confere("o aspirador Xiaomi usa o protocolo local (UDP 54321) com o token no Keychain", "54321" in xi and "Cofre.gravar" in xi and "Cofre.ler" in xi)
confere("a tela de aspiradores oferece Xiaomi e Apple Casa e confere o token antes de guardar", "AdicionarAspiradorXiaomiView" in txi and "Token incorreto" in xi and "AdicionarAspiradorView" in (J / "Telas.swift").read_text(encoding="utf-8"))
nuvem = (J / "XiaomiNuvem.swift").read_text(encoding="utf-8")
confere("a conta Xiaomi entra pela nuvem, guarda só o token e nunca a senha",
        "serviceLogin" in nuvem and "device_list" in nuvem and "conectarConta" in xi and "Cofre.gravar(\"xiaomi.conta" not in xi
        and "SecureField(\"Senha\"" in txi and "senha = \"\"" in txi and "UserDefaults.standard.set(senha" not in xi)
confere("a verificação da Xiaomi roda numa janela do app e o login continua sozinho", "WKWebView" in txi and "sts.api.io.mi.com" in txi and "depoisDaVerificacao" in xi and "idDoAparelho" in nuvem)
confere("a conta Xiaomi aparece nos Ajustes (dentro da Conta) e trata verificação extra", "SecaoXiaomiNaConta" in (J / "Telas.swift").read_text(encoding="utf-8") and "verificação de segurança" in xi)
confere("o token é digitado em campo seguro e nunca mostrado", "SecureField" in txi)
gh = (J / "GoogleHome.swift").read_text(encoding="utf-8")
tgh = (J / "TelasGoogle.swift").read_text(encoding="utf-8")
google_yml = (APP / "project_google.yml").read_text(encoding="utf-8")
confere("o Google Home só compila com o SDK presente e as telas ficam ocultas sem ele", "#if canImport(GoogleHomeSDK)" in gh and "GoogleCasa.disponivel" in tgh)
confere("o Google Home usa as Home APIs: configurar, conectar, retomar a sessão e ligar e desligar", all(x in gh for x in ("Home.configure", "Home.connect()", "Home.restoreSession()", "traco.off()", "traco.on()")))
confere("a parte do Google no projeto é opcional e exige iOS 17, App Groups e App Attest", "enable: ${INCLUDE_GOOGLE_HOME}" in projeto and 'deploymentTarget: "17.0"' in google_yml and "application-groups" in google_yml and "appattest" in google_yml)
confere("nenhuma chave do Google fica no repositório (vêm do arquivo privado do Mac)", not re.search(r"\d{6,}-[a-z0-9]{10,}", google_yml + gh) and "GOOGLE_HOME_CLIENT_ID" in google_yml)
confere("o SDK do Google fica fora do git", "iosapp/ThirdParty/" in (RAIZ / ".gitignore").read_text(encoding="utf-8"))
confere("desconectar do Google pede confirmação", "confirmationDialog" in tgh and "Desconectar do Google Home" in tgh)
dl = (J / "DetectorDeLuz.swift").read_text(encoding="utf-8")
confere("o detector de luz anuncia apagada, piscando rápido, piscando devagar e acesa, tem tom e descarta as imagens", all(x in dl for x in ("Luz piscando rápido", "Luz piscando devagar", "Luz acesa", "Luz apagada", "AVAudioEngine", "UIAccessibility.post")) and "UIImage" not in dl)
confere("a tela de pareamento da lâmpada tem um botão que liga e desliga a câmera da luz, sem tela nova", "Desligar a câmera" in telas_tuya and "VerificarLuzView" not in telas_tuya)
confere("lâmpadas: lista sem títulos extras, ligadas primeiro em ordem alfabética e Ligar todas ao lado de Desligar todas", "lampadasOrdenadas" in tuya and 'Section("Todas as lâmpadas")' not in telas_tuya and 'Section("Lâmpadas Wi-Fi")' not in telas_tuya and "HStack(spacing: 12)" in telas_tuya)
confere("adicionar lâmpada: rede antes da câmera, voz com botão próprio, tom e voz nunca desligados juntos e repetição a cada 5 segundos", telas_tuya.index("Alterar rede") < telas_tuya.index("Ligar a câmera para ouvir a luz") and "alternarVoz" in dl and "vozLigada" in dl and "t - ultimoAviso >= 5" in dl and "Ligue a voz antes de desligar o tom" in telas_tuya and "Ligue o tom antes de desligar a voz" in telas_tuya)
confere("lâmpada nova: o estado real é relido da nuvem e o brilho de 1 por cento não é elevado a 5", "sync(cloud:" in tuya and "acompanharLampadaNova" in tuya and "max(b, 5)" not in telas_tuya)
confere("o mapa do aspirador também pode ser lido pela nuvem da Xiaomi, só leitura e sem guardar a senha", "explorarMapa(ip:" in (J / "XiaomiNuvem.swift").read_text(encoding="utf-8") and "Explorar a nuvem" in (J / "InformacoesTecnicasXiaomi.swift").read_text(encoding="utf-8") and "xiaomi.sessao" in (J / "XiaomiNuvem.swift").read_text(encoding="utf-8"))
telas = (J / "Telas.swift").read_text(encoding="utf-8")
confere("abas por categoria: Lâmpadas, Televisão, Aspiradores e Outros, cada uma com o seu Adicionar, com Conta à esquerda e Adicionar à direita no topo", all(x in telas for x in ('Label("Lâmpadas"', 'Label("Televisão"', 'Label("Aspiradores"', 'Label("Outros"', "BarraDoTopo", "ContaView")) and 'Label("Adicionar"' not in telas and "AdicionarView()" not in telas)
av = (J / "AvisosCasa.swift").read_text(encoding="utf-8")
projeto_j = (RAIZ / "iosapp" / "project.yml").read_text(encoding="utf-8")
confere("avisos da casa: aparelho novo, fora do ar por mais de 3 minutos e de volta, sem aviso na primeira leitura", all(x in av for x in ("Novo dispositivo detectado", "Dispositivo fora do ar", "Dispositivo de volta", "FORA_MINIMO: Double = 180", "iniciado")))
confere("a conferência roda com o app aberto e em segundo plano (BGAppRefresh), com as chaves no projeto", "AvisosCasa.conferir(aparelhos)" in (J / "Casa.swift").read_text(encoding="utf-8") and "BGAppRefreshTaskRequest" in av and "io.studiolibre.jackbridge.verificar" in projeto_j and "UIBackgroundModes" in projeto_j)
fontes = {"apple": "Casa.swift", "tuya": "Tuya.swift", "google": "GoogleHome.swift", "tv": "Televisao.swift", "xiaomi": "Xiaomi.swift"}
confere("todas as fontes alimentam o vigia: Apple Casa, Tuya, Google Home, televisão e Xiaomi", all(("AvisosCasa.conferir" in (J / a).read_text(encoding="utf-8")) for a in fontes.values()) and all(f'fonte: "{f}"' in av or f == "apple" or f'fonte: "{f}"' in (J / a).read_text(encoding="utf-8") for f, a in fontes.items()))
confere("em segundo plano rodam Apple Casa, Xiaomi e televisão; a televisão só avisa depois de horas fora", "verificarPresenca()" in av and "verificarSalva()" in av and "LIMITE_TV" in av)
confere("quem some de uma lista mantém o último estado (não vira novo ao voltar)", "var novos = vistos" in av)
confere("as notificações são locais (nada sai do iPhone)", "UNNotificationRequest" in av and "URLSession" not in av)
cs = (J / "ContaStudio.swift").read_text(encoding="utf-8")
confere("o Jackbridge entra pela conta Microsoft (Access) e guarda o token no Keychain", "/app/entrar" in cs and "ASWebAuthenticationSession" in cs and "Cofre.gravar(Self.chaveToken" in cs and "SecureField" not in cs and "RaizStudioView" in (J / "JackbridgeApp.swift").read_text(encoding="utf-8"))
confere("Conta na ordem: Notificações, Perfil, Novidades, Ajustes e Ajuda; Ajustes não fica mais no topo", telas.index('NavigationLink("Notificações")') < telas.index('NavigationLink("Perfil")') < telas.index('NavigationLink("Novidades")') < telas.index('NavigationLink("Ajustes")') < telas.index('NavigationLink("Ajuda")') and 'ToolbarItemGroup' not in telas)
confere("Notificações guarda o histórico no aparelho e abre de novo a aba do aparelho", "HistoricoAvisos.registrar" in (J / "AvisosCasa.swift").read_text(encoding="utf-8") and "DestinoCasa" in cs and "TabView(selection" in telas)
confere("Perfil comum e Ajuda com perguntas frequentes e formulário", all(x in cs for x in ("Sexo biológico", "Identidade de gênero", "Data de nascimento", "Perguntas frequentes", "conta/ajuda")))
_desc = (RAIZ / "iosapp" / "Jackbridge" / "DescobertaDaCasa.swift").read_text(encoding="utf-8")
_yml = (RAIZ / "iosapp" / "project.yml").read_text(encoding="utf-8")
confere("a descoberta de aparelhos procura por Bonjour, Xiaomi e Bluetooth", all(t in _desc for t in ("NWBrowser", "Miio.procurar", "CBCentralManager")))
confere("a descoberta declara os serviços Bonjour no Info.plist", "NSBonjourServices" in _yml and "_googlecast._tcp" in _yml)
confere("a aba Outros leva à tela Procurar aparelhos da casa", "ProcurarAparelhosView()" in (RAIZ / "iosapp" / "Jackbridge" / "Telas.swift").read_text(encoding="utf-8"))
confere("a descoberta usa multicast e SSDP, com a permissão declarada", "com.apple.developer.networking.multicast: true" in projeto and "239.255.255.250" in (RAIZ / "iosapp" / "Jackbridge" / "Multicast.swift").read_text(encoding="utf-8") and "Multicast.descobrir()" in (RAIZ / "iosapp" / "Jackbridge" / "DescobertaDaCasa.swift").read_text(encoding="utf-8"))

_mapa = (RAIZ / "iosapp" / "Jackbridge" / "TelasMapa.swift").read_text(encoding="utf-8")
confere("o mapa do aspirador lê, descreve em texto e renomeia só com confirmação", "lerMapa(ip:" in (RAIZ / "iosapp" / "Jackbridge" / "XiaomiNuvem.swift").read_text(encoding="utf-8") and "MapaDoAspiradorView(" in (RAIZ / "iosapp" / "Jackbridge" / "AjustesAspiradorXiaomi.swift").read_text(encoding="utf-8") and ".alert(\"Nome do cômodo\"" in _mapa and "accessibilityAction(named: \"Renomear\")" in _mapa and "aiid: 7" in (RAIZ / "iosapp" / "Jackbridge" / "MapaAspirador.swift").read_text(encoding="utf-8"))
confere("Onde limpar usa os cômodos do último mapa lido e o aviso do cômodo pode ser desligado", "ComodosGuardados.ler(" in (RAIZ / "iosapp" / "Jackbridge" / "AjustesAspiradorXiaomi.swift").read_text(encoding="utf-8") and "Avisar o cômodo durante a limpeza" in _mapa)
_tab = (RAIZ / "iosapp" / "Jackbridge" / "TabelaDoMapa.swift").read_text(encoding="utf-8")
_tabv = (RAIZ / "iosapp" / "Jackbridge" / "TelasTabelaMapa.swift").read_text(encoding="utf-8")
confere("a tabela do mapa tem linhas e colunas de 50 cm e os objetos podem receber nome", "celulasPorFaixa = 10" in _tab and "onde fica a base de carga" in _tab and "ObjetosNomeados.gravar(" in _tabv and ".alert(\"Nome do objeto\"" in _tabv and "accessibilityAction(named: \"Renomear\")" in _tabv and "TabelaDoMapaSecao(m: m)" in _mapa and "ObjetosDoMapaSecao(m: m)" in _mapa)
_xi = (RAIZ / "iosapp" / "Jackbridge" / "Xiaomi.swift").read_text(encoding="utf-8")
_ca = (RAIZ / "iosapp" / "Jackbridge" / "AjustesAspiradorXiaomi.swift").read_text(encoding="utf-8")
confere("o vigia da limpeza roda em qualquer tela e a tela do aspirador mostra tempo, área, porcentagem e posição", "func iniciarVigia()" in _xi and "xiaomi.iniciarVigia()" in (RAIZ / "iosapp" / "Jackbridge" / "JackbridgeApp.swift").read_text(encoding="utf-8") and "var progressoDaLimpeza" in _ca and "Limpando há" in _ca and "por cento de" in _ca and "c.textoNaTela" in (RAIZ / "iosapp" / "Jackbridge" / "TelasXiaomi.swift").read_text(encoding="utf-8"))
confere("Onde limpar abre na própria tela do aspirador, sem tela à parte", "Acordeao(titulo: \"Onde limpar\"" in (RAIZ / "iosapp" / "Jackbridge" / "TelasXiaomi.swift").read_text(encoding="utf-8") and "EscolherComodosView" not in _ca)

_sa = (J / "SamsungAntiga.swift").read_text(encoding="utf-8")
_tv = (J / "Televisao.swift").read_text(encoding="utf-8")
confere("a Samsung antiga é controlada por teclas na porta 55000 com identificador fixo, e a permissão fica no Cofre", "static let porta: UInt16 = 55000" in _sa and 'static let idFixo = "02-4A-42-00-00-01"' in _sa and 'Cofre.gravar("tv.antiga"' in _tv and "UserDefaults.standard.set(t" not in codigo)

print("falhas: %d" % falhas)
raise SystemExit(1 if falhas else 0)

confere("botões que abrem e fecham são só botões, sem título (Acordeao), e nenhum DisclosureGroup sobrou", all("DisclosureGroup" not in f.read_text(encoding="utf-8") for f in (RAIZ / "iosapp" / "Jackbridge").glob("*.swift")) and "accessibilityRemoveTraits(.isHeader)" in (RAIZ / "iosapp" / "Jackbridge" / "Acordeao.swift").read_text(encoding="utf-8"))

import SwiftUI
import UIKit
import WebKit

/// Aspiradores Xiaomi da categoria Aspiradores: uma tela principal por aspirador, com a escolha de como e onde limpar e só os botões que fazem sentido no estado dele.
struct SecaoDeAspiradoresXiaomi: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @State private var removendo: AspiradorXiaomi?

    var body: some View {
        if !xiaomi.aviso.isEmpty {
            Section { Text(xiaomi.aviso).foregroundColor(Cor.erro) }.grupoStudio()
        }
        ForEach(xiaomi.aspiradores) { a in
            CartaoDoAspirador(aspirador: a, xiaomi: xiaomi, remover: { removendo = $0 })
        }
        .confirmationDialog("Remover \(removendo?.nome ?? "aspirador")?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
            Button("Remover aspirador", role: .destructive) { if let r = removendo { xiaomi.remover(r) }; removendo = nil }
            Button("Cancelar", role: .cancel) { removendo = nil }
        } message: { Text("O aspirador sai do Jackbridge e precisa ser adicionado de novo para voltar.") }
    }
}

struct CartaoDoAspirador: View {
    let aspirador: AspiradorXiaomi
    let remover: (AspiradorXiaomi) -> Void
    @EnvironmentObject var xiaomi: Xiaomi
    @ObservedObject private var apelidos = Apelidos.shared
    @StateObject private var c: ControleDoAspirador
    @AppStorage("jackbridge.mapa.avisarNaLimpeza") private var avisarNaLimpeza = true
    @State private var confirmandoMapa = false
    @State private var confirmandoApagar = false

    init(aspirador: AspiradorXiaomi, xiaomi: Xiaomi, remover: @escaping (AspiradorXiaomi) -> Void) {
        self.aspirador = aspirador
        self.remover = remover
        _c = StateObject(wrappedValue: ControleDoAspirador(aspirador, xiaomi))
    }

    private var miot: Bool { aspirador.protocolo != "legado" }

    var body: some View {
        Section(apelidos.nome("xiaomi-" + aspirador.ip, aspirador.nome)) {
            if miot {
                Text(c.textoDoEstado).foregroundColor(Cor.texto).accessibilityAddTraits(.updatesFrequently)
                if c.falhaAtiva {
                    Text(verbatim: "O aspirador informou o erro \(c.falha). Libere o sensor ou a peça indicada; depois use Continuar a limpeza ou Voltar à base.").foregroundColor(Cor.erro)
                }
                ForEach(Xiaomi.ajustesDeLimpeza.filter { ["modo", "succao", "agua"].contains($0.id) && c.vale($0) }) { SeletorDeAjuste(c: c, aj: $0) }
                if c.comodos.isEmpty && !c.buscandoComodos {
                    if c.mapeando || c.estado == 9 {
                        Text("Mapeando a casa. Quando o aspirador voltar à base, os cômodos aparecem aqui.").foregroundColor(Cor.suave).accessibilityAddTraits(.updatesFrequently)
                    } else if (c.valores["10.3"] ?? 0) == 0 {
                        if c.limpando {
                            Text("Limpando a casa toda. Ainda não há mapa; para criar um, mapeie a casa com o aspirador parado na base.").foregroundColor(Cor.suave)
                        } else {
                            Text("Ainda não há mapa. Mapeie a casa para poder escolher cômodos; enquanto isso a limpeza é da casa toda.").foregroundColor(Cor.suave)
                            Button("Mapear a casa") { confirmandoMapa = true }.botaoStudio(.secundario).listRowBackground(Color.clear)
                        }
                    } else {
                        Text("O aspirador não informou cômodos neste mapa. A limpeza é da casa toda. Para atualizar o mapa, apagar mapas ou mapear de novo, abra Mais ajustes.").foregroundColor(Cor.suave)
                    }
                } else if !c.comodos.isEmpty {
                    NavigationLink { EscolherComodosView(c: c) } label: {
                        HStack { Text("Onde limpar").foregroundColor(Cor.texto); Spacer(); Text(c.resumoDosComodos).foregroundColor(Cor.suave) }
                    }.accessibilityElement(children: .ignore).accessibilityLabel("Onde limpar").accessibilityValue(c.resumoDosComodos).accessibilityAddTraits(.isButton)
                }
            }
            if miot {
                // Um só botão para iniciar, continuar e pausar: o foco do leitor de tela não se perde quando o rótulo muda.
                let pausa = c.pausarVisivel
                Button(pausa ? "Pausar" : c.rotuloDeIniciar) { Task { if pausa { await c.pausar() } else { await c.iniciar() } } }
                    .botaoStudio(pausa ? .secundario : .principal).listRowBackground(Color.clear).id("acaoPrincipal")
            } else {
                Button("Iniciar limpeza") { Task { await xiaomi.executar(.iniciar, em: aspirador) } }.botaoStudio(.principal).listRowBackground(Color.clear)
                Button("Pausar") { Task { await xiaomi.executar(.pausar, em: aspirador) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }
            if !miot || c.voltarVisivel {
                Button("Voltar à base") { Task { if miot { await c.voltar() } else { await xiaomi.executar(.voltar, em: aspirador) } } }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }
            if miot { NavigationLink("Mais ajustes") { AspiradorXiaomiView(c: c, aspirador: aspirador) } }
            else { Button("Localizar") { Task { await xiaomi.executar(.localizar, em: aspirador) } }.botaoStudio(.secundario).listRowBackground(Color.clear) }
            NavigationLink("Informações técnicas") { InformacoesTecnicasXiaomiView(aspirador: aspirador) }
            if !miot {
                BotaoRenomear(id: "xiaomi-" + aspirador.ip, original: aspirador.nome)
                Button("Remover aspirador", role: .destructive) { remover(aspirador) }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }
        }
        .grupoStudio()
        .mapearEApagar(c: c, confirmandoMapa: $confirmandoMapa, confirmandoApagar: $confirmandoApagar)
        .task {
            guard miot else { return }
            await c.atualizar(completo: true)
            await c.carregarComodos()
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 8_000_000_000)
                await c.atualizar()
            }
        }
        .task {
            // Durante a limpeza, avisa por voz o cômodo em que o aspirador está, sem precisar abrir o mapa.
            guard miot else { return }
            while !Task.isCancelled {
                if c.limpando, avisarNaLimpeza, XiaomiNuvem.temSessao { await c.acompanharComodo() }
                try? await Task.sleep(nanoseconds: 5_000_000_000)
            }
        }
    }
}

/// Procura o aspirador na rede e pede o nome e o token.
struct AdicionarAspiradorXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @Environment(\.dismiss) private var voltarUm
    @Environment(\.fecharAdicao) private var fechar
    private func voltar() { if let f = fechar { f() } else { voltarUm() } }
    @State private var ip = ""
    @State private var nome = ""
    @State private var token = ""
    @State private var salvando = false

    var body: some View {
        List {
            if !xiaomi.aviso.isEmpty {
                Section { Text(xiaomi.aviso).foregroundColor(Cor.erro) }.grupoStudio()
            }
            Section("Pela conta Xiaomi") {
                NavigationLink(xiaomi.conta.isEmpty ? "Conectar conta Xiaomi" : "Buscar de novo pela conta") { ContaXiaomiView() }
            }.grupoStudio()
            Section("1. Encontrar o aspirador") {
                Button(xiaomi.procurando ? "Procurando aspiradores" : "Procurar na rede Wi-Fi") { Task { await xiaomi.procurar() } }
                    .botaoStudio(.principal).disabled(xiaomi.procurando).listRowBackground(Color.clear)
                ForEach(xiaomi.achados) { a in
                    Button("Aparelho Xiaomi em \(a.ip)") { ip = a.ip }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
                TextField("Endereço, como 192.168.0.30", text: $ip)
                    .keyboardType(.numbersAndPunctuation).textInputAutocapitalization(.never).autocorrectionDisabled()
            }.grupoStudio()
            Section("2. Token do aspirador") {
                SecureField("Token, 32 caracteres", text: $token)
                    .textInputAutocapitalization(.never).autocorrectionDisabled()
                Button("Colar token da área de transferência") {
                    if let t = UIPasteboard.general.string { token = t.trimmingCharacters(in: .whitespacesAndNewlines) }
                }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }.grupoStudio()
            Section("3. Nome") {
                TextField("Nome, como Aspirador da sala", text: $nome)
            }.grupoStudio()
            Section {
                Button(salvando ? "Conferindo" : "Adicionar aspirador") {
                    salvando = true
                    Task {
                        let ok = await xiaomi.adicionar(ip: ip.trimmingCharacters(in: .whitespaces), nome: nome, tokenHex: token)
                        salvando = false
                        if ok { voltar() }
                    }
                }
                .botaoStudio(.principal).disabled(salvando || ip.trimmingCharacters(in: .whitespaces).isEmpty || token.isEmpty)
                .listRowBackground(Color.clear)
            }
        }
        .temaStudio()
        .navigationTitle("Adicionar aspirador")
    }
}

/// Página de verificação de segurança da Xiaomi dentro do app. Ao terminar, avisa para o login continuar sozinho.
struct VerificacaoXiaomiWeb: UIViewRepresentable {
    let url: URL
    let usuario: String
    let pedirConsulta: Int
    let aoConcluir: () -> Void
    let aoFalhar: (String) -> Void

    func makeCoordinator() -> Coord { Coord(aoConcluir, aoFalhar) }

    func makeUIView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: .zero, configuration: cfg)
        web.navigationDelegate = context.coordinator
        web.customUserAgent = XiaomiNuvem.agente
        for (n, v) in [("userId", usuario), ("deviceId", XiaomiNuvem.idDoAparelho), ("sdkVersion", "3.8.6")] {
            if let c = HTTPCookie(properties: [.name: n, .value: v, .domain: ".xiaomi.com", .path: "/"]) { cfg.websiteDataStore.httpCookieStore.setCookie(c) }
        }
        web.isAccessibilityElement = false
        context.coordinator.web = web
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        if pedirConsulta > context.coordinator.consultasAtendidas {
            context.coordinator.consultasAtendidas = pedirConsulta
            context.coordinator.consultar()
        }
    }

    /// Depois da verificação, a própria janela (que guarda a sessão da Xiaomi) pede a chave de segurança e o endereço de retorno,
    /// abre o endereço para receber o token de serviço e entrega tudo ao app. Nada disso depende de copiar cookies entre sessões.
    final class Coord: NSObject, WKNavigationDelegate {
        enum Etapa { case verificando, consultando, trocando, pronto }
        let aoConcluir: () -> Void
        let aoFalhar: (String) -> Void
        weak var web: WKWebView?
        var consultasAtendidas = 0
        private var etapa = Etapa.verificando
        init(_ f: @escaping () -> Void, _ e: @escaping (String) -> Void) { aoConcluir = f; aoFalhar = e }

        func consultar() {
            guard etapa == .verificando, let web = web else { return }
            etapa = .consultando
            web.load(URLRequest(url: URL(string: "https://account.xiaomi.com/pass/serviceLogin?sid=xiaomiio&_json=true")!))
        }

        func webView(_ web: WKWebView, didFinish navigation: WKNavigation!) {
            let host = web.url?.host ?? ""
            DiagnosticoXiaomi.anotar("janela: terminou de carregar \(DiagnosticoXiaomi.local(web.url)), etapa \(etapa)")
            switch etapa {
            case .verificando:
                if host.hasSuffix("sts.api.io.mi.com") { consultar() }
            case .consultando:
                web.evaluateJavaScript("document.body ? document.body.innerText : ''") { [weak self] texto, _ in
                    guard let self = self else { return }
                    let r = XiaomiNuvem.json(Data(((texto as? String) ?? "").utf8))
                    DiagnosticoXiaomi.anotar("janela: consulta \(XiaomiNuvem.codigoPublico(r ?? [:])), campos: \((r ?? [:]).keys.sorted().joined(separator: " ")), ssecurity \(((r?["ssecurity"] as? String) ?? "").isEmpty ? "não" : "sim"), endereço de retorno \(((r?["location"] as? String) ?? "").isEmpty ? "não" : "sim")")
                    if let ss = r?["ssecurity"] as? String, !ss.isEmpty, let loc = r?["location"] as? String, !loc.isEmpty, let u = URL(string: loc) {
                        XiaomiNuvem.pendente = ("\(r?["userId"] ?? "")", ss)
                        self.etapa = .trocando
                        web.load(URLRequest(url: u))
                    } else {
                        self.etapa = .verificando
                        let campos = r?.keys.sorted().joined(separator: " ") ?? "sem resposta"
                        self.aoFalhar("A Xiaomi ainda não liberou a entrada (\(campos)). Conclua a verificação na página e toque em Concluí a verificação.")
                    }
                }
            case .trocando:
                web.configuration.websiteDataStore.httpCookieStore.getAllCookies { [weak self] cookies in
                    guard let self = self else { return }
                    XiaomiNuvem.guardarCookiesDaVerificacao(cookies)
                    DiagnosticoXiaomi.anotar("janela: cookies \(cookies.map { "\($0.name)@\($0.domain)" }.sorted().joined(separator: " "))")
                    if XiaomiNuvem.tokenDaVerificacao() != nil {
                        self.etapa = .pronto
                        DispatchQueue.main.async { self.aoConcluir() }
                    } else {
                        self.etapa = .verificando
                        DispatchQueue.main.async { self.aoFalhar("A Xiaomi não entregou o token de serviço. Tente de novo.") }
                    }
                }
            case .pronto:
                break
            }
        }
    }
}

/// Entrada na conta Xiaomi: busca e guarda o token dos aspiradores sem mostrá-lo.
struct ContaXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @Environment(\.dismiss) private var voltarUm
    @Environment(\.fecharAdicao) private var fechar
    private func voltar() { if let f = fechar { f() } else { voltarUm() } }
    @State private var usuario = ""
    @State private var senha = ""
    @State private var verificando = false
    @State private var jaVerificou = false
    @State private var consulta = 0
    @State private var avisoVerificacao = ""
    @State private var registro = DiagnosticoXiaomi.texto
    @State private var copiado = false
    @State private var apagando = false

    private func conectar() {
        Task {
            DiagnosticoXiaomi.anotar("conectar: depois da verificação \(jaVerificou ? "sim" : "não")")
            let ok = await xiaomi.conectarConta(usuario: usuario.trimmingCharacters(in: .whitespaces), senha: senha, depoisDaVerificacao: jaVerificou)
            DiagnosticoXiaomi.anotar("conectar: terminou \(ok ? "com sucesso" : "sem sucesso"). Aviso: \(xiaomi.aviso)")
            registro = DiagnosticoXiaomi.texto
            if ok { senha = ""; jaVerificou = false; voltar() }
            else if xiaomi.verificacaoURL != nil && !jaVerificou { verificando = true }
            else { jaVerificou = false }
        }
    }

    var body: some View {
        List {
            if xiaomi.entrando {
                Section { Text("Conectando à conta Xiaomi. Aguarde.").foregroundColor(Cor.texto) }.grupoStudio()
            } else if !xiaomi.aviso.isEmpty {
                Section { Text(xiaomi.aviso).foregroundColor(Cor.erro) }.grupoStudio()
            }
            Section("Conta Xiaomi") {
                TextField("E-mail ou número da conta", text: $usuario)
                    .keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
                SecureField("Senha", text: $senha)
                Button(xiaomi.entrando ? "Entrando" : "Conectar conta") { conectar() }
                .botaoStudio(.principal).disabled(xiaomi.entrando || usuario.isEmpty || senha.isEmpty)
                .listRowBackground(Color.clear)
            }.grupoStudio()
            Section("Informações técnicas da entrada") {
                Button(copiado ? "Copiado" : "Copiar registro") {
                    registro = DiagnosticoXiaomi.texto
                    UIPasteboard.general.string = registro
                    copiado = true
                }.botaoStudio(.secundario).disabled(registro.isEmpty).listRowBackground(Color.clear)
                Button("Apagar registro", role: .destructive) { apagando = true }
                    .botaoStudio(.secundario).disabled(registro.isEmpty).listRowBackground(Color.clear)
                Text(registro.isEmpty ? "O registro está vazio. Ele guarda só as etapas da entrada, sem senha, código nem chave." : registro)
                    .foregroundColor(Cor.suave)
            }.grupoStudio()
        }
        .temaStudio()
        .confirmationDialog("Apagar o registro da entrada?", isPresented: $apagando, titleVisibility: .visible) {
            Button("Apagar registro", role: .destructive) { DiagnosticoXiaomi.apagar(); registro = ""; copiado = false }
            Button("Cancelar", role: .cancel) {}
        }
        .navigationTitle("Conta Xiaomi")
        .sheet(isPresented: $verificando) {
            NavigationStack {
                if let u = xiaomi.verificacaoURL {
                    VStack(spacing: 0) {
                        if !avisoVerificacao.isEmpty {
                            Text(avisoVerificacao).foregroundColor(Cor.erro).padding().accessibilityAddTraits(.updatesFrequently)
                        }
                        VerificacaoXiaomiWeb(url: u, usuario: usuario.trimmingCharacters(in: .whitespaces), pedirConsulta: consulta, aoConcluir: {
                            verificando = false
                            avisoVerificacao = ""
                            jaVerificou = true
                            UIAccessibility.post(notification: .announcement, argument: "Verificação concluída. Continuando a entrada.")
                            conectar()
                        }, aoFalhar: { texto in
                            avisoVerificacao = texto
                            UIAccessibility.post(notification: .announcement, argument: texto)
                        })
                    }
                    .navigationTitle("Verificação da Xiaomi")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { verificando = false; avisoVerificacao = "" } }
                        ToolbarItem(placement: .confirmationAction) { Button("Concluí a verificação") { avisoVerificacao = ""; consulta += 1 } }
                    }
                }
            }
        }
    }
}

/// Estado da conta Xiaomi no menu Conta.
struct SecaoXiaomiNaConta: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @State private var confirmando = false

    var body: some View {
        Section("Aspiradores Xiaomi") {
            if xiaomi.conta.isEmpty {
                Text("Conta não conectada.").foregroundColor(Cor.suave)
                NavigationLink("Conectar conta Xiaomi") { ContaXiaomiView() }
            } else {
                Text("Conta conectada: \(xiaomi.conta)").foregroundColor(Cor.texto)
                Button("Desconectar conta Xiaomi", role: .destructive) { confirmando = true }.botaoStudio(.secundario)
            }
        }
        .grupoStudio()
        .confirmationDialog("Desconectar a conta Xiaomi?", isPresented: $confirmando, titleVisibility: .visible) {
            Button("Desconectar", role: .destructive) { xiaomi.sairDaConta() }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("Os aspiradores já adicionados continuam funcionando.") }
    }
}

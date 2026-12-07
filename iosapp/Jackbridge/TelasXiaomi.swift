import SwiftUI
import UIKit
import WebKit

/// Aspiradores Xiaomi da categoria Aspiradores: estado do cadastro e comandos.
struct SecaoDeAspiradoresXiaomi: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @State private var removendo: AspiradorXiaomi?

    var body: some View {
        if !xiaomi.aviso.isEmpty {
            Section { Text(xiaomi.aviso).foregroundColor(Cor.erro) }.grupoStudio()
        }
        if !xiaomi.aspiradores.isEmpty {
            ForEach(xiaomi.aspiradores) { a in
                Section(a.nome) {
                    Button("Iniciar limpeza") { Task { await xiaomi.executar(.iniciar, em: a) } }.botaoStudio(.principal).listRowBackground(Color.clear)
                    Button("Pausar") { Task { await xiaomi.executar(.pausar, em: a) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    Button("Voltar à base") { Task { await xiaomi.executar(.voltar, em: a) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    Button("Localizar") { Task { await xiaomi.executar(.localizar, em: a) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    Button("Remover aspirador", role: .destructive) { removendo = a }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
                .grupoStudio()
                .confirmationDialog("Remover \(removendo?.nome ?? "aspirador")?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
                    Button("Remover aspirador", role: .destructive) { if let r = removendo { xiaomi.remover(r) }; removendo = nil }
                    Button("Cancelar", role: .cancel) { removendo = nil }
                } message: { Text("O aspirador sai do Jackbridge e precisa ser adicionado de novo para voltar.") }
            }
        }
    }
}

/// Procura o aspirador na rede e pede o nome e o token.
struct AdicionarAspiradorXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @Environment(\.dismiss) private var voltar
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
    let aoConcluir: () -> Void

    func makeCoordinator() -> Coord { Coord(aoConcluir) }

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
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {}

    final class Coord: NSObject, WKNavigationDelegate {
        let aoConcluir: () -> Void
        private var feito = false
        init(_ f: @escaping () -> Void) { aoConcluir = f }

        func webView(_ web: WKWebView, didFinish navigation: WKNavigation!) {
            guard !feito, let host = web.url?.host, host.hasSuffix("sts.api.io.mi.com") else { return }
            feito = true
            web.configuration.websiteDataStore.httpCookieStore.getAllCookies { cookies in
                XiaomiNuvem.guardarCookiesDaVerificacao(cookies)
                DispatchQueue.main.async { self.aoConcluir() }
            }
        }
    }
}

/// Entrada na conta Xiaomi: busca e guarda o token dos aspiradores sem mostrá-lo.
struct ContaXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @Environment(\.dismiss) private var voltar
    @State private var usuario = ""
    @State private var senha = ""
    @State private var verificando = false
    @State private var jaVerificou = false

    private func conectar() {
        Task {
            let ok = await xiaomi.conectarConta(usuario: usuario.trimmingCharacters(in: .whitespaces), senha: senha, depoisDaVerificacao: jaVerificou)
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
        }
        .temaStudio()
        .navigationTitle("Conta Xiaomi")
        .sheet(isPresented: $verificando) {
            NavigationStack {
                if let u = xiaomi.verificacaoURL {
                    VerificacaoXiaomiWeb(url: u, usuario: usuario.trimmingCharacters(in: .whitespaces)) {
                        verificando = false
                        jaVerificou = true
                        UIAccessibility.post(notification: .announcement, argument: "Verificação concluída. Continuando a entrada.")
                        conectar()
                    }
                    .navigationTitle("Verificação da Xiaomi")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { verificando = false } } }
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

import SwiftUI
import UIKit
import WidgetKit

/// Abas principais embaixo (no máximo 5, uma palavra cada), como as abas do painel web. As subabas ficam no topo de cada aba.
/// Conta fica no topo à esquerda e Ajustes no topo à direita; Ajustes nunca é aba.
struct RaizView: View {
    @EnvironmentObject private var estado: Estado
    @Environment(\.scenePhase) private var fase
    @State private var aba = 0
    @State private var subAcompanhamento = 0
    @State private var subProntuario = 0

    /// Abre a tela pedida pela notificação em que a pessoa tocou.
    private func abrirDestino() {
        guard let d = estado.destino else { return }
        if d.hasPrefix("sugestao:"), let id = Int(d.dropFirst("sugestao:".count)) {
            estado.sugestaoParaAbrir = id; estado.mostrarSugestoes = true; estado.destino = nil
            return
        }
        switch d {
        case "resumo": aba = 0
        case "alertas": subAcompanhamento = 0; aba = 2
        case "sugestoes": estado.mostrarSugestoes = true
        case "agenda": subAcompanhamento = 1; aba = 2
        case "habitos": subAcompanhamento = 2; aba = 2
        case "documentos": subProntuario = Painel.prontuario.count; aba = 3
        default: break
        }
        estado.destino = nil
    }

    var body: some View {
        if estado.temTokenPainel { abas } else { NavigationStack { LoginView() } }
    }

    private var abas: some View {
        TabView(selection: $aba) {
            NavigationStack { GrupoView(titulo: "Resumo", secoes: Painel.resumo) }
            .tabItem { Label("Resumo", systemImage: "house") }.tag(0)
            NavigationStack { GrupoView(titulo: "Medidas", secoes: Painel.medidas) }
                .tabItem { Label("Medidas", systemImage: "chart.line.uptrend.xyaxis") }.tag(1)
            NavigationStack { AcompanhamentoView(atual: $subAcompanhamento) }
                .tabItem { Label("Acompanhamento", systemImage: "bell") }.tag(2)
            NavigationStack { ProntuarioView(atual: $subProntuario) }
                .tabItem { Label("Prontuário", systemImage: "doc.text") }.tag(3)
        }
        .sheet(isPresented: $estado.mostrarSugestoes) {
            NavigationStack {
                SugestoesView()
                    .navigationTitle("Sugestões")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { ToolbarItem(placement: .navigationBarTrailing) { Button("Fechar") { estado.mostrarSugestoes = false } } }
            }.environmentObject(estado).tint(Cor.acento)
        }
        .fullScreenCover(isPresented: Binding(get: { !estado.primeirosPassosConcluidos }, set: { _ in })) { PrimeirosPassosView().environmentObject(estado).tint(Cor.acento) }
        .novidadesAoAbrir(ativo: estado.primeirosPassosConcluidos)
        .reforcoDeLembrete()
        .onChange(of: estado.primeirosPassosConcluidos) { feito in if feito { Task { await prepararNotificacoes(); await estado.atualizarSugestoes() } } }
        .task { Task.detached(priority: .utility) { await BancoLocal.compartilhado.importarDoServidor(); await BancoLocal.compartilhado.importarOriginais() }; if estado.primeirosPassosConcluidos { await prepararNotificacoes() }; await estado.atualizarSugestoes() }
        .onChange(of: fase) { nova in if nova == .background { Task { await Avisos.agendarRetorno() } }; if nova == .active { WidgetCenter.shared.reloadAllTimelines(); Task { await estado.atualizarSugestoes(); await Lembretes.reagendar() } } }
        .onChange(of: estado.destino) { _ in abrirDestino() }
        .onAppear { abrirDestino() }
    }

    /// Na primeira entrada pede a permissão dos avisos do servidor; nas seguintes só renova o registro do aparelho nesta conta.
    private func prepararNotificacoes() async {
        guard estado.notificacoes else { return }
        if !UserDefaults.standard.bool(forKey: "pushPerguntado") {
            UserDefaults.standard.set(true, forKey: "pushPerguntado")
            if !(await Avisos.ativarNotificacoes()) { estado.notificacoes = false; return }
        } else {
            await Avisos.renovarRegistro()
        }
        if let t = Avisos.tokenAparelho { try? await Painel.registrarAparelho(t) }
    }
}

/// Subabas no topo, no seletor segmentado do sistema (a leitura de nome, seleção e posição é do próprio iOS).
struct SubabasView<Conteudo: View>: View {
    let titulos: [String]
    var comSugestoes = true
    @Binding var atual: Int
    let conteudo: (Int) -> Conteudo

    init(titulos: [String], comSugestoes: Bool = true, atual: Binding<Int>, @ViewBuilder conteudo: @escaping (Int) -> Conteudo) {
        self.titulos = titulos
        self.comSugestoes = comSugestoes
        self._atual = atual
        self.conteudo = conteudo
    }

    @EnvironmentObject private var estado: Estado

    var body: some View {
        VStack(spacing: 0) {
            // As sugestões atendem o app todo: o aviso fica logo abaixo do título, acima das subabas, em toda aba.
            if comSugestoes { Button(estado.sugestoesAbertas == 0 ? "Nenhuma sugestão de acompanhamento aguarda você. Ver sugestões"
                   : estado.sugestoesAbertas == 1 ? "1 sugestão de acompanhamento aguarda você. Ver sugestões"
                   : "\(estado.sugestoesAbertas) sugestões de acompanhamento aguardam você. Ver sugestões") {
                estado.mostrarSugestoes = true
            }
            .botaoStudio(estado.sugestoesAbertas == 0 ? .secundario : .principal).padding(.horizontal).padding(.top, 8) }
            if titulos.count > 1 {
                // Seletor segmentado do sistema: o VoiceOver já lê nome, "selecionado" e a posição por conta própria.
                SeletorSegmentado(titulos: titulos, atual: $atual)
                    .padding(.horizontal)
                    .padding(.vertical, 8)
                    .background(Cor.fundo)
            }
            conteudo(atual)
        }
    }
}

/// Seletor segmentado nativo (UISegmentedControl): o VoiceOver lê nome, seleção e posição por conta própria. Cada segmento ganha a largura
/// que o texto pede, então um nome longo como "Recuperação" aparece inteiro, sem reticências.
struct SeletorSegmentado: UIViewRepresentable {
    let titulos: [String]
    @Binding var atual: Int

    func makeUIView(context: Context) -> UISegmentedControl {
        let c = UISegmentedControl(items: titulos)
        c.apportionsSegmentWidthsByContent = true
        c.setTitleTextAttributes([.font: UIFont.preferredFont(forTextStyle: .subheadline)], for: .normal)
        c.setTitleTextAttributes([.font: UIFont.preferredFont(forTextStyle: .subheadline)], for: .selected)
        c.addTarget(context.coordinator, action: #selector(Coordinator.mudou(_:)), for: .valueChanged)
        c.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        c.selectedSegmentIndex = atual
        return c
    }

    func updateUIView(_ c: UISegmentedControl, context: Context) {
        context.coordinator.pai = self
        if c.selectedSegmentIndex != atual { c.selectedSegmentIndex = atual }
    }

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    final class Coordinator: NSObject {
        var pai: SeletorSegmentado
        init(_ pai: SeletorSegmentado) { self.pai = pai }
        @objc func mudou(_ c: UISegmentedControl) { pai.atual = c.selectedSegmentIndex }
    }
}

/// Uma aba principal: subabas no topo e o relatório da subaba escolhida.
struct GrupoView: View {
    let titulo: String
    let secoes: [Painel.Secao]
    @State private var atual = 0

    var body: some View {
        SubabasView(titulos: secoes.map { $0.titulo }, atual: $atual) { i in
            RelatorioView(chave: secoes[i].chave, titulo: secoes[i].titulo).id(secoes[i].chave)
        }
        .navigationTitle(titulo)
        .navigationBarTitleDisplayMode(.inline)
        .topoPadrao()
    }
}

extension View {
    /// Conta à esquerda e Perguntar à direita, no topo de toda tela principal. Ajustes fica dentro de Conta.
    func topoPadrao() -> some View {
        toolbar {
            ToolbarItem(placement: .navigationBarLeading) { BotaoConta() }
            ToolbarItem(placement: .navigationBarTrailing) { BotaoPerguntar() }
        }
    }
}

struct BotaoAjustes: View {
    var body: some View {
        NavigationLink(destination: AjustesView()) { Image(systemName: "gearshape") }
            .accessibilityLabel("Ajustes")
    }
}

struct BotaoConta: View {
    var body: some View {
        NavigationLink(destination: ContaView()) { Image(systemName: "person.crop.circle") }
            .accessibilityLabel("Conta")
    }
}

/// Anuncia um resultado ao leitor de tela.
func anunciar(_ texto: String) {
    UIAccessibility.post(notification: .announcement, argument: texto)
}

/// Menu Conta: quem está conectado, os serviços a que tem acesso e a saída.
struct ContaView: View {
    @EnvironmentObject private var estado: Estado
    @State private var conta: ContaApp?
    @State private var erro: String?
    @State private var confirmarSaida = false

    var body: some View {
        Form {
            if let erro = erro {
                Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio()
            }
            if let c = conta {
                Section("Conectado como") {
                    LabeledContent("Nome", value: c.nome.isEmpty ? "Não informado. Preencha em Perfil." : c.nome)
                    if !c.email.isEmpty { Text(c.email) }
                    Text(c.papel == "dono" ? "Dono" : "Convidado")
                }.grupoStudio()
            } else if erro == nil {
                Text("Carregando.")
            }
            Section {
                NavigationLink("Notificações") { NotificacoesView() }
                NavigationLink("Perfil") { PerfilView() }
                NavigationLink("Novidades") { NovidadesView() }
                NavigationLink("Ajustes") { AjustesView() }
                NavigationLink("Ajuda") { AjudaView() }
            }.grupoStudio()
            Section {
                Button("Sair deste aparelho", role: .destructive) { confirmarSaida = true }.botaoStudio(.destrutivo)
                    .confirmationDialog("Sair deste aparelho? A coleta de dados e os relatórios param até você entrar de novo.",
                                        isPresented: $confirmarSaida, titleVisibility: .visible) {
                        Button("Sair", role: .destructive) {
                            Task { await Painel.sair() }
                            estado.envioAutomatico = false
                            estado.removerTokenPainel()
                            Saude.compartilhado.pararObservadores()
                            Avisos.cancelarTodos()
                            conta = nil
                            erro = "Você saiu. Entre de novo para continuar."
                            anunciar("Você saiu.")
                        }
                        Button("Cancelar", role: .cancel) {}
                    }
            }.grupoStudio()
        }.temaStudio()
        .navigationTitle("Conta")
        .task {
            do {
                conta = try await Painel.conta(); erro = nil
            } catch {
                erro = (error as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Tente de novo."
            }
        }
    }
}

/// Entrada com a mesma senha e o mesmo código de seis dígitos do painel web. Sem token para copiar.
struct LoginView: View {
    @EnvironmentObject private var estado: Estado
    @State private var senha = ""
    @State private var codigo = ""
    @State private var erro: String?
    @State private var entrando = false
    @FocusState private var foco: Campo?
    enum Campo { case senha, codigo }

    private var codigoLimpo: String { codigo.filter { $0.isNumber } }
    private var pronto: Bool { !senha.isEmpty && codigoLimpo.count == 6 && !entrando }

    var body: some View {
        Form {
            Section("Entrar no Studio Health") {
                Button(entrando ? "Entrando, aguarde" : "Entrar com o autenticador") { Task { await entrarPeloAutenticador() } }.botaoStudio(.principal)
                    .disabled(entrando)
            }.grupoStudio()
            Section("Ou entrar com senha e código") {
                SecureField("Senha", text: $senha)
                    .textContentType(.password)
                    .focused($foco, equals: .senha)
                    .submitLabel(.next)
                    .onSubmit { foco = .codigo }
                TextField("Código de seis dígitos do autenticador", text: $codigo)
                    .textContentType(.oneTimeCode)
                    .keyboardType(.numberPad)
                    .focused($foco, equals: .codigo)
                Button("Colar o código da área de transferência") {
                    let colado = (UIPasteboard.general.string ?? "").filter { $0.isNumber }
                    if colado.count == 6 { codigo = colado; anunciar("Código colado.") } else { anunciar("A área de transferência não tem um código de seis dígitos.") }
                }.botaoStudio(.secundario)
                Button(entrando ? "Entrando, aguarde" : "Entrar") { Task { await entrar() } }.botaoStudio(.principal)
                    .disabled(!pronto)
            }.grupoStudio()
            if let erro = erro {
                Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio()
            }
            Text("Com o autenticador, o app abre a página de entrada, mostra um número de dois dígitos e você o digita no aviso do autenticador. A senha e o código de seis dígitos são os mesmos do navegador.").font(.footnote)
        }.temaStudio()
        .navigationTitle("Entrar")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .navigationBarTrailing) { BotaoAjustes() } }
    }

    private func entrarPeloAutenticador() async {
        entrando = true
        defer { entrando = false }
        do {
            try await Painel.entrarPeloAutenticador()
            erro = nil
            anunciar("Você entrou.")
        } catch {
            if case ErroPainel.cancelado = error { erro = nil; anunciar("Entrada cancelada."); return }
            let texto = (error as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Confira a internet e tente de novo."
            erro = texto
            anunciar(texto)
        }
    }

    private func entrar() async {
        entrando = true
        defer { entrando = false }
        do {
            try await Painel.entrar(senha: senha, codigo: codigoLimpo)
            senha = ""
            codigo = ""
            erro = nil
            anunciar("Você entrou.")
        } catch {
            let texto = (error as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Confira a internet e tente de novo."
            erro = texto
            codigo = ""
            anunciar(texto)
        }
    }
}


extension View {
    /// Aviso de resultado: o leitor de tela já o anuncia ao surgir; depois de alguns segundos, ou ao sair da tela, ele some e não fica abaixo das abas.
    func avisoTemporario(_ aviso: Binding<String?>, segundos: Double = 8) -> some View {
        self.onChange(of: aviso.wrappedValue) { novo in
            guard let texto = novo else { return }
            Task {
                try? await Task.sleep(nanoseconds: UInt64(segundos * 1_000_000_000))
                if aviso.wrappedValue == texto { aviso.wrappedValue = nil }
            }
        }
        .onDisappear { aviso.wrappedValue = nil }
    }
}

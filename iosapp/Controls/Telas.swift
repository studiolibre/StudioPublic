import SwiftUI

struct EntradaView: View {
    @EnvironmentObject var sessao: Sessao

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text("Entre com a conta aprovada para administrar o StudioLibre. A confirmação é feita no autenticador.")
                        .foregroundColor(Cor.suave)
                    Button("Entrar") { Task { await sessao.entrar() } }
                        .botaoStudio(.principal)
                        .disabled(sessao.entrando)
                    if sessao.entrando { ProgressView("Entrando").accessibilityLabel("Entrando, aguarde") }
                    if !sessao.aviso.isEmpty {
                        Text(sessao.aviso).foregroundColor(Cor.erro).accessibilityAddTraits(.isStaticText)
                    }
                }.grupoStudio()
            }
            .temaStudio()
            .navigationTitle("Studio Controls")
        }
    }
}

struct CarregandoView: View {
    @EnvironmentObject var sessao: Sessao

    var body: some View {
        NavigationStack {
            List {
                Section {
                    if sessao.aviso.isEmpty {
                        ProgressView("Carregando").accessibilityLabel("Carregando, aguarde")
                    } else {
                        Text(sessao.aviso).foregroundColor(Cor.erro)
                        Button("Tentar de novo") {
                            Task { do { try await sessao.carregarConta() } catch { sessao.aviso = (error as? LocalizedError)?.errorDescription ?? "" } }
                        }.botaoStudio(.principal)
                        Button("Sair deste aparelho") { Task { await sessao.sair() } }.botaoStudio(.destrutivo)
                    }
                }.grupoStudio()
            }
            .temaStudio()
            .navigationTitle("Studio Controls")
        }
    }
}

/// Abas montadas só com o que o papel permite. O servidor confere a permissão de novo em cada pedido.
struct AbasView: View {
    let conta: ContaControls

    var body: some View {
        TabView {
            ForEach(conta.telas) { t in
                NavigationStack {
                    conteudo(t.chave)
                        .temaStudio()
                        .navigationTitle(t.titulo)
                        .toolbar { ToolbarItem(placement: .navigationBarTrailing) { NavigationLink("Conta") { ContaView(conta: conta) } } }
                }
                .tabItem { Label(t.titulo, systemImage: icone(t.chave)) }
            }
        }
    }

    @ViewBuilder private func conteudo(_ chave: String) -> some View {
        switch chave {
        case "resumo": ResumoView()
        case "servicos": ServicosView(podeAlternar: conta.acoes.contains("servicos.alternar"))
        case "usuarios": UsuariosView()
        case "suporte": SuporteView()
        case "terminal": TerminalView()
        default: Text("Tela indisponível nesta versão do app. Atualize o app.").foregroundColor(Cor.suave)
        }
    }

    private func icone(_ chave: String) -> String {
        switch chave {
        case "resumo": return "gauge"
        case "servicos": return "switch.2"
        case "usuarios": return "person.2"
        case "terminal": return "terminal"
        default: return "tray"
        }
    }
}

/// Estado comum das telas de leitura: carregando, erro com nova tentativa e lista vazia dizendo o que fazer.
enum Carga<T> { case carregando, pronta(T), erro(String) }

struct ResumoView: View {
    @EnvironmentObject var sessao: Sessao
    @State private var carga: Carga<ResumoControls> = .carregando

    var body: some View {
        List {
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let r):
                Section("Situação") {
                    Text(r.texto).foregroundColor(Cor.texto)
                    Text("\(r.no_ar) de \(r.total) serviços no ar").foregroundColor(Cor.suave)
                }.grupoStudio()
                if !r.desligados.isEmpty {
                    Section("Desligados de propósito") { ForEach(r.desligados, id: \.self) { Text($0) } }.grupoStudio()
                }
            }
        }
        .refreshable { await recarregar() }
        .task { await recarregar() }
    }

    private func recarregar() async {
        do { carga = .pronta(try await sessao.buscar("resumo")) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

struct ServicosView: View {
    @EnvironmentObject var sessao: Sessao
    let podeAlternar: Bool
    private struct Lista: Decodable { let servicos: [ServicoControls] }
    @State private var carga: Carga<[ServicoControls]> = .carregando
    @State private var pendente: ServicoControls?
    @State private var resultado = ""

    var body: some View {
        List {
            if !resultado.isEmpty {
                Text(resultado).foregroundColor(Cor.texto).accessibilityAddTraits(.isStaticText).grupoStudio()
            }
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let itens):
                if itens.isEmpty {
                    Text("Nenhum serviço encontrado. Puxe a lista para baixo para atualizar.").foregroundColor(Cor.suave).grupoStudio()
                }
                ForEach(itens) { s in
                    Section(s.nome) {
                        Text(s.situacao).foregroundColor(s.no_ar ? Cor.ok : Cor.erro)
                        if !s.monitor.isEmpty { Text("Monitor: \(s.monitor)").font(.footnote).foregroundColor(Cor.suave) }
                        if podeAlternar {
                            Button(s.no_ar ? "Desligar" : "Ligar") { pendente = s }
                                .botaoStudio(s.no_ar ? .destrutivo : .principal)
                        }
                    }.grupoStudio()
                }
            }
        }
        .refreshable { await recarregar() }
        .task { await recarregar() }
        .confirmationDialog(pendente.map { "\($0.no_ar ? "Desligar" : "Ligar") \($0.nome)?" } ?? "", isPresented: Binding(get: { pendente != nil }, set: { if !$0 { pendente = nil } }), titleVisibility: .visible) {
            if let s = pendente {
                Button(s.no_ar ? "Desligar" : "Ligar", role: s.no_ar ? .destructive : nil) { Task { await alternar(s) } }
                Button("Cancelar", role: .cancel) { pendente = nil }
            }
        } message: {
            if let s = pendente { Text(s.no_ar ? "O serviço sai do ar até ser ligado de novo." : "O serviço volta ao ar.") }
        }
    }

    private func alternar(_ s: ServicoControls) async {
        pendente = nil
        do {
            let r = try await sessao.alternar(s.id, ligado: !s.no_ar)
            resultado = (r.ok ? "" : "Não deu. ") + (r.mensagem.isEmpty ? (r.ok ? "Feito." : "Tente de novo.") : r.mensagem)
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível concluir." }
        await recarregar()
    }

    private func recarregar() async {
        do { let l: Lista = try await sessao.buscar("servicos"); carga = .pronta(l.servicos) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

struct UsuariosView: View {
    @EnvironmentObject var sessao: Sessao
    @State private var carga: Carga<UsuariosControls> = .carregando

    var body: some View {
        List {
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let u):
                Section("Donos") { ForEach(u.donos, id: \.self) { Text($0) } }.grupoStudio()
                Section("Convidados") {
                    if u.convidados.isEmpty {
                        Text("Nenhum convidado. Inclua convidados pelo painel Controls na web.").foregroundColor(Cor.suave)
                    }
                    ForEach(u.convidados) { c in
                        VStack(alignment: .leading) {
                            Text(c.email).foregroundColor(Cor.texto)
                            Text(c.servicos.isEmpty ? "Sem serviços liberados" : c.servicos.joined(separator: ", ")).font(.footnote).foregroundColor(Cor.suave)
                        }
                    }
                }.grupoStudio()
            }
        }
        .refreshable { await recarregar() }
        .task { await recarregar() }
    }

    private func recarregar() async {
        do { carga = .pronta(try await sessao.buscar("usuarios")) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

struct SuporteView: View {
    @EnvironmentObject var sessao: Sessao
    private struct Lista: Decodable { let mensagens: [MensagemSuporte] }
    @State private var carga: Carga<[MensagemSuporte]> = .carregando

    var body: some View {
        List {
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let itens):
                if itens.isEmpty {
                    Text("Nenhuma mensagem de suporte. As mensagens enviadas pela Ajuda dos produtos aparecem aqui.").foregroundColor(Cor.suave).grupoStudio()
                }
                ForEach(itens) { m in
                    NavigationLink {
                        DetalheSuporteView(mensagem: m)
                    } label: {
                        VStack(alignment: .leading) {
                            Text(m.assunto).foregroundColor(Cor.texto)
                            Text("\(m.servico), \(m.data). \(m.estado)").font(.footnote).foregroundColor(Cor.suave)
                        }
                    }.grupoStudio()
                }
            }
        }
        .refreshable { await recarregar() }
        .task { await recarregar() }
    }

    private func recarregar() async {
        do { let l: Lista = try await sessao.buscar("suporte"); carga = .pronta(l.mensagens) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

struct DetalheSuporteView: View {
    let mensagem: MensagemSuporte

    var body: some View {
        List {
            Section("Mensagem") {
                Text("Protocolo \(mensagem.protocolo)").foregroundColor(Cor.suave)
                Text("\(mensagem.nome.isEmpty ? "Sem nome" : mensagem.nome), \(mensagem.email)").foregroundColor(Cor.suave)
                Text(mensagem.mensagem).foregroundColor(Cor.texto)
            }.grupoStudio()
            if !mensagem.respostas.isEmpty {
                Section("Respostas") {
                    ForEach(Array(mensagem.respostas.enumerated()), id: \.offset) { _, r in
                        VStack(alignment: .leading) { Text(r.data).font(.footnote).foregroundColor(Cor.suave); Text(r.texto) }
                    }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle(mensagem.assunto)
    }
}

struct ErroLinha: View {
    let mensagem: String
    let tentar: () async -> Void

    var body: some View {
        Section {
            Text(mensagem).foregroundColor(Cor.erro).accessibilityAddTraits(.isStaticText)
            Button("Tentar de novo") { Task { await tentar() } }.botaoStudio()
        }.grupoStudio()
    }
}

/// Conta: quem é a pessoa, o papel, sair deste aparelho (com confirmação) e a Ajuda por último.
struct ContaView: View {
    @EnvironmentObject var sessao: Sessao
    let conta: ContaControls
    @State private var confirmando = false

    var body: some View {
        List {
            Section("Conta") {
                if !conta.nome.isEmpty { Text(conta.nome) }
                if !conta.email.isEmpty { Text(conta.email).foregroundColor(Cor.suave) }
                Text("Papel: \(conta.papel_nome)").foregroundColor(Cor.suave)
            }.grupoStudio()
            Section("Este aparelho") {
                Button("Sair deste aparelho") { confirmando = true }.botaoStudio(.destrutivo)
            }.grupoStudio()
            Section("Ajuda") {
                Text("O Controls mostra a situação dos serviços do StudioLibre e permite ligar e desligar cada um, conforme o seu papel. Para tarefas avançadas, use o painel Controls na web.")
                    .foregroundColor(Cor.texto)
                Text("Em caso de dúvida, use Ajuda e suporte no rodapé do painel na web.").foregroundColor(Cor.suave)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Conta")
        .confirmationDialog("Sair deste aparelho?", isPresented: $confirmando, titleVisibility: .visible) {
            Button("Sair", role: .destructive) { Task { await sessao.sair() } }
            Button("Cancelar", role: .cancel) {}
        } message: {
            Text("Para voltar, será preciso entrar de novo.")
        }
    }
}

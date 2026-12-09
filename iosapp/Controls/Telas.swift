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
    @ObservedObject private var destino = DestinoAviso.compartilhado
    @State private var selecao = ""

    var body: some View {
        TabView(selection: $selecao) {
            ForEach(conta.telas) { t in
                NavigationStack {
                    conteudo(t.chave)
                        .temaStudio()
                        .navigationTitle(t.titulo)
                        .toolbar {
                            ToolbarItem(placement: .navigationBarLeading) { NavigationLink("Conta") { ContaView(conta: conta) } }
                            ToolbarItem(placement: .navigationBarTrailing) { NavigationLink("Notificações") { NotificacoesView() } }
                        }
                }
                .tabItem { Label(t.titulo, systemImage: icone(t.chave)) }
                .tag(t.chave)
            }
        }
        .onAppear { if selecao.isEmpty { selecao = conta.telas.first?.chave ?? "" } }
        .onChange(of: destino.chave) { nova in
            // O toque numa notificação abre a aba da informação, se a pessoa tiver acesso a ela.
            if let c = nova, conta.telas.contains(where: { $0.chave == c }) { selecao = c }
            destino.chave = nil
        }
    }

    @ViewBuilder private func conteudo(_ chave: String) -> some View {
        switch chave {
        case "resumo": ResumoView()
        case "servicos": ServicosAbaView(conta: conta)
        case "usuarios": UsuariosView(podeAlterar: conta.acoes.contains("usuarios.alterar"))
        case "suporte": SuporteView(podeResponder: conta.acoes.contains("suporte.responder"))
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
                ForEach([("produto", "Produtos"), ("servico", "Serviços")], id: \.0) { chave, titulo in
                    let grupo = itens.filter { ($0.grupo ?? "servico") == chave }
                    if !grupo.isEmpty {
                        Section { Text(titulo).font(.headline).foregroundColor(Cor.texto).accessibilityAddTraits(.isHeader) }.grupoStudio()
                        ForEach(grupo) { s in
                            Section(s.nome) {
                                Text(s.situacao).foregroundColor(s.no_ar ? Cor.ok : Cor.erro)
                                if !s.monitor.isEmpty { Text("Monitor: \(s.monitor)").font(.footnote).foregroundColor(Cor.suave) }
                                if podeAlternar {
                                    Toggle("Avisar se sair do ar", isOn: Binding(get: { s.avisar ?? false }, set: { v in Task { await avisar(s, v) } }))
                                    Button(s.no_ar ? "Desligar" : "Ligar") { pendente = s }
                                        .botaoStudio(s.no_ar ? .destrutivo : .principal)
                                }
                            }.grupoStudio()
                        }
                    }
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

    private func avisar(_ s: ServicoControls, _ valor: Bool) async {
        do {
            let r = try await sessao.avisar(s.id, avisar: valor)
            resultado = r.ok ? "" : (r.mensagem.isEmpty ? "Não foi possível alterar o aviso." : r.mensagem)
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível concluir." }
        await recarregar()
    }

    private func recarregar() async {
        do { let l: Lista = try await sessao.buscar("servicos"); carga = .pronta(l.servicos) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

struct SuporteView: View {
    @EnvironmentObject var sessao: Sessao
    let podeResponder: Bool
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
                        DetalheSuporteView(mensagem: m, podeResponder: podeResponder)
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
    @EnvironmentObject var sessao: Sessao
    let mensagem: MensagemSuporte
    let podeResponder: Bool
    @State private var texto = ""
    @State private var resultado = ""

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
            if podeResponder {
                Section("Responder") {
                    TextField("Resposta", text: $texto, axis: .vertical)
                    Button("Enviar resposta") { Task { await responder() } }
                        .botaoStudio().disabled(texto.trimmingCharacters(in: .whitespacesAndNewlines).count < 2)
                    if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto) }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle(mensagem.assunto)
    }

    private func responder() async {
        do {
            resultado = try await sessao.acao("suporte/responder", ["protocolo": mensagem.protocolo, "texto": texto])
            texto = ""
            anunciar(resultado)
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível enviar."; anunciar(resultado) }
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

/// Conta: quem é a pessoa e o papel; Perfil, Novidades, Ajustes (só o dono) e Ajuda; sair deste aparelho (com confirmação).
struct ContaView: View {
    @EnvironmentObject var sessao: Sessao
    let conta: ContaControls
    @State private var confirmando = false

    var body: some View {
        List {
            Section("Conectado como") {
                if !conta.nome.isEmpty { Text(conta.nome) }
                if !conta.email.isEmpty { Text(conta.email).foregroundColor(Cor.suave) }
                Text("Papel: \(conta.papel_nome)").foregroundColor(Cor.suave)
            }.grupoStudio()
            Section {
                NavigationLink("Perfil") { PerfilView() }
                NavigationLink("Novidades") { NovidadesView() }
                if conta.acoes.contains("variaveis") {
                    NavigationLink("Ajustes") { VariaveisView().temaStudio().navigationTitle("Ajustes") }
                }
                NavigationLink("Ajuda") { AjudaView() }
            }.grupoStudio()
            Section("Este aparelho") {
                Button("Sair deste aparelho") { confirmando = true }.botaoStudio(.destrutivo)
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

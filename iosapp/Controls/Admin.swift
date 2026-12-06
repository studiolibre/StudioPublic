import SwiftUI

/// Telas administrativas do Controls (mesmas funções do painel na web). Cada ação confirma o que faz quando apaga, remove ou interrompe,
/// e diz o resultado em texto e por anúncio ao leitor de tela. O servidor confere o papel em cada pedido.

// MARK: Serviços, Manutenção e Nuvem na mesma aba

struct ServicosAbaView: View {
    let conta: ContaControls
    @State private var parte = "servicos"

    private var partes: [(String, String)] {
        var p = [("servicos", "Serviços")]
        if conta.acoes.contains("manutencao") { p.append(("manutencao", "Manutenção")) }
        if conta.acoes.contains("nuvem.ler") { p.append(("nuvem", "Nuvem")) }
        return p
    }

    var body: some View {
        VStack(spacing: 0) {
            if partes.count > 1 {
                Picker("Mostrar", selection: $parte) { ForEach(partes, id: \.0) { Text($0.1).tag($0.0) } }
                    .pickerStyle(.segmented).padding()
            }
            switch parte {
            case "manutencao": ManutencaoView()
            case "nuvem": NuvemView(podeAlterar: conta.acoes.contains("nuvem.alterar"))
            default: ServicosView(podeAlternar: conta.acoes.contains("servicos.alternar"))
            }
        }
    }
}

// MARK: Usuários

struct UsuariosView: View {
    @EnvironmentObject var sessao: Sessao
    let podeAlterar: Bool
    @State private var carga: Carga<UsuariosControls> = .carregando
    @State private var resultado = ""
    @State private var plano: [String] = []
    @State private var confirmaAplicar = false

    var body: some View {
        List {
            if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto).grupoStudio() }
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let u):
                if podeAlterar {
                    Section {
                        NavigationLink("Adicionar usuário") { NovoUsuarioView(opcoes: u.opcoes) { await recarregar() }.temaStudio().navigationTitle("Novo usuário") }
                    }.grupoStudio()
                }
                Section("Donos") {
                    ForEach(u.donos_nomes ?? u.donos.map { DonoControls(email: $0, nome: nil) }) { d in
                        if podeAlterar {
                            NavigationLink { NomeView(email: d.email, nomeAtual: d.nome ?? "", titulo: "Dono") { await recarregar() } } label: { rotulo(d.nome, d.email) }
                        } else { rotulo(d.nome, d.email) }
                    }
                }.grupoStudio()
                Section("Convidados") {
                    if u.convidados.isEmpty {
                        Text("Nenhum convidado. Use Adicionar usuário para dar acesso a alguém.").foregroundColor(Cor.suave)
                    }
                    ForEach(u.convidados) { c in
                        if podeAlterar {
                            NavigationLink { ConvidadoView(convidado: c, opcoes: u.opcoes) { await recarregar() } } label: { linha(c) }
                        } else { linha(c) }
                    }
                }.grupoStudio()
                if podeAlterar {
                    Section("Cloudflare Access") {
                        if let falta = u.cloudflare_pendente, !falta.isEmpty {
                            Text("O Cloudflare ainda não está configurado neste servidor. A lista vale só no StudioLibre.").foregroundColor(Cor.suave)
                        } else {
                            Button("Ver o que vai mudar") { Task { await ver() } }.botaoStudio()
                            Button("Aplicar no Cloudflare") { confirmaAplicar = true }.botaoStudio()
                        }
                    }.grupoStudio()
                    if !plano.isEmpty {
                        Section("Plano do Cloudflare") { ForEach(Array(plano.enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) } }.grupoStudio()
                    }
                }
            }
        }
        .refreshable { await recarregar() }
        .task { await recarregar() }
        .confirmationDialog("Aplicar no Cloudflare?", isPresented: $confirmaAplicar, titleVisibility: .visible) {
            Button("Aplicar") { Task { await aplicar() } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("Cria ou atualiza as políticas e os aplicativos e encerra as sessões de quem saiu da lista.") }
    }

    private func linha(_ c: ConvidadoControls) -> some View {
        VStack(alignment: .leading) {
            Text(c.nome?.isEmpty == false ? c.nome! : c.email).foregroundColor(Cor.texto)
            if c.nome?.isEmpty == false { Text(c.email).font(.footnote).foregroundColor(Cor.suave) }
            Text(c.servicos.isEmpty ? "Sem serviços liberados" : c.servicos.joined(separator: ", ")).font(.footnote).foregroundColor(Cor.suave)
        }
    }

    private func rotulo(_ nome: String?, _ email: String) -> some View {
        VStack(alignment: .leading) {
            Text(nome?.isEmpty == false ? nome! : email).foregroundColor(Cor.texto)
            if nome?.isEmpty == false { Text(email).font(.footnote).foregroundColor(Cor.suave) }
        }
    }

    private func ver() async {
        do { let p = try await sessao.plano(false); plano = p.ok ? p.linhas : [p.mensagem ?? "Sem resposta."]; anunciar("Plano carregado, \(plano.count) linhas.") }
        catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível ler o plano." }
    }

    private func aplicar() async {
        do {
            let p = try await sessao.plano(true)
            plano = p.ok ? p.linhas : [p.mensagem ?? "Não foi possível aplicar."]
            anunciar(p.ok ? "Aplicado no Cloudflare." : "Não foi possível aplicar.")
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível aplicar." }
    }

    private func recarregar() async {
        do { carga = .pronta(try await sessao.buscar("usuarios")) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

struct ConvidadoView: View {
    @EnvironmentObject var sessao: Sessao
    @Environment(\.dismiss) private var voltar
    let convidado: ConvidadoControls
    let opcoes: [OpcaoServico]
    let aoMudar: () async -> Void
    @State private var marcados: Set<String> = []
    @State private var nome = ""
    @State private var resultado = ""
    @State private var confirmaRemover = false
    @State private var confirmaConvite = false

    var body: some View {
        List {
            if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto).grupoStudio() }
            Section("Usuário") {
                TextField("Nome", text: $nome).textContentType(.name)
                Text(convidado.email).foregroundColor(Cor.suave)
            }.grupoStudio()
            Section("Produtos liberados") {
                ForEach(opcoes) { o in
                    Toggle(o.nome, isOn: Binding(get: { marcados.contains(o.id) }, set: { if $0 { marcados.insert(o.id) } else { marcados.remove(o.id) } }))
                }
                Button("Salvar acessos") { Task { await salvar() } }.botaoStudio()
            }.grupoStudio()
            Section("Convite") {
                Button("Enviar convite por e-mail") { confirmaConvite = true }.botaoStudio()
            }.grupoStudio()
            Section("Remover") {
                Button("Remover convidado") { confirmaRemover = true }.botaoStudio(.destrutivo)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle(convidado.nome?.isEmpty == false ? convidado.nome! : convidado.email)
        .onAppear { marcados = Set(convidado.ids); nome = convidado.nome ?? "" }
        .confirmationDialog("Enviar o convite para \(convidado.email)?", isPresented: $confirmaConvite, titleVisibility: .visible) {
            Button("Enviar convite") { Task { await convidar() } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("A mensagem lista os produtos liberados e explica como criar a conta Microsoft e ativar o Authenticator. Salve os acessos antes.") }
        .confirmationDialog("Remover \(convidado.email)?", isPresented: $confirmaRemover, titleVisibility: .visible) {
            Button("Remover", role: .destructive) { Task { await remover() } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("A pessoa perde o acesso a todos os produtos.") }
    }

    private func convidar() async {
        do { resultado = try await sessao.acao("usuarios/convite", ["email": convidado.email]); anunciar(resultado) }
        catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível enviar o convite."; anunciar(resultado) }
    }

    private func salvar() async {
        do {
            resultado = try await sessao.acao("usuarios/salvar", ["email": convidado.email, "nome": nome, "servicos": Array(marcados)])
            anunciar(resultado)
            await aoMudar()
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível salvar."; anunciar(resultado) }
    }

    private func remover() async {
        do {
            _ = try await sessao.acao("usuarios/remover", ["email": convidado.email])
            anunciar("Convidado removido.")
            await aoMudar()
            voltar()
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível remover."; anunciar(resultado) }
    }
}

struct NovoUsuarioView: View {
    @EnvironmentObject var sessao: Sessao
    @Environment(\.dismiss) private var voltar
    let opcoes: [OpcaoServico]
    let aoMudar: () async -> Void
    @State private var nome = ""
    @State private var email = ""
    @State private var marcados: Set<String> = []
    @State private var resultado = ""

    private var incompleto: Bool { nome.trimmingCharacters(in: .whitespaces).isEmpty || email.trimmingCharacters(in: .whitespaces).isEmpty }

    var body: some View {
        List {
            if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto).grupoStudio() }
            Section("Novo usuário") {
                TextField("Nome", text: $nome).textContentType(.name)
                TextField("E-mail da conta Microsoft do convidado", text: $email)
                    .keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled().textContentType(.emailAddress)
            }.grupoStudio()
            Section("Produtos liberados") {
                ForEach(opcoes) { o in
                    Toggle(o.nome, isOn: Binding(get: { marcados.contains(o.id) }, set: { if $0 { marcados.insert(o.id) } else { marcados.remove(o.id) } }))
                }
            }.grupoStudio()
            Section {
                Button("Adicionar e convidar") { Task { await adicionar() } }.botaoStudio(.principal).disabled(incompleto)
            }.grupoStudio()
        }
    }

    private func adicionar() async {
        do {
            let msg = try await sessao.acao("usuarios/salvar", ["email": email, "nome": nome, "novo": true, "servicos": Array(marcados)])
            await aoMudar()
            let falhou = ["NÃO deu", "não alterado", "não enviado", "Não foi possível", "Não consegui"].contains { msg.contains($0) }
            if falhou { resultado = msg; anunciar(msg) } else { anunciar("Usuário adicionado. " + msg); voltar() }
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível adicionar."; anunciar(resultado) }
    }
}

struct NomeView: View {
    @EnvironmentObject var sessao: Sessao
    @Environment(\.dismiss) private var voltar
    let email: String
    let nomeAtual: String
    let titulo: String
    let aoMudar: () async -> Void
    @State private var nome = ""
    @State private var resultado = ""

    var body: some View {
        List {
            if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto).grupoStudio() }
            Section(titulo) {
                TextField("Nome", text: $nome).textContentType(.name)
                Text(email).foregroundColor(Cor.suave)
                Button("Salvar nome") { Task { await salvar() } }.botaoStudio(.principal)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle(nomeAtual.isEmpty ? email : nomeAtual)
        .onAppear { nome = nomeAtual }
    }

    private func salvar() async {
        do {
            _ = try await sessao.acao("usuarios/nome", ["email": email, "nome": nome])
            anunciar("Nome salvo.")
            await aoMudar()
            voltar()
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível salvar."; anunciar(resultado) }
    }
}

// MARK: Variáveis

struct VariaveisView: View {
    @EnvironmentObject var sessao: Sessao
    private struct Lista: Decodable { let grupos: [GrupoVariaveis] }
    @State private var carga: Carga<[GrupoVariaveis]> = .carregando
    @State private var busca = ""

    var body: some View {
        List {
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let grupos):
                Section("Nova variável") {
                    NavigationLink("Adicionar variável") { EditarVariavelView(variavel: nil, aoMudar: { await recarregar() }) }
                }.grupoStudio()
                ForEach(grupos) { g in
                    let def = g.definidas.filter { filtra($0) }
                    let falta = g.faltam.filter { filtra($0) }
                    if !def.isEmpty || !falta.isEmpty {
                        Section {
                            DisclosureGroup("\(g.grupo): \(def.count) definidas" + (falta.isEmpty ? "" : ", \(falta.count) sem valor")) {
                                ForEach(def) { v in NavigationLink(v.nome) { EditarVariavelView(variavel: v, aoMudar: { await recarregar() }) } }
                                ForEach(falta) { v in NavigationLink("\(v.nome), sem valor") { EditarVariavelView(variavel: v, aoMudar: { await recarregar() }) } }
                            }
                        }.grupoStudio()
                    }
                }
            }
        }
        .searchable(text: $busca, prompt: "Filtrar pelo nome")
        .refreshable { await recarregar() }
        .task { await recarregar() }
    }

    private func filtra(_ v: VariavelControls) -> Bool { busca.isEmpty || v.nome.localizedCaseInsensitiveContains(busca) }

    private func recarregar() async {
        do { let l: Lista = try await sessao.buscar("variaveis"); carga = .pronta(l.grupos) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

struct EditarVariavelView: View {
    @EnvironmentObject var sessao: Sessao
    @Environment(\.dismiss) private var voltar
    let variavel: VariavelControls?
    let aoMudar: () async -> Void
    @State private var nome = ""
    @State private var valor = ""
    @State private var mostrar = false
    @State private var resultado = ""
    @State private var confirmaRemover = false

    private var segredo: Bool { variavel?.segredo ?? false }
    private var definida: Bool { variavel?.valor != nil }

    var body: some View {
        List {
            if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto).grupoStudio() }
            Section(variavel == nil ? "Nova variável" : "Variável") {
                if variavel == nil {
                    TextField("Nome", text: $nome).textInputAutocapitalization(.characters).autocorrectionDisabled()
                } else {
                    Text(nome).foregroundColor(Cor.texto)
                    if let d = variavel?.descricao, !d.isEmpty { Text(d).foregroundColor(Cor.suave) }
                    if !definida, let p = variavel?.padrao, !p.isEmpty { Text("Valor padrão do código, ainda não gravado.").foregroundColor(Cor.suave) }
                }
                if segredo && !mostrar { SecureField("Valor", text: $valor).textInputAutocapitalization(.never).autocorrectionDisabled() }
                else { TextField("Valor", text: $valor).textInputAutocapitalization(.never).autocorrectionDisabled() }
                if segredo { Toggle("Mostrar o valor", isOn: $mostrar) }
                Button(definida || variavel == nil ? "Salvar" : "Definir") { Task { await salvar() } }
                    .botaoStudio().disabled(nome.trimmingCharacters(in: .whitespaces).isEmpty)
            }.grupoStudio()
            if definida {
                Section("Remover") { Button("Remover variável") { confirmaRemover = true }.botaoStudio(.destrutivo) }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle(variavel?.nome ?? "Nova variável")
        .onAppear {
            if let v = variavel { nome = v.nome; valor = v.valor ?? v.padrao ?? "" }
        }
        .confirmationDialog("Remover \(nome)?", isPresented: $confirmaRemover, titleVisibility: .visible) {
            Button("Remover", role: .destructive) { Task { await remover() } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("O serviço volta ao valor padrão.") }
    }

    private func salvar() async {
        do {
            resultado = try await sessao.acao("variaveis/salvar", ["nome": nome.trimmingCharacters(in: .whitespaces), "valor": valor])
            anunciar(resultado)
            await aoMudar()
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível salvar."; anunciar(resultado) }
    }

    private func remover() async {
        do {
            _ = try await sessao.acao("variaveis/remover", ["nome": nome])
            anunciar("Variável removida.")
            await aoMudar()
            voltar()
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível remover."; anunciar(resultado) }
    }
}

// MARK: Nuvem

struct NuvemView: View {
    @EnvironmentObject var sessao: Sessao
    let podeAlterar: Bool
    @State private var carga: Carga<EstadoNuvem> = .carregando
    @State private var resultado = ""
    @State private var consumoIA: ConsumoIA?
    @State private var confirmaDesligar = false

    private func usd(_ v: Double) -> String { "US$ " + String(format: "%.2f", v).replacingOccurrences(of: ".", with: ",") }

    var body: some View {
        List {
            if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto).grupoStudio() }
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let n):
                Section("Continuidade") {
                    Text("Continuidade \(n.ligado ? "ligada" : "desligada").").foregroundColor(Cor.texto)
                    Text(n.copia).foregroundColor(Cor.suave)
                    if podeAlterar {
                        if n.ligado { Button("Desligar a continuidade") { confirmaDesligar = true }.botaoStudio(.destrutivo) }
                        else { Button("Ligar a continuidade") { Task { await agir("ligar") } }.botaoStudio() }
                        Button("Enviar cópia agora") { Task { await agir("enviar") } }.botaoStudio()
                    }
                }.grupoStudio()
                Section("Consumo do mês") {
                    if let t = n.consumo_total {
                        Text("Total no mês: \(usd(t)) de um teto de \(usd(n.teto)).").foregroundColor(Cor.texto)
                        ForEach(n.consumo) { c in Text("\(c.servico): \(usd(c.custo))") }
                    } else { Text(n.consumo_erro.isEmpty ? "Consumo indisponível." : n.consumo_erro).foregroundColor(Cor.suave) }
                }.grupoStudio()
                Section("Limites de gasto") {
                    if n.limites.isEmpty { Text(n.limites_erro.isEmpty ? "Nenhum limite encontrado." : n.limites_erro).foregroundColor(Cor.suave) }
                    ForEach(n.limites) { l in Text("\(l.produto), \(l.tipo): limite \(usd(l.limite)), \(l.situacao)") }
                }.grupoStudio()
                Section("Avisos da Cloudflare") {
                    if n.avisos.isEmpty { Text(n.avisos_erro.isEmpty ? "Nenhum aviso nos últimos dias." : n.avisos_erro).foregroundColor(Cor.suave) }
                    ForEach(n.avisos) { a in Text("\(a.quando). \(a.nome): \(a.texto)") }
                }.grupoStudio()
                Section("Consumo de IA na nuvem") {
                    if let c = consumoIA {
                        Text(c.ok ? (c.resumo ?? "") : (c.mensagem ?? "Sem dados.")).foregroundColor(Cor.texto)
                        ForEach(c.modelos ?? []) { m in Text("\(m.modelo): \(m.requisicoes) requisições, \(m.custo)") }
                    } else {
                        Button("Ver o consumo de IA") { Task { await verIA() } }.botaoStudio()
                    }
                }.grupoStudio()
            }
        }
        .refreshable { await recarregar() }
        .task { await recarregar() }
        .confirmationDialog("Desligar a continuidade?", isPresented: $confirmaDesligar, titleVisibility: .visible) {
            Button("Desligar", role: .destructive) { Task { await agir("desligar") } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("O Mac deixa de enviar cópias à nuvem e, se cair, os sites não passam a ser atendidos por lá.") }
    }

    private func agir(_ acao: String) async {
        do { resultado = try await sessao.acao("nuvem/acao", ["acao": acao]); anunciar(resultado); await recarregar() }
        catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível concluir."; anunciar(resultado) }
    }

    private func verIA() async {
        do { consumoIA = try await sessao.buscar("nuvem/consumo") } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível ler o consumo." }
    }

    private func recarregar() async {
        do { carga = .pronta(try await sessao.buscar("nuvem")) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

// MARK: Manutenção

struct ManutencaoView: View {
    @EnvironmentObject var sessao: Sessao
    @State private var carga: Carga<InfoManutencao> = .carregando
    @State private var resultado = ""
    @State private var pendente: AcaoManutencao?
    @State private var log = ""

    private let perigosas: Set<String> = ["stop", "update_restart", "restart"]

    var body: some View {
        List {
            if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.texto).grupoStudio() }
            switch carga {
            case .carregando: Section { ProgressView("Carregando").accessibilityLabel("Carregando, aguarde") }.grupoStudio()
            case .erro(let m): ErroLinha(mensagem: m) { await recarregar() }
            case .pronta(let i):
                Section("StudioLibre") {
                    Text("O resultado dos comandos aparece na aba Terminal. Update e restart e Restart também reiniciam o painel: depois, espere cerca de um minuto.").foregroundColor(Cor.suave)
                    ForEach(i.acoes) { a in
                        VStack(alignment: .leading) {
                            Button(a.rotulo) { if perigosas.contains(a.chave) { pendente = a } else { Task { await executar(a.chave) } } }.botaoStudio()
                            Text(a.descricao).font(.footnote).foregroundColor(Cor.suave)
                        }
                    }
                }.grupoStudio()
                Section("Log de um serviço") {
                    Picker("Escolha um serviço", selection: $log) {
                        Text("Nenhum").tag("")
                        ForEach(i.logs) { l in Text(l.nome).tag(l.chave) }
                    }
                    Button("Exibir log") { Task { await executar("log", servico: log) } }.botaoStudio().disabled(log.isEmpty)
                }.grupoStudio()
            }
        }
        .refreshable { await recarregar() }
        .task { await recarregar() }
        .confirmationDialog(pendente.map { "\($0.rotulo)?" } ?? "", isPresented: Binding(get: { pendente != nil }, set: { if !$0 { pendente = nil } }), titleVisibility: .visible) {
            if let a = pendente {
                Button(a.rotulo, role: .destructive) { Task { await executar(a.chave) } }
                Button("Cancelar", role: .cancel) { pendente = nil }
            }
        } message: { Text(pendente?.descricao ?? "") }
    }

    private func executar(_ chave: String, servico: String = "") async {
        pendente = nil
        do {
            var corpo: [String: Any] = ["acao": chave]
            if !servico.isEmpty { corpo["servico"] = servico }
            resultado = try await sessao.acao("manutencao/acao", corpo)
            anunciar(resultado)
        } catch { resultado = (error as? LocalizedError)?.errorDescription ?? "Não foi possível concluir."; anunciar(resultado) }
    }

    private func recarregar() async {
        do { carga = .pronta(try await sessao.buscar("manutencao")) } catch { carga = .erro((error as? LocalizedError)?.errorDescription ?? "Não foi possível carregar.") }
    }
}

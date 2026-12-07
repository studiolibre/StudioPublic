import SwiftUI
import HealthKit

struct OpcaoPerfil: Decodable, Identifiable { let valor: String; let rotulo: String; var id: String { valor } }
struct OpcoesPerfil: Decodable {
    let mostrarCaixaCiclo: Bool
    let fases: [OpcaoPerfil]
    let sexos: [OpcaoPerfil]
    let generos: [OpcaoPerfil]?
    let atividade: [OpcaoPerfil]
    let sangue: [String]
    enum CodingKeys: String, CodingKey { case mostrarCaixaCiclo = "mostrar_caixa_ciclo", fases, sexos, generos, atividade, sangue }
}
struct CamposPerfil: Decodable { let nome: String?; let sexo: String; let genero: String?; let ciclo: String; let nascimento: String; let sangue: String; let atividade: String; let fase: String }
struct ItemPerfilApp: Decodable, Identifiable { let id: Int; let tipo: String; let texto: String; let desde: String }
struct RespostaPerfil: Decodable {
    let perfil: CamposPerfil
    let idade: Int
    let cicloAtivo: Bool
    let opcoes: OpcoesPerfil
    let itens: [ItemPerfilApp]
    let tipos: [OpcaoPerfil]?
    enum CodingKeys: String, CodingKey { case perfil, idade, cicloAtivo = "ciclo_ativo", opcoes, itens, tipos }
}
struct FluxoApp: Decodable, Identifiable { let nivel: Int; let rotulo: String; var id: Int { nivel } }
struct DiaFluxo: Decodable, Identifiable { let dia: String; let fluxo: Int; var id: String { dia } }
struct ResumoCiclo: Decodable {
    let ultimoInicio: String
    let media: Int
    let proximoPrevisto: String
    enum CodingKeys: String, CodingKey { case ultimoInicio = "ultimo_inicio", media, proximoPrevisto = "proximo_previsto" }
}
struct RespostaCiclo: Decodable { let ativo: Bool; let fluxos: [FluxoApp]; let resumo: ResumoCiclo; let dias: [DiaFluxo] }

extension Painel {
    static func perfil() async throws -> RespostaPerfil {
        let dados = try await chamar("perfil")
        guard let r = try? JSONDecoder().decode(RespostaPerfil.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    static func definirPerfil(_ campo: String, _ valor: String) async throws {
        _ = try await chamar("perfil", corpo: ["campo": campo, "valor": valor])
    }

    static func adicionarItemPerfil(tipo: String, texto: String, desde: String) async throws {
        _ = try await chamar("perfil", corpo: ["acao": "adicionar_item", "tipo": tipo, "texto": texto, "desde": desde])
    }

    static func removerItemPerfil(_ id: Int) async throws {
        _ = try await chamar("perfil", corpo: ["acao": "remover_item", "id": id])
    }

    /// Envia a ficha de saúde do aparelho (sexo biológico, nascimento e tipo sanguíneo); o servidor só completa o que a pessoa ainda não preencheu.
    static func enviarFichaDoAparelho(_ ficha: [String: String]) async {
        _ = try? await chamar("perfil", corpo: ["aparelho": ficha])
    }

    static func ciclo() async throws -> RespostaCiclo {
        let dados = try await chamar("ciclo")
        guard let r = try? JSONDecoder().decode(RespostaCiclo.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    static func registrarFluxo(dia: String, fluxo: Int) async throws {
        _ = try await chamar("ciclo", corpo: ["acao": "registrar", "dia": dia, "fluxo": fluxo])
    }

    static func removerFluxo(_ dia: String) async throws {
        _ = try await chamar("ciclo", corpo: ["acao": "remover", "dia": dia])
    }
}

/// Lê da ficha de saúde do aparelho só o que o iOS libera (sexo biológico, nascimento e tipo sanguíneo). Condições, alergias e medicamentos da ficha médica não são acessíveis a apps.
enum FichaAparelho {
    static func ler() -> [String: String] {
        guard HKHealthStore.isHealthDataAvailable() else { return [:] }
        let loja = HKHealthStore()
        var r: [String: String] = [:]
        if let s = try? loja.biologicalSex().biologicalSex {
            switch s { case .female: r["sexo"] = "feminino"; case .male: r["sexo"] = "masculino"; default: break }
        }
        if let c = try? loja.dateOfBirthComponents(), let d = Calendar.current.date(from: c) {
            let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
            r["nascimento"] = f.string(from: d)
        }
        if let t = try? loja.bloodType().bloodType {
            let m: [HKBloodType: String] = [.aPositive: "A+", .aNegative: "A-", .bPositive: "B+", .bNegative: "B-", .abPositive: "AB+", .abNegative: "AB-", .oPositive: "O+", .oNegative: "O-"]
            if let v = m[t] { r["sangue"] = v }
        }
        return r
    }
}

/// Perfil de saúde (Conta): dados pessoais, fase da vida, gestação e ciclo, e as condições, cirurgias e alergias. Entra nas sugestões e nas conclusões.
struct PerfilView: View {
    @State private var dados: RespostaPerfil?
    @State private var erro: String?
    @State private var aviso: String?
    @State private var nome = ""
    @State private var nascimento = Calendar.current.date(from: DateComponents(year: 1990, month: 1, day: 1)) ?? Date()
    @FocusState private var focoNome: Bool
    @State private var tipoNovo = "condicao"
    @State private var textoNovo = ""
    @State private var desdeNovo = ""
    @State private var removendo: ItemPerfilApp?
    @State private var tarefaData: Task<Void, Never>?
    @State private var nomeEnviado: String?

    private static let formato: DateFormatter = {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"; return f
    }()
    private var textoNascimento: String { Self.formato.string(from: nascimento) }

    var body: some View {
        Form {
            if let erro = erro {
                Section("Alerta") {
                    Text(erro).foregroundColor(Cor.erro)
                    if dados == nil { Button("Tentar de novo") { Task { await carregar(aplicarFicha: false) } }.botaoStudio(.principal) }
                }.grupoStudio()
            }
            if let d = dados {
                Section("Dados pessoais") {
                    TextField("Nome", text: $nome).textContentType(.name).focused($focoNome).submitLabel(.done)
                        .onSubmit { Task { await gravarNome() } }
                        .onChange(of: focoNome) { foco in
                            if !foco { Task { await gravarNome() } }
                        }
                    Picker("Sexo biológico", selection: ligacao("sexo", d.perfil.sexo)) { ForEach(d.opcoes.sexos) { Text($0.rotulo).tag($0.valor) } }
                    if let generos = d.opcoes.generos {
                        Picker("Identidade de gênero", selection: ligacao("genero", d.perfil.genero ?? "nao_informado")) { ForEach(generos) { Text($0.rotulo).tag($0.valor) } }
                    }
                    DatePicker("Data de nascimento", selection: $nascimento, in: ...Date(), displayedComponents: .date)
                        .environment(\.locale, Locale(identifier: "pt_BR"))
                        .onChange(of: nascimento) { _ in agendarGravacaoDaData() }
                    Picker("Tipo sanguíneo", selection: ligacao("sangue", d.perfil.sangue)) {
                        Text("Prefiro não informar").tag("")
                        ForEach(d.opcoes.sangue, id: \.self) { Text($0).tag($0) }
                    }
                    Picker("Atividade sexual", selection: ligacao("atividade", d.perfil.atividade)) { ForEach(d.opcoes.atividade) { Text($0.rotulo).tag($0.valor) } }
                }.grupoStudio()
                Section("Fase da vida") {
                    Picker("Fase da vida", selection: ligacao("fase", d.perfil.fase)) { ForEach(d.opcoes.fases) { Text($0.rotulo).tag($0.valor) } }
                    if d.opcoes.mostrarCaixaCiclo {
                        Toggle("Registrar ciclo menstrual", isOn: Binding(get: { d.perfil.ciclo == "1" }, set: { v in Task { await gravar("ciclo", v ? "1" : "0") } }))
                    }
                }.grupoStudio()
                Section("Condições, cirurgias e alergias") {
                    if d.itens.isEmpty { Text("Nada informado. Use o formulário abaixo para adicionar uma condição, cirurgia, alergia ou convênio.") }
                    ForEach(d.itens) { i in
                        HStack {
                            Text(i.desde.isEmpty ? i.texto : "\(i.texto) (desde \(i.desde))")
                            Spacer()
                            Button("Remover") { removendo = i }.botaoStudio()
                        }
                    }
                }.grupoStudio()
                Section("Adicionar ao perfil") {
                    Picker("Tipo", selection: $tipoNovo) { ForEach(d.tipos ?? [OpcaoPerfil(valor: "condicao", rotulo: "Condição ou doença")]) { Text($0.rotulo).tag($0.valor) } }
                    TextField("Informação", text: $textoNovo)
                    TextField("Desde (ano, opcional)", text: $desdeNovo).keyboardType(.numberPad)
                    Button("Adicionar") { Task { await adicionar() } }.botaoStudio(.principal)
                        .disabled(textoNovo.trimmingCharacters(in: .whitespaces).count < 2)
                }.grupoStudio()
            } else if erro == nil {
                Text("Carregando.")
            }
        }
        .temaStudio()
        .navigationTitle("Perfil")
        .avisoTemporario($aviso)
        .confirmationDialog("Remover este item do perfil de saúde?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
            Button("Remover", role: .destructive) { if let x = removendo { Task { await remover(x) } } }
            Button("Cancelar", role: .cancel) { removendo = nil }
        }
        .task { await carregar(aplicarFicha: true) }
        .refreshable { await carregar(aplicarFicha: false) }
        .onDisappear { fecharPendencias() }
    }

    /// A data é salva sozinha, pouco depois da última escolha (sem botão que aparece e some), e ao sair da tela.
    private func agendarGravacaoDaData() {
        guard let d = dados, textoNascimento != d.perfil.nascimento else { return }
        tarefaData?.cancel()
        tarefaData = Task {
            try? await Task.sleep(nanoseconds: 1_200_000_000)
            if Task.isCancelled { return }
            await gravarData()
        }
    }

    private func gravarData() async {
        guard let d = dados, textoNascimento != d.perfil.nascimento else { return }
        await gravar("nascimento", textoNascimento, aviso: "Data de nascimento salva.")
    }

    private func gravarNome() async {
        let atual = nomeEnviado ?? dados?.perfil.nome ?? ""
        guard nome != atual else { return }
        nomeEnviado = nome
        await gravar("nome", nome, aviso: "Nome salvo.")
    }

    /// Ao sair da tela, o que ainda não foi enviado (nome ou data) é enviado, sem depender de um toque a mais.
    private func fecharPendencias() {
        tarefaData?.cancel()
        Task { await gravarNome(); await gravarData() }
    }

    private func ligacao(_ campo: String, _ atual: String) -> Binding<String> {
        Binding(get: { atual }, set: { novo in Task { await gravar(campo, novo) } })
    }

    private func carregar(aplicarFicha: Bool) async {
        if aplicarFicha {
            let ficha = FichaAparelho.ler()
            if !ficha.isEmpty { await Painel.enviarFichaDoAparelho(ficha) }
        }
        do {
            let r = try await Painel.perfil()
            // O que a pessoa está digitando ou escolhendo e ainda não salvou não é sobrescrito por uma recarga.
            if nome == (dados?.perfil.nome ?? "") { nome = r.perfil.nome ?? "" }
            if textoNascimento == (dados?.perfil.nascimento ?? ""), let n = Self.formato.date(from: r.perfil.nascimento) { nascimento = n }
            dados = r; erro = nil
            Estado.compartilhado.cicloAtivo = r.cicloAtivo
        } catch { erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription }
    }

    private func adicionar() async {
        do {
            try await Painel.adicionarItemPerfil(tipo: tipoNovo, texto: textoNovo, desde: desdeNovo)
            textoNovo = ""; desdeNovo = ""; erro = nil; aviso = "Adicionado ao perfil."; anunciar("Adicionado ao perfil.")
        } catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        await carregar(aplicarFicha: false)
    }

    private func remover(_ x: ItemPerfilApp) async {
        removendo = nil
        do { try await Painel.removerItemPerfil(x.id); erro = nil; aviso = "Removido do perfil."; anunciar("Removido do perfil.") }
        catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        await carregar(aplicarFicha: false)
    }

    private func gravar(_ campo: String, _ valor: String, aviso texto: String = "Perfil salvo.") async {
        do { try await Painel.definirPerfil(campo, valor); erro = nil; aviso = texto; anunciar(texto) }
        catch {
            let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m)
            if campo == "nome" { nomeEnviado = nil }
        }
        await carregar(aplicarFicha: false)
    }
}

/// Ciclo menstrual (subaba de Acompanhamento, só quando o perfil registra o ciclo): registro de fluxo, ciclos e previsão.
struct CicloView: View {
    @State private var dados: RespostaCiclo?
    @State private var dia = ""
    @State private var fluxo = 2
    @State private var removendo: DiaFluxo?
    @State private var erro: String?
    @State private var aviso: String?

    var body: some View {
        Form {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if let d = dados {
                Section("Registrar menstruação") {
                    TextField("Dia (AAAA-MM-DD)", text: $dia).keyboardType(.numbersAndPunctuation)
                    Picker("Fluxo", selection: $fluxo) { ForEach(d.fluxos) { Text($0.rotulo).tag($0.nivel) } }
                    Button("Registrar dia de fluxo") { Task { await registrar() } }.botaoStudio()
                }.grupoStudio()
                Section("Seus ciclos") {
                    if d.resumo.ultimoInicio.isEmpty {
                        Text("Ainda não há menstruações registradas. Registre o primeiro dia de fluxo acima; com três ou mais ciclos o acompanhamento mostra a duração média e a previsão do próximo.")
                    } else {
                        Text("Último início: \(dataBR(d.resumo.ultimoInicio))")
                        if d.resumo.media > 0 { Text("Duração média do ciclo: \(d.resumo.media) dias") }
                        if !d.resumo.proximoPrevisto.isEmpty { Text("Próximo início previsto: \(dataBR(d.resumo.proximoPrevisto)), uma estimativa pela média dos últimos ciclos") }
                    }
                }.grupoStudio()
                if !d.dias.isEmpty {
                    Section("Dias de fluxo dos últimos 90 dias") {
                        ForEach(d.dias.reversed()) { x in
                            HStack { Text("\(dataBR(x.dia)): \(d.fluxos.first(where: { $0.nivel == x.fluxo })?.rotulo.lowercased() ?? "")"); Spacer(); Button("Remover") { removendo = x }.botaoStudio() }
                        }
                    }.grupoStudio()
                }
            } else if erro == nil {
                Text("Carregando.")
            }
        }
        .temaStudio()
        .avisoTemporario($aviso)
        .confirmationDialog("Remover este dia de fluxo?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
            Button("Remover", role: .destructive) { if let x = removendo { Task { await remover(x) } } }
            Button("Cancelar", role: .cancel) { removendo = nil }
        }
        .task {
            let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
            dia = f.string(from: Date())
            await carregar()
        }
        .refreshable { await carregar() }
    }

    private func carregar() async {
        do { dados = try await Painel.ciclo(); erro = nil } catch { erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription }
    }

    private func registrar() async {
        do { try await Painel.registrarFluxo(dia: dia, fluxo: fluxo); erro = nil; aviso = "Fluxo registrado."; anunciar("Fluxo registrado.") }
        catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        await carregar()
    }

    private func remover(_ x: DiaFluxo) async {
        removendo = nil
        do { try await Painel.removerFluxo(x.dia); erro = nil; aviso = "Registro removido."; anunciar("Registro removido.") }
        catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        await carregar()
    }
}

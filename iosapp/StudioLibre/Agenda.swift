import SwiftUI
import EventKit

/// Sugestões de acompanhamento e agenda. Quem aceita decide: nada é criado no Calendário ou no Lembretes antes do toque em Aceitar ou Adicionar.

struct SugestaoApp: Decodable, Identifiable {
    let id: Int
    let tipo: String
    let titulo: String
    let motivo: String
    let quando: String
    let sugerido: String?
    let compromisso: String
    let destino: String
    let pedeData: Bool
    /// De que documentos a sugestão nasceu (tipo e data), em uma linha; vazio nas sugestões que vêm só das medidas.
    let contexto: String?
    enum CodingKeys: String, CodingKey { case id, tipo, titulo, motivo, quando, sugerido, compromisso, destino, pedeData = "pede_data", contexto }
}

struct RespostaSugestoes: Decodable { let modo: String; let sugestoes: [SugestaoApp] }

struct GrupoAlimentar: Decodable, Identifiable {
    let chave: String
    let rotulo: String
    var porcoes: Int
    var id: String { chave }
}
struct DiaAlimentar: Decodable, Identifiable {
    let dia: String
    let frutas: Int
    let legumes: Int
    let integrais: Int
    let agua: Int
    var id: String { dia }
}
struct NivelHumor: Decodable, Identifiable { let nivel: Int; let rotulo: String; var id: Int { nivel } }
struct DiaHumor: Decodable, Identifiable { let dia: String; let nivel: Int; let rotulo: String; var id: String { dia } }
struct RespostaHumor: Decodable { let dia: String; let nivel: Int; let niveis: [NivelHumor]; let semana: [DiaHumor] }
struct SintomaDia: Decodable, Identifiable { let id: Int; let dia: String; let sintoma: String; let intensidade: Int; let rotulo: String }
struct IntensidadeSintoma: Decodable, Identifiable { let nivel: Int; let rotulo: String; var id: Int { nivel } }
struct RespostaSintomas: Decodable { let dia: String; let catalogo: [String]; let intensidades: [IntensidadeSintoma]; let semana: [SintomaDia] }
struct RespostaRegistroSintoma: Decodable { let alerta: String? }
struct RemedioApp: Decodable, Identifiable { let chave: String; let nome: String; let origem: String; let detalhe: String; let idBanco: Int; let tomado: Bool; let doses: Int?; let tomadoTexto: String?; let tipo: String?; let resumo: String?
    var id: String { chave }   // a chave é única; o id do banco é 0 para receitas e repetia as linhas
    enum CodingKeys: String, CodingKey { case chave, nome, origem, detalhe, idBanco = "id", tomado, doses, tomadoTexto = "tomado_texto", tipo, resumo } }
struct RespostaRemedios: Decodable { let dia: String; let remedios: [RemedioApp] }
struct RespostaAlimentacao: Decodable { let dia: String; let grupos: [GrupoAlimentar]; let semana: [DiaAlimentar] }

struct MetaApp: Decodable, Identifiable {
    let chave: String
    let rotulo: String
    let unidade: String
    let minimo: Double
    let maximo: Double
    let passo: Double
    let sugerida: Double
    var meta: Double?
    let progresso: String
    var id: String { chave }
}
struct AndamentoApp: Decodable, Identifiable {
    let id: Int
    let titulo: String
    let situacao: String
    let texto: String
}
struct RespostaHabitos: Decodable { let metas: [MetaApp]; let andamento: [AndamentoApp] }

/// O que o app cria no aparelho (evento no Calendário ou lembrete no app Lembretes).
struct ItemParaCriar: Decodable {
    let destino: String
    let titulo: String
    let dia: String
    let hora: String
    let notas: String
    let duracaoMin: Int
    let alertasMinAntes: [Int]
    enum CodingKeys: String, CodingKey { case destino, titulo, dia, hora, notas, duracaoMin = "duracao_min", alertasMinAntes = "alertas_min_antes" }
}

struct RespostaAcaoSugestao: Decodable {
    let modo: String?
    let texto: String?
    let criar: ItemParaCriar?
}

struct ItemAgenda: Decodable, Identifiable {
    let chave: String
    let titulo: String
    let dia: String
    let hora: String
    let local: String
    let duracaoMin: Int
    let alertasMinAntes: [Int]
    let alertaDiasAntes: Int
    let notas: String
    var id: String { chave }
    enum CodingKeys: String, CodingKey {
        case chave, titulo, dia, hora, local, notas
        case duracaoMin = "duracao_min", alertasMinAntes = "alertas_min_antes", alertaDiasAntes = "alerta_dias_antes"
    }
}

struct RespostaAgenda: Decodable { let modo: String; let itens: [ItemAgenda] }

extension Painel {
    static func chamar(_ caminho: String, corpo: [String: Any]? = nil) async throws -> Data {
        if BancoLocal.rotasLocais.contains(caminho) {   // registros da pessoa: ficam no aparelho, sem servidor
            do { return try await BancoLocal.compartilhado.rota(caminho, corpo: corpo) }
            catch let e as BancoLocal.Erro { if case .motor(let m) = e { throw ErroPainel.recusado(m) }; throw ErroPainel.recusado(e.localizedDescription) }
        }
        guard let token = await Estado.compartilhado.tokenPainel else { throw ErroPainel.semToken }
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/" + caminho) else { throw ErroPainel.formato }
        var pedido = URLRequest(url: url, timeoutInterval: 30)
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        if let corpo = corpo {
            pedido.httpMethod = "POST"
            pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
            pedido.httpBody = try JSONSerialization.data(withJSONObject: corpo)
        }
        var (dados, resposta) = try await URLSession.shared.data(for: pedido)
        var c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        // Falha passageira do caminho até o servidor (503 ou 504): uma única nova tentativa, só em leitura.
        if corpo == nil, c == 503 || c == 504 {
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            (dados, resposta) = try await URLSession.shared.data(for: pedido)
            c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        }
        if c == 401 { throw ErroPainel.tokenRecusado }
        if c == 429 { throw ErroPainel.tentativasDemais }
        if c == 400 || c == 502, let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let m = (j["motivo"] as? String) ?? (j["texto"] as? String) { throw ErroPainel.recusado(m) }
        guard (200..<300).contains(c) else { throw ErroPainel.servidor(c) }
        return dados
    }

    static func sugestoes() async throws -> RespostaSugestoes {
        let dados = try await chamar("sugestoes")
        guard let r = try? JSONDecoder().decode(RespostaSugestoes.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    /// acao: aceitar (com data e hora opcionais), concluir, recusar ou adiar. Toda ação tem efeito no app ou no servidor: não há resposta por texto.
    @discardableResult
    static func agirSugestao(_ id: Int, acao: String, data: String = "", hora: String = "") async throws -> RespostaAcaoSugestao {
        let dados = try await chamar("sugestoes", corpo: ["id": id, "acao": acao, "data": data, "hora": hora])
        return (try? JSONDecoder().decode(RespostaAcaoSugestao.self, from: dados)) ?? RespostaAcaoSugestao(modo: nil, texto: nil, criar: nil)
    }

    static func alimentacao() async throws -> RespostaAlimentacao {
        let dados = try await chamar("alimentacao")
        guard let r = try? JSONDecoder().decode(RespostaAlimentacao.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    static func humor() async throws -> RespostaHumor {
        let dados = try await chamar("humor")
        guard let r = try? JSONDecoder().decode(RespostaHumor.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    /// Grava o humor de hoje (1 a 5).
    static func registrarHumor(_ nivel: Int) async throws {
        _ = try await chamar("humor", corpo: ["nivel": nivel])
        Task { await Lembretes.reagendar() }
    }

    static func sintomas() async throws -> RespostaSintomas {
        let dados = try await chamar("sintomas")
        guard let r = try? JSONDecoder().decode(RespostaSintomas.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    /// Registra um sintoma de hoje com intensidade 1 (leve) a 3 (forte). Devolve o aviso de urgência, quando houver.
    static func registrarSintoma(_ nome: String, intensidade: Int) async throws -> String? {
        let dados = try await chamar("sintomas", corpo: ["acao": "registrar", "sintoma": nome, "intensidade": intensidade])
        return (try? JSONDecoder().decode(RespostaRegistroSintoma.self, from: dados))?.alerta.flatMap { $0.isEmpty ? nil : $0 }
    }

    static func removerSintoma(_ id: Int) async throws {
        _ = try await chamar("sintomas", corpo: ["acao": "remover", "id": id])
    }

    static func remedios() async throws -> RespostaRemedios {
        let dados = try await chamar("remedios")
        guard let r = try? JSONDecoder().decode(RespostaRemedios.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    /// Marca ou desmarca o remédio tomado hoje.
    static func marcarRemedio(_ chave: String, tomado: Bool) async throws {
        _ = try await chamar("remedios", corpo: ["acao": "marcar", "chave": chave, "tomado": tomado])
        Task { await Lembretes.reagendar() }
    }

    /// Cadastra um remédio sem receita; ele entra na lista na hora.
    static func adicionarRemedio(_ nome: String, tipo: String = "medicamento", dose: String = "", frequencia: String = "") async throws {
        _ = try await chamar("remedios", corpo: ["acao": "adicionar", "nome": nome, "tipo": tipo, "dose": dose, "frequencia": frequencia])
    }

    static func removerRemedio(_ id: Int) async throws {
        _ = try await chamar("remedios", corpo: ["acao": "remover", "id": id])
    }

    static func habitos() async throws -> RespostaHabitos {
        let dados = try await chamar("habitos")
        guard let r = try? JSONDecoder().decode(RespostaHabitos.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    /// Define a meta diária de uma métrica (agua, frutas_legumes, passos ou sono); valor nulo remove a meta.
    static func definirMeta(_ metrica: String, valor: Double?) async throws {
        _ = try await chamar("metas", corpo: ["metrica": metrica, "valor": valor.map { $0 as Any } ?? ""])
    }

    /// Grava as porções do dia de um grupo (frutas, legumes, integrais ou agua).
    static func registrarAlimentacao(grupo: String, porcoes: Int) async throws {
        _ = try await chamar("alimentacao", corpo: ["grupo": grupo, "porcoes": porcoes])
    }

    static func agenda() async throws -> RespostaAgenda {
        let dados = try await chamar("agenda")
        guard let r = try? JSONDecoder().decode(RespostaAgenda.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    static func concluirAgenda(_ chave: String) async throws {
        _ = try await chamar("agenda", corpo: ["chave": chave, "acao": "concluir"])
    }
}

enum ErroAgenda: LocalizedError {
    case semPermissao(Bool), semCalendario, dataInvalida
    var errorDescription: String? {
        switch self {
        case .semPermissao(let evento):
            return evento ? "Sem permissão para o Calendário. Libere o acesso ao Calendário para o Studio Health nos Ajustes do iPhone e tente de novo."
                          : "Sem permissão para o app Lembretes. Libere o acesso aos Lembretes para o Studio Health nos Ajustes do iPhone e tente de novo."
        case .semCalendario: return "Não foi possível criar o calendário Studio Events neste aparelho. Verifique se há uma conta de calendário ativa nos Ajustes do iPhone."
        case .dataInvalida: return "A data do compromisso não pôde ser lida."
        }
    }
}

/// Cria eventos e lembretes no aparelho (EventKit), no calendário e na lista chamados Studio Events.
@MainActor
final class Agendador {
    static let compartilhado = Agendador()
    private let loja = EKEventStore()
    private static let nome = "Studio Events"

    private func permitir(evento: Bool) async throws {
        var ok = false
        if #available(iOS 17.0, *) {
            if evento { ok = try await loja.requestFullAccessToEvents() } else { ok = try await loja.requestFullAccessToReminders() }
        } else {
            ok = try await loja.requestAccess(to: evento ? .event : .reminder)
        }
        if !ok { throw ErroAgenda.semPermissao(evento) }
    }

    private func calendario(_ tipo: EKEntityType) throws -> EKCalendar {
        if let c = loja.calendars(for: tipo).first(where: { $0.title == Self.nome && $0.allowsContentModifications }) { return c }
        let c = EKCalendar(for: tipo, eventStore: loja)
        c.title = Self.nome
        let fonte = (tipo == .event ? loja.defaultCalendarForNewEvents?.source : loja.defaultCalendarForNewReminders()?.source)
            ?? loja.sources.first(where: { $0.sourceType == .local })
        guard let origem = fonte else { throw ErroAgenda.semCalendario }
        c.source = origem
        do { try loja.saveCalendar(c, commit: true) } catch { throw ErroAgenda.semCalendario }
        return c
    }

    private static func data(_ dia: String, _ hora: String) -> Date? {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone.current
        f.dateFormat = hora.isEmpty ? "yyyy-MM-dd" : "yyyy-MM-dd HH:mm"
        return f.date(from: hora.isEmpty ? dia : dia + " " + hora)
    }

    /// Cria o evento (com hora: horário e duração; sem hora: dia inteiro) com os avisos indicados. Se um evento igual já existe no dia, não duplica.
    func criarEvento(titulo: String, dia: String, hora: String, duracaoMin: Int, alertasMinAntes: [Int], notas: String, local: String = "") async throws {
        try await permitir(evento: true)
        guard let inicio = Self.data(dia, hora) else { throw ErroAgenda.dataInvalida }
        let cal = try calendario(.event)
        let fim = hora.isEmpty ? inicio : inicio.addingTimeInterval(Double(max(duracaoMin, 15)) * 60)
        let janela = loja.predicateForEvents(withStart: inicio.addingTimeInterval(-60), end: max(fim, inicio).addingTimeInterval(86400), calendars: [cal])
        if loja.events(matching: janela).contains(where: { $0.title == titulo && Calendar.current.isDate($0.startDate, inSameDayAs: inicio) }) { return }
        let e = EKEvent(eventStore: loja)
        e.calendar = cal
        e.title = titulo
        e.notes = notas.isEmpty ? nil : notas
        if !local.isEmpty { e.location = local }
        e.isAllDay = hora.isEmpty
        e.startDate = inicio
        e.endDate = fim
        for m in alertasMinAntes {
            if hora.isEmpty {
                // Evento de dia inteiro: o aviso cai às 9h, m/1440 dias antes (nunca de madrugada).
                let dias = max(1, Int((Double(m) / 1440).rounded(.up)))
                if let base = Calendar.current.date(byAdding: .day, value: -dias, to: inicio), let nove = Calendar.current.date(bySettingHour: 9, minute: 0, second: 0, of: base) {
                    e.addAlarm(EKAlarm(absoluteDate: nove))
                }
            } else {
                e.addAlarm(EKAlarm(relativeOffset: -Double(m) * 60))
            }
        }
        try loja.save(e, span: .thisEvent, commit: true)
    }

    /// Cria o lembrete com vencimento no dia indicado, às 9 horas (ou na hora dada).
    func criarLembrete(titulo: String, dia: String, hora: String, notas: String) async throws {
        try await permitir(evento: false)
        guard let quando = Self.data(dia, hora.isEmpty ? "09:00" : hora) else { throw ErroAgenda.dataInvalida }
        let lista = try calendario(.reminder)
        let l = EKReminder(eventStore: loja)
        l.calendar = lista
        l.title = titulo
        l.notes = notas.isEmpty ? nil : notas
        l.dueDateComponents = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: quando)
        l.addAlarm(EKAlarm(absoluteDate: max(quando, Date().addingTimeInterval(60))))
        try loja.save(l, commit: true)
    }

    func criar(_ item: ItemParaCriar) async throws {
        if item.destino == "evento" {
            try await criarEvento(titulo: item.titulo, dia: item.dia, hora: item.hora, duracaoMin: item.duracaoMin, alertasMinAntes: item.alertasMinAntes, notas: item.notas)
        } else {
            try await criarLembrete(titulo: item.titulo, dia: item.dia, hora: item.hora, notas: item.notas)
        }
    }
}

/// "2026-12-20" vira "20/12/2026".
func dataBR(_ s: String) -> String {
    let p = s.split(separator: "-")
    return p.count == 3 ? "\(p[2])/\(p[1])/\(p[0])" : s
}

extension Estado {
    /// Quantas sugestões de acompanhamento aguardam a decisão da pessoa (selo da aba e aviso no Resumo).
    func atualizarSugestoes() async {
        if let r = try? await Painel.sugestoes() { sugestoesAbertas = r.sugestoes.count }
    }
}

/// Acompanhamento: alertas, agenda, hábitos e medicamentos. `atual` é a subaba aberta.
struct AcompanhamentoView: View {
    @Binding var atual: Int
    @EnvironmentObject private var estado: Estado
    var body: some View {
        SubabasView(titulos: ["Alertas", "Agenda", "Hábitos", "Medicamentos"] + (estado.cicloAtivo ? ["Ciclo"] : []), atual: $atual) { i in
            switch i {
            case 0: RelatorioView(chave: "alertas", titulo: "Alertas").id("alertas")
            case 1: AgendaView()
            case 2: HabitosView()
            case 3: MedicamentosView()
            default: CicloView()
            }
        }
        .task { if let r = try? await Painel.perfil() { estado.cicloAtivo = r.cicloAtivo } }
        .navigationTitle("Acompanhamento")
        .navigationBarTitleDisplayMode(.inline)
        .topoPadrao()
    }
}

struct SugestoesView: View {
    @State private var lista: [SugestaoApp] = []
    @State private var carregou = false
    @State private var ocupado = false
    @State private var aviso: String?
    @State private var erro: String?
    @State private var aberta: SugestaoApp?
    @State private var abrir = false

    var body: some View {
        List {
            if let aviso = aviso { Section { Text(aviso) }.grupoStudio() }
            if let erro = erro { Section { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if carregou && lista.isEmpty && erro == nil {
                Section { Text("Nenhuma sugestão aberta. Quando os seus documentos indicarem um acompanhamento, como uma consulta de retorno ou um exame periódico, a sugestão aparece aqui para você aceitar, adiar ou recusar.") }.grupoStudio()
            }
            // A lista mostra só o título e a data; os botões ficam na tela da sugestão, que abre ao tocar (como a conferência de documentos).
            ForEach(lista) { s in
                Section(s.titulo) {
                    if let d = s.sugerido, !d.isEmpty { Text("Sugerido em \(dataBR(d))") }
                    Button("Ver sugestão") { aberta = s; abrir = true }.botaoStudio(.principal)
                }.grupoStudio()
            }
        }
        .temaStudio()
        .avisoTemporario($aviso)
        .task { await carregar(); abrirPedida() }
        .refreshable { await carregar() }
        .onChange(of: Estado.compartilhado.sugestaoParaAbrir) { _ in abrirPedida() }
        .navigationDestination(isPresented: $abrir) {
            if let s = aberta {
                SugestaoDetalheView(sugestao: s, ocupado: ocupado,
                                    aceitar: { data, hora in await aceitar(s, data: data, hora: hora) },
                                    simples: { acao, texto in await simples(s, acao, texto) })
            }
        }
    }

    /// O toque na notificação de uma sugestão abre a tela dela, sem passar pela lista.
    private func abrirPedida() {
        guard let id = Estado.compartilhado.sugestaoParaAbrir, carregou else { return }
        if let s = lista.first(where: { $0.id == id }) { aberta = s; abrir = true }
        Estado.compartilhado.sugestaoParaAbrir = nil
    }

    private func carregar(manter: Bool = false) async {
        do {
            lista = try await Painel.sugestoes().sugestoes
            Estado.compartilhado.sugestoesAbertas = lista.count
            if !manter { erro = nil }
        } catch {
            erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
        carregou = true
    }

    private func aceitar(_ s: SugestaoApp, data: String, hora: String) async {
        ocupado = true
        anunciar("Processando, aguarde.")
        defer { ocupado = false }
        do {
            let r = try await Painel.agirSugestao(s.id, acao: "aceitar", data: data, hora: hora)
            if let item = r.criar {
                try await Agendador.compartilhado.criar(item)
                do { try await Painel.agirSugestao(s.id, acao: "concluir") } catch {
                    if (error as? ErroPainel).map({ if case .recusado = $0 { return false } else { return true } }) ?? true {
                        throw ErroPainel.recusado("O item foi criado neste aparelho, mas não foi possível confirmar no servidor. Toque de novo em Aceitar para confirmar; o evento não será duplicado.")
                    }
                }
                let t = item.destino == "evento" ? "Evento criado no Calendário." : "Lembrete criado no app Lembretes."
                aviso = t; erro = nil; anunciar(t)
            } else {
                let t = r.texto ?? "Sugestão aceita."
                aviso = t; erro = nil; anunciar(t)
            }
        } catch {
            let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            erro = m; aviso = nil; anunciar(m)
        }
        abrir = false
        await carregar(manter: true)
    }

    private func simples(_ s: SugestaoApp, _ acao: String, _ texto: String) async {
        ocupado = true
        anunciar("Processando, aguarde.")
        defer { ocupado = false }
        do {
            try await Painel.agirSugestao(s.id, acao: acao)
            aviso = texto; erro = nil; anunciar(texto)
        } catch {
            let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            erro = m; aviso = nil; anunciar(m)
        }
        abrir = false
        await carregar(manter: true)
    }
}

/// Hábitos: metas diárias da pessoa, hábitos aceitos em andamento e o registro simples do dia (frutas, legumes e verduras, integrais e copos de água), com os últimos 7 dias.
/// Medicamentos: o que foi registrado (à mão ou coletado do app Saúde) cruzado com as receitas do Prontuário, e o registro de hoje.
struct MedicamentosView: View {
    @State private var itens: [RemedioApp] = []
    @State private var adicionando = false
    @State private var tipo = "medicamento"
    @State private var nome = ""
    @State private var dose = ""
    @State private var frequencia = ""
    @State private var removendo: RemedioApp?
    @State private var carregou = false
    @State private var aviso: String?
    @State private var erro: String?

    private let tipos = [("medicamento", "Medicamento"), ("suplemento", "Suplemento"), ("procedimento", "Procedimento")]

    var body: some View {
        List {
            if let aviso = aviso { Section { Text(aviso) }.grupoStudio() }
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            Section {
                Button(adicionando ? "Fechar" : "Adicionar") { adicionando.toggle() }.botaoStudio()
            }.grupoStudio()
            if adicionando {
                Section("Novo item") {
                    Picker("Tipo", selection: $tipo) { ForEach(tipos, id: \.0) { Text($0.1).tag($0.0) } }
                    TextField("Nome", text: $nome).textInputAutocapitalization(.sentences)
                    TextField("Dose", text: $dose)
                    TextField("Frequência", text: $frequencia)
                    Button("Salvar item") { Task { await adicionar() } }.botaoStudio()
                }.grupoStudio()
            }
            if carregou && itens.isEmpty {
                Section { Text("Ainda não há itens. Envie uma receita em Prontuário, use Adicionar ou aguarde a coleta do app Saúde.") }.grupoStudio()
            }
            ForEach(itens) { r in
                Section(r.nome) {
                    if r.origem == "receita" || r.origem == "manual" {
                        Toggle(isOn: Binding(get: { r.tomado }, set: { novo in Task { await gravar(r.chave, novo) } })) {
                            Text("Tomado hoje" + ((r.tomadoTexto ?? "").isEmpty ? "" : ", " + (r.tomadoTexto ?? "")))
                        }
                        if (r.doses ?? 0) > 0 { Button("Tomei de novo") { Task { await gravar(r.chave, true) } }.botaoStudio(.secundario) }
                    }
                    Text((r.resumo ?? r.detalhe)).font(.footnote)
                    if r.origem == "manual" { Button("Remover") { removendo = r }.botaoStudio() }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .avisoTemporario($aviso)
        .confirmationDialog("Remover este item da lista? Os registros de tomada dele também são apagados.", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
            Button("Remover", role: .destructive) { if let r = removendo { Task { await remover(r) } } }
            Button("Cancelar", role: .cancel) { removendo = nil }
        }
        .task { await carregar() }
        .refreshable { await carregar() }
    }

    private func gravar(_ chave: String, _ tomado: Bool) async {
        do { try await Painel.marcarRemedio(chave, tomado: tomado); erro = nil }
        catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        await carregar()
    }

    private func adicionar() async {
        do {
            try await Painel.adicionarRemedio(nome.trimmingCharacters(in: .whitespacesAndNewlines), tipo: tipo, dose: dose, frequencia: frequencia)
            nome = ""; dose = ""; frequencia = ""; adicionando = false; erro = nil; aviso = "Item adicionado. Ele já aparece na lista."
        } catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        await carregar()
    }

    private func remover(_ r: RemedioApp) async {
        removendo = nil
        do { try await Painel.removerRemedio(r.idBanco); erro = nil; aviso = "Item removido da lista." }
        catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        await carregar()
    }

    private func carregar() async {
        do { itens = try await Painel.remedios().remedios; erro = nil }
        catch { if !itens.isEmpty || !carregou { erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription } }
        carregou = true
    }
}

struct HabitosView: View {
    @State private var metas: [MetaApp] = []
    @State private var andamento: [AndamentoApp] = []
    @State private var grupos: [GrupoAlimentar] = []
    @State private var semana: [DiaAlimentar] = []
    @State private var humor: RespostaHumor?
    @State private var sintomas: RespostaSintomas?
    @State private var sintomaEscolhido = ""
    @State private var sintomaOutro = ""
    @State private var intensidadeSintoma = 2
    @State private var removendoSintoma: SintomaDia?
    @State private var registroColetado = ""
    @State private var carregou = false
    @State private var aviso: String?
    @State private var erro: String?

    var body: some View {
        List {
            if let aviso = aviso { Section { Text(aviso) }.grupoStudio() }
            if let erro = erro { Section { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if carregou && grupos.isEmpty && erro == nil {
                Section { Text("Não foi possível carregar o registro de hoje. Puxe a lista para baixo para tentar de novo.") }.grupoStudio()
            }
            if !metas.isEmpty {
                Section("Metas") {
                    Text("Defina quanto quer alcançar por dia. Zero significa sem meta; as sugestões de hábito passam a usar a sua meta.")
                    ForEach($metas) { $m in
                        VStack(alignment: .leading) {
                            Stepper(value: Binding(get: { m.meta ?? 0 }, set: { novo in m.meta = novo == 0 ? nil : novo; Task { await gravarMeta(m.chave, novo == 0 ? nil : novo) } }),
                                    in: 0...m.maximo, step: m.passo) {
                                Text(m.meta == nil ? "\(m.rotulo): sem meta" : "\(m.rotulo): \(m.meta!.formatted()) \(m.unidade)")
                            }.accessibilityLabel("Meta de \(m.rotulo)").accessibilityValue(m.meta == nil ? "sem meta" : "\(m.meta!.formatted()) \(m.unidade)")
                            Text(m.progresso).font(.footnote)
                        }
                    }
                }.grupoStudio()
            }
            Section("Hábitos em andamento") {
                if andamento.isEmpty {
                    Text("Ainda não há hábitos aceitos. Quando você aceitar uma sugestão de hábito, o acompanhamento compara a sua média antes e depois e avisa quando houver melhora.")
                } else {
                    ForEach(andamento) { h in
                        VStack(alignment: .leading) { Text(h.titulo).font(.headline); Text(h.texto) }.accessibilityElement(children: .combine)
                    }
                }
            }.grupoStudio()
            if !grupos.isEmpty {
                Section("Hoje") {
                    Text("Anote as porções do dia: uma fruta, um prato de legumes ou verduras, uma porção de alimento integral e copos de água de 250 mL. Pode ser aproximado.")
                    ForEach($grupos) { $g in
                        Stepper(value: Binding(get: { g.porcoes }, set: { novo in g.porcoes = novo; Task { await gravar(g.chave, novo) } }), in: 0...20) {
                            Text("\(g.rotulo): \(g.porcoes)")
                        }.accessibilityLabel("\(g.rotulo)").accessibilityValue("\(g.porcoes)")
                    }
                }.grupoStudio()
            }
            if let h = humor {
                Section("Humor de hoje") {
                    Picker("Como você está hoje", selection: Binding(get: { h.nivel }, set: { novo in Task { await gravarHumor(novo) } })) {
                        Text("Escolha o seu humor").tag(0)
                        ForEach(h.niveis) { n in Text("\(n.nivel) - \(n.rotulo)").tag(n.nivel) }
                    }
                }.grupoStudio()
                Section("Humor dos últimos 7 dias") {
                    ForEach(h.semana.reversed()) { d in Text("\(dataBR(d.dia)): \(d.rotulo)") }
                }.grupoStudio()
            }
            if let sx = sintomas {
                Section("Registrar sintoma") {
                    Picker("Sintoma", selection: $sintomaEscolhido) {
                        Text("Escolha o sintoma").tag("")
                        ForEach(sx.catalogo, id: \.self) { Text($0).tag($0) }
                    }
                    TextField("Outro sintoma, se não estiver na lista", text: $sintomaOutro)
                    Picker("Intensidade", selection: $intensidadeSintoma) {
                        ForEach(sx.intensidades) { Text($0.rotulo).tag($0.nivel) }
                    }
                    Button("Registrar sintoma") { Task { await registrarSintoma() } }.botaoStudio()
                }.grupoStudio()
                Section("Sintomas dos últimos 7 dias") {
                    if sx.semana.isEmpty { Text("Nenhum sintoma registrado nos últimos 7 dias. Quando sentir algo, registre acima: o histórico ajuda na conversa com o médico.") }
                    ForEach(sx.semana) { d in
                        HStack { Text("\(dataBR(d.dia)): \(d.sintoma), \(d.rotulo.lowercased())"); Spacer(); Button("Remover") { removendoSintoma = d }.botaoStudio() }
                    }
                }.grupoStudio()
            }
            if !registroColetado.isEmpty {
                Section("Registrado no app Saúde (últimos 30 dias)") {
                    ForEach(registroColetado.components(separatedBy: "\n").filter { !$0.isEmpty }, id: \.self) { Text($0) }
                }.grupoStudio()
            }
            if !semana.isEmpty {
                Section("Últimos 7 dias") {
                    ForEach(semana.reversed()) { d in
                        Text("\(dataBR(d.dia)): frutas \(d.frutas), legumes \(d.legumes), integrais \(d.integrais), copos de água \(d.agua)")
                    }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .avisoTemporario($aviso)
        .confirmationDialog("Remover este registro de sintoma?", isPresented: Binding(get: { removendoSintoma != nil }, set: { if !$0 { removendoSintoma = nil } }), titleVisibility: .visible) {
            Button("Remover", role: .destructive) { if let d = removendoSintoma { Task { await removerSintoma(d) } } }
            Button("Cancelar", role: .cancel) { removendoSintoma = nil }
        }
        .task { await carregar() }
        .refreshable { await carregar() }
    }

    private func registrarSintoma() async {
        let nome = sintomaOutro.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? sintomaEscolhido : sintomaOutro
        do {
            let alerta = try await Painel.registrarSintoma(nome, intensidade: intensidadeSintoma)
            sintomaEscolhido = ""; sintomaOutro = ""; erro = nil
            let t = "Sintoma registrado." + (alerta.map { " " + $0 } ?? "")
            aviso = t; anunciar(t)
        } catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        sintomas = try? await Painel.sintomas()
    }

    private func removerSintoma(_ d: SintomaDia) async {
        removendoSintoma = nil
        do { try await Painel.removerSintoma(d.id); erro = nil; aviso = "Registro de sintoma removido." }
        catch { let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription; erro = m; anunciar(m) }
        sintomas = try? await Painel.sintomas()
    }

    private func carregar() async {
        do {
            let r = try await Painel.alimentacao()
            grupos = r.grupos; semana = r.semana; erro = nil
            humor = try? await Painel.humor()
            registroColetado = (try? await Painel.buscar("registro", dias: 30).texto) ?? ""
            if registroColetado.hasPrefix("Ainda não há dados") { registroColetado = "" }
            sintomas = try? await Painel.sintomas()
            if let h = try? await Painel.habitos() { metas = h.metas; andamento = h.andamento }
        } catch {
            erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
        carregou = true
    }

    private func gravarMeta(_ chave: String, _ valor: Double?) async {
        do {
            try await Painel.definirMeta(chave, valor: valor)
            erro = nil
            if let h = try? await Painel.habitos() { metas = h.metas }
        } catch {
            let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            erro = m; anunciar(m)
            await carregar()
        }
    }

    private func gravarHumor(_ nivel: Int) async {
        guard nivel > 0 else { return }
        do {
            try await Painel.registrarHumor(nivel)
            erro = nil
            humor = try? await Painel.humor()
        } catch {
            let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            erro = m; anunciar(m)
            await carregar()
        }
    }

    private func gravar(_ grupo: String, _ n: Int) async {
        do {
            try await Painel.registrarAlimentacao(grupo: grupo, porcoes: n)
            erro = nil
            if let r = try? await Painel.alimentacao() { semana = r.semana }
        } catch {
            let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            erro = m; anunciar(m)
            await carregar()
        }
    }
}

/// Tela de uma sugestão: o porquê, a origem e só então os botões (Aceitar, Já marquei, Adiar e Recusar).
struct SugestaoDetalheView: View {
    let sugestao: SugestaoApp
    let ocupado: Bool
    let aceitar: (String, String) async -> Void
    let simples: (String, String) async -> Void
    @State private var marcando = false
    @State private var recusando = false

    var body: some View {
        List {
            Section("Por quê e para quê") { Text(sugestao.motivo) }.grupoStudio()
            if let c = sugestao.contexto, !c.isEmpty { Section("Com base em") { Text(c) }.grupoStudio() }
            if !(sugestao.sugerido ?? "").isEmpty || !sugestao.compromisso.isEmpty {
                Section("Quando") {
                    if let d = sugestao.sugerido, !d.isEmpty { Text("Sugerido em \(dataBR(d))") }
                    if !sugestao.compromisso.isEmpty { Text("Compromisso em \(dataBR(sugestao.compromisso))") }
                }.grupoStudio()
            }
            Section("Ações") {
                Button(sugestao.destino == "evento" ? "Aceitar e criar evento" : "Aceitar e criar lembrete") { Task { await aceitar("", "") } }
                    .botaoStudio(.principal).disabled(ocupado)
                if sugestao.pedeData {
                    Button("Já marquei") { marcando = true }.botaoStudio(.secundario).disabled(ocupado)
                }
                Button("Adiar 14 dias") { Task { await simples("adiar", "Sugestão adiada por 14 dias.") } }.botaoStudio(.secundario).disabled(ocupado)
                Button("Recusar") { recusando = true }.botaoStudio(.destrutivo).disabled(ocupado)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle(sugestao.titulo)
        .navigationBarTitleDisplayMode(.inline)
        .confirmationDialog("Recusar esta sugestão?", isPresented: $recusando, titleVisibility: .visible) {
            Button("Recusar", role: .destructive) { Task { await simples("recusar", "Sugestão recusada.") } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("\(sugestao.titulo). Ela não será mostrada de novo.") }
        .sheet(isPresented: $marcando) {
            DataMarcadaView(titulo: sugestao.titulo) { data, hora in await aceitar(data, hora) }
        }
    }
}

/// Data (e hora opcional) de um compromisso que a pessoa já marcou.
struct DataMarcadaView: View {
    @State private var enviando = false
    let titulo: String
    let confirmar: (String, String) async -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var dia = Date()
    @State private var comHora = false
    @State private var hora = Date()

    var body: some View {
        NavigationStack {
            List {
                Section("Quando está marcado") {
                    DatePicker("Data", selection: $dia, in: Date()..., displayedComponents: .date)
                    Toggle("Informar o horário", isOn: $comHora)
                    if comHora { DatePicker("Horário", selection: $hora, displayedComponents: .hourAndMinute) }
                    Button("Criar evento no Calendário") {
                        let f = DateFormatter()
                        f.locale = Locale(identifier: "en_US_POSIX")
                        f.dateFormat = "yyyy-MM-dd"
                        let d = f.string(from: dia)
                        f.dateFormat = "HH:mm"
                        let h = comHora ? f.string(from: hora) : ""
                        enviando = true
                        Task { await confirmar(d, h); dismiss() }
                    }.botaoStudio(.principal).disabled(enviando)
                }.grupoStudio()
            }
            .temaStudio()
            .navigationTitle(titulo)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { dismiss() } } }
        }
    }
}

struct AgendaView: View {
    @State private var modo = ""
    @State private var itens: [ItemAgenda] = []
    @State private var carregou = false
    @State private var ocupado = false
    @State private var aviso: String?
    @State private var erro: String?

    var body: some View {
        List {
            if let aviso = aviso { Section { Text(aviso) }.grupoStudio() }
            if let erro = erro { Section { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if carregou && itens.isEmpty && erro == nil {
                Section {
                    Text("Nenhum compromisso para adicionar. Consultas e prazos de receita futuros aparecem aqui quando o Studio Health os encontra nos seus documentos.")
                }.grupoStudio()
            }
            if !itens.isEmpty {
                Section("Para adicionar ao Calendário") {
                    ForEach(itens) { it in
                        VStack(alignment: .leading, spacing: 8) {
                            Text(rotulo(it))
                            Button("Adicionar ao Calendário") { Task { await adicionar(it) } }
                                .botaoStudio(.principal).disabled(ocupado)
                        }
                    }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .avisoTemporario($aviso)
        .task { await carregar() }
        .refreshable { await carregar() }
    }

    private func rotulo(_ it: ItemAgenda) -> String {
        var t = "\(it.titulo), \(dataBR(it.dia))"
        if !it.hora.isEmpty { t += " às \(it.hora)" }
        if !it.local.isEmpty { t += ", \(it.local)" }
        return t
    }

    private func carregar(manter: Bool = false) async {
        do {
            let r = try await Painel.agenda()
            modo = r.modo
            itens = r.itens
            if !manter { erro = nil }
        } catch {
            erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
        carregou = true
    }

    private func adicionar(_ it: ItemAgenda) async {
        ocupado = true
        anunciar("Processando, aguarde.")
        defer { ocupado = false }
        do {
            try await Agendador.compartilhado.criarEvento(titulo: it.titulo, dia: it.dia, hora: it.hora, duracaoMin: it.duracaoMin,
                                                          alertasMinAntes: it.alertasMinAntes + (it.alertaDiasAntes > 0 ? [it.alertaDiasAntes * 1440] : []),
                                                          notas: it.notas, local: it.local)
            try await Painel.concluirAgenda(it.chave)
            aviso = "Evento criado no Calendário."; erro = nil; anunciar("Evento criado no Calendário.")
        } catch {
            let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            erro = m; aviso = nil; anunciar(m)
        }
        await carregar(manter: true)
    }
}

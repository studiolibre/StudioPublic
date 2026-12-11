import SwiftUI
import UserNotifications

/// Lembretes do próprio Studio Health (remédio e humor): a configuração e o texto vêm do servidor; o app agenda as notificações no iPhone,
/// por isso funcionam sem internet e sem o servidor ligado. Tocar em Tomei registra o remédio; Adiar repete o aviso em 30 minutos.

struct LembreteApp: Decodable, Identifiable {
    let tipo: String
    let alvo: String
    let rotulo: String
    let grupo: String
    var ativo: Bool
    var horarios: [String]
    var dias: String
    var diasSugeridos: String?
    var mostrarNome: Bool
    let maximo: Int
    let contagem: Bool
    var id: String { tipo + ":" + alvo }
    enum CodingKeys: String, CodingKey { case tipo, alvo, rotulo, grupo, ativo, horarios, dias, diasSugeridos = "dias_sugeridos", mostrarNome = "mostrar_nome", maximo, contagem }
}

struct ProximoLembrete: Decodable {
    let id: String
    let tipo: String
    let alvo: String
    let dia: String
    let hora: String
    let titulo: String
    let corpo: String
    let ultima: Bool
    let destino: String
}

struct RespostaLembretes: Decodable { let lembretes: [LembreteApp]; let proximos: [ProximoLembrete]; let dias: [String] }

extension Painel {
    static func lembretes() async throws -> RespostaLembretes {
        let dados = try await chamar("lembretes")
        guard let r = try? JSONDecoder().decode(RespostaLembretes.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    static func salvarLembrete(_ l: LembreteApp) async throws {
        _ = try await chamar("lembretes", corpo: ["tipo": l.tipo, "alvo": l.alvo, "ativo": l.ativo, "horarios": l.horarios, "dias": l.dias, "mostrar_nome": l.mostrarNome])
    }
}

enum Lembretes {
    private static var centro: UNUserNotificationCenter { UNUserNotificationCenter.current() }
    static let prefixo = "lembrete:"
    /// O iOS guarda no máximo 64 notificações pendentes por app; sobra espaço para os avisos de coleta.
    private static let limite = 56

    static func registrarCategorias() {
        let tomei = UNNotificationAction(identifier: "tomei", title: "Tomei", options: [])
        let adiar = UNNotificationAction(identifier: "adiar", title: "Adiar 30 minutos", options: [])
        let remedio = UNNotificationCategory(identifier: "lembrete_remedio", actions: [tomei, adiar], intentIdentifiers: [], options: [])
        // Reforço de lembrete: a mesma notificação com as respostas obrigatórias (ver Reforco.swift).
        let ja = { (t: String) in UNNotificationAction(identifier: "tomei", title: t, options: []) }
        let em5 = UNNotificationAction(identifier: "adiar5", title: "Lembrar em 5 minutos", options: [])
        let refRemedio = UNNotificationCategory(identifier: "reforco_remedio", actions: [ja("Já tomei"), em5], intentIdentifiers: [], options: [])
        let refHumor = UNNotificationCategory(identifier: "reforco_humor", actions: [ja("Já registrei"), em5], intentIdentifiers: [], options: [])
        let refOutro = UNNotificationCategory(identifier: "reforco_outro", actions: [ja("Já fiz"), em5], intentIdentifiers: [], options: [])
        centro.setNotificationCategories([remedio, refRemedio, refHumor, refOutro])
    }

    /// Lê o que o servidor calculou para os próximos dias e agenda no aparelho. Chamado ao abrir o app e depois de cada registro.
    static func reagendar() async {
        guard let r = try? await Painel.lembretes() else { return }
        let antigos = await centro.pendingNotificationRequests().map(\.identifier).filter { $0.hasPrefix(prefixo) }
        centro.removePendingNotificationRequests(withIdentifiers: antigos)
        guard r.lembretes.contains(where: { $0.ativo }) else { await Reforco.limpar(); return }
        let cal = Calendar.current
        for p in r.proximos.prefix(limite) {
            let partes = p.dia.split(separator: "-").compactMap { Int($0) }
            let hm = p.hora.split(separator: ":").compactMap { Int($0) }
            guard partes.count == 3, hm.count == 2 else { continue }
            var c = DateComponents(); c.year = partes[0]; c.month = partes[1]; c.day = partes[2]; c.hour = hm[0]; c.minute = hm[1]
            guard let quando = cal.date(from: c), quando > Date() else { continue }
            let conteudo = UNMutableNotificationContent()
            conteudo.title = p.titulo
            conteudo.body = p.corpo
            conteudo.sound = .default
            conteudo.userInfo = ["destino": p.destino, "alvo": p.alvo, "ultima": p.ultima, "tipo": p.tipo]
            if Reforco.ligado(p.tipo, p.alvo) {
                conteudo.categoryIdentifier = Reforco.categoria(p.tipo)
                conteudo.userInfo["pid"] = p.id; conteudo.userInfo["reforco"] = true
                if #available(iOS 15.0, *) { conteudo.interruptionLevel = .timeSensitive }
            } else if p.tipo == "remedio" { conteudo.categoryIdentifier = "lembrete_remedio" }
            let gatilho = UNCalendarNotificationTrigger(dateMatching: c, repeats: false)
            try? await centro.add(UNNotificationRequest(identifier: prefixo + p.id, content: conteudo, trigger: gatilho))
        }
        await Reforco.atualizar(proximos: r.proximos)
    }

    /// Resposta aos botões da notificação de remédio. Cada Tomei guarda a hora em que o remédio foi tomado (remédio de 6 em 6 ou de 8 em 8 horas tem vários por dia).
    static func responder(_ acao: String, _ info: [AnyHashable: Any], _ conteudo: UNNotificationContent) async {
        if let pid = info["pid"] as? String, info["reforco"] as? Bool == true {
            if acao == "tomei" { await Reforco.confirmar(pid: pid, tipo: info["tipo"] as? String ?? "", alvo: info["alvo"] as? String ?? "") }
            else if acao == "adiar5" { await Reforco.lembrarEm5(pid: pid) }
            return
        }
        if acao == "tomei" {
            if let alvo = info["alvo"] as? String, !alvo.isEmpty {
                try? await Painel.marcarRemedio(alvo, tomado: true)
            }
            await reagendar()
        } else if acao == "adiar" {
            let novo = UNMutableNotificationContent()
            novo.title = conteudo.title; novo.body = conteudo.body; novo.sound = .default
            novo.userInfo = conteudo.userInfo; novo.categoryIdentifier = conteudo.categoryIdentifier
            let gatilho = UNTimeIntervalNotificationTrigger(timeInterval: 30 * 60, repeats: false)
            try? await centro.add(UNNotificationRequest(identifier: prefixo + "adiado:" + UUID().uuidString, content: novo, trigger: gatilho))
        }
    }
}

/// Ajustes, Lembretes: lista dos lembretes e, para cada um, ligar, horários, dias da semana e (remédios) mostrar o nome.
struct LembretesView: View {
    @State private var lista: [LembreteApp] = []
    @State private var carregou = false
    @State private var erro: String?

    var body: some View {
        Form {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if carregou && !lista.contains(where: { $0.tipo == "remedio" }) {
                Section("Remédios") { Text("Os lembretes de remédio aparecem aqui quando há remédios nas suas receitas ou cadastrados em Acompanhamento, Hábitos.") }.grupoStudio()
            }
            Section("Lembretes") {
                ForEach(lista) { l in
                    NavigationLink(destination: LembreteEditorView(lembrete: l, aoSalvar: { Task { await carregar() } })) {
                        VStack(alignment: .leading) {
                            Text(l.tipo == "humor" ? "Humor" : l.rotulo)
                            Text(resumo(l)).font(.footnote)
                        }
                    }
                }
            }.grupoStudio()
        }
        .temaStudio()
        .task { await carregar() }
    }

    private func resumo(_ l: LembreteApp) -> String {
        l.ativo ? "Ligado: " + l.horarios.joined(separator: ", ") : "Desligado"
    }

    private func carregar() async {
        do { lista = try await Painel.lembretes().lembretes; erro = nil } catch { self.erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription }
        carregou = true
    }
}

struct LembreteEditorView: View {
    @State var lembrete: LembreteApp
    var aoSalvar: () -> Void
    @State private var horas: [Date] = []
    @State private var aviso: String?
    @State private var erro: String?
    @State private var reforco = false
    @State private var confirmarReforco = false
    private let nomesDias = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]

    var body: some View {
        Form {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if let aviso = aviso { Section { Text(aviso) }.grupoStudio() }
            Section(lembrete.tipo == "humor" ? "Humor, com a contagem de cada registro do dia" : lembrete.rotulo) {
                Toggle("Lembrar", isOn: $lembrete.ativo)
                if lembrete.tipo == "remedio" { Toggle("Mostrar o nome do remédio na notificação", isOn: $lembrete.mostrarNome) }
            }.grupoStudio()
            Section("Reforço de lembrete") {
                Toggle("Reforçar este lembrete", isOn: Binding(get: { reforco }, set: { novo in
                    if novo { confirmarReforco = true } else { reforco = false }
                }))
                Text("Desligado por padrão. Ligado, o lembrete chega como aviso de urgência com as respostas Já tomei (ou Já registrei) e Lembrar em 5 minutos. O aviso só volta depois de 5 minutos se você tocar em Lembrar em 5 minutos, até responder Já tomei. Ao abrir o app, uma janela cobra a resposta de um lembrete que ficou sem resposta.").font(.footnote)
            }.grupoStudio()
            .alert("Ligar o reforço deste lembrete?", isPresented: $confirmarReforco) {
                Button("Ligar") { reforco = true }
                Button("Cancelar", role: .cancel) {}
            } message: {
                Text("Este recurso é invasivo: a janela do app só fecha com uma resposta e o aviso é de urgência. O iPhone não permite abrir janela por cima de outros apps; ela aparece quando você abre o Studio Health. Para o aviso atravessar o modo Foco, permita avisos de urgência para o app nos Ajustes do iPhone.")
            }
            Section("Horários") {
                ForEach(horas.indices, id: \.self) { i in
                    HStack {
                        DatePicker("Horário \(i + 1)", selection: $horas[i], displayedComponents: .hourAndMinute)
                        Button("Remover") { horas.remove(at: i) }.botaoStudio(.secundario)
                    }
                }
                Button("Adicionar horário") { horas.append(Self.horaPadrao()) }
                    .botaoStudio(.secundario).disabled(horas.count >= lembrete.maximo)
            }.grupoStudio()
            Section("Dias da semana") {
                if let sug = lembrete.diasSugeridos, !sug.isEmpty {
                    Text("A receita indica: " + sug.compactMap { Int(String($0)) }.map { nomesDias[$0] }.joined(separator: ", ") + ". Ajuste se precisar.")
                }
                ForEach(0..<7, id: \.self) { n in
                    Toggle(nomesDias[n], isOn: Binding(
                        get: { lembrete.dias.contains(String(n)) },
                        set: { liga in
                            var s = Set(lembrete.dias)
                            if liga { s.insert(Character(String(n))) } else { s.remove(Character(String(n))) }
                            lembrete.dias = String(s.sorted())
                        }))
                }
            }.grupoStudio()
            Section {
                Button("Salvar lembrete") { Task { await salvar() } }.botaoStudio(.principal)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle(lembrete.tipo == "humor" ? "Humor" : lembrete.rotulo)
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { horas = lembrete.horarios.compactMap { Self.data($0) }; reforco = Reforco.ligado(lembrete.tipo, lembrete.alvo) }
        .avisoTemporario($aviso)
    }

    private static func horaPadrao() -> Date { data("08:00") ?? Date() }

    private static func data(_ hhmm: String) -> Date? {
        let p = hhmm.split(separator: ":").compactMap { Int($0) }
        guard p.count == 2 else { return nil }
        return Calendar.current.date(bySettingHour: p[0], minute: p[1], second: 0, of: Date())
    }

    private func salvar() async {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "HH:mm"
        lembrete.horarios = Array(Set(horas.map { f.string(from: $0) })).sorted()
        if lembrete.ativo, !(await Avisos.pedirPermissao()) {
            erro = "O iPhone não permitiu notificações. Libere em Ajustes do iPhone, Notificações, Studio Health."; anunciar(erro ?? ""); return
        }
        Reforco.definir(lembrete.tipo, lembrete.alvo, reforco)
        do {
            try await Painel.salvarLembrete(lembrete)
            await Lembretes.reagendar()
            erro = nil; aviso = lembrete.ativo ? "Lembrete salvo." : "Lembrete salvo e desligado."; anunciar(aviso ?? "")
            aoSalvar()
        } catch {
            let t = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            erro = t; anunciar(t)
        }
    }
}

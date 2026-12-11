import SwiftUI
import UserNotifications

/// Reforço de lembrete: com a chave ligada (desligada por padrão, com aviso ao ligar), o lembrete se repete a cada 5 minutos como aviso de urgência e,
/// ao abrir o app, uma janela exige uma resposta: Já tomei (ou Já registrei) ou Lembrar em 5 minutos. Vale para os lembretes de remédio e de humor.
/// O iPhone não deixa um app abrir janela por cima de outro app; por isso o reforço usa avisos repetidos (que atravessam o modo de foco quando a pessoa permite avisos de urgência) e a janela do app.
enum Reforco {
    private static let chaveLigado = "reforcoLigado"
    private static let chaveAgenda = "reforcoAgenda"
    private static let chaveFeitos = "reforcoFeitos"
    static let intervalo: TimeInterval = 5 * 60
    static let repeticoes = 12            // cada lembrete se repete por 1 hora; depois disso a janela do app continua cobrando
    private static let validade: TimeInterval = 12 * 3600
    private static let prefixo = "reforco|"
    private static let maximoDeCorrentes = 3   // o iOS guarda 64 avisos pendentes por app

    static var ligado: Bool {
        get { UserDefaults.standard.bool(forKey: chaveLigado) }
        set { UserDefaults.standard.set(newValue, forKey: chaveLigado) }
    }

    struct Item: Codable, Identifiable, Equatable {
        let id: String
        let tipo: String
        let alvo: String
        let titulo: String
        let corpo: String
        let destino: String
        let quando: Date
        var inicio: Date          // de onde contam as repetições: a hora do lembrete ou o momento do "lembrar em 5 minutos"
        var silencioAte: Date?    // enquanto não passa, a janela do app não reaparece
    }

    private static func ler<T: Decodable>(_ chave: String, _ vazio: T) -> T {
        guard let d = UserDefaults.standard.data(forKey: chave), let v = try? JSONDecoder().decode(T.self, from: d) else { return vazio }
        return v
    }
    private static func gravar<T: Encodable>(_ chave: String, _ valor: T) { if let d = try? JSONEncoder().encode(valor) { UserDefaults.standard.set(d, forKey: chave) } }

    private static func agenda() -> [Item] { ler(chaveAgenda, [Item]()) }
    private static func feitos() -> Set<String> { Set(ler(chaveFeitos, [String]())) }

    /// Guarda a agenda de lembretes calculada pelo app (os futuros e os que dispararam há pouco e ainda não foram respondidos) e refaz as repetições.
    static func atualizar(proximos: [ProximoLembrete]) async {
        guard ligado else { await limpar(); return }
        let cal = Calendar.current
        let agora = Date()
        var novos: [Item] = []
        for p in proximos {
            let ds = p.dia.split(separator: "-").compactMap { Int($0) }, hm = p.hora.split(separator: ":").compactMap { Int($0) }
            guard ds.count == 3, hm.count == 2 else { continue }
            var c = DateComponents(); c.year = ds[0]; c.month = ds[1]; c.day = ds[2]; c.hour = hm[0]; c.minute = hm[1]
            guard let quando = cal.date(from: c) else { continue }
            novos.append(Item(id: p.id, tipo: p.tipo, alvo: p.alvo, titulo: p.titulo, corpo: p.corpo, destino: p.destino, quando: quando, inicio: quando, silencioAte: nil))
        }
        // Os que já dispararam e seguem sem resposta continuam na agenda (o servidor só lista os futuros).
        let antigos = agenda().filter { $0.quando <= agora && agora.timeIntervalSince($0.quando) < validade && !feitos().contains($0.id) }
        var mapa: [String: Item] = [:]
        for i in novos { mapa[i.id] = i }
        for i in antigos { mapa[i.id] = i }
        gravar(chaveAgenda, mapa.values.sorted { $0.quando < $1.quando })
        gravar(chaveFeitos, Array(feitos().filter { id in mapa[id] != nil }))
        await refazerRepeticoes()
    }

    static func limpar() async {
        UserDefaults.standard.removeObject(forKey: chaveAgenda)
        let centro = UNUserNotificationCenter.current()
        let ids = await centro.pendingNotificationRequests().map(\.identifier).filter { $0.hasPrefix(prefixo) }
        centro.removePendingNotificationRequests(withIdentifiers: ids)
    }

    /// Itens que já tocaram, não foram respondidos e não estão em "lembrar em 5 minutos".
    static func pendentes(_ agora: Date = Date()) -> [Item] {
        let f = feitos()
        return agenda().filter { $0.quando <= agora && agora.timeIntervalSince($0.quando) < validade && !f.contains($0.id) && ($0.silencioAte ?? .distantPast) <= agora }
    }

    private static func categoria(_ tipo: String) -> String { tipo == "remedio" ? "reforco_remedio" : "reforco_humor" }

    private static func refazerRepeticoes() async {
        let centro = UNUserNotificationCenter.current()
        let antigos = await centro.pendingNotificationRequests().map(\.identifier).filter { $0.hasPrefix(prefixo) }
        centro.removePendingNotificationRequests(withIdentifiers: antigos)
        let agora = Date(), f = feitos()
        let emAberto = agenda().filter { !f.contains($0.id) && agora.timeIntervalSince($0.quando) < validade }
        for item in emAberto.prefix(maximoDeCorrentes) {
            for n in 1...repeticoes {
                let quando = item.inicio.addingTimeInterval(Double(n) * intervalo)
                guard quando > agora.addingTimeInterval(5) else { continue }
                let c = UNMutableNotificationContent()
                c.title = item.titulo; c.body = item.corpo; c.sound = .default
                c.categoryIdentifier = categoria(item.tipo)
                c.userInfo = ["destino": item.destino, "alvo": item.alvo, "tipo": item.tipo, "pid": item.id, "reforco": true]
                if #available(iOS 15.0, *) { c.interruptionLevel = .timeSensitive }
                let gatilho = UNTimeIntervalNotificationTrigger(timeInterval: quando.timeIntervalSince(agora), repeats: false)
                try? await centro.add(UNNotificationRequest(identifier: "\(prefixo)\(item.id)|\(n)", content: c, trigger: gatilho))
            }
        }
    }

    private static func removerRepeticoes(_ pid: String) async {
        let centro = UNUserNotificationCenter.current()
        let ids = await centro.pendingNotificationRequests().map(\.identifier).filter { $0.hasPrefix("\(prefixo)\(pid)|") }
        centro.removePendingNotificationRequests(withIdentifiers: ids)
        let entregues = await centro.deliveredNotifications().filter { ($0.request.content.userInfo["pid"] as? String) == pid }.map(\.request.identifier)
        centro.removeDeliveredNotifications(withIdentifiers: entregues)
    }

    /// Já tomei (ou Já registrei): encerra as repetições e, no remédio, registra a dose.
    static func confirmar(pid: String, tipo: String, alvo: String) async {
        var f = feitos(); f.insert(pid); gravar(chaveFeitos, Array(f))
        await removerRepeticoes(pid)
        if tipo == "remedio", !alvo.isEmpty { try? await Painel.marcarRemedio(alvo, tomado: true) }
    }

    /// Lembrar em 5 minutos: as repetições recomeçam daqui a 5 minutos e a janela do app fica quieta até lá.
    static func lembrarEm5(pid: String) async {
        var itens = agenda()
        guard let i = itens.firstIndex(where: { $0.id == pid }) else { return }
        let agora = Date()
        itens[i].inicio = agora; itens[i].silencioAte = agora.addingTimeInterval(intervalo)
        gravar(chaveAgenda, itens)
        await removerRepeticoes(pid)
        await refazerRepeticoes()
    }
}

/// A janela do Reforço: não tem como fechar sem escolher.
struct ReforcoJanela: ViewModifier {
    @State private var atual: Reforco.Item?
    private let relogio = Timer.publish(every: 20, on: .main, in: .common).autoconnect()
    @Environment(\.scenePhase) private var fase

    func body(content: Content) -> some View {
        content
            .alert(atual?.titulo ?? "Lembrete", isPresented: Binding(get: { atual != nil }, set: { _ in }), presenting: atual) { item in
                Button(item.tipo == "remedio" ? "Já tomei" : "Já registrei") { responder(item, feito: true) }
                Button("Lembrar em 5 minutos") { responder(item, feito: false) }
            } message: { item in Text(item.corpo) }
            .onAppear { checar() }
            .onReceive(relogio) { _ in checar() }
            .onChange(of: fase) { nova in if nova == .active { checar() } }
    }

    private func checar() {
        guard Reforco.ligado, atual == nil else { return }
        atual = Reforco.pendentes().first
    }

    private func responder(_ item: Reforco.Item, feito: Bool) {
        atual = nil
        Task {
            if feito { await Reforco.confirmar(pid: item.id, tipo: item.tipo, alvo: item.alvo) } else { await Reforco.lembrarEm5(pid: item.id) }
            await MainActor.run { checar() }
        }
    }
}

extension View { func reforcoDeLembrete() -> some View { modifier(ReforcoJanela()) } }

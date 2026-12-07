import SwiftUI
#if canImport(GoogleHomeSDK)
import GoogleHomeSDK
import GoogleHomeTypes
#endif

/// Lâmpada do Google Home, como a tela a mostra.
struct LampadaGoogle: Identifiable, Equatable {
    let id: String
    let nome: String
    var ligada: Bool?
}

/// Ligação com a conta do Google Home (Home APIs do Google).
/// Sem o SDK na compilação, `disponivel` é falso e nenhuma tela do Google aparece.
@MainActor
final class GoogleCasa: ObservableObject {
    static var disponivel: Bool {
        #if canImport(GoogleHomeSDK)
        return true
        #else
        return false
        #endif
    }

    @Published private(set) var conectada = false
    @Published private(set) var lampadas: [LampadaGoogle] = []
    @Published private(set) var outrosAparelhos = 0
    @Published private(set) var ocupado = false
    @Published var aviso: String?

    #if canImport(GoogleHomeSDK)
    private var home: Home?
    private var configurado = false

    private func configurar() -> Bool {
        if configurado { return true }
        let info = Bundle.main.infoDictionary ?? [:]
        guard let cliente = info["GoogleHomeClientID"] as? String, !cliente.isEmpty, !cliente.hasPrefix("$("),
              let equipe = info["GoogleHomeTeamID"] as? String, !equipe.isEmpty, !equipe.hasPrefix("$("),
              let grupo = info["GoogleHomeAppGroup"] as? String, !grupo.isEmpty else { return false }
        Home.configure {
            $0.teamID = equipe
            $0.clientID = cliente
            $0.sharedAppGroup = grupo
        }
        configurado = true
        return true
    }

    /// Retoma a sessão anterior, se houver, ao abrir o app.
    func iniciar() async {
        guard configurar() else { return }
        if let h = await Home.restoreSession() {
            home = h
            conectada = true
            await reler()
        }
    }

    func conectar() async {
        guard configurar() else {
            aviso = "A ligação com o Google Home não está configurada neste aplicativo."
            return
        }
        ocupado = true
        defer { ocupado = false }
        do {
            home = try await Home.connect()
            conectada = true
            await reler()
            if lampadas.isEmpty && outrosAparelhos == 0 {
                aviso = "Conta conectada, mas nenhum aparelho foi encontrado. Os aparelhos precisam estar em um hub compatível com o Google Home."
            } else {
                aviso = "Google Home conectado."
            }
        } catch {
            aviso = "Não foi possível conectar ao Google Home. Tente de novo."
        }
        anunciar()
    }

    func reler() async {
        guard let home else { return }
        do {
            let todos = try await home.devices().list()
            var luzes: [LampadaGoogle] = []
            var outros = 0
            for d in todos {
                if let (_, ligada) = await tracoLigaDesliga(d) {
                    luzes.append(LampadaGoogle(id: d.id, nome: d.name, ligada: ligada))
                } else {
                    outros += 1
                }
            }
            lampadas = luzes.sorted { $0.nome.localizedCaseInsensitiveCompare($1.nome) == .orderedAscending }
            outrosAparelhos = outros
            AvisosCasa.conferir(fonte: "google", lampadas.map { Dispositivo(chave: "google-" + $0.id, nome: $0.nome, local: "Google Home", alcancavel: true) })
        } catch {
            aviso = "Não foi possível ler os aparelhos do Google Home."
        }
    }

    func alternar(_ lampada: LampadaGoogle) async {
        guard let home else { return }
        ocupado = true
        defer { ocupado = false }
        do {
            let todos = try await home.devices().list()
            guard let d = todos.first(where: { $0.id == lampada.id }),
                  let (traco, ligada) = await tracoLigaDesliga(d) else {
                aviso = "A lâmpada \(lampada.nome) não foi encontrada."
                anunciar()
                return
            }
            if ligada == true { try await traco.off() } else { try await traco.on() }
            await reler()
            let agora = lampadas.first(where: { $0.id == lampada.id })?.ligada
            aviso = "\(lampada.nome) \(agora == true ? "ligada" : "desligada")."
        } catch {
            aviso = "Não foi possível controlar \(lampada.nome). Confira se o hub do Google Home está ligado."
        }
        anunciar()
    }

    func sair() async {
        await home?.disconnect()
        home = nil
        conectada = false
        lampadas = []
        outrosAparelhos = 0
        aviso = "Google Home desconectado."
        anunciar()
    }

    /// Devolve o controle de ligar e desligar, e o estado atual, de qualquer tipo de lâmpada ou tomada.
    private func tracoLigaDesliga(_ d: HomeDevice) async -> (Matter.OnOffTrait, Bool?)? {
        var traco: Matter.OnOffTrait?
        if let t = await d.types.get(OnOffLightDeviceType.self) { traco = t.matterTraits.onOffTrait }
        else if let t = await d.types.get(DimmableLightDeviceType.self) { traco = t.matterTraits.onOffTrait }
        else if let t = await d.types.get(ColorTemperatureLightDeviceType.self) { traco = t.matterTraits.onOffTrait }
        else if let t = await d.types.get(ExtendedColorLightDeviceType.self) { traco = t.matterTraits.onOffTrait }
        guard let traco else { return nil }
        return (traco, traco.attributes.onOff)
    }
    #else
    func iniciar() async {}
    func conectar() async {}
    func reler() async {}
    func alternar(_ lampada: LampadaGoogle) async {}
    func sair() async {}
    #endif

    private func anunciar() {
        if let a = aviso { UIAccessibility.post(notification: .announcement, argument: a) }
    }
}

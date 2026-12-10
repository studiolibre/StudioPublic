import Foundation
import HomeKit

/// Um aparelho da casa, como o Jackbridge o mostra: nome, cômodo, o que ele faz e o estado atual.
struct Aparelho: Identifiable, Equatable {
    enum Tipo { case luz, televisao, aspirador, outro }

    let id: UUID
    let nome: String
    let comodo: String
    let tipo: Tipo
    let alcancavel: Bool
    let ligado: Bool?
    let brilho: Int?

    var rotuloDoTipo: String {
        switch tipo {
        case .luz: return "Luz"
        case .televisao: return "Televisão"
        case .aspirador: return "Robô aspirador"
        case .outro: return "Aparelho"
        }
    }
}

/// Lê e controla os aparelhos pela Apple Casa (HomeKit e Matter): o mesmo padrão para qualquer marca compatível.
/// Nada sai do aparelho do usuário: o Jackbridge conversa com a casa direto pelo iPhone.
@MainActor
final class Casa: NSObject, ObservableObject, HMHomeManagerDelegate {
    enum Situacao { case carregando, pronta, semPermissao, semCasa }

    @Published private(set) var situacao: Situacao = .carregando
    @Published private(set) var aparelhos: [Aparelho] = []
    @Published var aviso: String = ""

    private let gerente = HMHomeManager()
    private var porId: [UUID: HMAccessory] = [:]
    private var casa: HMHome? { gerente.primaryHome ?? gerente.homes.first }

    override init() {
        super.init()
        gerente.delegate = self
    }

    // MARK: Leitura

    nonisolated func homeManagerDidUpdateHomes(_ manager: HMHomeManager) {
        Task { @MainActor in self.atualizar() }
    }

    nonisolated func homeManager(_ manager: HMHomeManager, didUpdate status: HMHomeManagerAuthorizationStatus) {
        Task { @MainActor in self.atualizar() }
    }

    func atualizar() {
        let estado = gerente.authorizationStatus
        if estado.contains(.determined) && !estado.contains(.authorized) {
            situacao = .semPermissao
            aparelhos = []
            return
        }
        guard let casa = casa else {
            situacao = gerente.homes.isEmpty ? .semCasa : .carregando
            aparelhos = []
            return
        }
        porId = [:]
        var lista: [Aparelho] = []
        for acessorio in casa.accessories {
            porId[acessorio.uniqueIdentifier] = acessorio
            lista.append(Self.descrever(acessorio))
        }
        aparelhos = lista.sorted { ($0.comodo, $0.nome) < ($1.comodo, $1.nome) }
        situacao = .pronta
        AvisosCasa.conferir(aparelhos)
    }

    private static func caracteristica(_ a: HMAccessory, _ tipo: String) -> HMCharacteristic? {
        for servico in a.services {
            if let c = servico.characteristics.first(where: { $0.characteristicType == tipo }) { return c }
        }
        return nil
    }

    private static func descrever(_ a: HMAccessory) -> Aparelho {
        let tipos = Set(a.services.map { $0.serviceType })
        let tipo: Aparelho.Tipo
        if tipos.contains(HMServiceTypeLightbulb) { tipo = .luz }
        else if tipos.contains("000000D8-0000-1000-8000-0026BB765291") { tipo = .televisao }   // serviço de televisão do HomeKit
        else if a.category.categoryType == HMAccessoryCategoryTypeOther, a.name.lowercased().contains("aspirador") { tipo = .aspirador }
        else { tipo = .outro }
        let liga = caracteristica(a, HMCharacteristicTypePowerState) ?? caracteristica(a, HMCharacteristicTypeActive)
        let valorLiga = liga?.value as? Bool ?? ((liga?.value as? Int).map { $0 != 0 })
        let brilho = caracteristica(a, HMCharacteristicTypeBrightness)?.value as? Int
        return Aparelho(id: a.uniqueIdentifier, nome: a.name, comodo: a.room?.name ?? "Sem cômodo", tipo: tipo,
                        alcancavel: a.isReachable, ligado: valorLiga, brilho: brilho)
    }

    /// Lê o estado atual dos aparelhos (o iOS guarda o último valor; isto pede o valor novo).
    func reler() async {
        for acessorio in porId.values where acessorio.isReachable {
            for servico in acessorio.services {
                for c in servico.characteristics where c.properties.contains(HMCharacteristicPropertyReadable) {
                    _ = try? await c.readValue()
                }
            }
        }
        atualizar()
    }

    // MARK: Ações

    func ligar(_ aparelho: Aparelho, _ ligado: Bool) async {
        guard let a = porId[aparelho.id] else { return }
        guard let c = Self.caracteristica(a, HMCharacteristicTypePowerState) ?? Self.caracteristica(a, HMCharacteristicTypeActive) else {
            aviso = "\(aparelho.nome) não aceita ligar e desligar por aqui."
            return
        }
        await escrever(c, ligado ? (c.characteristicType == HMCharacteristicTypeActive ? 1 : true) : (c.characteristicType == HMCharacteristicTypeActive ? 0 : false), aparelho)
    }

    func definirBrilho(_ aparelho: Aparelho, _ valor: Int) async {
        guard let a = porId[aparelho.id], let c = Self.caracteristica(a, HMCharacteristicTypeBrightness) else { return }
        await escrever(c, valor, aparelho)
    }

    private func escrever(_ c: HMCharacteristic, _ valor: Any, _ aparelho: Aparelho) async {
        do {
            try await c.writeValue(valor)
            aviso = ""
            atualizar()
        } catch {
            aviso = "Não foi possível controlar \(aparelho.nome). Confira se ele está ligado na tomada e conectado à rede da casa."
        }
    }

    /// Abre o assistente da Apple para encontrar e adicionar aparelhos Matter ou HomeKit (código ou câmera, como na Apple Casa).
    /// Devolve verdadeiro quando a Apple Casa concluiu a adição; as telas de adicionar se fecham só nesse caso.
    @discardableResult
    func adicionarAparelho() async -> Bool {
        guard casa != nil else { aviso = "Crie uma casa no app Casa da Apple antes de adicionar aparelhos."; return false }
        do {
            _ = try await HMAccessorySetupManager().performAccessorySetup(using: HMAccessorySetupRequest())
            atualizar()
            return true
        } catch {
            aviso = "A adição do aparelho não foi concluída. Se quiser, tente de novo perto dele."
            return false
        }
    }
}

import SwiftUI
import UIKit

/// Ajustes de limpeza de aspiradores Xiaomi que falam miot (modo, sucção e água), lidos e gravados pela rede local.
struct AjustesLimpeza: Equatable {
    var modo: Int?
    var succao: Int?
    var agua: Int?
}

extension Xiaomi {
    static let modos: [(Int, String)] = [(0, "Aspirar"), (1, "Aspirar e passar pano"), (2, "Passar pano"), (3, "Aspirar e depois passar pano")]
    static let succoes: [(Int, String)] = [(0, "Silenciosa"), (1, "Básica"), (2, "Forte"), (3, "Máxima")]
    static let aguas: [(Int, String)] = [(0, "Pouca"), (1, "Média"), (2, "Muita")]

    enum Ajuste {
        case modo, succao, agua
        var ids: (siid: Int, piid: Int) { switch self { case .modo: return (2, 4); case .succao: return (2, 11); case .agua: return (7, 6) } }
        var nome: String { switch self { case .modo: return "Modo"; case .succao: return "Sucção"; case .agua: return "Água" } }
    }

    /// Lê os três ajustes; devolve nil quando o aparelho não os informa (modelo legado ou outro desenho miot).
    func lerAjustes(_ a: AspiradorXiaomi) async -> AjustesLimpeza? {
        guard a.protocolo != "legado" else { return nil }
        let pedidos: [[String: Any]] = [Ajuste.modo, .succao, .agua].map { ["did": "0", "siid": $0.ids.siid, "piid": $0.ids.piid] }
        guard let r = try? await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "get_properties", parametros: pedidos),
              let itens = r["result"] as? [[String: Any]] else { return nil }
        func valor(_ aj: Ajuste) -> Int? {
            itens.first { ($0["siid"] as? Int) == aj.ids.siid && ($0["piid"] as? Int) == aj.ids.piid && ($0["code"] as? Int) == 0 }?["value"] as? Int
        }
        let l = AjustesLimpeza(modo: valor(.modo), succao: valor(.succao), agua: valor(.agua))
        return (l.modo == nil && l.succao == nil && l.agua == nil) ? nil : l
    }

    /// Grava um ajuste e diz se o aspirador aceitou.
    func definir(_ aj: Ajuste, _ valor: Int, em a: AspiradorXiaomi) async -> Bool {
        do {
            let r = try await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "set_properties",
                                          parametros: [["did": "0", "siid": aj.ids.siid, "piid": aj.ids.piid, "value": valor]])
            if let itens = r["result"] as? [[String: Any]], let c = itens.first?["code"] as? Int, c != 0 { throw Miio.Falha.resposta("código \(c)") }
            return true
        } catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }
}

/// Listas suspensas de modo, sucção e água de um aspirador. Só aparece quando o aparelho informa esses ajustes.
struct AjustesDoAspirador: View {
    @EnvironmentObject var xiaomi: Xiaomi
    let aspirador: AspiradorXiaomi
    @State private var ajustes: AjustesLimpeza?
    @State private var carregou = false

    var body: some View {
        Group {
            if let aj = ajustes {
                Section("Ajustes da limpeza") {
                    if aj.modo != nil { seletor("Modo de limpeza", .modo, Xiaomi.modos, aj.modo) }
                    if aj.succao != nil { seletor("Potência de sucção", .succao, Xiaomi.succoes, aj.succao) }
                    if aj.agua != nil { seletor("Quantidade de água", .agua, Xiaomi.aguas, aj.agua) }
                }.grupoStudio()
            }
        }
        .task { if !carregou { carregou = true; ajustes = await xiaomi.lerAjustes(aspirador) } }
    }

    private func seletor(_ titulo: String, _ aj: Xiaomi.Ajuste, _ opcoes: [(Int, String)], _ atual: Int?) -> some View {
        Picker(titulo, selection: Binding(get: { atual ?? -1 }, set: { novo in
            Task {
                let antes = ajustes
                if let n = ajustes { ajustes = trocar(n, aj, novo) }
                if await xiaomi.definir(aj, novo, em: aspirador) {
                    UIAccessibility.post(notification: .announcement, argument: "\(titulo): \(opcoes.first { $0.0 == novo }?.1 ?? "")")
                } else { ajustes = antes }
            }
        })) {
            if atual == nil || !opcoes.contains(where: { $0.0 == atual }) { Text("Valor \(atual ?? 0)").tag(atual ?? -1) }
            ForEach(opcoes, id: \.0) { Text($0.1).tag($0.0) }
        }.pickerStyle(.menu).foregroundColor(Cor.texto)
    }

    private func trocar(_ a: AjustesLimpeza, _ aj: Xiaomi.Ajuste, _ v: Int) -> AjustesLimpeza {
        var n = a
        switch aj { case .modo: n.modo = v; case .succao: n.succao = v; case .agua: n.agua = v }
        return n
    }
}

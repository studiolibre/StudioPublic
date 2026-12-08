import SwiftUI

/// Nome personalizado de cada aparelho (Apple Casa, Google Home, televisão, aspirador), guardado no próprio iPhone.
/// O nome original continua sendo o do aparelho; o apelido só muda o que o Jackbridge mostra e fala.
final class Apelidos: ObservableObject {
    static let shared = Apelidos()
    private let chave = "apelidos_dos_aparelhos"
    @Published private(set) var mapa: [String: String]

    private init() { mapa = (UserDefaults.standard.dictionary(forKey: "apelidos_dos_aparelhos") as? [String: String]) ?? [:] }

    func nome(_ id: String, _ original: String) -> String { mapa[id] ?? original }

    /// Texto vazio volta ao nome original.
    func definir(_ id: String, _ texto: String) {
        let novo = texto.trimmingCharacters(in: .whitespacesAndNewlines)
        if novo.isEmpty { mapa.removeValue(forKey: id) } else { mapa[id] = novo }
        UserDefaults.standard.set(mapa, forKey: chave)
    }
}

private struct AlertaRenomear: ViewModifier {
    @ObservedObject private var apelidos = Apelidos.shared
    @Binding var aberto: Bool
    let id: String
    let original: String
    @State private var texto = ""

    func body(content: Content) -> some View {
        content
            .onChange(of: aberto) { if $0 { texto = apelidos.nome(id, original) } }
            .alert("Nome do aparelho", isPresented: $aberto) {
                TextField("Nome", text: $texto)
                Button("Salvar") { apelidos.definir(id, texto) }
                if apelidos.mapa[id] != nil { Button("Usar o nome original") { apelidos.definir(id, "") } }
                Button("Cancelar", role: .cancel) {}
            } message: { Text("Original: \(original). Deixe em branco para voltar ao nome original.") }
    }
}

private struct Renomeavel: ViewModifier {
    let id: String
    let original: String
    @State private var aberto = false

    func body(content: Content) -> some View {
        content
            .swipeActions(edge: .trailing) { Button("Renomear") { aberto = true }.tint(Cor.acento) }
            .accessibilityAction(named: "Renomear") { aberto = true }
            .modifier(AlertaRenomear(aberto: $aberto, id: id, original: original))
    }
}

/// Botão Renomear para telas sem linha de lista (por exemplo, a de um aspirador).
struct BotaoRenomear: View {
    let id: String
    let original: String
    @State private var aberto = false

    var body: some View {
        Button("Renomear") { aberto = true }.botaoStudio(.secundario).listRowBackground(Color.clear)
            .modifier(AlertaRenomear(aberto: $aberto, id: id, original: original))
    }
}

extension View {
    /// Linha de lista cujo aparelho pode ganhar nome personalizado (deslizar, ação do VoiceOver Renomear).
    func renomeavel(id: String, original: String) -> some View { modifier(Renomeavel(id: id, original: original)) }
}

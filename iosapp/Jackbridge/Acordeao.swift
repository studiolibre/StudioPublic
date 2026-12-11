import SwiftUI

/// Botão que abre e fecha o conteúdo logo abaixo, como o accordion do Android e da web. É só um botão: o leitor de tela diz o nome, o resumo e se está expandido ou recolhido, nunca como título. Dentro de uma lista, o conteúdo entra como linhas seguintes.
struct Acordeao<Conteudo: View>: View {
    let titulo: String
    var resumo: String = ""
    @Binding var aberto: Bool
    @ViewBuilder let conteudo: () -> Conteudo

    var body: some View {
        Group {
            Button { aberto.toggle() } label: {
                HStack {
                    Text(titulo).foregroundColor(Cor.texto)
                    Spacer()
                    if !resumo.isEmpty { Text(resumo).foregroundColor(Cor.suave) }
                    Image(systemName: aberto ? "chevron.up" : "chevron.down").foregroundColor(Cor.suave).accessibilityHidden(true)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(titulo)
            .accessibilityValue((resumo.isEmpty ? "" : resumo + ", ") + (aberto ? "expandido" : "recolhido"))
            .accessibilityRemoveTraits(.isHeader)
            .accessibilityAddTraits(.isButton)
            if aberto { conteudo() }
        }
    }
}

/// Accordion que guarda sozinho se está aberto.
struct AcordeaoSolto<Conteudo: View>: View {
    let titulo: String
    @State private var aberto = false
    @ViewBuilder let conteudo: () -> Conteudo

    init(_ titulo: String, @ViewBuilder conteudo: @escaping () -> Conteudo) {
        self.titulo = titulo
        self.conteudo = conteudo
    }

    var body: some View { Acordeao(titulo: titulo, aberto: $aberto, conteudo: conteudo) }
}

import SwiftUI
import UIKit

/// Um relatório do painel, em parágrafos que o leitor de tela percorre um a um.
struct RelatorioView: View {
    let chave: String
    let titulo: String
    @State private var relatorio: RelatorioApp?
    @State private var erro: String?
    @State private var carregando = false
    @State private var series: [SerieApp] = []
    @State private var noite: NoiteApp?

    var body: some View {
        List {
            if let erro = erro {
                Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio()
            }
            if let n = noite {
                // Resumo da última noite: valores reais (hora, tempo, vezes) e uma só classificação, sem porcentagem.
                Section("Última noite") {
                    ForEach(n.linhas, id: \.rotulo) { l in
                        LabeledContent(l.rotulo, value: l.valor).accessibilityElement(children: .combine)
                    }
                    if !n.motivos.isEmpty {
                        Text("O que pesou: " + n.motivos.joined(separator: "; ") + ".")
                    }
                }.grupoStudio()
            }
            ForEach(series, id: \.metrica) { s in
                Section { GraficoView(serie: s) }.grupoStudio()
            }
            if let r = relatorio {
                // Cada linha do relatório é um item próprio: respiro visual para quem enxerga e um elemento por vez para o leitor de tela.
                // O título da seção não se repete aqui: o seletor do topo já diz qual é.
                Section {
                    let linhas = paragrafos(r.texto)
                    ForEach(Array(linhas.enumerated()), id: \.offset) { i, p in
                        Text(p)
                            .fontWeight(i == 0 ? .semibold : .regular)
                            .textSelection(.enabled)
                            .listRowInsets(EdgeInsets(top: i == 0 ? 14 : 5, leading: 16, bottom: i == linhas.count - 1 ? 14 : 5, trailing: 16))
                            .listRowSeparator(.hidden)
                    }
                }.grupoStudio()
                Text("O Studio Health não substitui um profissional de saúde.").font(.footnote)
            } else if erro == nil {
                Text(carregando ? "Carregando." : "Puxe para atualizar.")
            }
        }.temaStudio()
        .environment(\.defaultMinListRowHeight, 1)
        .task { await carregar() }
        .refreshable { await carregar() }
    }

    private func paragrafos(_ texto: String) -> [String] {
        texto.components(separatedBy: "\n").map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
    }

    private func carregar() async {
        carregando = true
        defer { carregando = false }
        do {
            relatorio = try await Painel.buscar(chave)
            erro = nil
            // O gráfico vem depois do texto: a tela já é útil enquanto as séries chegam.
            series = await GraficosDaSecao.carregar(chave)
            if chave == "sono" { noite = try? await Painel.noiteDeSono() }
        } catch {
            let texto = (error as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Confira a internet e tente de novo."
            erro = texto
            anunciar(texto)
        }
    }
}

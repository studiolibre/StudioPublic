import SwiftUI
import UIKit

/// Tabela do mapa só em texto: faixas de 50 cm a partir da base, cada uma com os trechos de piso, obstáculo e sem informação, na ordem em que se percorrem.
struct TabelaDoMapaView: View {
    @ObservedObject var m: MapaDoAspirador
    @AppStorage("jackbridge.mapa.inverterFrente") private var inverter = false
    @AppStorage("jackbridge.mapa.inverterLados") private var espelhar = false
    @AppStorage("jackbridge.mapa.trocarClasses") private var trocar = false
    @AppStorage("jackbridge.mapa.tabelaPorColunas") private var porColunas = false
    @State private var copiado = false

    var body: some View {
        List {
            if let mapa = m.mapa, let g = TabelaDoMapa.grade(mapa, inverter: inverter, espelhar: espelhar, trocar: trocar) {
                let todas = TabelaDoMapa.faixas(g, porColunas: porColunas)
                let adiante = todas.filter { $0.indice >= 0 }
                let atras = todas.filter { $0.indice < 0 }.sorted { $0.indice > $1.indice }
                Section {
                    Picker("Percorrer o mapa", selection: $porColunas) {
                        Text("Faixas, da base para a frente").tag(false)
                        Text("Colunas, da base para a direita").tag(true)
                    }
                    Text(porColunas
                         ? "Cada coluna tem 50 cm de largura e vai de trás para a frente. O mapa é descrito para a direita da base e depois para a esquerda."
                         : "Cada faixa tem 50 cm de profundidade e vai da esquerda para a direita. O mapa é descrito para a frente da base e depois para trás.")
                        .foregroundColor(Cor.suave)
                    Text("Piso livre é o chão que o aspirador conhece; obstáculo é parede ou móvel. Os trechos têm a medida real, em centímetros ou metros. A orientação é a escolhida em Mapa e cômodos.").font(.footnote).foregroundColor(Cor.suave)
                }.grupoStudio()
                if !adiante.isEmpty {
                    Section(porColunas ? "À direita da base" : "À frente da base") {
                        ForEach(adiante) { f in linha(f, g) }
                    }.grupoStudio()
                }
                if !atras.isEmpty {
                    Section(porColunas ? "À esquerda da base" : "Atrás da base") {
                        ForEach(atras) { f in linha(f, g) }
                    }.grupoStudio()
                }
                Section {
                    Button(copiado ? "Copiado" : "Copiar a tabela") {
                        UIPasteboard.general.string = TabelaDoMapa.linhas(g, porColunas: porColunas).joined(separator: "\n"); copiado = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }.grupoStudio()
            } else if m.mapa != nil {
                Text("O mapa não tem a base de carga ou a grade de células, então não dá para montar a tabela. Leia o mapa de novo em Mapa e cômodos.").foregroundColor(Cor.suave)
            } else {
                Text("Leia o mapa em Mapa e cômodos e volte aqui.").foregroundColor(Cor.suave)
            }
        }
        .temaStudio()
        .navigationTitle("Tabela do mapa")
        .navigationBarTitleDisplayMode(.inline)
        .onChange(of: porColunas) { _ in copiado = false }
    }

    private func linha(_ f: FaixaDoMapa, _ g: GradeDaBase) -> some View {
        let t = TabelaDoMapa.texto(f, passo: g.passo)
        return VStack(alignment: .leading, spacing: 2) {
            Text(t.titulo).foregroundColor(Cor.texto)
            Text(t.detalhe).font(.footnote).foregroundColor(Cor.suave)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Dar nome a um objeto do mapa, no mesmo padrão dos aparelhos e dos cômodos: alerta com o campo do nome.
private struct AlertaNomeDoObjeto: ViewModifier {
    @Binding var objeto: ObjetoDoMapa?
    let salvar: (ObjetoDoMapa, String?) -> Void
    @State private var texto = ""

    private var aberto: Binding<Bool> { Binding(get: { objeto != nil }, set: { if !$0 { objeto = nil } }) }

    func body(content: Content) -> some View {
        content
            .onChange(of: objeto?.id) { _ in texto = objeto?.nome ?? "" }
            .alert("Nome do objeto", isPresented: aberto) {
                TextField("Nome", text: $texto)
                Button("Salvar") {
                    if let o = objeto { salvar(o, texto.trimmingCharacters(in: .whitespacesAndNewlines)) }
                }
                if objeto?.nome != nil {
                    Button("Usar o nome original") { if let o = objeto { salvar(o, nil) } }
                }
                Button("Cancelar", role: .cancel) {}
            } message: { Text("O nome fica guardado neste iPhone, por exemplo Sofá, Escada ou Mesa, e vale enquanto o mapa for o mesmo.") }
    }
}

/// Objetos do mapa: grupos de obstáculos com tamanho e posição em relação à base, que a pessoa pode nomear.
struct ObjetosDoMapaView: View {
    @ObservedObject var m: MapaDoAspirador
    @AppStorage("jackbridge.mapa.inverterFrente") private var inverter = false
    @AppStorage("jackbridge.mapa.inverterLados") private var espelhar = false
    @AppStorage("jackbridge.mapa.trocarClasses") private var trocar = false
    @State private var editando: ObjetoDoMapa?
    @State private var versao = 0
    @State private var copiado = false

    private func lista() -> [ObjetoDoMapa] {
        guard let mapa = m.mapa, let g = TabelaDoMapa.grade(mapa, inverter: inverter, espelhar: espelhar, trocar: trocar) else { return [] }
        return TabelaDoMapa.objetos(g, nomeados: ObjetosNomeados.ler(m.did, mapa: mapa.idDoMapa))
    }

    var body: some View {
        let objetos = lista()
        let moveis = objetos.filter { !$0.contorno }
        let contornos = objetos.filter { $0.contorno }
        List {
            if m.mapa == nil {
                Text("Leia o mapa em Mapa e cômodos e volte aqui.").foregroundColor(Cor.suave)
            } else if objetos.isEmpty {
                Text("Não há obstáculos conhecidos no mapa. O aspirador só marca o que o sensor dele alcança, como paredes e móveis grandes.").foregroundColor(Cor.suave)
            } else {
                Section {
                    Text("Cada item é um grupo de obstáculos ligados, da base para longe. Toque num item para dar um nome, como Sofá ou Escada. O aspirador pode não ver pés de móveis, tapetes ou o vão de uma escada.").foregroundColor(Cor.suave)
                }.grupoStudio()
                if !moveis.isEmpty {
                    Section("Objetos, do mais perto ao mais longe") { ForEach(moveis) { o in linha(o) } }.grupoStudio()
                }
                if !contornos.isEmpty {
                    Section("Contornos grandes") { ForEach(contornos) { o in linha(o) } }.grupoStudio()
                }
                Section {
                    Button(copiado ? "Copiado" : "Copiar a lista") {
                        UIPasteboard.general.string = objetos.map { ($0.nome ?? "Sem nome") + ". " + TabelaDoMapa.descricao($0) }.joined(separator: "\n"); copiado = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }.grupoStudio()
            }
        }
        .modifier(AlertaNomeDoObjeto(objeto: $editando) { o, nome in
            ObjetosNomeados.gravar(m.did, mapa: m.mapa?.idDoMapa ?? 0, x: o.x, y: o.y, nome: nome)
            versao += 1
            falar((nome ?? "").isEmpty ? "Nome removido." : "Nome guardado: \(nome ?? "").")
        })
        .temaStudio()
        .navigationTitle("Objetos do mapa")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func linha(_ o: ObjetoDoMapa) -> some View {
        Button { editando = o } label: {
            VStack(alignment: .leading, spacing: 2) {
                Text(o.nome ?? "Sem nome").foregroundColor(Cor.texto)
                Text(TabelaDoMapa.descricao(o)).font(.footnote).foregroundColor(Cor.suave)
            }
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityHint("Toque duas vezes para dar um nome.")
        .swipeActions(edge: .trailing) { Button("Renomear") { editando = o }.tint(Cor.acento) }
        .accessibilityAction(named: "Renomear") { editando = o }
    }
}

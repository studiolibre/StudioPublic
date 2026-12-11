import SwiftUI
import UIKit

/// Tabela do mapa em linhas e colunas de 50 cm, vista da base de carga: cada linha é uma distância à frente (ou atrás) e cada coluna uma distância à esquerda ou à direita. Cada célula diz se o chão é livre, se tem obstáculo ou se não há informação.
struct TabelaDoMapaSecao: View {
    @ObservedObject var m: MapaDoAspirador
    @AppStorage("jackbridge.mapa.inverterFrente") private var inverter = false
    @AppStorage("jackbridge.mapa.inverterLados") private var espelhar = false
    @AppStorage("jackbridge.mapa.trocarClasses") private var trocar = false
    @State private var copiado = false

    private let larguraCelula: CGFloat = 54
    private let larguraTitulo: CGFloat = 92

    var body: some View {
        DisclosureGroup("Tabela do mapa") {
            if let mapa = m.mapa, let g = TabelaDoMapa.grade(mapa, inverter: inverter, espelhar: espelhar, trocar: trocar), let t = TabelaDoMapa.tabela(g) {
                Text("Linhas: distância à frente da base, de cima para baixo. Colunas: da esquerda para a direita. Cada célula tem 50 cm.").foregroundColor(Cor.suave)
                ScrollView(.horizontal) {
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 2) {
                            Text("").frame(width: larguraTitulo)
                            ForEach(t.colunas, id: \.self) { c in
                                Text(TabelaDoMapa.cabecalhoColuna(c, t.passo)).font(.caption2).foregroundColor(Cor.suave).frame(width: larguraCelula)
                            }
                        }.accessibilityHidden(true)
                        ForEach(Array(t.linhas.enumerated()), id: \.offset) { i, k in
                            HStack(spacing: 2) {
                                Text(TabelaDoMapa.cabecalhoLinha(k, t.passo)).font(.caption2).foregroundColor(Cor.suave).frame(width: larguraTitulo, alignment: .leading).accessibilityHidden(true)
                                ForEach(Array(t.colunas.indices), id: \.self) { j in
                                    Text(TabelaDoMapa.celulaCurta(t, i, j))
                                        .font(.caption)
                                        .foregroundColor(t.valores[i][j] == 0 ? Cor.suave : Cor.texto)
                                        .frame(width: larguraCelula, height: 28)
                                        .background(t.valores[i][j] == 2 ? Cor.acento.opacity(0.25) : Color.clear)
                                        .border(Cor.suave.opacity(0.4), width: 0.5)
                                        .accessibilityLabel(TabelaDoMapa.celulaFalada(t, i, j))
                                }
                            }
                            .accessibilityElement(children: .contain)
                            .accessibilityLabel(TabelaDoMapa.faixaFalada(k, t.passo, frente: true))
                        }
                    }
                }
                Button(copiado ? "Copiado" : "Copiar a tabela") {
                    UIPasteboard.general.string = TabelaDoMapa.linhas(g).joined(separator: "\n"); copiado = true
                }.botaoStudio(.secundario).listRowBackground(Color.clear)
            } else {
                Text("O mapa não tem a base de carga ou a grade de células. Leia o mapa de novo.").foregroundColor(Cor.suave)
            }
        }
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

/// Objetos do mapa, dentro de Mapa e cômodos: grupos de obstáculos com tamanho e posição em relação à base, que a pessoa pode nomear.
struct ObjetosDoMapaSecao: View {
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
        DisclosureGroup("Objetos do mapa") {
            let objetos = lista()
            let moveis = objetos.filter { !$0.contorno }
            let contornos = objetos.filter { $0.contorno }
            if objetos.isEmpty {
                Text("Não há obstáculos conhecidos no mapa.").foregroundColor(Cor.suave)
            } else {
                Text("Grupos de obstáculos, do mais perto ao mais longe. Toque num para dar um nome, como Sofá ou Escada.").foregroundColor(Cor.suave)
                ForEach(moveis) { o in linha(o) }
                if !contornos.isEmpty {
                    Text("Contornos grandes").font(.headline).accessibilityAddTraits(.isHeader)
                    ForEach(contornos) { o in linha(o) }
                }
                Button(copiado ? "Copiado" : "Copiar a lista") {
                    UIPasteboard.general.string = objetos.map { ($0.nome ?? "Sem nome") + ". " + TabelaDoMapa.descricao($0) }.joined(separator: "\n"); copiado = true
                }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }
        }
        .modifier(AlertaNomeDoObjeto(objeto: $editando) { o, nome in
            ObjetosNomeados.gravar(m.did, mapa: m.mapa?.idDoMapa ?? 0, x: o.x, y: o.y, nome: nome)
            versao += 1
            falar((nome ?? "").isEmpty ? "Nome removido." : "Nome guardado: \(nome ?? "").")
        })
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

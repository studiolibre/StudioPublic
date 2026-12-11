import SwiftUI
import UIKit

/// Mapa e cômodos de um aspirador Xiaomi, só em texto: lista de cômodos com tamanho e posição em relação à base, e renomear.
struct MapaDoAspiradorView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    let aspirador: AspiradorXiaomi
    @StateObject private var m: MapaDoAspirador
    @AppStorage("jackbridge.mapa.inverter") private var inverter = false
    @AppStorage("jackbridge.mapa.espelhar") private var espelhar = false
    @State private var copiado = false

    init(aspirador: AspiradorXiaomi, xiaomi: Xiaomi) {
        self.aspirador = aspirador
        _m = StateObject(wrappedValue: MapaDoAspirador(aspirador, xiaomi))
    }

    var body: some View {
        List {
            Section {
                if !XiaomiNuvem.temSessao {
                    Text("Para ler o mapa, entre uma vez na conta Xiaomi. A senha não fica guardada.").foregroundColor(Cor.suave)
                    NavigationLink("Entrar na conta Xiaomi") { ContaXiaomiView() }
                } else {
                    Text("O aspirador envia o mapa à conta Xiaomi e o Jackbridge o lê aqui. Nada é alterado e o aspirador não se move. A leitura leva uns 10 segundos.").foregroundColor(Cor.suave)
                    Button(m.lendo ? "Lendo o mapa, aguarde" : (m.mapa == nil ? "Ler o mapa" : "Ler o mapa de novo")) { Task { await m.ler() } }
                        .botaoStudio(.principal).disabled(m.lendo).listRowBackground(Color.clear)
                }
                if !m.aviso.isEmpty { Text(m.aviso).foregroundColor(Cor.erro) }
            }.grupoStudio()
            if let mapa = m.mapa {
                Section("Cômodos") {
                    if mapa.comodos.isEmpty {
                        Text("O mapa não tem cômodos. Mapeie a casa pelo aspirador e leia de novo.").foregroundColor(Cor.suave)
                    }
                    ForEach(mapa.comodos) { c in
                        NavigationLink {
                            ComodoDoMapaView(m: m, comodoId: c.id)
                        } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(DescricaoDoMapa.nome(c, escolhidos: m.nomes)).foregroundColor(Cor.texto)
                                Text(DescricaoDoMapa.tamanho(c) + ". " + DescricaoDoMapa.posicao(c.centro.x, c.centro.y, mapa: mapa, inverter: inverter, espelhar: espelhar) + (DescricaoDoMapa.baseDentro(c, mapa) ? ". A base de carga está aqui." : "")).font(.footnote).foregroundColor(Cor.suave)
                            }
                        }
                        .accessibilityElement(children: .combine)
                    }
                }.grupoStudio()
                Section("Base e aspirador") {
                    if let b = mapa.base { Text("A base de carga fica no cômodo \(nomeDoComodoDa(b.x, b.y, mapa)).").foregroundColor(Cor.texto) }
                    if let a = mapa.atual { Text("O aspirador está \(DescricaoDoMapa.posicao(a.x, a.y, mapa: mapa, inverter: inverter, espelhar: espelhar)).").foregroundColor(Cor.texto) }
                    Button("Atualizar a posição") { Task { await m.ler() } }.botaoStudio(.secundario).disabled(m.lendo).listRowBackground(Color.clear)
                }.grupoStudio()
                Section("Orientação") {
                    Text("A frente é para onde a base aponta, para dentro do cômodo. Se as descrições vierem ao contrário do que você sente no local, ajuste aqui.").foregroundColor(Cor.suave)
                    Toggle("Inverter frente e atrás", isOn: $inverter)
                    Toggle("Inverter esquerda e direita", isOn: $espelhar)
                }.grupoStudio()
                Section {
                    Button(copiado ? "Copiado" : "Copiar descrição do mapa") {
                        UIPasteboard.general.string = DescricaoDoMapa.texto(mapa, escolhidos: m.nomes, inverter: inverter, espelhar: espelhar).joined(separator: "\n"); copiado = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Mapa e cômodos")
        .navigationBarTitleDisplayMode(.inline)
        .task { if XiaomiNuvem.temSessao && m.mapa == nil { await m.ler() } }
    }

    private func nomeDoComodoDa(_ x: Double, _ y: Double, _ mapa: MapaXiaomi) -> String {
        mapa.comodos.first { x >= $0.xMin && x <= $0.xMax && y >= $0.yMin && y <= $0.yMax }.map { DescricaoDoMapa.nome($0, escolhidos: m.nomes) } ?? "sem nome"
    }
}

/// Um cômodo: o que se sabe dele e o formulário para trocar o nome.
struct ComodoDoMapaView: View {
    @ObservedObject var m: MapaDoAspirador
    let comodoId: Int
    @AppStorage("jackbridge.mapa.inverter") private var inverter = false
    @AppStorage("jackbridge.mapa.espelhar") private var espelhar = false
    @State private var novoNome = ""
    @State private var confirmando = false
    @State private var trabalhando = false

    private var comodo: ComodoDoMapa? { m.mapa?.comodos.first { $0.id == comodoId } }

    var body: some View {
        List {
            if let c = comodo, let mapa = m.mapa {
                Section("Sobre o cômodo") {
                    Text("Tamanho: \(DescricaoDoMapa.tamanho(c)).").foregroundColor(Cor.texto)
                    Text("O centro fica a \(DescricaoDoMapa.posicao(c.centro.x, c.centro.y, mapa: mapa, inverter: inverter, espelhar: espelhar)).").foregroundColor(Cor.texto)
                    if DescricaoDoMapa.baseDentro(c, mapa) { Text("A base de carga está neste cômodo.").foregroundColor(Cor.texto) }
                    let v = DescricaoDoMapa.vizinhos(c, mapa).map { DescricaoDoMapa.nome($0, escolhidos: m.nomes) }
                    if !v.isEmpty { Text("Encosta em: \(v.joined(separator: ", ")).").foregroundColor(Cor.texto) }
                    if let a = mapa.atual, a.x >= c.xMin, a.x <= c.xMax, a.y >= c.yMin, a.y <= c.yMax { Text("O aspirador está neste cômodo.").foregroundColor(Cor.texto) }
                }.grupoStudio()
                Section("Renomear") {
                    TextField("Novo nome", text: $novoNome).textInputAutocapitalization(.sentences)
                    Button(trabalhando ? "Renomeando, aguarde" : "Renomear cômodo") { confirmando = true }
                        .botaoStudio(.principal).disabled(trabalhando || novoNome.trimmingCharacters(in: .whitespaces).isEmpty).listRowBackground(Color.clear)
                    if !m.resultado.isEmpty { Text(m.resultado).foregroundColor(Cor.texto).accessibilityAddTraits(.updatesFrequently) }
                }.grupoStudio()
            } else {
                Text("Este cômodo não está mais no mapa. Volte e leia o mapa de novo.").foregroundColor(Cor.suave)
            }
        }
        .temaStudio()
        .navigationTitle(comodo.map { DescricaoDoMapa.nome($0, escolhidos: m.nomes) } ?? "Cômodo")
        .navigationBarTitleDisplayMode(.inline)
        .confirmationDialog("Renomear o cômodo para \(novoNome.trimmingCharacters(in: .whitespaces))?", isPresented: $confirmando, titleVisibility: .visible) {
            Button("Renomear") {
                guard let c = comodo else { return }
                trabalhando = true
                Task { await m.renomear(c, para: novoNome); trabalhando = false; novoNome = "" }
            }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("O nome é guardado neste iPhone e enviado ao aspirador. Uma cópia do mapa fica guardada antes da troca. Nenhum outro dado do mapa muda.") }
    }
}

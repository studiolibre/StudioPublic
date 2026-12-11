import SwiftUI
import UIKit

/// Renomear cômodo no padrão do app (como os aparelhos): ação Renomear do VoiceOver, deslizar na linha e um alerta com o campo do nome.
private struct AlertaRenomearComodo: ViewModifier {
    @ObservedObject var m: MapaDoAspirador
    @Binding var comodo: ComodoDoMapa?
    @State private var texto = ""

    private var aberto: Binding<Bool> { Binding(get: { comodo != nil }, set: { if !$0 { comodo = nil } }) }

    func body(content: Content) -> some View {
        content
            .onChange(of: comodo) { novo in if let c = novo { texto = DescricaoDoMapa.nome(c, escolhidos: m.nomes) } }
            .alert("Nome do cômodo", isPresented: aberto) {
                TextField("Nome", text: $texto)
                Button("Salvar") {
                    if let c = comodo { let t = texto; Task { await m.renomear(c, para: t) } }
                }
                Button("Cancelar", role: .cancel) {}
            } message: { Text("O nome é guardado neste iPhone e enviado ao aspirador. Uma cópia do mapa fica guardada antes da troca.") }
    }
}

/// Mapa e cômodos de um aspirador Xiaomi, só em texto: lista de cômodos com tamanho e posição em relação à base, e renomear.
struct MapaDoAspiradorView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    let aspirador: AspiradorXiaomi
    @StateObject private var m: MapaDoAspirador
    @AppStorage("jackbridge.mapa.inverterFrente") private var inverter = false
    @AppStorage("jackbridge.mapa.inverterLados") private var espelhar = false
    @AppStorage("jackbridge.mapa.trocarClasses") private var trocar = false
    @AppStorage("jackbridge.mapa.avisarNaLimpeza") private var avisarNaLimpeza = true
    @State private var copiado = false
    @State private var renomeando: ComodoDoMapa?
    @State private var acompanhar = false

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
                    Text("O aspirador envia o mapa à conta Xiaomi e o Jackbridge o lê aqui. Ler não altera nada e o aspirador não se move. A leitura leva uns 10 segundos.").foregroundColor(Cor.suave)
                    Button(m.lendo ? "Lendo o mapa, aguarde" : (m.mapa == nil ? "Ler o mapa" : "Ler o mapa de novo")) { Task { await m.ler() } }
                        .botaoStudio(.principal).disabled(m.lendo).listRowBackground(Color.clear)
                }
                if !m.aviso.isEmpty { Text(m.aviso).foregroundColor(Cor.erro) }
                if !m.resultado.isEmpty { Text(m.resultado).foregroundColor(Cor.texto).accessibilityAddTraits(.updatesFrequently) }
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
                        .swipeActions(edge: .trailing) { Button("Renomear") { renomeando = c }.tint(Cor.acento) }
                        .accessibilityAction(named: "Renomear") { renomeando = c }
                    }
                }.grupoStudio()
                Section("Explorar o mapa") {
                    NavigationLink {
                        TabelaDoMapaView(m: m)
                    } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Tabela do mapa").foregroundColor(Cor.texto)
                            Text("Faixas de 50 cm a partir da base, com as medidas de piso, parede e obstáculos.").font(.footnote).foregroundColor(Cor.suave)
                        }
                    }.accessibilityElement(children: .combine)
                    NavigationLink {
                        ObjetosDoMapaView(m: m)
                    } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Objetos do mapa").foregroundColor(Cor.texto)
                            Text("Grupos de obstáculos com tamanho e posição, que você pode nomear, como Sofá ou Escada.").font(.footnote).foregroundColor(Cor.suave)
                        }
                    }.accessibilityElement(children: .combine)
                }.grupoStudio()
                Section("Áreas fora dos cômodos") {
                    let fora = DescricaoDoMapa.areasForaDosComodos(mapa)
                    if fora.isEmpty {
                        Text("O aspirador não conhece nenhuma área fora dos cômodos. Portas fechadas e cômodos pequenos, como um lavabo, só entram no mapa depois que ele passa por lá com a porta aberta.").foregroundColor(Cor.suave)
                    } else {
                        Text("Trechos que o aspirador conhece, mas não colocou em nenhum cômodo. Podem ser cômodos pequenos, como um lavabo, ou só paredes e móveis.").foregroundColor(Cor.suave)
                        ForEach(Array(fora.enumerated()), id: \.offset) { i, a in
                            Text("Trecho \(i + 1): " + DescricaoDoMapa.descricao(a, mapa, escolhidos: m.nomes, inverter: inverter, espelhar: espelhar)).foregroundColor(Cor.texto)
                        }
                    }
                }.grupoStudio()
                Section("Base e aspirador") {
                    if let b = mapa.base { Text("A base de carga fica no cômodo \(nomeDoComodoDa(b.x, b.y, mapa)).").foregroundColor(Cor.texto) }
                    if let a = mapa.atual {
                        let onde = m.comodoDoAspirador().map { "No cômodo \($0), " } ?? ""
                        Text("\(onde)o aspirador está \(DescricaoDoMapa.posicao(a.x, a.y, mapa: mapa, inverter: inverter, espelhar: espelhar)).").foregroundColor(Cor.texto).accessibilityAddTraits(.updatesFrequently)
                    }
                    Button("Atualizar a posição") { Task { await m.ler() } }.botaoStudio(.secundario).disabled(m.lendo || acompanhar).listRowBackground(Color.clear)
                    Toggle("Acompanhar a posição do aspirador", isOn: $acompanhar)
                    Text("Atualiza a cada poucos segundos e avisa quando o aspirador muda de cômodo. Para sozinho depois de 10 minutos ou ao sair desta tela.").font(.footnote).foregroundColor(Cor.suave)
                    Toggle("Avisar o cômodo durante a limpeza", isOn: $avisarNaLimpeza)
                    Text("Enquanto o aspirador limpa, a tela Aspiradores avisa por voz em que cômodo ele está, sem precisar abrir o mapa.").font(.footnote).foregroundColor(Cor.suave)
                }.grupoStudio()
                Section("Orientação e leitura") {
                    Text("A frente é a direção oposta à parede em que a base está encostada. Se as descrições vierem ao contrário do que você sente no local, ajuste aqui.").foregroundColor(Cor.suave)
                    Toggle("Inverter frente e atrás", isOn: $inverter)
                    Toggle("Inverter esquerda e direita", isOn: $espelhar)
                    Toggle("Trocar piso e obstáculo", isOn: $trocar)
                    Text("Use a última chave só se, na tabela do mapa, o que é parede aparecer como piso livre e o contrário.").font(.footnote).foregroundColor(Cor.suave)
                }.grupoStudio()
                Section {
                    Button(copiado ? "Copiado" : "Copiar descrição do mapa") {
                        UIPasteboard.general.string = DescricaoDoMapa.texto(mapa, escolhidos: m.nomes, inverter: inverter, espelhar: espelhar).joined(separator: "\n"); copiado = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }.grupoStudio()
            }
        }
        .modifier(AlertaRenomearComodo(m: m, comodo: $renomeando))
        .temaStudio()
        .navigationTitle("Mapa e cômodos")
        .navigationBarTitleDisplayMode(.inline)
        .task { m.limparResultado(); if XiaomiNuvem.temSessao && m.mapa == nil { await m.ler() } }
        .task(id: acompanhar) {
            guard acompanhar else { return }
            let fim = Date().addingTimeInterval(600)
            while !Task.isCancelled && Date() < fim {
                await m.ler(silencioso: true)
                try? await Task.sleep(nanoseconds: 4_000_000_000)
            }
            if !Task.isCancelled { acompanhar = false; falar("Acompanhamento da posição encerrado.") }
        }
    }

    private func nomeDoComodoDa(_ x: Double, _ y: Double, _ mapa: MapaXiaomi) -> String {
        DescricaoDoMapa.comodoEm(x, y, mapa).map { DescricaoDoMapa.nome($0, escolhidos: m.nomes) } ?? "sem nome"
    }
}

/// Um cômodo: o que se sabe dele e o botão Renomear, igual ao dos aparelhos.
struct ComodoDoMapaView: View {
    @ObservedObject var m: MapaDoAspirador
    let comodoId: Int
    @AppStorage("jackbridge.mapa.inverterFrente") private var inverter = false
    @AppStorage("jackbridge.mapa.inverterLados") private var espelhar = false
    @State private var renomeando: ComodoDoMapa?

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
                Section {
                    Button("Renomear") { renomeando = c }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    if !m.resultado.isEmpty { Text(m.resultado).foregroundColor(Cor.texto).accessibilityAddTraits(.updatesFrequently) }
                }.grupoStudio()
            } else {
                Text("Este cômodo não está mais no mapa. Volte e leia o mapa de novo.").foregroundColor(Cor.suave)
            }
        }
        .modifier(AlertaRenomearComodo(m: m, comodo: $renomeando))
        .temaStudio()
        .navigationTitle(comodo.map { DescricaoDoMapa.nome($0, escolhidos: m.nomes) } ?? "Cômodo")
        .navigationBarTitleDisplayMode(.inline)
        .task { m.limparResultado() }
    }
}

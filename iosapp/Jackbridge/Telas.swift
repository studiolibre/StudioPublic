import SwiftUI
import HomeKit

struct CasaView: View {
    @EnvironmentObject var casa: Casa

    var body: some View {
        NavigationStack {
            Group {
                switch casa.situacao {
                case .carregando:
                    ProgressView("Carregando a casa").frame(maxWidth: .infinity, maxHeight: .infinity)
                case .semPermissao:
                    Aviso(titulo: "Acesso à casa não permitido",
                          texto: "O Jackbridge precisa do acesso à Casa para mostrar e controlar os aparelhos. Permita em Ajustes do iPhone, Privacidade e Segurança, Casa.")
                case .semCasa:
                    Aviso(titulo: "Nenhuma casa encontrada",
                          texto: "Crie uma casa no app Casa da Apple. Depois, adicione aqui as lâmpadas, a televisão e o robô aspirador.",
                          acao: ("Adicionar aparelho", { Task { await casa.adicionarAparelho() } }))
                case .pronta:
                    Lista()
                }
            }
            .temaStudio()
            .navigationTitle("Jackbridge")
        }
    }
}

private struct Lista: View {
    @EnvironmentObject var casa: Casa

    private var comodos: [String] { Array(Set(casa.aparelhos.map { $0.comodo })).sorted() }

    var body: some View {
        List {
            if !casa.aviso.isEmpty {
                Text(casa.aviso).foregroundColor(Cor.erro).accessibilityAddTraits(.isStaticText)
                    .grupoStudio()
            }
            if casa.aparelhos.isEmpty {
                Section {
                    Text("A casa ainda não tem aparelhos. Use Adicionar aparelho para encontrar lâmpadas, televisões e aspiradores compatíveis com Matter ou Apple Casa.")
                        .foregroundColor(Cor.texto).grupoStudio()
                }
            }
            ForEach(comodos, id: \.self) { comodo in
                Section(comodo) {
                    ForEach(casa.aparelhos.filter { $0.comodo == comodo }) { aparelho in
                        LinhaDeAparelho(aparelho: aparelho)
                    }.grupoStudio()
                }
            }
            Section {
                Button("Adicionar aparelho") { Task { await casa.adicionarAparelho() } }.botaoStudio(.principal)
                    .listRowBackground(Color.clear)
            }
        }
        .temaStudio()
        .refreshable { await casa.reler() }
        .task { await casa.reler() }
    }
}

private struct LinhaDeAparelho: View {
    @EnvironmentObject var casa: Casa
    let aparelho: Aparelho
    @State private var brilho: Double = 0

    private var estado: String {
        if !aparelho.alcancavel { return "sem conexão" }
        guard let l = aparelho.ligado else { return "estado desconhecido" }
        return l ? "ligado" : "desligado"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if aparelho.ligado != nil {
                Toggle(isOn: Binding(get: { aparelho.ligado ?? false }, set: { novo in Task { await casa.ligar(aparelho, novo) } })) {
                    VStack(alignment: .leading) {
                        Text(aparelho.nome).foregroundColor(Cor.texto)
                        Text("\(aparelho.rotuloDoTipo), \(estado)").font(.footnote).foregroundColor(Cor.suave)
                    }
                }
                .disabled(!aparelho.alcancavel)
            } else {
                VStack(alignment: .leading) {
                    Text(aparelho.nome).foregroundColor(Cor.texto)
                    Text("\(aparelho.rotuloDoTipo), \(estado)").font(.footnote).foregroundColor(Cor.suave)
                }
                .accessibilityElement(children: .combine)
            }
            if let atual = aparelho.brilho, aparelho.alcancavel {
                HStack {
                    Text("Brilho").foregroundColor(Cor.suave)
                    Slider(value: $brilho, in: 0...100, step: 5) { editando in
                        if !editando { Task { await casa.definirBrilho(aparelho, Int(brilho)) } }
                    }
                    .accessibilityLabel("Brilho de \(aparelho.nome)")
                    .accessibilityValue("\(Int(brilho)) por cento")
                }
                .onAppear { brilho = Double(atual) }
            }
        }
    }
}

private struct Aviso: View {
    let titulo: String
    let texto: String
    var acao: (String, () -> Void)? = nil

    var body: some View {
        VStack(spacing: 16) {
            Text(titulo).font(.title3.weight(.semibold)).foregroundColor(Cor.texto)
            Text(texto).multilineTextAlignment(.center).foregroundColor(Cor.suave)
            if let (rotulo, fazer) = acao {
                Button(rotulo, action: fazer).botaoStudio(.principal)
            }
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .accessibilityElement(children: .contain)
    }
}

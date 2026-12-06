import SwiftUI
import HomeKit

struct CasaView: View {
    @EnvironmentObject var casa: Casa

    var body: some View {
        TabView {
            NavigationStack {
                Lista()
                    .temaStudio()
                    .navigationTitle("Aparelhos")
                    .toolbar { ToolbarItem(placement: .navigationBarTrailing) { NavigationLink("Ajustes") { AjustesView() } } }
            }
            .tabItem { Label("Aparelhos", systemImage: "house") }
            NavigationStack {
                AdicionarView()
                    .temaStudio()
                    .navigationTitle("Adicionar")
            }
            .tabItem { Label("Adicionar", systemImage: "plus.circle") }
        }
    }
}

/// Adicionar: um lugar só para todo tipo de aparelho. Cada fonte (rede local, Apple Casa, e as futuras) entra aqui.
struct AdicionarView: View {
    @EnvironmentObject var casa: Casa

    var body: some View {
        List {
            Section("Escolha o tipo de aparelho") {
                NavigationLink("Lâmpada Wi-Fi (conta do Jackbridge)") { AdicionarLampadaTuyaView() }
                NavigationLink("Lâmpada por atalho") { AdicionarAtalhoView(tipo: TipoDeAtalho.luz).temaStudio().navigationTitle("Adicionar lâmpada") }
                NavigationLink("Aspirador") { AdicionarAtalhoView(tipo: TipoDeAtalho.aspirador).temaStudio().navigationTitle("Adicionar aspirador") }
                NavigationLink("Televisão") { AdicionarTVView() }
                Button("Aparelho da Apple Casa (Matter e HomeKit)") { Task { await casa.adicionarAparelho() } }
            }.grupoStudio()
        }
    }
}

struct AjustesView: View {
    var body: some View {
        List {
            Section("Ajuda") {
                Text("O Jackbridge controla aparelhos da casa em um só lugar. Hoje ele trabalha com aparelhos da Apple Casa (Matter e HomeKit), com televisões Samsung pela rede Wi-Fi e, para lâmpadas e aspiradores, com atalhos do app Atalhos da Apple. Outros tipos e marcas serão acrescentados; quando um aparelho não for compatível, o app avisa.")
                    .foregroundColor(Cor.texto)
                Text("Se um aparelho não aparece, confira se ele está ligado, na mesma rede Wi-Fi do iPhone, e se o acesso à rede local está permitido em Ajustes do iPhone, Jackbridge.")
                    .foregroundColor(Cor.suave)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Ajustes")
    }
}

private struct Lista: View {
    @EnvironmentObject var casa: Casa
    @EnvironmentObject var tv: Televisao

    private var comodos: [String] { Array(Set(casa.aparelhos.map { $0.comodo })).sorted() }

    var body: some View {
        List {
            if !casa.aviso.isEmpty {
                Text(casa.aviso).foregroundColor(Cor.erro).accessibilityAddTraits(.isStaticText)
                    .grupoStudio()
            }
            Section("Televisão") {
                if let d = tv.dados {
                    NavigationLink {
                        ControleTVView()
                    } label: {
                        VStack(alignment: .leading) {
                            Text(d.nome).foregroundColor(Cor.texto)
                            Text("Televisão, \(tv.ligada == nil ? "estado desconhecido" : (tv.ligada == true ? "ligada" : "desligada"))")
                                .font(.footnote).foregroundColor(Cor.suave)
                        }
                    }
                    if !tv.pareada {
                        NavigationLink("Concluir a conexão com a TV") { AdicionarTVView() }
                    }
                } else {
                    Text("Nenhuma televisão adicionada. Use a aba Adicionar.").foregroundColor(Cor.suave)
                }
            }.grupoStudio()
            switch casa.situacao {
            case .semPermissao:
                Section("Apple Casa") {
                    Text("Para mostrar os aparelhos da Apple Casa, permita o acesso em Ajustes do iPhone, Privacidade e Segurança, Casa.")
                        .foregroundColor(Cor.suave)
                }.grupoStudio()
            case .semCasa:
                Section("Apple Casa") {
                    Text("Nenhuma casa foi encontrada na Apple Casa. Crie uma no app Casa para usar aparelhos Matter e HomeKit aqui.")
                        .foregroundColor(Cor.suave)
                }.grupoStudio()
            default:
                if casa.aparelhos.isEmpty && casa.situacao == .pronta {
                    Section("Apple Casa") {
                        Text("A Apple Casa ainda não tem aparelhos. Use a aba Adicionar para aparelhos compatíveis com Matter ou HomeKit.")
                            .foregroundColor(Cor.suave)
                    }.grupoStudio()
                }
            }
            SecaoDeLampadasTuya()
            SecaoDeAtalhos()
            ForEach(comodos, id: \.self) { comodo in
                Section(comodo) {
                    ForEach(casa.aparelhos.filter { $0.comodo == comodo }) { aparelho in
                        LinhaDeAparelho(aparelho: aparelho)
                    }.grupoStudio()
                }
            }
        }
        .temaStudio()
        .refreshable { await casa.reler(); await tv.atualizarEstado() }
        .task { await casa.reler(); await tv.atualizarEstado() }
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

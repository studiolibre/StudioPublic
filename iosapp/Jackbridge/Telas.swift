import SwiftUI
import HomeKit

struct CasaView: View {
    var body: some View {
        TabView {
            NavigationStack { PaginaLampadas() }.tabItem { Label("Lâmpadas", systemImage: "lightbulb") }
            NavigationStack { PaginaTelevisao() }.tabItem { Label("Televisão", systemImage: "tv") }
            NavigationStack { PaginaAspiradores() }
                .tabItem { Label("Aspiradores", systemImage: "fan") }
            NavigationStack { PaginaDaCasa(tipo: .outro, titulo: "Outros", vazio: "Nenhum outro aparelho na Apple Casa. Toque em Adicionar para parear um aparelho compatível com Matter ou HomeKit.") }
                .tabItem { Label("Outros", systemImage: "house") }
        }
    }
}

/// Topo de toda aba: Conta à esquerda; Adicionar e Ajustes à direita (nessa ordem de leitura: Conta, Adicionar, Ajustes).
private struct BarraDoTopo<Adicionar: View>: ToolbarContent {
    let adicionar: Adicionar
    init(@ViewBuilder adicionar: () -> Adicionar) { self.adicionar = adicionar() }

    var body: some ToolbarContent {
        ToolbarItem(placement: .navigationBarLeading) { NavigationLink("Conta") { ContaView() } }
        ToolbarItemGroup(placement: .navigationBarTrailing) {
            adicionar
            NavigationLink("Ajustes") { AjustesView() }
        }
    }
}

/// Conta: onde ficam as ligações do Jackbridge com as casas e as contas dos aparelhos.
private struct ContaView: View {
    @EnvironmentObject var casa: Casa
    @EnvironmentObject var tuya: Tuya

    private var estadoCasa: String {
        switch casa.situacao {
        case .pronta: return "Conectada. \(casa.aparelhos.count == 1 ? "1 aparelho" : "\(casa.aparelhos.count) aparelhos")."
        case .carregando: return "Carregando."
        case .semPermissao: return "Sem permissão. Permita o acesso em Ajustes do iPhone, Privacidade e Segurança, Casa."
        case .semCasa: return "Nenhuma casa encontrada. Crie uma no app Casa da Apple."
        }
    }

    var body: some View {
        List {
            Section {
                NavigationLink("Novidades") { NovidadesView() }
            }.grupoStudio()
            Section("Apple Casa") {
                Text(estadoCasa).foregroundColor(Cor.texto)
                if casa.situacao == .semPermissao {
                    Button("Abrir Ajustes do iPhone") {
                        if let u = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(u) }
                    }.botaoStudio(.secundario)
                }
            }.grupoStudio()
            Section("Aparelhos Wi-Fi do Jackbridge") {
                if tuya.logado {
                    Text("Conectada: \(tuya.email)").foregroundColor(Cor.texto)
                    Button("Sair da conta dos aparelhos") { tuya.sair() }.botaoStudio(.secundario)
                } else {
                    Text("Não conectada.").foregroundColor(Cor.suave)
                    EscolhaDeContaTuya()
                }
            }.grupoStudio()
            SecaoXiaomiNaConta()
            SecaoGoogleNaConta()
        }
        .temaStudio()
        .navigationTitle("Conta")
    }
}

/// Avisos e estado da Apple Casa, mostrados em toda categoria que depende dela.
private struct EstadoDaCasa: View {
    @EnvironmentObject var casa: Casa

    var body: some View {
        if !casa.aviso.isEmpty {
            Section { Text(casa.aviso).foregroundColor(Cor.erro).accessibilityAddTraits(.isStaticText) }.grupoStudio()
        }
        switch casa.situacao {
        case .semPermissao:
            Section("Apple Casa") {
                Text("Para mostrar os aparelhos da Apple Casa, permita o acesso em Ajustes do iPhone, Privacidade e Segurança, Casa.").foregroundColor(Cor.suave)
            }.grupoStudio()
        case .semCasa:
            Section("Apple Casa") {
                Text("Nenhuma casa foi encontrada na Apple Casa. Crie uma no app Casa para usar aparelhos Matter e HomeKit aqui.").foregroundColor(Cor.suave)
            }.grupoStudio()
        default: EmptyView()
        }
    }
}

/// Aparelhos da Apple Casa de um tipo, agrupados por cômodo.
private struct AparelhosDaCasa: View {
    @EnvironmentObject var casa: Casa
    let tipo: Aparelho.Tipo
    var vazio: String? = nil

    private var lista: [Aparelho] { casa.aparelhos.filter { $0.tipo == tipo } }
    private var comodos: [String] { Array(Set(lista.map { $0.comodo })).sorted() }

    var body: some View {
        ForEach(comodos, id: \.self) { comodo in
            Section(comodo) {
                ForEach(lista.filter { $0.comodo == comodo }) { LinhaDeAparelho(aparelho: $0) }
            }.grupoStudio()
        }
        if let vazio, lista.isEmpty, casa.situacao == .pronta {
            Section { Text(vazio).foregroundColor(Cor.suave) }.grupoStudio()
        }
    }
}

/// Uma categoria alimentada só pela Apple Casa (aspiradores e demais aparelhos).
private struct PaginaDaCasa: View {
    @EnvironmentObject var casa: Casa
    let tipo: Aparelho.Tipo
    let titulo: String
    let vazio: String

    var body: some View {
        List {
            EstadoDaCasa()
            AparelhosDaCasa(tipo: tipo, vazio: vazio)
        }
        .temaStudio()
        .navigationTitle(titulo)
        .toolbar {
            BarraDoTopo { Button("Adicionar") { Task { await casa.adicionarAparelho() } } }
        }
        .refreshable { await casa.reler() }
        .task { await casa.reler() }
    }
}

/// Aspiradores: os Xiaomi controlados pela rede Wi-Fi e os da Apple Casa.
private struct PaginaAspiradores: View {
    @EnvironmentObject var casa: Casa
    @EnvironmentObject var xiaomi: Xiaomi

    var body: some View {
        List {
            EstadoDaCasa()
            SecaoDeAspiradoresXiaomi()
            AparelhosDaCasa(tipo: .aspirador)
            if xiaomi.aspiradores.isEmpty && !casa.aparelhos.contains(where: { $0.tipo == .aspirador }) && casa.situacao == .pronta {
                Section { Text("Nenhum aspirador adicionado. Toque em Adicionar para escolher como.").foregroundColor(Cor.suave) }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Aspiradores")
        .toolbar {
            BarraDoTopo { NavigationLink("Adicionar") { AdicionarAspiradorView() } }
        }
        .refreshable { await casa.reler() }
        .task { await casa.reler() }
    }
}

/// Escolha de como adicionar um aspirador.
private struct AdicionarAspiradorView: View {
    @EnvironmentObject var casa: Casa

    var body: some View {
        List {
            Section("Escolha como adicionar") {
                NavigationLink("Aspirador Xiaomi (rede Wi-Fi)") { AdicionarAspiradorXiaomiView() }
                Button("Aspirador da Apple Casa (Matter e HomeKit)") { Task { await casa.adicionarAparelho() } }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Adicionar aspirador")
    }
}

/// Lâmpadas: as pareadas pela conta do Jackbridge e as da Apple Casa.
private struct PaginaLampadas: View {
    @EnvironmentObject var casa: Casa
    @EnvironmentObject var google: GoogleCasa

    var body: some View {
        List {
            EstadoDaCasa()
            SecaoDeLampadasTuya()
            SecaoDeLampadasGoogle()
            AparelhosDaCasa(tipo: .luz)
        }
        .temaStudio()
        .navigationTitle("Lâmpadas")
        .toolbar {
            BarraDoTopo { NavigationLink("Adicionar") { AdicionarLampadaView() } }
        }
        .refreshable { await casa.reler(); await google.reler() }
        .task { await casa.reler() }
    }
}

/// Escolha de como adicionar uma lâmpada.
private struct AdicionarLampadaView: View {
    @EnvironmentObject var casa: Casa

    var body: some View {
        List {
            Section("Escolha como adicionar") {
                NavigationLink("Lâmpada Wi-Fi (conta do Jackbridge)") { AdicionarLampadaTuyaView() }
                Button("Lâmpada da Apple Casa (Matter e HomeKit)") { Task { await casa.adicionarAparelho() } }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Adicionar lâmpada")
    }
}

private struct PaginaTelevisao: View {
    @EnvironmentObject var tv: Televisao

    var body: some View {
        List {
            Section {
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
                    Text("Nenhuma televisão adicionada. Toque em Adicionar para procurar uma na rede.").foregroundColor(Cor.suave)
                }
            }.grupoStudio()
            AparelhosDaCasa(tipo: .televisao)
        }
        .temaStudio()
        .navigationTitle("Televisão")
        .toolbar {
            BarraDoTopo { NavigationLink("Adicionar") { AdicionarTVView() } }
        }
        .refreshable { await tv.atualizarEstado() }
        .task { await tv.atualizarEstado() }
    }
}

struct AjustesView: View {
    var body: some View {
        List {
            Section("Ajuda") {
                Text("O Jackbridge controla aparelhos da casa em um só lugar. Hoje ele trabalha com aparelhos da Apple Casa (Matter e HomeKit), com televisões Samsung e aspiradores Xiaomi pela rede Wi-Fi e com lâmpadas Wi-Fi pareadas pelo próprio app. Outros tipos e marcas serão acrescentados; quando um aparelho não for compatível, o app avisa.")
                    .foregroundColor(Cor.texto)
                Text("Se um aparelho não aparece, confira se ele está ligado, na mesma rede Wi-Fi do iPhone, e se o acesso à rede local está permitido em Ajustes do iPhone, Jackbridge.")
                    .foregroundColor(Cor.suave)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Ajustes")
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

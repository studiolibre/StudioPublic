import SwiftUI
import HomeKit

/// Fecha a tela de adicionar e volta à aba principal do aparelho; nil quando a tela não foi aberta por "Adicionar".
private struct FecharAdicaoKey: EnvironmentKey { static let defaultValue: (() -> Void)? = nil }
extension EnvironmentValues {
    var fecharAdicao: (() -> Void)? {
        get { self[FecharAdicaoKey.self] }
        set { self[FecharAdicaoKey.self] = newValue }
    }
}

struct CasaView: View {
    @ObservedObject private var destino = DestinoCasa.compartilhado

    var body: some View {
        TabView(selection: $destino.aba) {
            NavigationStack { PaginaLampadas() }.tabItem { Label("Lâmpadas", systemImage: "lightbulb") }.tag(0)
            NavigationStack { PaginaTelevisao() }.tabItem { Label("Televisão", systemImage: "tv") }.tag(1)
            NavigationStack { PaginaAspiradores() }
                .tabItem { Label("Aspiradores", systemImage: "fan") }.tag(2)
            NavigationStack { PaginaDaCasa(tipo: .outro, titulo: "Outros", vazio: "Nenhum outro aparelho conectado.") }
                .tabItem { Label("Outros", systemImage: "house") }.tag(3)
        }
    }
}

/// Topo de toda aba: Conta à esquerda e Adicionar à direita.
private struct BarraDoTopo<Adicionar: View>: ToolbarContent {
    let adicionar: Adicionar
    init(@ViewBuilder adicionar: () -> Adicionar) { self.adicionar = adicionar() }

    var body: some ToolbarContent {
        ToolbarItem(placement: .navigationBarLeading) { NavigationLink("Conta") { ContaView() } }
        ToolbarItem(placement: .navigationBarTrailing) { adicionar }
    }
}

/// Conta: quem é a pessoa; Notificações, Perfil, Novidades, Ajustes (as ligações com as casas e as contas dos aparelhos) e Ajuda.
private struct ContaView: View {
    @EnvironmentObject var sessao: SessaoStudio
    @State private var confirmando = false
    @State private var tentando = false
    @State private var resultado = ""

    private var identificada: Bool { !(sessao.conta?.nome.isEmpty ?? true) || !(sessao.conta?.email.isEmpty ?? true) }

    var body: some View {
        List {
            if sessao.semServidor {
                Section("Servidor") {
                    Text("O servidor da conta não respondeu. O controle da casa continua funcionando; perfil, notificações e ajuda voltam quando ele responder.")
                    Button(tentando ? "Tentando, aguarde" : "Tentar de novo") {
                        Task {
                            tentando = true; resultado = ""
                            falar("Tentando de novo, aguarde.")
                            let ok = await sessao.atualizarConta()
                            tentando = false
                            resultado = ok ? "Conectado ao servidor." : (sessao.semServidor ? "O servidor ainda não respondeu. Tente de novo em alguns minutos." : "A sessão terminou. Entre de novo.")
                            falar(resultado)
                        }
                    }.botaoStudio(.principal).disabled(tentando)
                    if !resultado.isEmpty { Text(resultado).foregroundColor(Cor.suave) }
                }.grupoStudio()
            }
            if identificada, let c = sessao.conta {
                Section("Conectado como") {
                    if !c.nome.isEmpty { Text(c.nome) }
                    if !c.email.isEmpty { Text(c.email).foregroundColor(Cor.suave) }
                    Text("Papel: \(c.papel == "dono" ? "Dono" : "Convidado")").foregroundColor(Cor.suave)
                }.grupoStudio()
            } else if !sessao.temToken {
                Section("Conta") {
                    Text("Você está usando o Jackbridge sem entrar. Entre para ter perfil, notificações e ajuda.").foregroundColor(Cor.suave)
                    Button("Entrar") { Task { await sessao.sairDoModoSemConta() } }.botaoStudio(.principal)
                }.grupoStudio()
            }
            Section {
                NavigationLink("Notificações") { NotificacoesView() }
                NavigationLink("Perfil") { PerfilView() }
                NavigationLink("Novidades") { NovidadesView() }
                NavigationLink("Ajustes") { AjustesView() }
                NavigationLink("Ajuda") { AjudaView() }
            }.grupoStudio()
            if sessao.temToken {
                Section("Este aparelho") {
                    Button("Sair deste aparelho") { confirmando = true }.botaoStudio(.destrutivo)
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Conta")
        .confirmationDialog("Sair deste aparelho?", isPresented: $confirmando, titleVisibility: .visible) {
            Button("Sair", role: .destructive) { Task { await sessao.sair() } }
            Button("Cancelar", role: .cancel) {}
        } message: {
            Text("Para voltar, será preciso entrar de novo.")
        }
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
            if tipo == .outro {
                Section { NavigationLink("Procurar aparelhos da casa") { ProcurarAparelhosView() } }.grupoStudio()
            }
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
    @State private var adicionando = false

    var body: some View {
        List {
            EstadoDaCasa()
            SecaoDeAspiradoresXiaomi()
            AparelhosDaCasa(tipo: .aspirador)
            if xiaomi.aspiradores.isEmpty && !casa.aparelhos.contains(where: { $0.tipo == .aspirador }) && casa.situacao == .pronta {
                Section { Text("Nenhum aspirador conectado.").foregroundColor(Cor.suave) }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Aspiradores")
        .toolbar {
            BarraDoTopo { Button("Adicionar") { adicionando = true } }
        }
        .navigationDestination(isPresented: $adicionando) { AdicionarAspiradorView().environment(\.fecharAdicao, { adicionando = false }) }
        .refreshable { await casa.reler() }
        .task { await casa.reler() }
    }
}

/// Escolha de como adicionar um aspirador.
private struct AdicionarAspiradorView: View {
    @EnvironmentObject var casa: Casa
    @Environment(\.fecharAdicao) private var fechar

    var body: some View {
        List {
            Section("Escolha como adicionar") {
                NavigationLink("Aspirador Xiaomi (rede Wi-Fi)") { AdicionarAspiradorXiaomiView() }
                Button("Aspirador da Apple Casa (Matter e HomeKit)") { Task { if await casa.adicionarAparelho() { fechar?() } } }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Adicionar aspirador")
    }
}

/// Lâmpadas: as pareadas pela conta do Jackbridge e as da Apple Casa.
private struct PaginaLampadas: View {
    @EnvironmentObject var tuya: Tuya
    @EnvironmentObject var casa: Casa
    @EnvironmentObject var google: GoogleCasa
    @State private var adicionando = false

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
            BarraDoTopo { Button("Adicionar") { adicionando = true } }
        }
        .navigationDestination(isPresented: $adicionando) { AdicionarLampadaView().environment(\.fecharAdicao, { adicionando = false }) }
        .refreshable { tuya.sincronizarEstados(); await casa.reler(); await google.reler() }
        .task { tuya.sincronizarEstados(); await casa.reler() }
    }
}

/// Escolha de como adicionar uma lâmpada.
private struct AdicionarLampadaView: View {
    @EnvironmentObject var casa: Casa
    @Environment(\.fecharAdicao) private var fechar
    @State private var pareando = false

    var body: some View {
        List {
            Section {
                Button("Lâmpada Wi-Fi (conta do Jackbridge)") { pareando = true }
                Button("Lâmpada da Apple Casa (Matter e HomeKit)") { Task { if await casa.adicionarAparelho() { fechar?() } } }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Adicionar lâmpada")
        .navigationDestination(isPresented: $pareando) {
            // Ao achar a lâmpada, fecha as duas telas em sequência e volta à lista de lâmpadas.
            AdicionarLampadaTuyaView().environment(\.fecharAdicao, {
                pareando = false
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) { fechar?() }
            })
        }
    }
}

private struct PaginaTelevisao: View {
    @EnvironmentObject var tv: Televisao
    @ObservedObject private var apelidos = Apelidos.shared
    @State private var adicionando = false

    var body: some View {
        List {
            Section {
                if let d = tv.dados {
                    NavigationLink {
                        ControleTVView()
                    } label: {
                        VStack(alignment: .leading) {
                            Text(apelidos.nome("tv-" + d.ip, d.nome)).foregroundColor(Cor.texto)
                            Text("Televisão, \(tv.ligada == nil ? "estado desconhecido" : (tv.ligada == true ? "ligada" : "desligada"))")
                                .font(.footnote).foregroundColor(Cor.suave)
                        }
                    }
                    .renomeavel(id: "tv-" + d.ip, original: d.nome)
                    if !tv.pareada {
                        NavigationLink("Concluir a conexão com a TV") { AdicionarTVView() }
                    }
                } else {
                    Text("Nenhuma televisão conectada.").foregroundColor(Cor.suave)
                }
            }.grupoStudio()
            AparelhosDaCasa(tipo: .televisao)
        }
        .temaStudio()
        .navigationTitle("Televisão")
        .toolbar {
            BarraDoTopo { Button("Adicionar") { adicionando = true } }
        }
        .navigationDestination(isPresented: $adicionando) { AdicionarTVView().environment(\.fecharAdicao, { adicionando = false }) }
        .refreshable { await tv.atualizarEstado() }
        .task { await tv.atualizarEstado() }
    }
}

/// Ajustes: as ligações do Jackbridge com as casas e as contas dos aparelhos.
struct AjustesView: View {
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
        .navigationTitle("Ajustes")
    }
}

private struct LinhaDeAparelho: View {
    @EnvironmentObject var casa: Casa
    @ObservedObject private var apelidos = Apelidos.shared
    let aparelho: Aparelho
    private var nome: String { apelidos.nome("apple-" + aparelho.id.uuidString, aparelho.nome) }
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
                        Text(nome).foregroundColor(Cor.texto)
                        Text("\(aparelho.rotuloDoTipo), \(estado)").font(.footnote).foregroundColor(Cor.suave)
                    }
                }
                .disabled(!aparelho.alcancavel)
            } else {
                VStack(alignment: .leading) {
                    Text(nome).foregroundColor(Cor.texto)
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
                    .accessibilityLabel("Brilho de \(nome)")
                    .accessibilityValue("\(Int(brilho)) por cento")
                }
                .onAppear { brilho = Double(atual) }
            }
        }
        .renomeavel(id: "apple-" + aparelho.id.uuidString, original: aparelho.nome)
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

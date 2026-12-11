import SwiftUI
import AuthenticationServices

/// Entrada e menu Conta do Jackbridge: o mesmo login Microsoft (Cloudflare Access) dos outros apps, o perfil comum e a Ajuda.
/// O controle dos aparelhos continua no aparelho: o servidor só cuida da conta, do perfil e do suporte.
enum ErroStudio: LocalizedError {
    case formato, entradaRecusada, cancelado, tentativasDemais, indisponivel, sessaoExpirada, rede, mensagem(String), servidor(Int)

    var errorDescription: String? {
        switch self {
        case .cancelado: return "A entrada foi cancelada."
        case .entradaRecusada: return "Esta conta não tem acesso ao Studio Jackbridge."
        case .tentativasDemais: return "Tentativas demais. Aguarde 15 minutos e tente de novo."
        case .indisponivel: return "O servidor não está disponível no momento. Tente de novo mais tarde."
        case .sessaoExpirada: return "A sessão deste aparelho terminou. Entre de novo."
        case .mensagem(let m): return m
        case .rede: return "Sem conexão com o servidor. Confira a internet e tente de novo."
        case .servidor(let c): return "O servidor respondeu com erro (\(c)). Tente de novo mais tarde."
        case .formato: return "A resposta do servidor não pôde ser lida. Tente de novo mais tarde."
        }
    }
}

struct ContaStudio: Codable {
    let nome: String
    let email: String
    let papel: String
}

struct OpcaoLista: Decodable, Identifiable { let valor: String; let rotulo: String; var id: String { valor } }
struct OpcoesPerfilComum: Decodable { let sexos: [OpcaoLista]; let generos: [OpcaoLista] }
struct PerfilComum: Decodable {
    let nome: String
    let nome_exibido: String
    let nome_conta: String
    let sexo: String
    let genero: String
    let nascimento: String
    let opcoes: OpcoesPerfilComum
}
struct PerguntaFrequente: Decodable, Identifiable { let pergunta: String; let resposta: String; var id: String { pergunta } }
struct RespostaAjuda: Decodable { let perguntas: [PerguntaFrequente]; let assuntos: [OpcaoLista] }
struct RespostaMensagem: Decodable { let protocolo: String; let texto: String }

/// Fala um resultado para o leitor de tela (confirmação de ação, erro).
func falar(_ texto: String) { UIAccessibility.post(notification: .announcement, argument: texto) }

final class ApresentadorWeb: NSObject, ASWebAuthenticationPresentationContextProviding {
    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        let cenas = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        return cenas.flatMap { $0.windows }.first(where: { $0.isKeyWindow }) ?? ASPresentationAnchor()
    }
}

/// Cliente da API da conta. O token é só deste app, fica no Keychain e nunca aparece na tela.
@MainActor
final class SessaoStudio: ObservableObject {
    static let endereco = "https://account.studiolibre.io"
    private static let chaveToken = "token_studio"

    @Published var conta: ContaStudio?
    @Published var entrando = false
    @Published var aviso = ""
    /// O servidor da conta não respondeu: o controle da casa segue normal, só perfil, avisos e ajuda esperam.
    @Published var semServidor = false
    @Published var semConta = Cofre.ler("jackbridge.semConta") == "1"
    private static let chaveCache = "conta_studio"
    private var ponte: (ASWebAuthenticationSession, ApresentadorWeb)?

    var token: String? { Cofre.ler(Self.chaveToken) }
    var temToken: Bool { token != nil }

    func entrar() async {
        entrando = true
        aviso = ""
        defer { entrando = false }
        do {
            guard let url = URL(string: Self.endereco + "/app/entrar") else { throw ErroStudio.formato }
            let apresentador = ApresentadorWeb()
            let retorno: URL = try await withCheckedThrowingContinuation { continuacao in
                let s = ASWebAuthenticationSession(url: url, callbackURLScheme: "studiolibre") { r, erro in
                    if let r = r { continuacao.resume(returning: r) } else {
                        let cancelou = (erro as? ASWebAuthenticationSessionError)?.code == .canceledLogin
                        continuacao.resume(throwing: cancelou ? ErroStudio.cancelado : ErroStudio.entradaRecusada)
                    }
                }
                s.presentationContextProvider = apresentador
                s.prefersEphemeralWebBrowserSession = false
                if !s.start() { continuacao.resume(throwing: ErroStudio.formato) }
                ponte = (s, apresentador)
            }
            ponte = nil
            guard let itens = URLComponents(url: retorno, resolvingAgainstBaseURL: false)?.queryItems,
                  let codigo = itens.first(where: { $0.name == "codigo" })?.value, !codigo.isEmpty else { throw ErroStudio.entradaRecusada }
            let dados = try await pedir("POST", "trocar", corpo: ["codigo": codigo, "aparelho": UIDevice.current.name], comToken: false)
            guard let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let t = j["token"] as? String else { throw ErroStudio.formato }
            Cofre.gravar(Self.chaveToken, t)
            try await carregarConta()
        } catch ErroStudio.cancelado {
            aviso = ""
        } catch {
            aviso = (error as? LocalizedError)?.errorDescription ?? "Não foi possível entrar."
        }
    }

    func carregarConta() async throws {
        let c: ContaStudio = try await buscar("conta")
        conta = c
        semServidor = false
        if let d = try? JSONEncoder().encode(c), let t = String(data: d, encoding: .utf8) { Cofre.gravar(Self.chaveCache, t) }
    }

    /// Abre o app com a última conta conhecida, sem esperar o servidor.
    func abrirComContaGuardada() {
        guard conta == nil else { return }
        if let t = Cofre.ler(Self.chaveCache), let c = try? JSONDecoder().decode(ContaStudio.self, from: Data(t.utf8)) { conta = c }
        else { conta = ContaStudio(nome: "", email: "", papel: "convidado") }
    }

    /// Confere a conta no servidor em segundo plano; só uma sessão recusada leva de volta à entrada.
    func atualizarConta() async -> Bool {
        do { try await carregarConta(); aviso = ""; return true }
        catch ErroStudio.sessaoExpirada { return false }
        catch { semServidor = true; return false }
    }

    func usarSemConta() {
        semConta = true
        Cofre.gravar("jackbridge.semConta", "1")
    }

    /// Do uso sem conta para a tela de entrada.
    func sairDoModoSemConta() async {
        Cofre.apagar("jackbridge.semConta")
        semConta = false
        conta = nil
        objectWillChange.send()
    }

    func sair() async {
        _ = try? await pedir("POST", "sair")
        Cofre.apagar(Self.chaveToken)
        Cofre.apagar(Self.chaveCache)
        Cofre.apagar("jackbridge.semConta")
        semConta = false
        semServidor = false
        conta = nil
        objectWillChange.send()
    }

    func buscar<T: Decodable>(_ rota: String) async throws -> T {
        let d = try await pedir("GET", rota)
        guard let r = try? JSONDecoder().decode(T.self, from: d) else { throw ErroStudio.formato }
        return r
    }

    func definirPerfil(_ campo: String, _ valor: String) async throws -> PerfilComum {
        let d = try await pedir("POST", "conta/perfil", corpo: ["campo": campo, "valor": valor])
        guard let r = try? JSONDecoder().decode(PerfilComum.self, from: d) else { throw ErroStudio.formato }
        return r
    }

    func enviarMensagem(assunto: String, mensagem: String) async throws -> RespostaMensagem {
        let d = try await pedir("POST", "conta/ajuda", corpo: ["assunto": assunto, "mensagem": mensagem])
        guard let r = try? JSONDecoder().decode(RespostaMensagem.self, from: d) else { throw ErroStudio.formato }
        return r
    }

    func pedir(_ metodo: String, _ rota: String, corpo: [String: Any]? = nil, comToken: Bool = true) async throws -> Data {
        guard let url = URL(string: Self.endereco + "/api/app/v1/" + rota) else { throw ErroStudio.formato }
        var p = URLRequest(url: url, timeoutInterval: 30)
        p.httpMethod = metodo
        if comToken {
            guard let t = token else { throw ErroStudio.sessaoExpirada }
            p.setValue("Bearer " + t, forHTTPHeaderField: "Authorization")
        }
        if let corpo = corpo {
            p.setValue("application/json", forHTTPHeaderField: "Content-Type")
            p.httpBody = try JSONSerialization.data(withJSONObject: corpo)
        }
        let dados: Data, resposta: URLResponse
        do { (dados, resposta) = try await URLSession.shared.data(for: p) } catch { throw ErroStudio.rede }
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        switch c {
        case 200..<300: return dados
        case 401:
            if comToken { Cofre.apagar(Self.chaveToken); Cofre.apagar(Self.chaveCache); conta = nil; aviso = "A sessão deste aparelho terminou. Entre de novo."; objectWillChange.send(); throw ErroStudio.sessaoExpirada }
            throw ErroStudio.entradaRecusada
        case 400:
            if let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let m = j["motivo"] as? String, !m.isEmpty { throw ErroStudio.mensagem(m) }
            throw ErroStudio.servidor(c)
        case 404: throw ErroStudio.indisponivel
        case 429: throw ErroStudio.tentativasDemais
        default: throw ErroStudio.servidor(c)
        }
    }
}

private func textoDoErro(_ e: Error) -> String { (e as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Tente de novo." }

/// O app abre sempre: com a conta guardada no aparelho, ou sem conta. O servidor só entra em perfil, avisos e ajuda.
struct RaizStudioView: View {
    @EnvironmentObject var sessao: SessaoStudio

    var body: some View {
        Group {
            if sessao.conta != nil || sessao.temToken || sessao.semConta {
                CasaView()
            } else {
                NavigationStack {
                    List {
                        Section {
                            Text("Entre com a sua conta Microsoft, a mesma dos outros apps do StudioLibre, para usar perfil, notificações e ajuda. A confirmação é feita no autenticador. O controle dos aparelhos da casa funciona sem entrar.")
                                .foregroundColor(Cor.suave)
                            Button("Entrar") { Task { await sessao.entrar() } }.botaoStudio(.principal).disabled(sessao.entrando)
                            if sessao.entrando { ProgressView("Entrando").accessibilityLabel("Entrando, aguarde") }
                            Button("Usar sem entrar") { sessao.usarSemConta() }.botaoStudio(.secundario)
                            if !sessao.aviso.isEmpty { Text(sessao.aviso).foregroundColor(Cor.erro).accessibilityAddTraits(.isStaticText) }
                        }.grupoStudio()
                    }.temaStudio().navigationTitle("Studio Jackbridge")
                }
            }
        }
        .task {
            if sessao.temToken && sessao.conta == nil {
                sessao.abrirComContaGuardada()
                _ = await sessao.atualizarConta()
            }
        }
    }
}

struct PerfilView: View {
    @EnvironmentObject var sessao: SessaoStudio
    @State private var perfil: PerfilComum?
    @State private var nome = ""
    @State private var nascimento = Date()
    @State private var mostrandoData = false
    @State private var erro: String?
    @State private var aviso: String?
    @FocusState private var focoNome: Bool

    private static let iso: DateFormatter = {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"; return f
    }()

    var body: some View {
        Form {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if let aviso = aviso { Section("Salvo") { Text(aviso) }.grupoStudio() }
            if let p = perfil {
                Section("Dados pessoais") {
                    TextField("Nome pelo qual prefere ser chamado", text: $nome).textContentType(.name).focused($focoNome).submitLabel(.done)
                        .onSubmit { Task { await gravar("nome", nome) } }
                        .onChange(of: focoNome) { foco in if !foco && nome != p.nome { Task { await gravar("nome", nome) } } }
                    if !p.nome_conta.isEmpty { Text("Nome da conta: \(p.nome_conta)").font(.footnote).foregroundColor(Cor.suave) }
                    Picker("Sexo biológico", selection: ligacao("sexo", p.sexo)) { ForEach(p.opcoes.sexos) { Text($0.rotulo).tag($0.valor) } }
                    Picker("Identidade de gênero", selection: ligacao("genero", p.genero)) { ForEach(p.opcoes.generos) { Text($0.rotulo).tag($0.valor) } }
                    if p.nascimento.isEmpty && !mostrandoData {
                        Button("Informar a data de nascimento") { mostrandoData = true }.botaoStudio(.secundario)
                    } else {
                        DatePicker("Data de nascimento", selection: $nascimento, in: ...Date(), displayedComponents: .date)
                            .environment(\.locale, Locale(identifier: "pt_BR"))
                            .onChange(of: nascimento) { nova in Task { await gravar("nascimento", Self.iso.string(from: nova)) } }
                    }
                }.grupoStudio()
            } else if erro == nil {
                Text("Carregando.")
            }
        }
        .temaStudio()
        .navigationTitle("Perfil")
        .task { await carregar() }
        .onDisappear { if let p = perfil, nome != p.nome { Task { await gravar("nome", nome) } } }
    }

    private func ligacao(_ campo: String, _ atual: String) -> Binding<String> {
        Binding(get: { atual }, set: { novo in Task { await gravar(campo, novo) } })
    }

    private func carregar() async {
        do {
            let p: PerfilComum = try await sessao.buscar("conta/perfil")
            aplicar(p, preservandoData: false)
            erro = nil
        } catch { erro = textoDoErro(error) }
    }

    private func aplicar(_ p: PerfilComum, preservandoData: Bool) {
        perfil = p
        nome = p.nome
        if !preservandoData, let d = Self.iso.date(from: p.nascimento) { nascimento = d }
    }

    private func gravar(_ campo: String, _ valor: String) async {
        do {
            let p = try await sessao.definirPerfil(campo, valor)
            aplicar(p, preservandoData: campo == "nascimento")
            erro = nil
            aviso = "Salvo."
            falar("Salvo.")
            try? await sessao.carregarConta()
        } catch {
            let t = textoDoErro(error)
            erro = t
            falar(t)
        }
    }
}

struct AjudaView: View {
    @EnvironmentObject var sessao: SessaoStudio
    @State private var ajuda: RespostaAjuda?
    @State private var assunto = "duvida"
    @State private var mensagem = ""
    @State private var enviando = false
    @State private var resultado: String?
    @State private var erro: String?

    private var pronta: Bool { mensagem.trimmingCharacters(in: .whitespacesAndNewlines).count >= 10 && !enviando }

    var body: some View {
        Form {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if let resultado = resultado { Section("Mensagem enviada") { Text(resultado).foregroundColor(Cor.texto) }.grupoStudio() }
            Section("Sobre o app") {
                Text("O Studio Jackbridge controla aparelhos da casa em um só lugar. Hoje ele trabalha com aparelhos da Apple Casa (Matter e HomeKit), com televisões Samsung e aspiradores Xiaomi pela rede Wi-Fi e com lâmpadas Wi-Fi pareadas pelo próprio app. Quando um aparelho não for compatível, o app avisa.")
                    .foregroundColor(Cor.texto)
                Text("Se um aparelho não aparece, confira se ele está ligado, na mesma rede Wi-Fi do iPhone, e se o acesso à rede local está permitido em Ajustes do iPhone, Jackbridge.")
                    .foregroundColor(Cor.suave)
                let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
                let c = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?"
                Text("Versão \(v), compilação \(c)")
                Text("© \(Calendar.current.component(.year, from: Date())) StudioLibre. Todos os direitos reservados.").font(.footnote)
            }.grupoStudio()
            if let a = ajuda {
                Section("Perguntas frequentes") {
                    ForEach(a.perguntas) { p in DisclosureGroup(p.pergunta) { Text(p.resposta).foregroundColor(Cor.texto) } }
                }.grupoStudio()
                Section("Enviar uma mensagem ao suporte") {
                    Picker("Assunto", selection: $assunto) { ForEach(a.assuntos) { Text($0.rotulo).tag($0.valor) } }
                    TextField("Mensagem, com pelo menos 10 caracteres", text: $mensagem, axis: .vertical).lineLimit(4...10)
                    Button(enviando ? "Enviando, aguarde" : "Enviar mensagem") { Task { await enviar() } }.botaoStudio(.principal).disabled(!pronta)
                }.grupoStudio()
            } else if erro == nil {
                Text("Carregando.")
            }
        }
        .temaStudio()
        .navigationTitle("Ajuda")
        .task { do { ajuda = try await sessao.buscar("conta/ajuda"); erro = nil } catch { erro = textoDoErro(error) } }
    }

    private func enviar() async {
        enviando = true
        defer { enviando = false }
        do {
            let r = try await sessao.enviarMensagem(assunto: assunto, mensagem: mensagem)
            resultado = r.texto; erro = nil; mensagem = ""
            falar(r.texto)
        } catch {
            let t = textoDoErro(error)
            erro = t
            falar(t)
        }
    }
}

// MARK: - Notificações do Jackbridge (os avisos são locais; o histórico fica no aparelho)

struct AvisoGuardado: Codable, Identifiable {
    let id: String
    let quando: Date
    let titulo: String
    let texto: String
    let fonte: String
}

/// A aba que cada fonte de aviso abre de novo.
@MainActor
final class DestinoCasa: ObservableObject {
    static let compartilhado = DestinoCasa()
    @Published var aba = 0

    static func aba(da fonte: String) -> Int {
        switch fonte {
        case "tuya", "google": return 0
        case "tv": return 1
        case "xiaomi": return 2
        default: return 3
        }
    }
}

enum HistoricoAvisos {
    private static let chave = "historico_avisos_casa"
    static let limite = 100

    static func todos() -> [AvisoGuardado] {
        guard let d = UserDefaults.standard.data(forKey: chave), let l = try? JSONDecoder().decode([AvisoGuardado].self, from: d) else { return [] }
        return l
    }

    static func registrar(titulo: String, texto: String, fonte: String) {
        var l = todos()
        l.insert(AvisoGuardado(id: UUID().uuidString, quando: Date(), titulo: titulo, texto: texto, fonte: fonte), at: 0)
        if l.count > limite { l = Array(l.prefix(limite)) }
        if let d = try? JSONEncoder().encode(l) { UserDefaults.standard.set(d, forKey: chave) }
    }
}

struct NotificacoesView: View {
    @ObservedObject private var destino = DestinoCasa.compartilhado
    @Environment(\.dismiss) private var voltar
    @State private var avisos: [AvisoGuardado] = HistoricoAvisos.todos()

    private static let formato: DateFormatter = {
        let f = DateFormatter(); f.locale = Locale(identifier: "pt_BR"); f.dateFormat = "d 'de' MMMM 'às' HH'h'mm"; return f
    }()

    var body: some View {
        List {
            if avisos.isEmpty {
                Section { Text("Nenhuma notificação ainda. Os avisos de aparelho novo, fora do ar e de volta aparecem aqui, e você pode abrir cada um de novo.").foregroundColor(Cor.suave) }.grupoStudio()
            } else {
                Section("Mais recentes primeiro") {
                    ForEach(avisos) { a in
                        Button {
                            destino.aba = DestinoCasa.aba(da: a.fonte)
                            voltar()
                        } label: {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(a.titulo).font(.headline).foregroundColor(Cor.texto)
                                Text(a.texto).foregroundColor(Cor.texto)
                                Text(Self.formato.string(from: a.quando)).font(.footnote).foregroundColor(Cor.suave)
                            }
                        }
                        .accessibilityElement(children: .combine)
                        .accessibilityHint("Abre a aba do aparelho.")
                    }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Notificações")
        .onAppear { avisos = HistoricoAvisos.todos() }
    }
}

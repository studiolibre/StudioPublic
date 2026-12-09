import SwiftUI
import AuthenticationServices

enum ErroControls: LocalizedError {
    case formato, entradaRecusada, cancelado, tentativasDemais, indisponivel, sessaoExpirada, semPermissao, rede, ocupado, mensagem(String), servidor(Int)

    var errorDescription: String? {
        switch self {
        case .cancelado: return "A entrada foi cancelada."
        case .entradaRecusada: return "Esta conta não tem acesso ao Controls."
        case .tentativasDemais: return "Tentativas demais. Aguarde 15 minutos e tente de novo."
        case .indisponivel: return "O Controls não está disponível no momento. Tente de novo mais tarde."
        case .sessaoExpirada: return "A sessão deste aparelho terminou. Entre de novo."
        case .semPermissao: return "Seu papel não permite esta ação."
        case .mensagem(let m): return m
        case .ocupado: return "Não foi possível agora: já há um comando em execução ou nenhum espera resposta."
        case .rede: return "Sem conexão com o servidor. Confira a internet e tente de novo."
        case .servidor(let c): return "O servidor respondeu com erro (\(c)). Tente de novo mais tarde."
        case .formato: return "A resposta do servidor não pôde ser lida. Tente de novo mais tarde."
        }
    }
}

struct TelaDaConta: Decodable, Identifiable { let chave: String; let titulo: String; var id: String { chave } }

struct ContaControls: Decodable {
    let nome: String
    let email: String
    let papel: String
    let papel_nome: String
    let telas: [TelaDaConta]
    let acoes: [String]
}

struct ServicoControls: Decodable, Identifiable {
    let id: String
    let nome: String
    let no_ar: Bool
    let desligado: Bool
    let situacao: String
    let monitor: String
    let grupo: String?
    let avisar: Bool?
}

struct ResumoControls: Decodable {
    let total: Int
    let no_ar: Int
    let fora_do_ar: [String]
    let desligados: [String]
    let texto: String
}

struct BlocoTerminal: Decodable, Identifiable {
    let n: Int
    let comando: String
    let rodando: Bool
    let situacao: String
    let saida: String
    var id: Int { n }
}

struct EstadoTerminal: Decodable {
    let rodando: Bool
    let pasta: String
    let blocos: [BlocoTerminal]
}

struct ConvidadoControls: Decodable, Identifiable { let email: String; let nome: String?; let servicos: [String]; let ids: [String]; var id: String { email } }
struct DonoControls: Decodable, Identifiable { let email: String; let nome: String?; var id: String { email } }
struct OpcaoServico: Decodable, Identifiable { let id: String; let nome: String }
struct UsuariosControls: Decodable { let donos: [String]; let donos_nomes: [DonoControls]?; let convidados: [ConvidadoControls]; let opcoes: [OpcaoServico]; let cloudflare_pendente: String? }

struct VariavelControls: Decodable, Identifiable {
    let nome: String
    let valor: String?
    let padrao: String?
    let segredo: Bool
    let descricao: String
    var id: String { nome }
}
struct GrupoVariaveis: Decodable, Identifiable {
    let grupo: String
    let definidas: [VariavelControls]
    let faltam: [VariavelControls]
    var id: String { grupo }
}
struct LimiteNuvem: Decodable, Identifiable { let produto: String; let tipo: String; let limite: Double; let situacao: String; var id: String { produto + tipo } }
struct ConsumoNuvem: Decodable, Identifiable { let servico: String; let custo: Double; var id: String { servico } }
struct AvisoNuvem: Decodable, Identifiable { let quando: String; let nome: String; let texto: String; var id: String { quando + nome } }
struct EstadoNuvem: Decodable {
    let ligado: Bool
    let copia: String
    let teto: Double
    let limites: [LimiteNuvem]
    let limites_erro: String
    let consumo_total: Double?
    let consumo: [ConsumoNuvem]
    let consumo_erro: String
    let avisos: [AvisoNuvem]
    let avisos_erro: String
}
struct ModeloIA: Decodable, Identifiable { let modelo: String; let requisicoes: Int; let custo: String; var id: String { modelo } }
struct ConsumoIA: Decodable { let ok: Bool; let mensagem: String?; let resumo: String?; let modelos: [ModeloIA]? }
struct AcaoManutencao: Decodable, Identifiable { let chave: String; let rotulo: String; let descricao: String; var id: String { chave } }
struct LogManutencao: Decodable, Identifiable { let chave: String; let nome: String; var id: String { chave } }
struct InfoManutencao: Decodable { let acoes: [AcaoManutencao]; let logs: [LogManutencao] }
struct PlanoCloudflare: Decodable { let ok: Bool; let aplicado: Bool?; let linhas: [String]; let mensagem: String? }

struct RespostaSuporte: Decodable { let data: String; let texto: String }
struct MensagemSuporte: Decodable, Identifiable {
    let protocolo: String
    let data: String
    let nome: String
    let email: String
    let servico: String
    let assunto: String
    let estado: String
    let mensagem: String
    let respostas: [RespostaSuporte]
    var id: String { protocolo }
}

/// Cliente da API do Controls. O token é do app (só vale para o Controls), fica no Keychain e nunca aparece na tela.
@MainActor
final class Sessao: ObservableObject {
    static let endereco = "https://controls.studiolibre.io"

    @Published var conta: ContaControls?
    @Published var entrando = false
    @Published var aviso = ""
    private var ponte: (ASWebAuthenticationSession, ApresentadorWeb)?

    var token: String? { Cofre.ler("token") }
    var temToken: Bool { token != nil }

    /// Abre a página de entrada (Cloudflare Access, aprovação no autenticador); o servidor devolve um código de uso único, trocado por um token.
    func entrar() async {
        entrando = true
        aviso = ""
        defer { entrando = false }
        do {
            guard let url = URL(string: Self.endereco + "/app/entrar") else { throw ErroControls.formato }
            let apresentador = ApresentadorWeb()
            let retorno: URL = try await withCheckedThrowingContinuation { continuacao in
                let s = ASWebAuthenticationSession(url: url, callbackURLScheme: "studiolibre") { r, erro in
                    if let r = r { continuacao.resume(returning: r) } else {
                        let cancelou = (erro as? ASWebAuthenticationSessionError)?.code == .canceledLogin
                        continuacao.resume(throwing: cancelou ? ErroControls.cancelado : ErroControls.entradaRecusada)
                    }
                }
                s.presentationContextProvider = apresentador
                s.prefersEphemeralWebBrowserSession = false
                if !s.start() { continuacao.resume(throwing: ErroControls.formato) }
                ponte = (s, apresentador)
            }
            ponte = nil
            guard let itens = URLComponents(url: retorno, resolvingAgainstBaseURL: false)?.queryItems,
                  let codigo = itens.first(where: { $0.name == "codigo" })?.value, !codigo.isEmpty else { throw ErroControls.entradaRecusada }
            let dados = try await pedir("POST", "trocar", corpo: ["codigo": codigo, "aparelho": UIDevice.current.name], comToken: false)
            guard let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let t = j["token"] as? String else { throw ErroControls.formato }
            Cofre.gravar("token", t)
            try await carregarConta()
        } catch ErroControls.cancelado {
            aviso = ""
        } catch {
            aviso = (error as? LocalizedError)?.errorDescription ?? "Não foi possível entrar."
        }
    }

    func carregarConta() async throws {
        conta = try await buscar("conta")
    }

    func sair() async {
        await removerAparelho()
        _ = try? await pedir("POST", "sair")
        Cofre.apagar("token")
        conta = nil
    }

    func buscar<T: Decodable>(_ rota: String) async throws -> T {
        let d = try await pedir("GET", rota)
        guard let r = try? JSONDecoder().decode(T.self, from: d) else { throw ErroControls.formato }
        return r
    }

    func avisar(_ id: String, avisar: Bool) async throws -> (ok: Bool, mensagem: String) {
        let d = try await pedir("POST", "servicos/avisar", corpo: ["id": id, "avisar": avisar])
        let o = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any]
        return ((o?["ok"] as? Bool) ?? false, (o?["mensagem"] as? String) ?? "")
    }

    func alternar(_ id: String, ligado: Bool) async throws -> (ok: Bool, mensagem: String) {
        let d = try await pedir("POST", "servicos/alternar", corpo: ["id": id, "ligado": ligado])
        guard let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { throw ErroControls.formato }
        return ((j["ok"] as? Bool) ?? false, (j["mensagem"] as? String) ?? "")
    }

    /// Ação administrativa que devolve {ok, mensagem}: erro do servidor com motivo vira ErroControls.mensagem.
    func acao(_ rota: String, _ corpo: [String: Any] = [:]) async throws -> String {
        let d = try await pedir("POST", rota, corpo: corpo)
        let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any]
        return (j?["mensagem"] as? String) ?? ""
    }

    func plano(_ aplicar: Bool) async throws -> PlanoCloudflare {
        let d = try await pedir("POST", "usuarios/cloudflare", corpo: ["acao": aplicar ? "aplicar" : "ver"])
        guard let r = try? JSONDecoder().decode(PlanoCloudflare.self, from: d) else { throw ErroControls.formato }
        return r
    }

    /// Ação do terminal (executar, entrada, interromper, limpar, reiniciar). Só o dono tem esta tela; o servidor confere de novo.
    func terminal(_ acao: String, _ corpo: [String: Any] = [:]) async throws {
        _ = try await pedir("POST", "terminal/" + acao, corpo: corpo)
    }

    func pedir(_ metodo: String, _ rota: String, corpo: [String: Any]? = nil, comToken: Bool = true) async throws -> Data {
        guard let url = URL(string: Self.endereco + "/api/app/v1/" + rota) else { throw ErroControls.formato }
        var p = URLRequest(url: url, timeoutInterval: 30)
        p.httpMethod = metodo
        if comToken {
            guard let t = token else { throw ErroControls.sessaoExpirada }
            p.setValue("Bearer " + t, forHTTPHeaderField: "Authorization")
        }
        if let corpo = corpo {
            p.setValue("application/json", forHTTPHeaderField: "Content-Type")
            p.httpBody = try JSONSerialization.data(withJSONObject: corpo)
        }
        let dados: Data, resposta: URLResponse
        do { (dados, resposta) = try await URLSession.shared.data(for: p) } catch { throw ErroControls.rede }
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        switch c {
        case 200..<300: return dados
        case 401:
            if comToken { Cofre.apagar("token"); conta = nil; throw ErroControls.sessaoExpirada }
            throw ErroControls.entradaRecusada
        case 403: throw ErroControls.semPermissao
        case 400, 409:
            if let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let m = (j["mensagem"] as? String) ?? (j["motivo"] as? String), !m.isEmpty { throw ErroControls.mensagem(m) }
            throw c == 409 ? ErroControls.ocupado : ErroControls.servidor(c)
        case 404: throw ErroControls.indisponivel
        case 429: throw ErroControls.tentativasDemais
        default: throw ErroControls.servidor(c)
        }
    }
}

/// Diz ao sistema em qual janela mostrar a página de entrada.
final class ApresentadorWeb: NSObject, ASWebAuthenticationPresentationContextProviding {
    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        let cenas = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        return cenas.flatMap { $0.windows }.first(where: { $0.isKeyWindow }) ?? ASPresentationAnchor()
    }
}

/// Fala um resultado para o leitor de tela (confirmação de ação, erro). Uma fala curta por ação.
func anunciar(_ texto: String) { UIAccessibility.post(notification: .announcement, argument: texto) }

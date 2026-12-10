import Foundation
import UIKit
import AuthenticationServices

/// Relatórios do Studio Health, lidos do painel (somente leitura, com o token de consulta do app).
struct RelatorioApp: Decodable {
    let titulo: String
    let texto: String
    let gerado: String?
}

struct ContaApp: Decodable {
    struct Servico: Decodable { let chave: String; let nome: String }
    let nome: String
    let email: String
    let papel: String
    let servicos: [Servico]
}

enum Painel {
    typealias Secao = (chave: String, titulo: String)
    /// Abas e subabas, na mesma ordem do painel web (a chave é a da API do painel). Subabas ficam no topo de cada aba.
    static let resumo: [Secao] = [("hoje", "Hoje"), ("semana", "Semana"), ("tendencias", "Tendências")]
    static let medidas: [Secao] = [("sono", "Sono"), ("recuperacao", "Recuperação"), ("atividade", "Atividade"), ("coracao", "Coração"), ("oxigenio", "Oxigênio")]
    static let prontuario: [Secao] = [("exames", "Exames"), ("consultas", "Consultas"), ("receitas", "Receitas"), ("atestados", "Atestados")]

    /// Entrada com a mesma senha e o mesmo código de seis dígitos do painel web. O servidor devolve um token de app, guardado no Keychain.
    static func entrar(senha: String, codigo: String) async throws {
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/entrar") else { throw ErroPainel.formato }
        var pedido = URLRequest(url: url, timeoutInterval: 30)
        pedido.httpMethod = "POST"
        pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let nome = await UIDevice.current.name
        pedido.httpBody = try JSONSerialization.data(withJSONObject: ["senha": senha, "codigo": codigo, "aparelho": nome])
        let (dados, resposta) = try await URLSession.shared.data(for: pedido)
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        if c == 401 { throw ErroPainel.entradaRecusada }
        if c == 429 { throw ErroPainel.tentativasDemais }
        if c == 404 { throw ErroPainel.indisponivel }
        guard (200..<300).contains(c) else { throw ErroPainel.servidor(c) }
        guard let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let t = j["token"] as? String else { throw ErroPainel.formato }
        let estado = await Estado.compartilhado
        guard await estado.salvarTokenPainel(t) else { throw ErroPainel.formato }
    }

    /// Entrada por aprovação no autenticador: abre a página de entrada do StudioLibre (Cloudflare Access, com o número mostrado na tela
    /// para digitar no autenticador). Ao aprovar, o servidor devolve um código de uso único, que o app troca por um token de app.
    @MainActor
    static func entrarPeloAutenticador() async throws {
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/app/entrar") else { throw ErroPainel.formato }
        let ponte = ApresentadorWeb()
        let retorno: URL = try await withCheckedThrowingContinuation { continuacao in
            let sessao = ASWebAuthenticationSession(url: url, callbackURLScheme: "studiolibre") { r, erro in
                if let r = r { continuacao.resume(returning: r) } else {
                    let cancelou = (erro as? ASWebAuthenticationSessionError)?.code == .canceledLogin
                    continuacao.resume(throwing: cancelou ? ErroPainel.cancelado : ErroPainel.entradaRecusada)
                }
            }
            sessao.presentationContextProvider = ponte
            sessao.prefersEphemeralWebBrowserSession = false
            if !sessao.start() { continuacao.resume(throwing: ErroPainel.formato) }
            ponteAtiva = (sessao, ponte)
        }
        defer { ponteAtiva = nil }
        guard let itens = URLComponents(url: retorno, resolvingAgainstBaseURL: false)?.queryItems,
              let codigo = itens.first(where: { $0.name == "codigo" })?.value, !codigo.isEmpty else { throw ErroPainel.entradaRecusada }
        guard let destino = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/trocar") else { throw ErroPainel.formato }
        var pedido = URLRequest(url: destino, timeoutInterval: 30)
        pedido.httpMethod = "POST"
        pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
        pedido.httpBody = try JSONSerialization.data(withJSONObject: ["codigo": codigo, "aparelho": UIDevice.current.name])
        let (dados, resposta) = try await URLSession.shared.data(for: pedido)
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        if c == 401 { throw ErroPainel.entradaRecusada }
        if c == 429 { throw ErroPainel.tentativasDemais }
        guard (200..<300).contains(c) else { throw ErroPainel.servidor(c) }
        guard let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let t = j["token"] as? String,
              Estado.compartilhado.salvarTokenPainel(t) else { throw ErroPainel.formato }
    }

    @MainActor private static var ponteAtiva: (ASWebAuthenticationSession, ApresentadorWeb)?

    /// Diz ao servidor para qual aparelho enviar os avisos desta pessoa.
    static func registrarAparelho(_ codigo: String) async throws {
        try await enviarAparelho(["token": codigo, "ambiente": Avisos.ambiente])
    }

    /// Tira este aparelho da lista de avisos (ao desligar as notificações ou sair da conta).
    static func removerAparelho() async {
        guard let codigo = Avisos.tokenAparelho else { return }
        try? await enviarAparelho(["token": codigo, "acao": "remover"])
    }

    private static func enviarAparelho(_ corpo: [String: String]) async throws {
        guard let token = await Estado.compartilhado.tokenPainel else { throw ErroPainel.semToken }
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/aparelho") else { throw ErroPainel.formato }
        var pedido = URLRequest(url: url, timeoutInterval: 20)
        pedido.httpMethod = "POST"
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
        pedido.httpBody = try JSONSerialization.data(withJSONObject: corpo)
        let (_, resposta) = try await URLSession.shared.data(for: pedido)
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(c) else { throw ErroPainel.servidor(c) }
    }

    /// Revoga no servidor o token deste aparelho (melhor esforço; a saída local acontece de qualquer jeito).
    static func sair() async {
        await removerAparelho()
        guard let token = await Estado.compartilhado.tokenPainel, let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/sair") else { return }
        var pedido = URLRequest(url: url, timeoutInterval: 15)
        pedido.httpMethod = "POST"
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        _ = try? await URLSession.shared.data(for: pedido)
    }

    /// Adiciona um exame, receita ou encaminhamento (PDF ou imagem, até 25 MB) ao prontuário.
    static func adicionarDocumento(_ dados: Data, nome: String) async throws {
        guard let token = await Estado.compartilhado.tokenPainel else { throw ErroPainel.semToken }
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/documento") else { throw ErroPainel.formato }
        guard dados.count <= 25 * 1024 * 1024 else { throw ErroPainel.arquivoGrande }
        var pedido = URLRequest(url: url, timeoutInterval: 120)
        pedido.httpMethod = "POST"
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        pedido.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        pedido.setValue(nome.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "documento", forHTTPHeaderField: "X-Studio-Nome")
        pedido.httpBody = dados
        let (corpo, resposta) = try await URLSession.shared.data(for: pedido)
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        if c == 401 { throw ErroPainel.tokenRecusado }
        if c == 403 { throw ErroPainel.naoDisponivel }
        if c == 413 { throw ErroPainel.arquivoGrande }
        if c == 400, let j = try? JSONSerialization.jsonObject(with: corpo) as? [String: Any], let m = j["motivo"] as? String { throw ErroPainel.recusado(m) }
        guard (200..<300).contains(c) else { throw ErroPainel.servidor(c) }
    }

    /// Documentos lidos que aguardam a conferência da pessoa.
    static func aConferir() async throws -> [DocumentoAConferir] { try await conferencia().documentos }

    /// Documentos a conferir e documentos descartados (que podem ser reabertos).
    static func conferencia() async throws -> RespostaConferir {
        guard let token = await Estado.compartilhado.tokenPainel else { throw ErroPainel.semToken }
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/conferir") else { throw ErroPainel.formato }
        var pedido = URLRequest(url: url, timeoutInterval: 30)
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        let (dados, resposta) = try await URLSession.shared.data(for: pedido)
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        if c == 401 { throw ErroPainel.tokenRecusado }
        guard (200..<300).contains(c) else { throw ErroPainel.servidor(c) }
        guard let r = try? JSONDecoder().decode(RespostaConferir.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    /// Guarda nos registros (acao "confirmar", com itens de fora e data opcionais) descarta (acao "descartar") reabre um descartado (acao "reabrir") ou corrige um item à mão (acao "editar", com o número do item e os campos).
    static func decidir(_ id: Int, acao: String, dia: String = "", sem: [Int] = [], item: Int = 0, campos: [String: String] = [:]) async throws {
        do {
            try await enviarDecisao(id, acao: acao, dia: dia, sem: sem, item: item, campos: campos)
        } catch {
            // Servidor ocupado ou rede instável: uma segunda tentativa, que o servidor trata sem duplicar (guardar de novo um documento já guardado responde que está guardado).
            guard podeRepetir(error) else { throw error }
            try await Task.sleep(nanoseconds: 2_000_000_000)
            try await enviarDecisao(id, acao: acao, dia: dia, sem: sem, item: item, campos: campos)
        }
    }

    private static func podeRepetir(_ erro: Error) -> Bool {
        if case ErroPainel.servidor(let c) = erro { return [502, 503, 504].contains(c) }
        return erro is URLError
    }

    private static func enviarDecisao(_ id: Int, acao: String, dia: String, sem: [Int], item: Int, campos: [String: String]) async throws {
        guard let token = await Estado.compartilhado.tokenPainel else { throw ErroPainel.semToken }
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/conferir") else { throw ErroPainel.formato }
        var pedido = URLRequest(url: url, timeoutInterval: 60)
        pedido.httpMethod = "POST"
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
        pedido.httpBody = try JSONSerialization.data(withJSONObject: ["id": id, "acao": acao, "dia": dia, "sem": sem, "item": item, "campos": campos] as [String: Any])
        let (corpo, resposta) = try await URLSession.shared.data(for: pedido)
        let c = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        if c == 401 { throw ErroPainel.tokenRecusado }
        if c == 400, let j = try? JSONSerialization.jsonObject(with: corpo) as? [String: Any], let m = j["motivo"] as? String { throw ErroPainel.recusado(m) }
        guard (200..<300).contains(c) else { throw ErroPainel.servidor(c) }
    }

    static func conta() async throws -> ContaApp {
        let estado = await Estado.compartilhado
        guard let token = await estado.tokenPainel else { throw ErroPainel.semToken }
        guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/conta") else { throw ErroPainel.formato }
        var pedido = URLRequest(url: url, timeoutInterval: 30)
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        let (dados, resposta) = try await URLSession.shared.data(for: pedido)
        let codigo = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        if codigo == 401 { throw ErroPainel.tokenRecusado }
        guard (200..<300).contains(codigo) else { throw ErroPainel.servidor(codigo) }
        guard let c = try? JSONDecoder().decode(ContaApp.self, from: dados) else { throw ErroPainel.formato }
        return c
    }

    /// Lê do servidor; se ele não responder, calcula no aparelho com os dados já coletados (mesmo texto).
    static func buscar(_ chave: String, dias: Int = 30) async throws -> RelatorioApp {
        do { return try await buscarNoServidor(chave, dias: dias) }
        catch {
            if let e = error as? ErroPainel, case .tokenRecusado = e { throw error }
            if let local = try? await BancoLocal.compartilhado.relatorio(chave, dias: dias) { return local }
            throw error
        }
    }

    static func buscarNoServidor(_ chave: String, dias: Int = 30) async throws -> RelatorioApp {
        let estado = await Estado.compartilhado
        guard let token = await estado.tokenPainel else { throw ErroPainel.semToken }
        guard var partes = URLComponents(string: Estado.enderecoPainelPadrao + "/api/app/v1/" + chave) else { throw ErroPainel.formato }
        partes.queryItems = [URLQueryItem(name: "dias", value: String(dias))]
        guard let url = partes.url, url.scheme == "https" else { throw ErroPainel.formato }
        var pedido = URLRequest(url: url, timeoutInterval: 30)
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        pedido.setValue("application/json", forHTTPHeaderField: "Accept")
        let (dados, resposta) = try await URLSession.shared.data(for: pedido)
        let codigo = (resposta as? HTTPURLResponse)?.statusCode ?? 0
        if codigo == 401 { throw ErroPainel.tokenRecusado }
        if codigo == 404 { throw ErroPainel.indisponivel }
        guard (200..<300).contains(codigo) else { throw ErroPainel.servidor(codigo) }
        guard let r = try? JSONDecoder().decode(RelatorioApp.self, from: dados) else { throw ErroPainel.formato }
        return r
    }
}

enum ErroPainel: LocalizedError {
    case cancelado, semToken, tokenRecusado, indisponivel, servidor(Int), formato, entradaRecusada, tentativasDemais, arquivoGrande, naoDisponivel, recusado(String)

    var errorDescription: String? {
        switch self {
        case .arquivoGrande: return "O arquivo passa de 25 MB. Escolha um arquivo menor."
        case .naoDisponivel: return "Adicionar documentos ainda não está disponível para a sua conta."
        case .recusado(let m): return m
        case .semToken: return "Entre com a sua senha e o código do autenticador para ver os relatórios."
        case .tokenRecusado: return "O servidor não reconheceu este aparelho. Entre de novo com a senha e o código do autenticador."
        case .indisponivel: return "Este relatório não está disponível no servidor agora."
        case .servidor(let c): return "O servidor não respondeu como esperado (código \(c)). Tente de novo mais tarde."
        case .cancelado: return "Entrada cancelada."
        case .entradaRecusada: return "Senha ou código incorretos. O código muda a cada 30 segundos: use o código atual."
        case .tentativasDemais: return "Tentativas demais. Aguarde 15 minutos e tente de novo."
        case .formato: return "A resposta do servidor não pôde ser lida. Tente de novo mais tarde."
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

struct DocumentoAConferir: Decodable, Identifiable {
    let id: Int
    let tipo: String
    let dia: String
    let resumo: String
    var arquivo: String? = nil
    var itens: [ItemConferencia]? = nil
    /// O que distingue este documento de outro do mesmo tipo e dia (medicamento, especialidade, grupo de exames...).
    var detalhe: String? = nil
}

/// Um ponto identificado pela leitura de um documento: pode ser corrigido à mão ou deixado de fora antes de guardar.
struct ItemConferencia: Decodable, Identifiable {
    let numero: Int
    let texto: String
    let grupo: String
    let aviso: String
    let campos: [CampoItem]
    var id: Int { numero }
}

struct CampoItem: Decodable, Identifiable {
    let chave: String
    let rotulo: String
    let valor: String
    var id: String { chave }
}

struct DocumentoDescartado: Decodable, Identifiable {
    let id: Int
    let tipo: String
    let dia: String
    let arquivo: String
    var detalhe: String? = nil
}

struct DocumentoConfirmado: Decodable, Identifiable {
    let id: Int
    let tipo: String
    let dia: String
    var arquivo: String? = nil
    var detalhe: String? = nil
}

/// Arquivo recebido que ainda espera a leitura.
struct DocumentoAguardando: Decodable, Identifiable {
    let nome: String
    var id: String { nome }
}

struct RespostaConferir: Decodable {
    var aguardando: [DocumentoAguardando]? = nil
    let documentos: [DocumentoAConferir]
    let descartados: [DocumentoDescartado]?
    let confirmados: [DocumentoConfirmado]?
}

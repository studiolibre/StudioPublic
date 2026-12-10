import Foundation
import Security

/// Guarda o token no Keychain (nunca em UserDefaults).
enum Cofre {
    private static let servico = "io.studiolibre.studio"
    static let contaEnvio = "token-saude"
    static let contaPainel = "token-painel"

    static func ler(_ conta: String = contaEnvio) -> String? {
        let consulta: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: servico,
            kSecAttrAccount as String: conta,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var item: CFTypeRef?
        guard SecItemCopyMatching(consulta as CFDictionary, &item) == errSecSuccess,
              let dados = item as? Data else { return nil }
        return String(data: dados, encoding: .utf8)
    }

    @discardableResult
    static func gravar(_ valor: String, _ conta: String = contaEnvio) -> Bool {
        apagar(conta)
        let item: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: servico,
            kSecAttrAccount as String: conta,
            // Disponível depois do primeiro desbloqueio: o envio em segundo plano precisa ler com o aparelho bloqueado.
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
            kSecValueData as String: Data(valor.utf8),
        ]
        return SecItemAdd(item as CFDictionary, nil) == errSecSuccess
    }

    static func apagar(_ conta: String = contaEnvio) {
        let consulta: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: servico,
            kSecAttrAccount as String: conta,
        ]
        SecItemDelete(consulta as CFDictionary)
    }
}

@MainActor
final class Estado: ObservableObject {
    static let compartilhado = Estado()
    static let enderecoPainelPadrao = "https://health.studiolibre.io"

    private let padroes = UserDefaults.standard

    @Published var envioAutomatico: Bool { didSet { padroes.set(envioAutomatico, forKey: "automatico") } }
    @Published var avisos: Bool { didSet { padroes.set(avisos, forKey: "avisos") } }
    /// Avisos do servidor neste aparelho (Studio Health). Ligados por padrão; o iPhone ainda pede a permissão na primeira vez.
    @Published var notificacoes: Bool { didSet { padroes.set(notificacoes, forKey: "notificacoes") } }
    @Published private(set) var temTokenPainel: Bool
    @Published var ultimoEnvio: Date? { didSet { padroes.set(ultimoEnvio, forKey: "ultimoEnvio") } }
    @Published var mensagem: String?
    /// Sugestões de acompanhamento abertas: vira o selo da aba Acompanhamento e o aviso no Resumo.
    @Published var sugestoesAbertas = 0
    /// O perfil registra o ciclo menstrual: a subaba Ciclo aparece em Acompanhamento.
    @Published var cicloAtivo = false
    /// Tela que o toque numa notificação pede (resumo, alertas, sugestoes, agenda ou documentos); a tela inicial a abre e limpa.
    @Published var destino: String?
    /// Sugestão que o toque na notificação pediu para abrir direto (id); a lista de sugestões a abre e limpa o valor.
    @Published var sugestaoParaAbrir: Int?
    @Published var mostrarSugestoes = false
    @Published var erro: String?
    @Published var enviando = false
    @Published var permissaoPedida: Bool { didSet { padroes.set(permissaoPedida, forKey: "permissaoPedida") } }
    /// Os primeiros passos (permissões de saúde e perfil) foram concluídos neste aparelho.
    @Published var primeirosPassosConcluidos: Bool { didSet { padroes.set(primeirosPassosConcluidos, forKey: "primeirosPassosConcluidos") } }

    private init() {
        envioAutomatico = padroes.bool(forKey: "automatico")
        avisos = padroes.bool(forKey: "avisos")
        notificacoes = padroes.object(forKey: "notificacoes") as? Bool ?? true
        permissaoPedida = padroes.bool(forKey: "permissaoPedida")
        primeirosPassosConcluidos = padroes.bool(forKey: "primeirosPassosConcluidos")
        ultimoEnvio = padroes.object(forKey: "ultimoEnvio") as? Date
        Cofre.apagar()   // o token de envio digitado deixou de existir: a coleta usa o login
        temTokenPainel = Cofre.ler(Cofre.contaPainel) != nil
    }

    var tokenPainel: String? { Cofre.ler(Cofre.contaPainel) }

    /// Token de leitura do painel (os relatórios do Studio Health no app). É outro token, só de consulta.
    /// Aceita o que vem da área de transferência ou digitado: ignora "Bearer", aspas, quebras de linha e texto em volta.
    static func extrairToken(_ bruto: String) -> String {
        let separadores = CharacterSet.whitespacesAndNewlines.union(CharacterSet(charactersIn: "\"'`“”‘’<>(),;"))
        let partes = bruto.components(separatedBy: separadores).filter { !$0.isEmpty && $0.lowercased() != "bearer" }
        if let sa = partes.first(where: { $0.hasPrefix("sa_") && $0.count >= 16 }) { return sa }
        if partes.count == 1 { return partes[0] }
        return partes.first(where: { $0.count >= 16 }) ?? ""
    }

    func salvarTokenPainel(_ bruto: String) -> Bool {
        let t = Estado.extrairToken(bruto)
        guard t.count >= 16, t.count <= 256, t.rangeOfCharacter(from: .whitespacesAndNewlines) == nil else { return false }
        guard Cofre.gravar(t, Cofre.contaPainel) else { return false }
        temTokenPainel = true
        return true
    }

    func removerTokenPainel() {
        Cofre.apagar(Cofre.contaPainel)
        temTokenPainel = false
    }

    var conectado: Bool { temTokenPainel }
}

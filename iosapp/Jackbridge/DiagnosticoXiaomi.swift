import Foundation

/// Registro dos passos da entrada na conta Xiaomi, para achar onde a verificação se perde.
/// Guarda só o que ajuda a diagnosticar: etapa, endereço sem parâmetros, código e nomes de campos e de cookies. Nunca valores de chave, token ou senha.
enum DiagnosticoXiaomi {
    private static let chave = "xiaomi.diagnostico"
    private static let limite = 150

    static var texto: String { (UserDefaults.standard.stringArray(forKey: chave) ?? []).joined(separator: "\n") }

    static func anotar(_ linha: String) {
        let f = DateFormatter()
        f.dateFormat = "HH:mm:ss"
        var l = UserDefaults.standard.stringArray(forKey: chave) ?? []
        l.append("\(f.string(from: Date())) \(linha)")
        if l.count > limite { l.removeFirst(l.count - limite) }
        UserDefaults.standard.set(l, forKey: chave)
    }

    static func apagar() { UserDefaults.standard.removeObject(forKey: chave) }

    /// Endereço sem parâmetros, para o registro não carregar códigos de sessão.
    static func local(_ url: URL?) -> String {
        guard let u = url else { return "sem endereço" }
        return (u.host ?? "?") + u.path
    }
}

import Foundation
import Security

/// Guarda o token do app no Keychain do iPhone. O token nunca é digitado nem exibido.
enum Cofre {
    private static func consulta(_ chave: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "io.studiolibre.controls",
         kSecAttrAccount as String: chave]
    }

    static func ler(_ chave: String) -> String? {
        var q = consulta(chave)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var saida: AnyObject?
        guard SecItemCopyMatching(q as CFDictionary, &saida) == errSecSuccess, let d = saida as? Data else { return nil }
        return String(data: d, encoding: .utf8)
    }

    static func gravar(_ chave: String, _ valor: String) {
        apagar(chave)
        var q = consulta(chave)
        q[kSecValueData as String] = Data(valor.utf8)
        q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(q as CFDictionary, nil)
    }

    static func apagar(_ chave: String) {
        SecItemDelete(consulta(chave) as CFDictionary)
    }
}

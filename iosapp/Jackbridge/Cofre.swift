import Foundation
import Security

/// Guarda segredos (como o token de uma TV) no Keychain do iPhone. Nada disso é digitado nem exibido ao usuário.
enum Cofre {
    private static func consulta(_ chave: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "io.studiolibre.jackbridge",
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

import Foundation
import CryptoKit
import CommonCrypto

/// Criptografia da cópia de segurança: senha -> chave (PBKDF2-SHA256) -> AES-256-GCM. O arquivo guarda só dados cifrados.
/// Formato: "SLB1" + repetições (4 bytes) + sal (16 bytes) + nonce, texto cifrado e etiqueta (CryptoKit combined).
enum CopiaCripto {
    enum Erro: LocalizedError {
        case formato, senha, chave
        var errorDescription: String? {
            switch self {
            case .formato: return "O arquivo não é uma cópia do Studio Health."
            case .senha: return "A senha não abre esta cópia."
            case .chave: return "Não foi possível derivar a chave da senha."
            }
        }
    }
    private static let cabecalho = Data("SLB1".utf8)
    static let repeticoes: UInt32 = 200_000

    static func chave(senha: String, sal: Data, repeticoes: UInt32) throws -> SymmetricKey {
        var derivada = [UInt8](repeating: 0, count: 32)
        let senhaBytes = Array(senha.utf8)
        let r = sal.withUnsafeBytes { s in
            CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), senhaBytes.map { Int8(bitPattern: $0) }, senhaBytes.count,
                                 s.bindMemory(to: UInt8.self).baseAddress, sal.count, CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256), repeticoes, &derivada, derivada.count)
        }
        guard r == kCCSuccess else { throw Erro.chave }
        return SymmetricKey(data: derivada)
    }

    static func cifrar(_ dados: Data, senha: String) throws -> Data {
        let comprimido = (try? (dados as NSData).compressed(using: .zlib) as Data) ?? dados
        // Marca se está comprimido (1) ou não (0), dentro da parte cifrada.
        let corpo = Data([comprimido.count < dados.count ? 1 : 0]) + (comprimido.count < dados.count ? comprimido : dados)
        var sal = Data(count: 16)
        let ok = sal.withUnsafeMutableBytes { SecRandomCopyBytes(kSecRandomDefault, 16, $0.baseAddress!) }
        guard ok == errSecSuccess else { throw Erro.chave }
        let k = try chave(senha: senha, sal: sal, repeticoes: repeticoes)
        let selado = try AES.GCM.seal(corpo, using: k)
        var saida = cabecalho
        withUnsafeBytes(of: repeticoes.bigEndian) { saida.append(contentsOf: $0) }
        saida.append(sal)
        saida.append(selado.combined!)
        return saida
    }

    static func decifrar(_ arquivo: Data, senha: String) throws -> Data {
        guard arquivo.count > 4 + 4 + 16 + 28, arquivo.prefix(4) == cabecalho else { throw Erro.formato }
        let rep = arquivo.subdata(in: 4..<8).reduce(UInt32(0)) { ($0 << 8) | UInt32($1) }
        guard rep >= 1000, rep <= 2_000_000 else { throw Erro.formato }
        let sal = arquivo.subdata(in: 8..<24)
        let k = try chave(senha: senha, sal: sal, repeticoes: rep)
        guard let caixa = try? AES.GCM.SealedBox(combined: arquivo.subdata(in: 24..<arquivo.count)),
              let corpo = try? AES.GCM.open(caixa, using: k), let marca = corpo.first else { throw Erro.senha }
        let resto = corpo.dropFirst()
        if marca == 1 { guard let d = try? (Data(resto) as NSData).decompressed(using: .zlib) as Data else { throw Erro.formato }; return d }
        return Data(resto)
    }
}

import Foundation
import CryptoKit
import CommonCrypto
import Darwin
import SwiftUI
import UIKit

/// Protocolo local dos aparelhos Xiaomi (UDP, porta 54321): o iPhone fala direto com o aparelho pela rede Wi-Fi,
/// sem nuvem e sem computador. Cada aparelho tem um token de 16 bytes (32 caracteres hexadecimais), guardado no Keychain.
enum Miio {
    struct Achado: Identifiable, Hashable { let ip: String; let id: UInt32; var identificador: String { ip } }

    private static let porta: UInt16 = 54321
    private static let ola: Data = {
        var d = Data([0x21, 0x31, 0x00, 0x20])
        d.append(Data(repeating: 0xFF, count: 28))
        return d
    }()

    private static func md5(_ d: Data) -> Data { Data(Insecure.MD5.hash(data: d)) }

    private static func aes(_ dados: Data, chave: Data, iv: Data, cifrar: Bool) -> Data? {
        var saida = Data(count: dados.count + kCCBlockSizeAES128)
        var n = 0
        let tamanho = saida.count
        let r: CCCryptorStatus = saida.withUnsafeMutableBytes { s in
            dados.withUnsafeBytes { d in
                chave.withUnsafeBytes { k in
                    iv.withUnsafeBytes { i in
                        CCCrypt(CCOperation(cifrar ? kCCEncrypt : kCCDecrypt), CCAlgorithm(kCCAlgorithmAES), CCOptions(kCCOptionPKCS7Padding),
                                k.baseAddress, chave.count, i.baseAddress, d.baseAddress, dados.count, s.baseAddress, tamanho, &n)
                    }
                }
            }
        }
        guard r == kCCSuccess else { return nil }
        return Data(saida.prefix(n))
    }

    private static func abrir(segundos: Int) -> Int32 {
        let s = socket(AF_INET, SOCK_DGRAM, 0)
        var tv = timeval(tv_sec: segundos, tv_usec: 0)
        setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))
        return s
    }

    private static func enviar(_ s: Int32, _ ip: String, _ dados: Data) {
        var fim = sockaddr_in()
        fim.sin_family = sa_family_t(AF_INET)
        fim.sin_port = porta.bigEndian
        inet_pton(AF_INET, ip, &fim.sin_addr)
        dados.withUnsafeBytes { b in
            withUnsafePointer(to: &fim) { p in
                p.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                    _ = sendto(s, b.baseAddress, dados.count, 0, sa, socklen_t(MemoryLayout<sockaddr_in>.size))
                }
            }
        }
    }

    private static func receber(_ s: Int32) -> (Data, String)? {
        var buf = [UInt8](repeating: 0, count: 4096)
        var de = sockaddr_in()
        var tam = socklen_t(MemoryLayout<sockaddr_in>.size)
        let n: Int = withUnsafeMutablePointer(to: &de) { p in
            p.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                recvfrom(s, &buf, buf.count, 0, sa, &tam)
            }
        }
        guard n > 0 else { return nil }
        var endereco = de.sin_addr
        var texto = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
        inet_ntop(AF_INET, &endereco, &texto, socklen_t(INET_ADDRSTRLEN))
        return (Data(buf[0..<n]), String(cString: texto))
    }

    private static func inteiro(_ d: Data, _ de: Int) -> UInt32 {
        let b = [UInt8](d)
        return (UInt32(b[de]) << 24) | (UInt32(b[de + 1]) << 16) | (UInt32(b[de + 2]) << 8) | UInt32(b[de + 3])
    }

    /// Endereço do iPhone na rede Wi-Fi (primeiros três números), para procurar aparelhos na mesma rede.
    private static func baseDaRede() -> String? {
        var lista: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&lista) == 0, let primeiro = lista else { return nil }
        defer { freeifaddrs(lista) }
        var atual: UnsafeMutablePointer<ifaddrs>? = primeiro
        while let i = atual {
            let nome = String(cString: i.pointee.ifa_name)
            if nome == "en0", let sa = i.pointee.ifa_addr, sa.pointee.sa_family == UInt8(AF_INET) {
                var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                getnameinfo(sa, socklen_t(sa.pointee.sa_len), &host, socklen_t(host.count), nil, 0, NI_NUMERICHOST)
                let partes = String(cString: host).split(separator: ".")
                if partes.count == 4 { return partes[0...2].joined(separator: ".") }
            }
            atual = i.pointee.ifa_next
        }
        return nil
    }

    /// Procura aparelhos Xiaomi na rede Wi-Fi atual (envia um cumprimento a cada endereço e ouve as respostas).
    static func procurar() async -> [Achado] {
        await Task.detached(priority: .userInitiated) { () -> [Achado] in
            guard let base = baseDaRede() else { return [] }
            let s = abrir(segundos: 2)
            defer { close(s) }
            for n in 1...254 { enviar(s, "\(base).\(n)", ola) }
            var achados: [Achado] = []
            while let (dados, de) = receber(s) {
                guard dados.count >= 32, dados[0] == 0x21, dados[1] == 0x31 else { continue }
                let a = Achado(ip: de, id: inteiro(dados, 8))
                if !achados.contains(where: { $0.ip == a.ip }) { achados.append(a) }
            }
            return achados.sorted { $0.ip < $1.ip }
        }.value
    }

    enum Falha: Error { case semResposta, tokenInvalido, resposta(String) }

    /// Envia um comando e devolve o texto JSON da resposta.
    static func chamar(ip: String, tokenHex: String, metodo: String, parametros: Any) async throws -> [String: Any] {
        try await Task.detached(priority: .userInitiated) { () -> [String: Any] in
            guard let token = dados(hex: tokenHex), token.count == 16 else { throw Falha.tokenInvalido }
            let s = abrir(segundos: 3)
            defer { close(s) }
            enviar(s, ip, ola)
            guard let (resp, _) = receber(s), resp.count >= 32 else { throw Falha.semResposta }
            let id = inteiro(resp, 8)
            let carimbo = inteiro(resp, 12) &+ 1
            let chave = md5(token)
            let iv = md5(chave + token)
            let corpo: [String: Any] = ["id": Int.random(in: 1...9_000), "method": metodo, "params": parametros]
            guard let json = try? JSONSerialization.data(withJSONObject: corpo), let cifrado = aes(json, chave: chave, iv: iv, cifrar: true) else { throw Falha.tokenInvalido }
            var cab = Data([0x21, 0x31])
            let total = UInt16(32 + cifrado.count)
            cab.append(contentsOf: [UInt8(total >> 8), UInt8(total & 0xFF), 0, 0, 0, 0])
            for v in [id, carimbo] { cab.append(contentsOf: [UInt8(v >> 24), UInt8((v >> 16) & 0xFF), UInt8((v >> 8) & 0xFF), UInt8(v & 0xFF)]) }
            let soma = md5(cab + token + cifrado)
            enviar(s, ip, cab + soma + cifrado)
            guard let (r2, _) = receber(s), r2.count > 32 else { throw Falha.semResposta }
            guard let aberto = aes(Data(r2.dropFirst(32)), chave: chave, iv: iv, cifrar: false) else { throw Falha.tokenInvalido }
            let limpo = Data(aberto.filter { $0 != 0 })
            guard let obj = try? JSONSerialization.jsonObject(with: limpo) as? [String: Any] else { throw Falha.resposta("resposta ilegível") }
            if let erro = obj["error"] as? [String: Any] { throw Falha.resposta((erro["message"] as? String) ?? "erro") }
            return obj
        }.value
    }

    static func dados(hex: String) -> Data? {
        let limpo = hex.filter { $0.isHexDigit }
        guard limpo.count % 2 == 0 else { return nil }
        var d = Data()
        var i = limpo.startIndex
        while i < limpo.endIndex {
            let j = limpo.index(i, offsetBy: 2)
            guard let b = UInt8(limpo[i..<j], radix: 16) else { return nil }
            d.append(b)
            i = j
        }
        return d
    }
}

struct AspiradorXiaomi: Identifiable, Codable, Hashable {
    var id: String { ip }
    var ip: String
    var nome: String
    var protocolo: String = "miot"   // "miot" (modelos novos) ou "legado" (modelos com app_start)
}

/// Aspiradores Xiaomi controlados pela rede Wi-Fi.
@MainActor
final class Xiaomi: ObservableObject {
    @Published var aspiradores: [AspiradorXiaomi] = []
    @Published var estado: [String: String] = [:]
    @Published var aviso = ""
    @Published var procurando = false
    @Published var achados: [Miio.Achado] = []
    @Published var conta: String = UserDefaults.standard.string(forKey: "xiaomi.conta") ?? ""
    @Published var entrando = false
    @Published var verificacaoURL: URL?

    private let chaveLista = "xiaomi.aspiradores"

    init() {
        if let d = UserDefaults.standard.data(forKey: chaveLista), let l = try? JSONDecoder().decode([AspiradorXiaomi].self, from: d) { aspiradores = l }
    }

    private func salvar() {
        if let d = try? JSONEncoder().encode(aspiradores) { UserDefaults.standard.set(d, forKey: chaveLista) }
    }

    private func token(_ a: AspiradorXiaomi) -> String { Cofre.ler("xiaomi.\(a.ip)") ?? "" }

    private func anunciar(_ t: String) { UIAccessibility.post(notification: .announcement, argument: t) }

    /// Pergunta a cada aspirador salvo se ele responde na rede e entrega o resultado ao vigia de avisos.
    func verificarPresenca() async {
        var lista: [Dispositivo] = []
        for a in aspiradores {
            let legado = a.protocolo == "legado"
            var responde = true
            do {
                _ = try await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: legado ? "get_status" : "get_properties",
                                          parametros: legado ? [] : [["did": "0", "siid": 2, "piid": 1]])
            } catch Miio.Falha.semResposta {
                responde = false
            } catch {
                responde = true   // respondeu, ainda que com erro: está na rede
            }
            lista.append(Dispositivo(chave: "xiaomi-" + a.ip, nome: a.nome, local: "Aspirador Xiaomi", alcancavel: responde))
        }
        AvisosCasa.conferir(fonte: "xiaomi", lista)
    }

    func procurar() async {
        procurando = true
        aviso = ""
        achados = await Miio.procurar()
        procurando = false
        if achados.isEmpty { aviso = "Nenhum aparelho Xiaomi respondeu. Confira se o iPhone está na mesma rede Wi-Fi do aspirador e se o acesso à rede local está permitido." }
    }

    /// Guarda o aspirador depois de conferir que o token abre a conversa com ele.
    func adicionar(ip: String, nome: String, tokenHex: String) async -> Bool {
        aviso = ""
        let limpo = tokenHex.filter { $0.isHexDigit }
        guard limpo.count == 32 else { aviso = "O token tem 32 caracteres, de 0 a 9 e de A a F."; return false }
        var proto = "miot"
        do {
            _ = try await Miio.chamar(ip: ip, tokenHex: limpo, metodo: "get_properties", parametros: [["did": "0", "siid": 2, "piid": 1]])
        } catch Miio.Falha.tokenInvalido {
            aviso = "Token incorreto."; return false
        } catch Miio.Falha.semResposta {
            aviso = "O aspirador não respondeu. Confira o endereço e a rede Wi-Fi."; return false
        } catch {
            do {
                _ = try await Miio.chamar(ip: ip, tokenHex: limpo, metodo: "get_status", parametros: [])
                proto = "legado"
            } catch {
                aviso = "O aspirador respondeu, mas não aceitou o comando. Este modelo pode não ser compatível."; return false
            }
        }
        Cofre.gravar("xiaomi.\(ip)", limpo)
        aspiradores.removeAll { $0.ip == ip }
        aspiradores.append(AspiradorXiaomi(ip: ip, nome: nome.isEmpty ? "Aspirador Xiaomi" : nome, protocolo: proto))
        salvar()
        anunciar("Aspirador adicionado.")
        return true
    }

    func remover(_ a: AspiradorXiaomi) {
        Cofre.apagar("xiaomi.\(a.ip)")
        aspiradores.removeAll { $0.ip == a.ip }
        estado[a.ip] = nil
        salvar()
    }

    /// Entra na conta Xiaomi, busca os aspiradores e guarda o token de cada um no Keychain. A senha não é guardada.
    func conectarConta(usuario: String, senha: String, depoisDaVerificacao: Bool = false) async -> Bool {
        aviso = ""
        anunciar("Conectando à conta Xiaomi.")
        verificacaoURL = nil
        entrando = true
        defer { entrando = false }
        do {
            let todos = try await XiaomiNuvem.listar(usuario: usuario, senha: senha, depoisDaVerificacao: depoisDaVerificacao)
            let aspiradoresDaConta = todos.filter { $0.modelo.lowercased().contains("vacuum") }
            guard !aspiradoresDaConta.isEmpty else {
                aviso = "A conta foi aceita, mas não há aspiradores nela."
                return false
            }
            let locais = await Miio.procurar()
            var adicionados = 0
            for a in aspiradoresDaConta {
                var candidatos = a.ip.isEmpty ? [] : [a.ip]
                candidatos += locais.map { $0.ip }.filter { !candidatos.contains($0) }
                for ip in candidatos {
                    if await adicionar(ip: ip, nome: a.nome, tokenHex: a.token) { adicionados += 1; break }
                }
            }
            XiaomiNuvem.esquecerVerificacao()
            conta = usuario
            UserDefaults.standard.set(usuario, forKey: "xiaomi.conta")
            if adicionados == 0 {
                aviso = "Conta conectada, mas nenhum aspirador respondeu na rede. Confira se o iPhone está no mesmo Wi-Fi e tente de novo."
                return false
            }
            aviso = ""
            anunciar("Conta conectada. \(adicionados) aspirador adicionado.")
            return true
        } catch XiaomiNuvem.Falha.credenciais {
            aviso = "E-mail ou senha incorretos."
        } catch XiaomiNuvem.Falha.recusada(let detalhe) {
            aviso = "A Xiaomi recusou a entrada (\(detalhe))."
        } catch XiaomiNuvem.Falha.verificacao(let url, let detalhe) {
            verificacaoURL = url
            aviso = depoisDaVerificacao
                ? "A Xiaomi ainda pede verificação de segurança (\(detalhe)). Tente conectar de novo em alguns minutos."
                : "A Xiaomi pediu uma verificação de segurança. Conclua o código enviado; a entrada continua sozinha."
            if depoisDaVerificacao { verificacaoURL = nil }
        } catch XiaomiNuvem.Falha.captcha {
            aviso = "A Xiaomi pediu um desafio de imagem (captcha) que o app ainda não consegue mostrar. Tente de novo mais tarde ou use o token manual."
        } catch {
            aviso = "Não foi possível falar com a Xiaomi. Confira a conexão e tente de novo."
        }
        if !aviso.isEmpty { anunciar(aviso) }
        return false
    }

    func sairDaConta() {
        conta = ""
        UserDefaults.standard.removeObject(forKey: "xiaomi.conta")
    }

    enum Acao { case iniciar, pausar, voltar, localizar }

    func executar(_ acao: Acao, em a: AspiradorXiaomi) async {
        let t = token(a)
        do {
            if a.protocolo == "legado" {
                let metodo = [Acao.iniciar: "app_start", .pausar: "app_pause", .voltar: "app_charge", .localizar: "find_me"][acao] ?? ""
                _ = try await Miio.chamar(ip: a.ip, tokenHex: t, metodo: metodo, parametros: [])
            } else {
                let ids: (Int, Int) = { switch acao { case .iniciar: return (2, 1); case .pausar: return (2, 2); case .voltar: return (3, 1); case .localizar: return (7, 1) } }()
                _ = try await Miio.chamar(ip: a.ip, tokenHex: t, metodo: "action", parametros: ["did": "0", "siid": ids.0, "aiid": ids.1, "in": [Any]()])
            }
            let dito = [Acao.iniciar: "Iniciando a limpeza.", .pausar: "Pausado.", .voltar: "Voltando à base.", .localizar: "Localizando."][acao] ?? ""
            aviso = ""
            anunciar(dito)
        } catch {
            aviso = "Não foi possível falar com \(a.nome). Confira se ele está ligado e na mesma rede Wi-Fi."
            anunciar(aviso)
        }
    }
}

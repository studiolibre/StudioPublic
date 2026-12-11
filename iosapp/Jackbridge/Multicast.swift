import Foundation
import CommonCrypto
import CryptoKit

/// Descoberta pela rede local por multicast e broadcast (SSDP e anúncios da Tuya). Só ouve e pergunta o que os aparelhos já respondem a qualquer
/// aplicativo da rede; nada é guardado nem enviado para fora. Usa a permissão de rede multicast do app.
enum Multicast {
    struct Pacote { let ip: String; let dados: Data }

    private static let tamanho = socklen_t(MemoryLayout<sockaddr_in>.size)

    private static func abrir(porta: UInt16) -> Int32? {
        let s = socket(AF_INET, SOCK_DGRAM, 0)
        guard s >= 0 else { return nil }
        var um: Int32 = 1
        let n = socklen_t(MemoryLayout<Int32>.size)
        setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &um, n)
        setsockopt(s, SOL_SOCKET, SO_REUSEPORT, &um, n)
        setsockopt(s, SOL_SOCKET, SO_BROADCAST, &um, n)
        var a = sockaddr_in()
        a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        a.sin_family = sa_family_t(AF_INET)
        a.sin_port = porta.bigEndian
        a.sin_addr = in_addr(s_addr: 0)
        let r = withUnsafePointer(to: &a) { p in p.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(s, $0, tamanho) } }
        guard r == 0 else { close(s); return nil }
        return s
    }

    private static func enviar(_ s: Int32, _ texto: String, _ ip: String, _ porta: UInt16) {
        var d = sockaddr_in()
        d.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        d.sin_family = sa_family_t(AF_INET)
        d.sin_port = porta.bigEndian
        guard inet_pton(AF_INET, ip, &d.sin_addr) == 1 else { return }
        let dados = Data(texto.utf8)
        _ = dados.withUnsafeBytes { b in
            withUnsafePointer(to: &d) { p in p.withMemoryRebound(to: sockaddr.self, capacity: 1) { sendto(s, b.baseAddress, dados.count, 0, $0, tamanho) } }
        }
    }

    private static func receber(_ sockets: [Int32], segundos: Double) -> [Pacote] {
        var saida: [Pacote] = []
        var buf = [UInt8](repeating: 0, count: 4096)
        let fim = Date().addingTimeInterval(segundos)
        while Date() < fim {
            var fds = sockets.map { pollfd(fd: $0, events: Int16(POLLIN), revents: 0) }
            let espera = Int32(min(250, max(1, fim.timeIntervalSinceNow * 1000)))
            guard poll(&fds, nfds_t(fds.count), espera) > 0 else { continue }
            for f in fds where f.revents & Int16(POLLIN) != 0 {
                var de = sockaddr_in()
                var n = tamanho
                let c = buf.withUnsafeMutableBytes { b in
                    withUnsafeMutablePointer(to: &de) { dp in dp.withMemoryRebound(to: sockaddr.self, capacity: 1) { recvfrom(f.fd, b.baseAddress, b.count, 0, $0, &n) } }
                }
                guard c > 0 else { continue }
                var ipTexto = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
                var origem = de.sin_addr
                inet_ntop(AF_INET, &origem, &ipTexto, socklen_t(INET_ADDRSTRLEN))
                saida.append(Pacote(ip: String(cString: ipTexto), dados: Data(buf[0..<c])))
            }
        }
        return saida
    }

    /// Procura por SSDP (aparelhos de rede em geral, televisões, pontes) e por anúncios da Tuya, em paralelo, por cerca de 7 segundos.
    static func descobrir() -> [AparelhoAchado] {
        var abertos: [Int32] = []
        defer { abertos.forEach { close($0) } }
        guard let busca = abrir(porta: 0) else { return [] }
        abertos.append(busca)
        let tuya = [UInt16(6666), 6667].compactMap { abrir(porta: $0) }
        abertos += tuya
        for _ in 0..<2 {
            enviar(busca, "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 3\r\nST: ssdp:all\r\n\r\n", "239.255.255.250", 1900)
            enviar(busca, "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1982\r\nMAN: \"ssdp:discover\"\r\nST: wifi_bulb\r\n\r\n", "239.255.255.250", 1982)
        }
        let pacotes = receber(abertos, segundos: 7)
        var porIp: [String: AparelhoAchado] = [:]
        var especifico = Set<String>()
        for p in pacotes {
            if let a = tuyaAnunciado(p) { porIp[a.id] = a; especifico.insert(a.id); continue }
            guard let texto = String(data: p.dados, encoding: .utf8), texto.hasPrefix("HTTP/1.1 200") || texto.hasPrefix("NOTIFY") else { continue }
            let (a, ehEspecifico) = classificar(texto, ip: p.ip)
            if ehEspecifico || !especifico.contains(a.id) { porIp[a.id] = a; if ehEspecifico { especifico.insert(a.id) } }
        }
        return Array(porIp.values)
    }

    private static func cabecalhos(_ texto: String) -> [String: String] {
        var c: [String: String] = [:]
        for linha in texto.components(separatedBy: "\r\n").dropFirst() {
            guard let i = linha.firstIndex(of: ":") else { continue }
            c[linha[..<i].lowercased()] = linha[linha.index(after: i)...].trimmingCharacters(in: .whitespaces)
        }
        return c
    }

    private static func classificar(_ texto: String, ip: String) -> (AparelhoAchado, Bool) {
        let c = cabecalhos(texto)
        let tudo = texto.lowercased()
        let id = "ssdp-\(ip)"
        let nao = "O Jackbridge ainda não o controla."
        func achado(_ nome: String, _ tipo: String, _ situacao: String) -> AparelhoAchado {
            AparelhoAchado(id: id, nome: nome, tipo: tipo, via: .rede, situacao: situacao, proximidade: nil)
        }
        if (c["location"] ?? "").hasPrefix("yeelight://") {
            return (achado("Lâmpada Yeelight em \(ip)", "Lâmpada Yeelight", "O Jackbridge ainda não a controla."), true)
        }
        if tudo.contains("samsung") { return (achado("Televisão Samsung em \(ip)", "Televisão Samsung", Descoberta.situacaoVerificada("TV_SAMSUNG")), true) }
        if tudo.contains("philips hue") || tudo.contains("hue-bridgeid") { return (achado("Ponte Philips Hue em \(ip)", "Ponte Philips Hue", "O Jackbridge ainda não a controla; as lâmpadas dela aparecem pela Apple Casa."), true) }
        if tudo.contains("roku") { return (achado("Roku em \(ip)", "Aparelho Roku", nao), true) }
        if tudo.contains("sonos") { return (achado("Sonos em \(ip)", "Caixa de som Sonos", nao), true) }
        if tudo.contains("googlecast") || tudo.contains("chromecast") { return (achado("Google Cast em \(ip)", "Aparelho Google Cast", "Está na rede; o Jackbridge só o controla se a conta do Google Home estiver conectada."), true) }
        let servidor = c["server"] ?? ""
        return (achado("Aparelho de rede em \(ip)", servidor.isEmpty ? "Aparelho que responde pela rede (UPnP)" : servidor, "Não é um aparelho de casa inteligente conhecido."), false)
    }

    /// Anúncio da Tuya: porta 6666 em texto aberto, porta 6667 cifrado com uma chave pública e igual para todos os aparelhos Tuya.
    private static func tuyaAnunciado(_ p: Pacote) -> AparelhoAchado? {
        guard p.dados.count > 28, p.dados.prefix(4) == Data([0x00, 0x00, 0x55, 0xAA]) else { return nil }
        let corpo = p.dados.subdata(in: (p.dados.startIndex + 20)..<(p.dados.endIndex - 8))
        var json = try? JSONSerialization.jsonObject(with: corpo) as? [String: Any]
        if json == nil {
            let chave = Data(Insecure.MD5.hash(data: Data("yGAdlopoPVldABfn".utf8)))
            let capacidade = corpo.count + 32
            var saida = Data(count: capacidade)
            var n = 0
            let r = saida.withUnsafeMutableBytes { sp in corpo.withUnsafeBytes { dp in chave.withUnsafeBytes { kp in
                CCCrypt(CCOperation(kCCDecrypt), CCAlgorithm(kCCAlgorithmAES), CCOptions(kCCOptionECBMode | kCCOptionPKCS7Padding),
                        kp.baseAddress, chave.count, nil, dp.baseAddress, corpo.count, sp.baseAddress, capacidade, &n) } } }
            if r == kCCSuccess { json = try? JSONSerialization.jsonObject(with: saida.prefix(n)) as? [String: Any] }
        }
        guard let j = json else { return nil }
        let ip = (j["ip"] as? String) ?? p.ip
        let versao = (j["version"] as? String).map { ", protocolo \($0)" } ?? ""
        return AparelhoAchado(id: "ssdp-\(ip)", nome: "Aparelho Tuya em \(ip)", tipo: "Aparelho Tuya (lâmpada, tomada ou sensor)\(versao)", via: .rede,
                              situacao: "Está na rede local; o Jackbridge o controla se ele estiver na sua conta Tuya.", proximidade: nil)
    }
}

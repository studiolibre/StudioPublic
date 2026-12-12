import Foundation
import Network
import UIKit

/// Dados públicos da TV encontrados na rede (o token fica no Cofre, nunca aqui).
struct DadosDaTV: Codable, Equatable, Identifiable {
    var ip: String
    var nome: String
    var modelo: String
    var mac: String
    /// Verdadeiro para Samsung de antes de 2016 (controle só por teclas, sem estado).
    var antiga: Bool? = nil
    var id: String { ip }
}

enum ErroTV: Error { case semTV, recusada }

/// Aceita o certificado da própria TV (ela usa um certificado autoassinado), só para endereços da rede local.
final class ConfiaNaTV: NSObject, URLSessionDelegate {
    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        let host = challenge.protectionSpace.host
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
           let trust = challenge.protectionSpace.serverTrust, Self.redeLocal(host) {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.performDefaultHandling, nil)
        }
    }

    static func redeLocal(_ host: String) -> Bool {
        if host.hasPrefix("192.168.") || host.hasPrefix("10.") { return true }
        if host.hasPrefix("172."), let n = Int(host.split(separator: ".").dropFirst().first ?? ""), (16...31).contains(n) { return true }
        return false
    }
}

/// Televisão Samsung (Tizen, 2016 em diante) controlada pela rede local da casa, sem nuvem e sem conta.
@MainActor
final class Televisao: ObservableObject {
    @Published private(set) var dados: DadosDaTV?
    @Published private(set) var ligada: Bool?
    @Published private(set) var pareada: Bool = Cofre.ler("tv.token") != nil || Cofre.ler("tv.antiga") != nil
    @Published private(set) var encontradas: [DadosDaTV] = []
    @Published private(set) var procurando = false
    @Published var aviso: String = ""

    private static let chaveDados = "tv.dados"
    private let sessao: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 40
        return URLSession(configuration: c, delegate: ConfiaNaTV(), delegateQueue: nil)
    }()

    init() {
        if let d = UserDefaults.standard.data(forKey: Self.chaveDados), let v = try? JSONDecoder().decode(DadosDaTV.self, from: d) {
            dados = v
        }
    }

    private func anunciar(_ texto: String) {
        UIAccessibility.post(notification: .announcement, argument: texto)
    }

    // MARK: Descoberta

    /// Sessão que aceita o certificado autoassinado da TV, usada na porta segura (8002) das televisões que não respondem na 8001.
    private nonisolated static let sessaoSegura: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        return URLSession(configuration: c, delegate: ConfiaNaTV(), delegateQueue: nil)
    }()

    /// Consulta o endereço de informações da TV (sem autenticação). Responde só se for uma TV Samsung.
    /// Tenta a porta comum (8001) e, se ela não responder, a porta segura (8002), que alguns modelos usam sozinha.
    nonisolated static func consultar(_ ip: String, tempo: TimeInterval = 1.2) async -> (DadosDaTV, String?)? {
        if let r = await consultar(ip, esquema: "http", porta: 8001, sessao: URLSession.shared, tempo: tempo) { return r }
        if let r = await consultar(ip, esquema: "https", porta: 8002, sessao: sessaoSegura, tempo: tempo) { return r }
        if let antiga = await SamsungAntiga.consultar(ip, tempo: tempo) { return (antiga, nil) }
        return nil
    }

    /// Consulta o endereço de uma TV já escolhida, pelo caminho do tipo dela.
    nonisolated static func consultarSalva(_ d: DadosDaTV, tempo: TimeInterval) async -> (DadosDaTV, String?)? {
        if d.antiga == true {
            guard let r = await SamsungAntiga.consultar(d.ip, tempo: tempo) else { return nil }
            return (r, nil)
        }
        return await consultar(d.ip, tempo: tempo)
    }

    var antiga: Bool { dados?.antiga == true }

    private nonisolated static func consultar(_ ip: String, esquema: String, porta: Int, sessao: URLSession, tempo: TimeInterval) async -> (DadosDaTV, String?)? {
        var partes = URLComponents()
        partes.scheme = esquema
        partes.host = ip
        partes.port = porta
        partes.path = "/api/v2/"
        guard let url = partes.url else { return nil }
        let pedido = URLRequest(url: url, timeoutInterval: tempo)
        guard let (corpo, resp) = try? await sessao.data(for: pedido),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let j = try? JSONSerialization.jsonObject(with: corpo) as? [String: Any],
              let d = j["device"] as? [String: Any] else { return nil }
        let tipo = (d["type"] as? String) ?? ""
        let modelo = (d["modelName"] as? String) ?? ""
        guard tipo.lowercased().contains("samsung") || modelo.isEmpty == false else { return nil }
        let nome = (d["name"] as? String).map { $0.removingPercentEncoding ?? $0 } ?? "Televisão"
        let mac = (d["wifiMac"] as? String) ?? ""
        return (DadosDaTV(ip: ip, nome: nome, modelo: modelo, mac: mac), d["PowerState"] as? String)
    }

    nonisolated static func ipLocal() -> String? {
        var achado: String?
        var lista: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&lista) == 0, let primeiro = lista else { return nil }
        defer { freeifaddrs(lista) }
        for p in sequence(first: primeiro, next: { $0.pointee.ifa_next }) {
            let i = p.pointee
            guard let endereco = i.ifa_addr, endereco.pointee.sa_family == UInt8(AF_INET),
                  String(cString: i.ifa_name) == "en0" else { continue }
            var nome = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            getnameinfo(endereco, socklen_t(endereco.pointee.sa_len), &nome, socklen_t(nome.count), nil, 0, NI_NUMERICHOST)
            achado = String(cString: nome)
        }
        return achado
    }

    /// Procura TVs Samsung na rede Wi-Fi da casa (mesma faixa de endereços do iPhone).
    func procurar() async {
        procurando = true
        encontradas = []
        aviso = ""
        defer { procurando = false }
        guard let meu = Self.ipLocal() else {
            aviso = "O iPhone não está em uma rede Wi-Fi. Conecte-o ao Wi-Fi da casa e tente de novo."
            return
        }
        let base = meu.split(separator: ".").prefix(3).joined(separator: ".")
        var achadas: [DadosDaTV] = []
        await withTaskGroup(of: DadosDaTV?.self) { grupo in
            for n in 1...254 {
                grupo.addTask { await Self.consultar("\(base).\(n)")?.0 }
            }
            for await d in grupo { if let d = d { achadas.append(d) } }
        }
        encontradas = achadas.sorted { $0.ip < $1.ip }
        if achadas.isEmpty {
            aviso = "Nenhuma televisão compatível foi encontrada. Hoje o app controla televisões Samsung conectadas ao Wi-Fi; outras marcas e televisões fora da rede ainda não são compatíveis (o Bluetooth da televisão não permite esse controle). Se a sua é Samsung, confira se está ligada, na mesma rede do iPhone (por Wi-Fi ou por cabo) e se o acesso à rede local está permitido em Ajustes do iPhone, Jackbridge, ou informe o endereço da televisão."
        } else {
            anunciar(achadas.count == 1 ? "Uma TV encontrada: \(achadas[0].nome)." : "\(achadas.count) TVs encontradas.")
        }
    }

    /// Usa um endereço informado (por exemplo, lido da tela da TV pela câmera).
    func usarEndereco(_ ip: String) async {
        aviso = ""
        if let (d, _) = await Self.consultar(ip, tempo: 3) {
            escolher(d)
        } else {
            aviso = "Não encontrei uma televisão compatível no endereço \(ip). Confira se ela está ligada (não em espera) e na mesma rede do iPhone. Se a televisão usa cabo de rede, o endereço dela pode ser outro: veja o endereço atual nas informações de rede da televisão e informe-o aqui."
        }
    }

    func escolher(_ d: DadosDaTV) {
        if d.ip != dados?.ip || d.antiga != dados?.antiga { Cofre.apagar("tv.token"); Cofre.apagar("tv.antiga"); pareada = false }
        dados = d
        if let json = try? JSONEncoder().encode(d) { UserDefaults.standard.set(json, forKey: Self.chaveDados) }
    }

    func esquecer() {
        dados = nil
        ligada = nil
        pareada = false
        Cofre.apagar("tv.token")
        Cofre.apagar("tv.antiga")
        UserDefaults.standard.removeObject(forKey: Self.chaveDados)
    }

    // MARK: Estado

    func atualizarEstado() async {
        guard let d = dados else { return }
        let resposta = await Self.consultarSalva(d, tempo: 2)
        AvisosCasa.conferir(fonte: "tv", [Dispositivo(chave: "tv-" + d.ip, nome: d.nome, local: "Televisão", alcancavel: resposta != nil)])
        if let (novo, energia) = resposta {
            ligada = (energia ?? "on").lowercased() != "standby"
            if novo.mac != d.mac && !novo.mac.isEmpty { escolher(DadosDaTV(ip: d.ip, nome: novo.nome, modelo: novo.modelo, mac: novo.mac, antiga: d.antiga)) }
        } else {
            ligada = false
        }
    }

    /// Conferência sem tela (segundo plano): consulta a televisão pareada, se houver, e entrega o resultado ao vigia.
    nonisolated static func verificarSalva() async {
        guard let d = UserDefaults.standard.data(forKey: chaveDados), let tv = try? JSONDecoder().decode(DadosDaTV.self, from: d) else { return }
        let resposta = await consultarSalva(tv, tempo: 3)
        AvisosCasa.conferir(fonte: "tv", [Dispositivo(chave: "tv-" + tv.ip, nome: tv.nome, local: "Televisão", alcancavel: resposta != nil)])
    }

    // MARK: Controle

    private func abrir() async throws -> URLSessionWebSocketTask {
        guard let d = dados else { throw ErroTV.semTV }
        let nome = Data("Jackbridge".utf8).base64EncodedString()
        var endereco = "wss://\(d.ip):8002/api/v2/channels/samsung.remote.control?name=\(nome)"
        if let t = Cofre.ler("tv.token") { endereco += "&token=\(t)" }
        guard let url = URL(string: endereco) else { throw ErroTV.semTV }
        let tarefa = sessao.webSocketTask(with: url)
        tarefa.resume()
        let limite = Date().addingTimeInterval(40)
        while Date() < limite {
            let msg = try await tarefa.receive()
            guard case .string(let texto) = msg,
                  let j = try? JSONSerialization.jsonObject(with: Data(texto.utf8)) as? [String: Any],
                  let evento = j["event"] as? String else { continue }
            if evento == "ms.channel.connect" {
                if let t = (j["data"] as? [String: Any])?["token"] as? String { Cofre.gravar("tv.token", t) }
                pareada = true
                return tarefa
            }
            if evento == "ms.channel.timeOut" || evento.hasPrefix("ms.error") {
                tarefa.cancel(with: .normalClosure, reason: nil)
                throw ErroTV.recusada
            }
        }
        tarefa.cancel(with: .normalClosure, reason: nil)
        throw ErroTV.recusada
    }

    /// Conecta e, na primeira vez, a TV mostra um pedido de permissão que deve ser aceito com o controle remoto.
    func parear() async {
        if antiga && Cofre.ler("tv.antiga") == nil {
            anunciar("A TV vai mostrar um pedido de permissão. Aperte agora a seta para a esquerda do controle remoto da TV e depois o botão OK. Você tem cerca de 40 segundos.")
        } else if !antiga && Cofre.ler("tv.token") == nil {
            anunciar("A TV vai mostrar um pedido de permissão. Aperte agora o botão central, o OK, do controle remoto da TV. Você tem cerca de 40 segundos.")
        }
        await enviar([])
        if pareada && aviso.isEmpty { anunciar("TV pareada.") }
    }

    private func enviarAntiga(_ teclas: [String]) async {
        guard let d = dados else { return }
        do {
            try await SamsungAntiga.enviar(ip: d.ip, modelo: d.modelo, teclas: teclas)
            Cofre.gravar("tv.antiga", "sim")
            pareada = true
            aviso = ""
        } catch ErroTV.recusada {
            aviso = "A TV não permitiu o Jackbridge. Toque em Conectar de novo e, quando ela pedir permissão, aperte a seta para a esquerda do controle remoto e depois o botão OK, sem precisar ver a tela."
        } catch {
            aviso = "Não foi possível falar com a TV. Confira se ela está ligada e na mesma rede do iPhone (por Wi-Fi ou por cabo)."
        }
        await atualizarEstado()
    }

    func enviar(_ teclas: [String]) async {
        if antiga { await enviarAntiga(teclas); return }
        do {
            let t = try await abrir()
            for k in teclas {
                let corpo: [String: Any] = ["method": "ms.remote.control",
                                            "params": ["Cmd": "Click", "DataOfCmd": k, "Option": "false", "TypeOfRemote": "SendRemoteKey"]]
                let json = try JSONSerialization.data(withJSONObject: corpo)
                try await t.send(.string(String(decoding: json, as: UTF8.self)))
                try? await Task.sleep(nanoseconds: 150_000_000)
            }
            try? await Task.sleep(nanoseconds: 200_000_000)
            t.cancel(with: .normalClosure, reason: nil)
            aviso = ""
        } catch ErroTV.recusada {
            aviso = "A TV não permitiu o Jackbridge. Toque em Conectar de novo e, em seguida, aperte o botão central, o OK, do controle remoto da TV, que aceita o pedido Permitir sem precisar ver a tela. Use Ler a tela da TV para conferir o que ela mostra."
        } catch {
            aviso = "Não foi possível falar com a TV. Confira se ela está ligada e na mesma rede Wi-Fi do iPhone."
        }
        await atualizarEstado()
    }

    func alternarEnergia() async {
        if antiga {
            await enviarAntiga(["KEY_POWER"])
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            await atualizarEstado()
            if ligada == true, aviso.isEmpty { return }
            if aviso.isEmpty { aviso = "Essa televisão é de um modelo antigo e talvez não ligue pela rede. Se ela não ligou, use o controle remoto." }
            return
        }
        if ligada == true {
            await enviar(["KEY_POWER"])
        } else {
            await ligarPorRede()
            try? await Task.sleep(nanoseconds: 4_000_000_000)
            await atualizarEstado()
            if ligada != true {
                aviso = "A TV não ligou. Na TV, ative a opção de ligar pelo celular em Configurações, Geral, Rede, Configurações de especialista, Ligar com celular. Se ela estiver sem rede em espera, use o controle remoto."
            } else {
                aviso = ""
            }
        }
    }

    /// Liga a TV com o pacote de rede Wake-on-LAN (precisa do endereço físico da TV, que o app obtém sozinho).
    private func ligarPorRede() async {
        guard let d = dados, d.mac.isEmpty == false else {
            aviso = "Não tenho o endereço físico da TV para ligá-la. Ligue-a uma vez com o controle remoto e tente de novo."
            return
        }
        let bytes = d.mac.split(whereSeparator: { ":-".contains($0) }).compactMap { UInt8($0, radix: 16) }
        guard bytes.count == 6 else { return }
        let pacote = Data(Array(repeating: 0xFF, count: 6) + Array((0..<16).flatMap { _ in bytes }))
        for destino in ["255.255.255.255", d.ip] {
            let con = NWConnection(host: NWEndpoint.Host(destino), port: 9, using: .udp)
            con.start(queue: .global())
            con.send(content: pacote, completion: .contentProcessed { _ in con.cancel() })
        }
    }
}

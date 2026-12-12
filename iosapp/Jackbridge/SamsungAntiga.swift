import Foundation
import Network

/// Televisão Samsung de antes de 2016: controle por teclas pela rede local (porta 55000), sem nuvem e sem conta.
/// Esse protocolo só envia teclas; a televisão não informa o estado. O primeiro pareamento pede uma permissão na própria TV.
enum SamsungAntiga {
    static let porta: UInt16 = 55000
    /// Identificador fixo do Jackbridge: a TV guarda a permissão por ele, então não pode mudar.
    static let idFixo = "02-4A-42-00-00-01"

    private final class UmaVez: @unchecked Sendable {
        private let trava = NSLock()
        private var feito = false
        func vez() -> Bool {
            trava.lock(); defer { trava.unlock() }
            if feito { return false }
            feito = true
            return true
        }
    }

    // MARK: Formato dos pacotes

    private static func serializar(_ d: Data) -> Data { Data([UInt8(d.count & 255), UInt8((d.count >> 8) & 255)]) + d }
    private static func texto(_ s: String) -> Data { serializar(Data(Data(s.utf8).base64EncodedString().utf8)) }
    private static func pacote(app: String, carga: Data) -> Data { Data([0]) + serializar(Data(app.utf8)) + serializar(carga) }

    // MARK: Conexão

    private static func ligar(_ con: NWConnection) async throws {
        let uma = UmaVez()
        try await withCheckedThrowingContinuation { (c: CheckedContinuation<Void, Error>) in
            con.stateUpdateHandler = { estado in
                switch estado {
                case .ready: if uma.vez() { c.resume() }
                case .failed(let e): if uma.vez() { c.resume(throwing: e) }
                case .waiting(let e): if uma.vez() { con.cancel(); c.resume(throwing: e) }
                case .cancelled: if uma.vez() { c.resume(throwing: ErroTV.semTV) }
                default: break
                }
            }
            con.start(queue: .global())
        }
    }

    private static func escrever(_ con: NWConnection, _ d: Data) async throws {
        try await withCheckedThrowingContinuation { (c: CheckedContinuation<Void, Error>) in
            con.send(content: d, completion: .contentProcessed { e in
                if let e = e { c.resume(throwing: e) } else { c.resume() }
            })
        }
    }

    private static func receber(_ con: NWConnection, _ n: Int) async throws -> [UInt8] {
        try await withCheckedThrowingContinuation { (c: CheckedContinuation<[UInt8], Error>) in
            con.receive(minimumIncompleteLength: n, maximumLength: n) { dado, _, _, erro in
                if let erro = erro { c.resume(throwing: erro) }
                else if let d = dado, d.count == n { c.resume(returning: Array(d)) }
                else { c.resume(throwing: ErroTV.semTV) }
            }
        }
    }

    /// Lê uma mensagem da TV e devolve só a carga (o que importa é o código de resposta).
    private static func ler(_ con: NWConnection) async throws -> [UInt8] {
        _ = try await receber(con, 1)
        let a = try await receber(con, 2)
        let na = Int(a[0]) | (Int(a[1]) << 8)
        if na > 0 { _ = try await receber(con, na) }
        let b = try await receber(con, 2)
        let nb = Int(b[0]) | (Int(b[1]) << 8)
        return nb > 0 ? try await receber(con, nb) : []
    }

    private static func comTempo<T: Sendable>(_ segundos: Double, _ operacao: @escaping @Sendable () async throws -> T) async throws -> T {
        try await withThrowingTaskGroup(of: T.self) { grupo in
            grupo.addTask { try await operacao() }
            grupo.addTask {
                try await Task.sleep(nanoseconds: UInt64(segundos * 1_000_000_000))
                throw ErroTV.semTV
            }
            guard let primeiro = try await grupo.next() else { throw ErroTV.semTV }
            grupo.cancelAll()
            return primeiro
        }
    }

    // MARK: Uso

    /// Conecta, pede permissão (na primeira vez a TV mostra o pedido) e envia as teclas. Lança `recusada` se a TV negar.
    nonisolated static func enviar(ip: String, modelo: String, teclas: [String]) async throws {
        let con = NWConnection(host: NWEndpoint.Host(ip), port: NWEndpoint.Port(rawValue: porta)!, using: .tcp)
        let appDaTV = "iphone.\(modelo).iapp.samsung"
        let meuIP = Televisao.ipLocal() ?? "192.168.0.2"
        try await comTempo(45) {
            try await withTaskCancellationHandler {
                try await ligar(con)
                let carga = Data([0x64, 0x00]) + texto(meuIP) + texto(idFixo) + texto("Jackbridge")
                try await escrever(con, pacote(app: "iphone..iapp.samsung", carga: carga))
                var aceito = false
                while !aceito {
                    let r = try await ler(con)
                    if r == [0x64, 0, 1, 0] { aceito = true }
                    else if r == [0x64, 0, 0, 0] || r.first == 0x65 || r == [0, 0, 0, 0] { throw ErroTV.recusada }
                    // 0x0a: a TV aguarda a permissão; qualquer outra mensagem também espera.
                }
                for k in teclas {
                    try await escrever(con, pacote(app: appDaTV, carga: Data([0, 0, 0]) + texto(k)))
                    try? await Task.sleep(nanoseconds: 200_000_000)
                }
                try? await Task.sleep(nanoseconds: 200_000_000)
            } onCancel: { con.cancel() }
        }
        con.cancel()
    }

    /// Reconhece uma Samsung antiga no endereço: a porta 55000 aceita conexão e a descrição de rede da TV cita a Samsung.
    nonisolated static func consultar(_ ip: String, tempo: TimeInterval = 1.2) async -> DadosDaTV? {
        let con = NWConnection(host: NWEndpoint.Host(ip), port: NWEndpoint.Port(rawValue: porta)!, using: .tcp)
        let aberta: Bool = await {
            do { try await comTempo(tempo) { try await ligar(con) }; return true } catch { return false }
        }()
        con.cancel()
        guard aberta else { return nil }
        var partes = URLComponents()
        partes.scheme = "http"; partes.host = ip; partes.port = 52235; partes.path = "/dmr/SamsungMRDesc.xml"
        guard let url = partes.url,
              let (corpo, _) = try? await URLSession.shared.data(for: URLRequest(url: url, timeoutInterval: max(tempo, 2))),
              let xml = String(data: corpo, encoding: .utf8), xml.localizedCaseInsensitiveContains("samsung") else { return nil }
        func campo(_ nome: String) -> String {
            guard let a = xml.range(of: "<\(nome)>"), let b = xml.range(of: "</\(nome)>", range: a.upperBound..<xml.endIndex) else { return "" }
            return String(xml[a.upperBound..<b.lowerBound])
        }
        let modelo = campo("modelName")
        var nome = campo("friendlyName")
        if nome.hasPrefix("[TV]") { nome = String(nome.dropFirst(4)) }
        if nome.isEmpty { nome = "Televisão Samsung" }
        return DadosDaTV(ip: ip, nome: nome, modelo: modelo, mac: "", antiga: true)
    }
}

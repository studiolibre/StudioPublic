import Foundation
import CryptoKit

/// Entrada na conta Xiaomi para obter o token dos aspiradores. Só o e-mail e a senha digitados são usados, uma vez;
/// a senha nunca é guardada. O token vai para o Keychain e depois disso o controle é local, sem nuvem.
enum XiaomiNuvem {
    struct Aparelho {
        let nome: String
        let modelo: String
        let token: String
        let ip: String
        let did: String
    }

    enum Falha: Error {
        case credenciais
        case verificacao(URL?, String)
        case captcha
        case recusada(String)
        case rede
        case sessao
    }

    private static let regioes = ["de", "us", "sg", "cn", "ru", "i2"]

    /// Entra na conta e devolve os aparelhos de todas as regiões.
    static func listar(usuario: String, senha: String, depoisDaVerificacao: Bool = false) async throws -> [Aparelho] {
        let sessao: Sessao
        DiagnosticoXiaomi.anotar("listar: depois da verificação \(depoisDaVerificacao ? "sim" : "não"), dados pendentes \(pendente != nil ? "sim" : "não"), token da verificação \(tokenDaVerificacao() != nil ? "sim" : "não")")
        if depoisDaVerificacao, let p = pendente, let t = tokenDaVerificacao() {
            sessao = Sessao(userId: p.userId, servico: t, ssecurity: p.ssecurity)
        } else {
            if depoisDaVerificacao { DiagnosticoXiaomi.anotar("listar: faltou dado da verificação; entrando de novo com a senha") }
            sessao = try await entrar(usuario: usuario, senha: senha)
        }
        var todos: [String: Aparelho] = [:]
        for regiao in regioes {
            do {
                let lista = try await aparelhos(sessao, regiao: regiao)
                DiagnosticoXiaomi.anotar("região \(regiao): \(lista.count) aparelhos")
                for a in lista { todos[a.did] = a }
            } catch {
                DiagnosticoXiaomi.anotar("região \(regiao): falhou (\(error))")
            }
        }
        return Array(todos.values).sorted { $0.nome < $1.nome }
    }

    // MARK: Entrada

    private struct Sessao {
        let userId: String
        let servico: String
        let ssecurity: String
    }

    /// Dados da primeira resposta da Xiaomi, usados quando a verificação de segurança termina na janela do app.
    static var pendente: (userId: String, ssecurity: String)?

    static func tokenDaVerificacao() -> String? {
        let l = UserDefaults.standard.array(forKey: "xiaomi.cookies") as? [[String: String]] ?? []
        return l.first { $0["name"] == "serviceToken" && !($0["value"] ?? "").isEmpty }?["value"]
    }

    static func codigoPublico(_ r: [String: Any]) -> String { codigoDaResposta(r) }

    private static func codigoDaResposta(_ r: [String: Any]) -> String {
        "código \(r["code"] ?? "?"), \((r["desc"] as? String) ?? "sem descrição")"
    }

    /// Mesmo agente de navegação no login e na janela de verificação, para a Xiaomi reconhecer o aparelho.
    static var agente: String {
        if let v = UserDefaults.standard.string(forKey: "xiaomi.agente") { return v }
        let letras = Array("ABCDEF")
        let v = "Android-7.1.1-1.0.0-ONEPLUS A3010-136-\(String((0..<13).map { _ in letras.randomElement()! })) APP/xiaomi.smarthome APPV/62830"
        UserDefaults.standard.set(v, forKey: "xiaomi.agente")
        return v
    }

    private static func novaSessao() -> (URLSession, HTTPCookieStorage) {
        let armazem = HTTPCookieStorage()
        let cfg = URLSessionConfiguration.ephemeral
        cfg.httpCookieStorage = armazem
        cfg.httpCookieAcceptPolicy = .always
        cfg.httpShouldSetCookies = true
        cfg.httpAdditionalHeaders = ["User-Agent": agente]
        return (URLSession(configuration: cfg), armazem)
    }

    /// Identificador do aparelho, fixo, para a Xiaomi reconhecer o iPhone depois da verificação de segurança.
    static var idDoAparelho: String {
        if let v = UserDefaults.standard.string(forKey: "xiaomi.deviceId") { return v }
        let letras = Array("abcdefghijklmnopqrstuvwxyz")
        let v = String((0..<6).map { _ in letras.randomElement()! })
        UserDefaults.standard.set(v, forKey: "xiaomi.deviceId")
        return v
    }

    /// Guarda os cookies da verificação feita na janela do app, para o próximo login usá-los.
    static func guardarCookiesDaVerificacao(_ cookies: [HTTPCookie]) {
        let l = cookies.filter { $0.domain.contains("xiaomi.com") || $0.domain.contains("mi.com") }
            .map { ["name": $0.name, "value": $0.value, "domain": $0.domain, "path": $0.path] }
        UserDefaults.standard.set(l, forKey: "xiaomi.cookies")
    }

    private static func restaurarCookies(em armazem: HTTPCookieStorage) {
        let l = UserDefaults.standard.array(forKey: "xiaomi.cookies") as? [[String: String]] ?? []
        for d in l {
            if let c = HTTPCookie(properties: [.name: d["name"] ?? "", .value: d["value"] ?? "", .domain: d["domain"] ?? ".xiaomi.com", .path: d["path"] ?? "/"]) { armazem.setCookie(c) }
        }
    }

    static func esquecerVerificacao() { UserDefaults.standard.removeObject(forKey: "xiaomi.cookies") }

    private static func cookie(_ nome: String, _ valor: String, em armazem: HTTPCookieStorage) {
        if let c = HTTPCookie(properties: [.name: nome, .value: valor, .domain: ".xiaomi.com", .path: "/"]) { armazem.setCookie(c) }
    }

    static func json(_ dados: Data) -> [String: Any]? {
        var texto = String(decoding: dados, as: UTF8.self)
        texto = texto.replacingOccurrences(of: "&&&START&&&", with: "")
        return (try? JSONSerialization.jsonObject(with: Data(texto.utf8))) as? [String: Any]
    }

    private static func formulario(_ campos: [(String, String)]) -> Data {
        let permitido = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
        let texto = campos.map { k, v in
            "\(k.addingPercentEncoding(withAllowedCharacters: permitido) ?? k)=\(v.addingPercentEncoding(withAllowedCharacters: permitido) ?? v)"
        }.joined(separator: "&")
        return Data(texto.utf8)
    }

    private static func entrar(usuario: String, senha: String) async throws -> Sessao {
        let (rede, armazem) = novaSessao()
        restaurarCookies(em: armazem)
        if !(armazem.cookies ?? []).contains(where: { $0.name == "userId" }) { cookie("userId", usuario, em: armazem) }
        cookie("sdkVersion", "3.8.6", em: armazem)
        cookie("deviceId", idDoAparelho, em: armazem)
        do {
            // Passo 1: pede a assinatura de entrada.
            let (d1, _) = try await rede.data(from: URL(string: "https://account.xiaomi.com/pass/serviceLogin?sid=xiaomiio&_json=true")!)
            let r1 = json(d1)
            DiagnosticoXiaomi.anotar("entrar passo 1: \(codigoDaResposta(r1 ?? [:])), campos: \((r1 ?? [:]).keys.sorted().joined(separator: " ")), cookies restaurados: \((armazem.cookies ?? []).map { $0.name }.sorted().joined(separator: " "))")
            // Depois da verificação, o cookie de sessão faz esta primeira resposta já trazer a chave e o endereço de retorno.
            if let ss = r1?["ssecurity"] as? String, !ss.isEmpty, let loc = r1?["location"] as? String, !loc.isEmpty, let u = URL(string: loc) {
                _ = try await rede.data(from: u)
                if let t = armazem.cookies?.first(where: { $0.name == "serviceToken" && !$0.value.isEmpty })?.value {
                    return Sessao(userId: "\(r1?["userId"] ?? usuario)", servico: t, ssecurity: ss)
                }
            }
            let assinatura = (r1?["_sign"] as? String) ?? ""
            // Passo 2: envia o usuário e o resumo (MD5) da senha.
            var pedido = URLRequest(url: URL(string: "https://account.xiaomi.com/pass/serviceLoginAuth2")!)
            pedido.httpMethod = "POST"
            pedido.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
            let resumo = Insecure.MD5.hash(data: Data(senha.utf8)).map { String(format: "%02X", $0) }.joined()
            var campos: [(String, String)] = [("sid", "xiaomiio"), ("hash", resumo), ("callback", "https://sts.api.io.mi.com/sts"),
                                              ("qs", "%3Fsid%3Dxiaomiio%26_json%3Dtrue"), ("user", usuario), ("_json", "true")]
            if !assinatura.isEmpty { campos.append(("_sign", assinatura)) }
            pedido.httpBody = formulario(campos)
            let (d2, _) = try await rede.data(for: pedido)
            guard let r2 = json(d2) else { DiagnosticoXiaomi.anotar("entrar passo 2: resposta ilegível"); throw Falha.rede }
            DiagnosticoXiaomi.anotar("entrar passo 2: resultado \(r2["result"] ?? "?"), \(codigoDaResposta(r2)), campos: \(r2.keys.sorted().joined(separator: " ")), ssecurity \(((r2["ssecurity"] as? String) ?? "").isEmpty ? "não" : "sim"), endereço de retorno \(((r2["location"] as? String) ?? "").isEmpty ? "não" : "sim")")
            guard (r2["result"] as? String) == "ok" else {
                if "\(r2["code"] ?? "")" == "70016" || "\(r2["code"] ?? "")" == "70002" { throw Falha.credenciais }
                throw Falha.recusada(codigoDaResposta(r2))
            }
            // Código 0 com ssecurity e endereço de retorno é entrada concluída, mesmo que a resposta traga um aviso (como termos).
            guard let ssecurity = r2["ssecurity"] as? String, !ssecurity.isEmpty,
                  let local = r2["location"] as? String, !local.isEmpty, let url = URL(string: local) else {
                if let aviso = r2["notificationUrl"] as? String, !aviso.isEmpty {
                let completo = aviso.hasPrefix("http") ? aviso : "https://account.xiaomi.com" + aviso
                DiagnosticoXiaomi.anotar("entrar: a Xiaomi pediu verificação em \(DiagnosticoXiaomi.local(URL(string: completo)))")
                throw Falha.verificacao(URL(string: completo), codigoDaResposta(r2) + ", campos: " + r2.keys.sorted().joined(separator: " "))
            }
            if let captcha = r2["captchaUrl"] as? String, !captcha.isEmpty { throw Falha.captcha }
                throw Falha.recusada(codigoDaResposta(r2))
            }
            let idUsuario = "\(r2["userId"] ?? "")"
            // Passo 3: troca o endereço de retorno pelo token de serviço, entregue num cookie.
            _ = try await rede.data(from: url)
            let c = armazem.cookies?.first { $0.name == "serviceToken" && !$0.value.isEmpty }
            DiagnosticoXiaomi.anotar("entrar passo 3: token de serviço \(c != nil ? "sim" : "não"), cookies: \((armazem.cookies ?? []).map { $0.name }.sorted().joined(separator: " "))")
            guard let servico = c?.value else { throw Falha.sessao }
            return Sessao(userId: idUsuario, servico: servico, ssecurity: ssecurity)
        } catch let f as Falha {
            throw f
        } catch {
            throw Falha.rede
        }
    }

    // MARK: Lista de aparelhos

    private static func aparelhos(_ s: Sessao, regiao: String) async throws -> [Aparelho] {
        let host = (regiao == "cn" ? "" : "\(regiao).") + "api.io.mi.com"
        let caminho = "/home/device_list"
        let url = URL(string: "https://\(host)/app\(caminho)")!
        let nonce = gerarNonce()
        let nonceAssinado = assinar(ssecurity: s.ssecurity, nonce: nonce)
        var campos: [(String, String)] = [("data", #"{"getVirtualModel":true,"getHuamiDevices":1,"get_split_device":false,"support_smart_home":true}"#)]
        campos.append(("rc4_hash__", assinaturaCifrada(caminho: caminho, campos: campos, nonceAssinado: nonceAssinado)))
        campos = campos.map { ($0.0, cifrarRC4(chave: nonceAssinado, texto: Data($0.1.utf8))) }
        campos.append(("signature", assinaturaCifrada(caminho: caminho, campos: campos, nonceAssinado: nonceAssinado)))
        campos.append(("ssecurity", s.ssecurity))
        campos.append(("_nonce", nonce))

        var pedido = URLRequest(url: url)
        pedido.httpMethod = "POST"
        pedido.httpBody = formulario(campos)
        let cookies = "userId=\(s.userId); yetAnotherServiceToken=\(s.servico); serviceToken=\(s.servico); locale=pt_BR; timezone=GMT-03:00; is_daylight=0; dst_offset=0; channel=MI_APP_STORE"
        for (k, v) in ["Cookie": cookies, "Accept-Encoding": "identity", "x-xiaomi-protocal-flag-cli": "PROTOCAL-HTTP2",
                       "Content-Type": "application/x-www-form-urlencoded", "MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4",
                       "User-Agent": "Android-7.1.1-1.0.0-ONEPLUS A3010-136-ABCDEFABCDEFA APP/xiaomi.smarthome APPV/62830"] {
            pedido.setValue(v, forHTTPHeaderField: k)
        }
        let cfg = URLSessionConfiguration.ephemeral
        cfg.httpShouldSetCookies = false
        let (dados, resp) = try await URLSession(configuration: cfg).data(for: pedido)
        if (resp as? HTTPURLResponse)?.statusCode == 403 { throw Falha.sessao }
        guard let cifrado = Data(base64Encoded: String(decoding: dados, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)),
              let chave = Data(base64Encoded: nonceAssinado) else { throw Falha.rede }
        let aberto = rc4(chave: chave, dados: cifrado)
        guard let raiz = (try? JSONSerialization.jsonObject(with: aberto)) as? [String: Any],
              let resultado = raiz["result"] as? [String: Any], let lista = resultado["list"] as? [[String: Any]] else { return [] }
        return lista.compactMap { d in
            guard let token = d["token"] as? String, token.count == 32 else { return nil }
            return Aparelho(nome: (d["name"] as? String) ?? "Aparelho Xiaomi", modelo: (d["model"] as? String) ?? "",
                            token: token, ip: (d["localip"] as? String) ?? "", did: "\(d["did"] ?? "")")
        }
    }

    // MARK: Criptografia do protocolo da nuvem Xiaomi

    private static func gerarNonce() -> String {
        var bytes = (0..<8).map { _ in UInt8.random(in: 0...255) }
        var minutos = Int(Date().timeIntervalSince1970 * 1000) / 60000
        var cauda: [UInt8] = []
        while minutos > 0 { cauda.insert(UInt8(minutos & 0xFF), at: 0); minutos >>= 8 }
        bytes += cauda
        return Data(bytes).base64EncodedString()
    }

    private static func assinar(ssecurity: String, nonce: String) -> String {
        var h = SHA256()
        h.update(data: Data(base64Encoded: ssecurity) ?? Data())
        h.update(data: Data(base64Encoded: nonce) ?? Data())
        return Data(h.finalize()).base64EncodedString()
    }

    private static func assinaturaCifrada(caminho: String, campos: [(String, String)], nonceAssinado: String) -> String {
        var partes = ["POST", caminho] + campos.map { "\($0.0)=\($0.1)" }
        partes.append(nonceAssinado)
        return Data(Insecure.SHA1.hash(data: Data(partes.joined(separator: "&").utf8))).base64EncodedString()
    }

    private static func cifrarRC4(chave: String, texto: Data) -> String {
        rc4(chave: Data(base64Encoded: chave) ?? Data(), dados: texto).base64EncodedString()
    }

    /// RC4 com descarte dos primeiros 1024 bytes, como o protocolo da Xiaomi exige.
    private static func rc4(chave: Data, dados: Data) -> Data {
        guard !chave.isEmpty else { return Data() }
        var s = [UInt8](0...255)
        var j = 0
        let k = [UInt8](chave)
        for i in 0..<256 {
            j = (j + Int(s[i]) + Int(k[i % k.count])) & 255
            s.swapAt(i, j)
        }
        var i = 0
        j = 0
        func proximo() -> UInt8 {
            i = (i + 1) & 255
            j = (j + Int(s[i])) & 255
            s.swapAt(i, j)
            return s[(Int(s[i]) + Int(s[j])) & 255]
        }
        for _ in 0..<1024 { _ = proximo() }
        return Data(dados.map { $0 ^ proximo() })
    }
}

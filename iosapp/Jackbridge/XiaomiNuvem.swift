import Foundation
import CryptoKit
import CommonCrypto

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
        ultimaSessao = sessao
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

    private struct Sessao: Codable {
        let userId: String
        let servico: String
        let ssecurity: String
    }

    /// Sessão da última entrada, guardada no Keychain deste aparelho (a senha nunca é guardada). Serve à consulta do mapa sem entrar de novo.
    private static var ultimaSessao: Sessao? {
        get {
            guard let t = Cofre.ler("xiaomi.sessao"), let d = t.data(using: .utf8) else { return nil }
            return try? JSONDecoder().decode(Sessao.self, from: d)
        }
        set {
            if let n = newValue, let d = try? JSONEncoder().encode(n) { Cofre.gravar("xiaomi.sessao", String(decoding: d, as: UTF8.self)) }
            else { Cofre.apagar("xiaomi.sessao") }
        }
    }
    /// Esquece a sessão guardada (ao desconectar a conta).
    static func esquecerSessao() { ultimaSessao = nil }
    static var temSessao: Bool { ultimaSessao != nil }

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

    private static func hostDa(_ regiao: String) -> String { (regiao == "cn" ? "" : "\(regiao).") + "api.io.mi.com" }

    /// Pedido assinado e cifrado à nuvem da Xiaomi; devolve a resposta já aberta.
    private static func pedir(_ s: Sessao, regiao: String, caminho: String, dados: String) async throws -> [String: Any]? {
        let url = URL(string: "https://\(hostDa(regiao))/app\(caminho)")!
        let nonce = gerarNonce()
        let nonceAssinado = assinar(ssecurity: s.ssecurity, nonce: nonce)
        var campos: [(String, String)] = [("data", dados)]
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
        pedido.timeoutInterval = 30
        let (dadosResp, resp) = try await URLSession(configuration: cfg).data(for: pedido)
        if (resp as? HTTPURLResponse)?.statusCode == 403 { throw Falha.sessao }
        guard let cifrado = Data(base64Encoded: String(decoding: dadosResp, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)),
              let chave = Data(base64Encoded: nonceAssinado) else { throw Falha.rede }
        let aberto = rc4(chave: chave, dados: cifrado)
        return (try? JSONSerialization.jsonObject(with: aberto)) as? [String: Any]
    }

    private static func listaBruta(_ s: Sessao, regiao: String) async throws -> [[String: Any]] {
        let raiz = try await pedir(s, regiao: regiao, caminho: "/home/device_list",
                                   dados: #"{"getVirtualModel":true,"getHuamiDevices":1,"get_split_device":false,"support_smart_home":true}"#)
        return ((raiz?["result"] as? [String: Any])?["list"] as? [[String: Any]]) ?? []
    }

    private static func aparelhos(_ s: Sessao, regiao: String) async throws -> [Aparelho] {
        let lista = try await listaBruta(s, regiao: regiao)
        return lista.compactMap { d in
            guard let token = d["token"] as? String, token.count == 32 else { return nil }
            return Aparelho(nome: (d["name"] as? String) ?? "Aparelho Xiaomi", modelo: (d["model"] as? String) ?? "",
                            token: token, ip: (d["localip"] as? String) ?? "", did: "\(d["did"] ?? "")")
        }
    }

    // MARK: Exploração do mapa pela nuvem (só leitura)

    private static func curto(_ x: Any?, _ limite: Int = 500) -> String {
        guard let x else { return "sem resposta" }
        let t: String
        if let d = try? JSONSerialization.data(withJSONObject: x, options: [.fragmentsAllowed]) { t = String(decoding: d, as: UTF8.self) } else { t = "\(x)" }
        let sem = t.replacingOccurrences(of: #"https?:[^\s"]+"#, with: "[endereço temporário]", options: .regularExpression)
        return sem.count > limite ? String(sem.prefix(limite)) + "… (cortado)" : sem
    }

    /// Só leitura: entra na conta uma vez, localiza o aspirador pelo endereço na rede e pergunta à nuvem o que ela guarda do mapa.
    /// Nada é gravado, a senha não é guardada e o aspirador não recebe comando de movimento.
    static func explorarMapa(ip: String) async -> [String] {
        var l: [String] = []
        guard let sessao = ultimaSessao else { return ["Não há entrada guardada na conta Xiaomi. Entre na conta pelo botão acima e tente de novo."] }
        var expirou = false
        l.append("Usando a entrada guardada na conta.")
        var regiaoAchada: String?
        var did = ""
        var aparelho: [String: Any] = [:]
        for r in regioes {
            let lista: [[String: Any]]
            do { lista = try await listaBruta(sessao, regiao: r) }
            catch { if case Falha.sessao = error { expirou = true }; continue }
            if let d = lista.first(where: { ($0["localip"] as? String) == ip }) ?? lista.first(where: { (($0["model"] as? String) ?? "").contains("vacuum") }) {
                regiaoAchada = r; did = "\(d["did"] ?? "")"; aparelho = d; break
            }
        }
        guard let regiao = regiaoAchada else {
            ultimaSessao = expirou ? nil : ultimaSessao
            return l + [expirou ? "A Xiaomi recusou a entrada guardada, que expirou. Entre na conta de novo e tente outra vez." : "O aspirador não apareceu na lista da conta em nenhuma região."]
        }
        l.append("Aspirador na região \(regiao). Modelo \(aparelho["model"] ?? "?"), \((aparelho["isOnline"] as? Bool) == true ? "online na nuvem" : "sem conexão com a nuvem").")
        l.append("Campos que a nuvem guarda do aparelho: " + aparelho.keys.filter { !["token", "mac", "bssid", "ssid", "localip"].contains($0) }.sorted().joined(separator: ", "))
        if let extra = aparelho["extra"] as? [String: Any] { l.append("Campos extras: " + extra.keys.sorted().joined(separator: ", ")) }
        func ler(_ rotulo: String, _ caminho: String, _ dados: [String: Any]) async -> [String: Any]? {
            guard let d = try? JSONSerialization.data(withJSONObject: dados, options: [.withoutEscapingSlashes]), let texto = String(data: d, encoding: .utf8) else { return nil }
            do {
                let r = try await pedir(sessao, regiao: regiao, caminho: caminho, dados: texto)
                l.append("\(rotulo): \(curto(r))")
                return r
            } catch { l.append("\(rotulo): falhou (\(error))"); return nil }
        }
        _ = await ler("propriedades do mapa na nuvem", "/miotspec/prop/get",
                      ["params": [["did": did, "siid": 10, "piid": 2], ["did": did, "siid": 10, "piid": 3], ["did": did, "siid": 10, "piid": 14]]])
        let lista = await ler("lista de mapas pela nuvem (ação 10.1)", "/miotspec/action", ["params": ["did": did, "siid": 10, "aiid": 1, "in": []]])
        var mapa = 0
        let texto = curto(lista, 4000)
        if let m = texto.range(of: #"id\\?":(\d{6,})"#, options: .regularExpression) {
            mapa = Int(texto[m].filter(\.isNumber)) ?? 0
        }
        _ = await ler("cômodos do mapa \(mapa) pela nuvem (ação 10.13)", "/miotspec/action", ["params": ["did": did, "siid": 10, "aiid": 13, "in": [mapa]]])
        _ = await ler("trajeto atual pela nuvem (ação 10.12)", "/miotspec/action", ["params": ["did": did, "siid": 10, "aiid": 12, "in": [0, 0]]])
        // Cômodos com o parâmetro no formato de propriedade (piid 2 = número do mapa), como outros projetos usam.
        _ = await ler("cômodos do mapa \(mapa) (ação 10.13, parâmetro com piid)", "/miotspec/action", ["params": ["did": did, "siid": 10, "aiid": 13, "in": [["piid": 2, "value": mapa]]]])
        // Arquivo do mapa: pede ao aspirador que envie o mapa à nuvem (ação 10.2, não altera o mapa); depois pede o endereço do arquivo
        // (nome usuário/aparelho/posição, nos dois caminhos que a Xiaomi usa) e baixa só para conferir o conteúdo.
        for formato in [[mapa] as [Any], [["piid": 6, "value": mapa]] as [Any]] {
            let r = await ler("envio do mapa à nuvem (ação 10.2)", "/miotspec/action", ["params": ["did": did, "siid": 10, "aiid": 2, "in": formato]])
            if let out = ((r?["result"] as? [String: Any])?["out"]) as? [Any], !out.isEmpty { break }
        }
        try? await Task.sleep(nanoseconds: 4_000_000_000)
        let usuario = sessao.userId, modelo = "\(aparelho["model"] ?? "")"
        var baixado: Data?
        busca: for caminho in ["/v2/home/get_interim_file_url_pro", "/v2/home/get_interim_file_url"] {
            for posicao in ["0", "1"] {
                let r = await ler("endereço do arquivo do mapa (\(caminho.hasSuffix("pro") ? "pro" : "simples"), posição \(posicao))", caminho, ["obj_name": "\(usuario)/\(did)/\(posicao)"])
                if let r, let res = r["result"] as? [String: Any], let u = res["url"] as? String, let url = URL(string: u) {
                    do {
                        let (dados, resp) = try await URLSession.shared.data(from: url)
                        let cod = (resp as? HTTPURLResponse)?.statusCode ?? 0
                        let inicio = dados.prefix(16).map { String(format: "%02x", $0) }.joined()
                        l.append("arquivo baixado: código \(cod), \(dados.count) bytes, início em hexadecimal \(inicio)")
                        if cod == 200 && !dados.isEmpty { baixado = dados; break busca }
                    } catch { l.append("download do arquivo do mapa falhou (\(error.localizedDescription))") }
                }
            }
        }
        if let b = baixado { l += descreverMapa(b, modelo: modelo, did: did) }
        return l
    }

    /// Abre o arquivo do mapa (envelope versão 2: AES-CBC com chave derivada do modelo e do aparelho, depois zlib) e descreve só a estrutura.
    private static func descreverMapa(_ bruto: Data, modelo: String, did: String) -> [String] {
        var l: [String] = []
        var cifrado: Data?
        if let j = (try? JSONSerialization.jsonObject(with: bruto)) as? [String: Any] {
            l.append("arquivo é JSON com campos: " + j.keys.sorted().joined(separator: ", ") + "; versão \(j["version"] ?? "?")")
            if let b64 = j["data"] as? String { cifrado = Data(base64Encoded: b64) }
        } else if let b64 = Data(base64Encoded: String(decoding: bruto, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)) {
            l.append("arquivo é texto em base64 (\(b64.count) bytes)"); cifrado = b64
        } else { l.append("arquivo em formato binário sem envelope; não decifrado") }
        guard let c = cifrado else { return l }
        let chaveModelo = Data(modelo.suffix(16).utf8)
        let iv = Data("ABCDEF1234123412".utf8)
        func aes(_ chave: Data, _ dados: Data, cifrar: Bool) -> Data? {
            let capacidade = dados.count + 32
            var saida = Data(count: capacidade)
            var n = 0
            let r = saida.withUnsafeMutableBytes { sp in dados.withUnsafeBytes { dp in chave.withUnsafeBytes { kp in iv.withUnsafeBytes { ip in
                CCCrypt(CCOperation(cifrar ? kCCEncrypt : kCCDecrypt), CCAlgorithm(kCCAlgorithmAES), CCOptions(kCCOptionPKCS7Padding),
                        kp.baseAddress, chave.count, ip.baseAddress, dp.baseAddress, dados.count, sp.baseAddress, capacidade, &n) } } } }
            guard r == kCCSuccess else { return nil }
            return saida.prefix(n)
        }
        guard chaveModelo.count == 16, let intermediaria = aes(chaveModelo, chaveModelo + Data(did.utf8), cifrar: true) else { l.append("não foi possível derivar a chave"); return l }
        let chave = Data(Insecure.MD5.hash(data: intermediaria))
        guard let claro = aes(chave, c, cifrar: false) else { l.append("não decifrou com a chave derivada do modelo (preenchimento inválido)"); return l }
        l.append("decifrado: \(claro.count) bytes")
        let miolo = Data(claro.dropFirst(2).dropLast(4))
        let aberto = try? (miolo as NSData).decompressed(using: .zlib)
        guard claro.count > 6, let ns = aberto else {
            l.append("não descompactou; início em hexadecimal " + claro.prefix(16).map { String(format: "%02x", $0) }.joined()); return l
        }
        let plano = Data(referencing: ns)
        l.append("descompactado: \(plano.count) bytes")
        if let obj = (try? JSONSerialization.jsonObject(with: plano)) as? [String: Any] {
            l.append("estrutura do mapa (JSON), campos de topo:")
            for k in obj.keys.sorted() {
                let v = obj[k]
                let resumo: String
                if let a = v as? [Any] { resumo = "lista com \(a.count) itens" }
                else if let d = v as? [String: Any] { resumo = "objeto com campos " + d.keys.sorted().prefix(12).joined(separator: ", ") }
                else if let t = v as? String { resumo = "texto de \(t.count) caracteres" }
                else { resumo = "valor \(v ?? "vazio")" }
                l.append("  \(k): \(resumo)")
            }
        } else {
            l.append("não é JSON; início em hexadecimal " + plano.prefix(24).map { String(format: "%02x", $0) }.joined())
        }
        return l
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

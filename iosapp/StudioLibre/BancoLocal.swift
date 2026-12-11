import Foundation
import SQLite3
import JavaScriptCore
import Compression

/// Banco de saúde que mora no aparelho (SQLite) e os mesmos relatórios do servidor, calculados aqui pelo JavaScriptCore.
/// O código de coleta e de relatório é o do Worker (SaudeLocal.js, gerado por scripts/empacotar_saude_js.mjs), com resultado idêntico ao dele.
/// Tudo roda numa fila própria: nem o SQLite nem o JSContext podem ser usados de duas threads ao mesmo tempo.
final class BancoLocal: @unchecked Sendable {
    static let compartilhado = BancoLocal()
    /// Chave da pessoa neste banco: o aparelho guarda só os dados de quem o usa.
    static let pessoa = "local"

    private let fila = DispatchQueue(label: "io.studiolibre.bancolocal", qos: .utility)
    private var banco: OpaquePointer?
    private var contexto: JSContext?
    private var erroJS: String?

    enum Erro: LocalizedError {
        case abrir(String), consulta(String), motor(String)
        var errorDescription: String? {
            switch self {
            case .abrir(let m): return "Não foi possível abrir o banco local: \(m)"
            case .consulta(let m): return "Erro no banco local: \(m)"
            case .motor(let m): return "Erro ao calcular no aparelho: \(m)"
            }
        }
    }

    // MARK: API

    /// Grava no banco local o mesmo corpo que o app envia ao servidor (formato do Health Auto Export). Devolve o resumo em JSON.
    func ingerir(_ corpo: [String: Any]) async throws {
        let dados = try JSONSerialization.data(withJSONObject: corpo)
        let json = String(data: dados, encoding: .utf8) ?? "{}"
        _ = try await rodar("ingerir", [Self.pessoa, json, Self.agoraISO()])
    }

    /// Primeira carga: traz do app Saúde o histórico recente só para o banco do aparelho (o servidor já recebe o que precisa pela coleta normal).
    func carregarHistorico() async {
        let marca = "bancoLocalHistorico400"
        if UserDefaults.standard.bool(forKey: marca) { return }
        let dias = 400
        guard let metricas = try? await Saude.compartilhado.metricas(dias: dias), !metricas.isEmpty else { return }
        var conteudo: [String: Any] = ["metrics": metricas, "workouts": (try? await Saude.compartilhado.treinos(dias: dias)) ?? []]
        for (chave, linhas) in await Saude.compartilhado.registrosDiarios(dias: dias) where !linhas.isEmpty { conteudo[chave] = linhas }
        do { try await ingerir(["data": conteudo]); UserDefaults.standard.set(true, forKey: marca) } catch {}
    }

    /// Relatório de leitura, com o mesmo texto do servidor. `nil` quando ainda não há dados locais suficientes.
    func relatorio(_ chave: String, dias: Int = 30) async throws -> RelatorioApp? {
        if await totalDiario() == 0 { await carregarHistorico() }
        let agora = Self.agoraISO()
        switch chave {
        case "alertas", "semana":
            guard let texto = (try await rodar(chave == "alertas" ? "anomalias" : "semana", [Self.pessoa, agora])) as? String, !texto.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
            return RelatorioApp(titulo: chave == "alertas" ? "Alertas" : "Semana", texto: texto, gerado: nil)
        default:
            guard let r = try await rodar("relatorio", [Self.pessoa, chave, dias, agora]) as? [String: Any],
                  let titulo = r["titulo"] as? String, let texto = r["texto"] as? String else { return nil }
            if texto.hasPrefix("Ainda não há dados suficientes") { return nil }
            return RelatorioApp(titulo: titulo, texto: texto, gerado: r["gerado"] as? String)
        }
    }

    /// Resumo do dia (o mesmo texto dos avisos do servidor), calculado no aparelho.
    func resumoDoDia() async throws -> String? {
        (try await rodar("resumo", [Self.pessoa, Self.agoraISO()])) as? String
    }

    struct AvisoDoDia { let resumo: String; let alerta: String?; let hoje: String; let dados: Bool }

    /// O que o aparelho avisa hoje, calculado aqui: o início do resumo do dia e, se houver sinal forte, o motivo do alerta.
    func avisoDoDia() async throws -> AvisoDoDia? {
        guard let r = try await rodar("avisoDia", [Self.pessoa, Self.agoraISO()]) as? [String: Any],
              let resumo = r["resumo"] as? String, let hoje = r["hoje"] as? String else { return nil }
        return AvisoDoDia(resumo: resumo, alerta: r["alerta"] as? String, hoje: hoje, dados: (r["dados"] as? Bool) ?? false)
    }

    /// Rotas do painel que o aparelho atende sozinho (registros da própria pessoa): o mesmo JSON do servidor, calculado e gravado no banco local.
    static let rotasLocais: Set<String> = ["sugestoes", "agenda", "habitos", "humor", "perfil", "ciclo", "sintomas", "lembretes", "remedios", "alimentacao", "metas", "conferir", "categorias", "perguntar_documentos", "serie", "noite", "presenca"]

    func rota(_ caminho: String, corpo: [String: Any]?) async throws -> Data {
        var json: Any = NSNull()
        if let corpo = corpo, let d = try? JSONSerialization.data(withJSONObject: corpo), let t = String(data: d, encoding: .utf8) { json = t }
        let minutos = TimeZone.current.secondsFromGMT() / 60
        guard let r = try await rodar("rota", [Self.pessoa, caminho, json, Self.agoraISO(), minutos]) else { throw Erro.motor("sem resposta") }
        return try JSONSerialization.data(withJSONObject: r)
    }


    /// Guarda como pendente um documento já lido (texto do PDF ou reconhecimento de imagem); o mesmo arquivo não entra duas vezes. Devolve id e se era repetido.
    func registrarDocumento(hash: String, nome: String, texto: String, ocr: Bool) async throws -> (id: Int, duplicado: Bool) {
        let minutos = TimeZone.current.secondsFromGMT() / 60
        guard let r = try await rodar("documento", [Self.pessoa, hash, nome, texto, ocr, "iphone", Self.agoraISO(), minutos]) as? [String: Any] else { throw Erro.motor("sem resposta") }
        return ((r["id"] as? Int) ?? Int((r["id"] as? Double) ?? 0), (r["duplicado"] as? Bool) ?? false)
    }

    // MARK: importação única do servidor

    private static let importaveis = ["humor_diario", "humor_leituras", "sintomas_registro", "alimentacao_diaria", "ciclo_menstrual", "remedios_manuais", "remedios_tomados", "remedios_doses", "lembretes",
        "perfil_ajustes", "perfil_clinico", "receitas", "documentos_saude", "exames_resultados", "encaminhamentos", "consultas", "atestados", "laudos", "pedidos_exame", "sugestoes_saude", "agenda_saude", "perguntas_saude"]

    /// Transição: copia para o aparelho o que já estava no servidor, em páginas, sem sobrescrever nada. Guarda o ponto de cada tabela e retoma de onde parou.
    func importarDoServidor() async {
        let d = UserDefaults.standard
        if d.bool(forKey: "importacao_unica_v1") { return }
        guard await Estado.compartilhado.tokenPainel != nil else { return }
        for t in Self.importaveis {
            let chaveCursor = "importacao_" + t
            var depois = d.integer(forKey: chaveCursor)
            if depois < 0 { continue }
            while true {
                guard let dados = try? await Painel.chamar("exportar?t=\(t)&depois=\(depois)"),
                      let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], (j["ok"] as? Bool) == true else { return }
                let linhas = (j["linhas"] as? [[String: Any]]) ?? []
                if !linhas.isEmpty {
                    guard let bruto = try? JSONSerialization.data(withJSONObject: linhas), let texto = String(data: bruto, encoding: .utf8),
                          (try? await rodar("importar", [Self.pessoa, t, texto])) != nil else { return }
                }
                let prox = (j["proximo"] as? Int) ?? 0
                if prox == 0 { d.set(-1, forKey: chaveCursor); break }
                depois = prox
                d.set(depois, forKey: chaveCursor)
            }
        }
        d.set(true, forKey: "importacao_unica_v1")
    }

    /// Traz do servidor, uma só vez, o arquivo original dos documentos importados (depois disso o aparelho guarda tudo e não depende mais dele).
    /// Documento sem original no servidor é pulado; falha de rede interrompe e tenta de novo na próxima abertura.
    func importarOriginais() async {
        let d = UserDefaults.standard
        guard d.bool(forKey: "importacao_unica_v1"), !d.bool(forKey: "originais_v1"), await Estado.compartilhado.tokenPainel != nil else { return }
        let docs: [[String: Any]] = await withCheckedContinuation { c in
            fila.async {
                do { try self.abrirSePreciso(); c.resume(returning: try self.consultar("SELECT id, arquivo FROM documentos_saude WHERE pessoa = ? ORDER BY id", [Self.pessoa])) }
                catch { c.resume(returning: []) }
            }
        }
        for doc in docs {
            guard let id = doc["id"] as? Int, LeitorDocumento.original(id: id) == nil else { continue }
            do {
                let dados = try await Painel.chamar("original?id=\(id)")
                if !dados.isEmpty { LeitorDocumento.guardarOriginal(dados, id: id, nome: (doc["arquivo"] as? String) ?? "") }
            } catch ErroPainel.servidor(let c) where c == 404 || c == 400 { continue }
            catch { return }
        }
        d.set(true, forKey: "originais_v1")
    }

    /// Quantos registros diários o aparelho já tem.
    func totalDiario() async -> Int {
        await withCheckedContinuation { c in
            fila.async {
                do { try self.abrirSePreciso(); let l = try self.consultar("SELECT COUNT(*) AS n FROM saude_diaria WHERE pessoa = ?", [Self.pessoa]); c.resume(returning: (l.first?["n"] as? Int) ?? 0) }
                catch { c.resume(returning: 0) }
            }
        }
    }

    // MARK: cópia de segurança

    /// Grava um retrato consistente do banco num arquivo SQLite (VACUUM INTO), para cifrar e guardar fora do aparelho.
    func exportar(para url: URL) async throws {
        try await withCheckedThrowingContinuation { (c: CheckedContinuation<Void, Error>) in
            fila.async {
                do {
                    try self.abrirSePreciso()
                    try? FileManager.default.removeItem(at: url)
                    try self.executar("VACUUM INTO ?", [url.path])
                    c.resume()
                } catch { c.resume(throwing: error) }
            }
        }
    }

    /// Troca o banco do aparelho pelo de uma cópia (já decifrada). Confere que é um banco do Studio Health antes de trocar.
    func restaurar(de url: URL) async throws {
        try await withCheckedThrowingContinuation { (c: CheckedContinuation<Void, Error>) in
            fila.async {
                do {
                    var teste: OpaquePointer?
                    guard sqlite3_open_v2(url.path, &teste, SQLITE_OPEN_READONLY, nil) == SQLITE_OK, let t = teste else { sqlite3_close(teste); throw Erro.abrir("a cópia não abre") }
                    var st: OpaquePointer?
                    let ok = sqlite3_prepare_v2(t, "SELECT COUNT(*) FROM saude_diaria", -1, &st, nil) == SQLITE_OK
                    sqlite3_finalize(st); sqlite3_close(t)
                    guard ok else { throw Erro.abrir("a cópia não é do Studio Health") }
                    if let atual = self.banco { sqlite3_close(atual); self.banco = nil }
                    let base = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
                    for ext in ["", "-wal", "-shm"] { try? FileManager.default.removeItem(at: base.appendingPathComponent("saude.sqlite" + ext)) }
                    try FileManager.default.copyItem(at: url, to: base.appendingPathComponent("saude.sqlite"))
                    try self.abrirSePreciso()
                    c.resume()
                } catch { c.resume(throwing: error) }
            }
        }
    }

    // MARK: motor

    private func rodar(_ acao: String, _ args: [Any]) async throws -> Any? {
        try await withCheckedThrowingContinuation { c in
            fila.async {
                do { c.resume(returning: try self.rodarAgora(acao, args)) } catch { c.resume(throwing: error) }
            }
        }
    }

    private func rodarAgora(_ acao: String, _ args: [Any]) throws -> Any? {
        try abrirSePreciso()
        let ctx = try prepararContexto()
        erroJS = nil
        ctx.setObject(nil, forKeyedSubscript: "__resultado" as NSString)
        guard let f = ctx.objectForKeyedSubscript("studioRodar") else { throw Erro.motor("função ausente") }
        f.call(withArguments: [acao] + args)
        // O JavaScriptCore resolve as promessas ao sair da chamada; as voltas extras são só garantia.
        var texto: String?
        for _ in 0..<4 {
            if let v = ctx.objectForKeyedSubscript("__resultado"), v.isString { texto = v.toString(); break }
            _ = ctx.evaluateScript("0;")
        }
        if let e = erroJS { throw Erro.motor(e) }
        guard let t = texto, let d = t.data(using: .utf8), let obj = try JSONSerialization.jsonObject(with: d) as? [String: Any] else { throw Erro.motor("sem resultado") }
        if let e = obj["erro"] as? String { throw Erro.motor(e) }
        return obj["ok"] is NSNull ? nil : obj["ok"]
    }

    private func prepararContexto() throws -> JSContext {
        if let c = contexto { return c }
        guard let url = Bundle.main.url(forResource: "SaudeLocal", withExtension: "js"), let codigo = try? String(contentsOf: url, encoding: .utf8) else { throw Erro.motor("pacote SaudeLocal.js ausente") }
        guard let ctx = JSContext() else { throw Erro.motor("JavaScriptCore indisponível") }
        ctx.exceptionHandler = { [weak self] _, e in self?.erroJS = e?.toString() }
        let nativo = JSValue(newObjectIn: ctx)!
        let consultar: @convention(block) (String, String) -> String = { [unowned self] sql, p in
            do { return try self.consultarJSON(sql, p) } catch { JSContext.current()?.exception = JSValue(newErrorFromMessage: error.localizedDescription, in: JSContext.current()); return "[]" }
        }
        let executar: @convention(block) (String, String) -> Void = { [unowned self] sql, p in
            do { _ = try self.executar(sql, Self.parametros(p)) } catch { JSContext.current()?.exception = JSValue(newErrorFromMessage: error.localizedDescription, in: JSContext.current()) }
        }
        let lote: @convention(block) (String) -> Void = { [unowned self] json in
            do { try self.lote(json) } catch { JSContext.current()?.exception = JSValue(newErrorFromMessage: error.localizedDescription, in: JSContext.current()) }
        }
        let zlib: @convention(block) (String) -> String = { b64 in Self.zlib(b64) }
        nativo.setObject(consultar, forKeyedSubscript: "consultar" as NSString)
        nativo.setObject(executar, forKeyedSubscript: "executar" as NSString)
        nativo.setObject(lote, forKeyedSubscript: "lote" as NSString)
        nativo.setObject(zlib, forKeyedSubscript: "zlib" as NSString)
        ctx.setObject(nativo, forKeyedSubscript: "__nativo" as NSString)
        ctx.evaluateScript(codigo)
        if let e = erroJS { throw Erro.motor(e) }
        contexto = ctx
        return ctx
    }

    // MARK: SQLite

    private func abrirSePreciso() throws {
        if banco != nil { return }
        let base = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let arquivo = base.appendingPathComponent("saude.sqlite")
        var db: OpaquePointer?
        guard sqlite3_open_v2(arquivo.path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX, nil) == SQLITE_OK, let aberto = db else {
            let m = db.map { String(cString: sqlite3_errmsg($0)) } ?? "erro desconhecido"
            sqlite3_close(db)
            throw Erro.abrir(m)
        }
        banco = aberto
        // Os dados de saúde ficam protegidos até o primeiro desbloqueio (a coleta em segundo plano precisa gravar com o aparelho bloqueado).
        try? FileManager.default.setAttributes([.protectionKey: FileProtectionType.completeUntilFirstUserAuthentication], ofItemAtPath: arquivo.path)
        sqlite3_exec(aberto, "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;", nil, nil, nil)
        guard let esquema = Bundle.main.url(forResource: "SaudeLocal", withExtension: "sql"), let sql = try? String(contentsOf: esquema, encoding: .utf8) else { throw Erro.abrir("esquema ausente") }
        var msg: UnsafeMutablePointer<CChar>?
        if sqlite3_exec(aberto, sql, nil, nil, &msg) != SQLITE_OK {
            let m = msg.map { String(cString: $0) } ?? "esquema"
            sqlite3_free(msg)
            throw Erro.abrir(m)
        }
    }

    private static func parametros(_ json: String) -> [Any] {
        guard let d = json.data(using: .utf8), let a = try? JSONSerialization.jsonObject(with: d) as? [Any] else { return [] }
        return a
    }

    private func preparar(_ sql: String, _ params: [Any]) throws -> OpaquePointer {
        guard let db = banco else { throw Erro.consulta("banco fechado") }
        var st: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &st, nil) == SQLITE_OK, let stmt = st else { throw Erro.consulta(String(cString: sqlite3_errmsg(db))) }
        let transitorio = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
        for (i, v) in params.enumerated() {
            let n = Int32(i + 1)
            switch v {
            case is NSNull: sqlite3_bind_null(stmt, n)
            case let s as String: sqlite3_bind_text(stmt, n, s, -1, transitorio)
            case let d as [String: Any]:
                if let b = d["b64"] as? String, let dados = Data(base64Encoded: b) {
                    _ = dados.withUnsafeBytes { sqlite3_bind_blob(stmt, n, $0.baseAddress, Int32(dados.count), transitorio) }
                } else { sqlite3_bind_null(stmt, n) }
            case let num as NSNumber:
                if CFGetTypeID(num) == CFBooleanGetTypeID() { sqlite3_bind_int(stmt, n, num.boolValue ? 1 : 0) }
                else if CFNumberIsFloatType(num) { sqlite3_bind_double(stmt, n, num.doubleValue) }
                else { sqlite3_bind_int64(stmt, n, num.int64Value) }
            default: sqlite3_bind_null(stmt, n)
            }
        }
        return stmt
    }

    @discardableResult
    private func executar(_ sql: String, _ params: [Any]) throws -> Int {
        let st = try preparar(sql, params)
        defer { sqlite3_finalize(st) }
        let r = sqlite3_step(st)
        guard r == SQLITE_DONE || r == SQLITE_ROW else { throw Erro.consulta(String(cString: sqlite3_errmsg(banco))) }
        return Int(sqlite3_changes(banco))
    }

    private func lote(_ json: String) throws {
        guard let d = json.data(using: .utf8), let cmds = try JSONSerialization.jsonObject(with: d) as? [[Any]] else { return }
        guard let db = banco else { throw Erro.consulta("banco fechado") }
        sqlite3_exec(db, "BEGIN", nil, nil, nil)
        do {
            for c in cmds {
                guard let sql = c.first as? String else { continue }
                try executar(sql, (c.count > 1 ? c[1] as? [Any] : nil) ?? [])
            }
            sqlite3_exec(db, "COMMIT", nil, nil, nil)
        } catch {
            sqlite3_exec(db, "ROLLBACK", nil, nil, nil)
            throw error
        }
    }

    private func consultar(_ sql: String, _ params: [Any]) throws -> [[String: Any]] {
        let st = try preparar(sql, params)
        defer { sqlite3_finalize(st) }
        var linhas: [[String: Any]] = []
        let colunas = sqlite3_column_count(st)
        while true {
            let r = sqlite3_step(st)
            if r == SQLITE_DONE { break }
            guard r == SQLITE_ROW else { throw Erro.consulta(String(cString: sqlite3_errmsg(banco))) }
            var linha: [String: Any] = [:]
            for i in 0..<colunas {
                let nome = String(cString: sqlite3_column_name(st, i))
                switch sqlite3_column_type(st, i) {
                case SQLITE_INTEGER: linha[nome] = Int(sqlite3_column_int64(st, i))
                case SQLITE_FLOAT: linha[nome] = sqlite3_column_double(st, i)
                case SQLITE_TEXT: linha[nome] = String(cString: sqlite3_column_text(st, i))
                default: linha[nome] = NSNull()   // BLOB (ondas do ECG) não é lido pelos relatórios
                }
            }
            linhas.append(linha)
        }
        return linhas
    }

    private func consultarJSON(_ sql: String, _ params: String) throws -> String {
        let linhas = try consultar(sql, Self.parametros(params))
        let d = try JSONSerialization.data(withJSONObject: linhas)
        return String(data: d, encoding: .utf8) ?? "[]"
    }

    // MARK: utilidades

    static func agoraISO() -> String {
        let f = ISO8601DateFormatter(); f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.string(from: Date())
    }

    /// zlib (cabeçalho, deflate e soma de verificação), o formato das ondas do ECG no Mac e no Worker.
    static func zlib(_ b64: String) -> String {
        guard let entrada = Data(base64Encoded: b64) else { return "" }
        guard let comprimido = try? (entrada as NSData).compressed(using: .zlib) as Data else { return "" }
        var a: UInt32 = 1, b: UInt32 = 0
        for byte in entrada { a = (a + UInt32(byte)) % 65521; b = (b + a) % 65521 }
        let adler = (b << 16) | a
        var saida = Data([0x78, 0x9c])
        saida.append(comprimido)
        saida.append(contentsOf: [UInt8(adler >> 24), UInt8((adler >> 16) & 255), UInt8((adler >> 8) & 255), UInt8(adler & 255)])
        return saida.base64EncodedString()
    }
}

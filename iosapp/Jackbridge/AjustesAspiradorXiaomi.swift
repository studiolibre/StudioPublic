import SwiftUI
import UIKit

/// Ajuste de limpeza de um aspirador Xiaomi miot: uma propriedade com uma lista fixa de opções.
struct OpcaoDeAjuste: Identifiable {
    let id: String
    let titulo: String
    let siid: Int
    let piid: Int
    let opcoes: [(Int, String)]
    var extras: [(Int, String)] = []   // valores que o aparelho pode informar, mas que o app não oferece
    var chave: String { "\(siid).\(piid)" }
}

struct ComodoXiaomi: Identifiable, Hashable {
    let id: Int
    let nome: String
}

/// Histórico dos botões tocados, dos comandos enviados, das respostas do aspirador e do estado real lido depois; fica guardado no iPhone.
@MainActor
final class HistoricoXiaomi: ObservableObject {
    static let shared = HistoricoXiaomi()
    @Published private(set) var linhas: [String]
    private let chave = "jackbridge.historicoAspirador"
    private init() { linhas = UserDefaults.standard.stringArray(forKey: chave) ?? [] }
    func registrar(_ texto: String) {
        let f = DateFormatter(); f.dateFormat = "dd/MM HH:mm:ss"
        linhas.append("\(f.string(from: Date())) \(texto)")
        if linhas.count > 400 { linhas.removeFirst(linhas.count - 400) }
        UserDefaults.standard.set(linhas, forKey: chave)
    }
    func apagar() { linhas = []; UserDefaults.standard.removeObject(forKey: chave) }
    /// Texto curto de um valor de resposta, para caber numa linha do histórico.
    static func compacto(_ v: Any?) -> String {
        guard let v = v else { return "sem conteúdo" }
        let t: String
        if JSONSerialization.isValidJSONObject(v), let d = try? JSONSerialization.data(withJSONObject: v), let s = String(data: d, encoding: .utf8) { t = s } else { t = "\(v)" }
        return t.count > 220 ? String(t.prefix(220)) + "…" : t
    }
}

extension Xiaomi {
    /// Valores conforme a descrição pública do modelo (Xiaomi Robot Vacuum S20).
    static let ajustesDeLimpeza: [OpcaoDeAjuste] = [
        OpcaoDeAjuste(id: "modo", titulo: "Modo de limpeza", siid: 2, piid: 4, opcoes: [(0, "Aspirar"), (1, "Aspirar e passar pano"), (2, "Passar pano"), (3, "Aspirar e depois passar pano")]),
        OpcaoDeAjuste(id: "succao", titulo: "Potência de sucção", siid: 2, piid: 11, opcoes: [(0, "Silenciosa"), (1, "Normal"), (3, "Turbo")], extras: [(2, "Forte")]),
        OpcaoDeAjuste(id: "agua", titulo: "Vazão de água", siid: 7, piid: 6, opcoes: [(0, "Baixa"), (1, "Média"), (2, "Alta")]),
        OpcaoDeAjuste(id: "rota", titulo: "Trajeto do pano", siid: 7, piid: 7, opcoes: [(0, "Em S"), (1, "Em Y")]),
        OpcaoDeAjuste(id: "tapete", titulo: "Reforço de sucção em tapetes", siid: 7, piid: 44, opcoes: [(0, "Desligado"), (1, "Ligado")]),
        OpcaoDeAjuste(id: "repetir", titulo: "Limpar duas vezes", siid: 7, piid: 1, opcoes: [(0, "Desligado"), (1, "Ligado")]),
    ]
    static let ajusteDeVolume = OpcaoDeAjuste(id: "volume", titulo: "Volume do aspirador", siid: 4, piid: 2, opcoes: (0...10).map { ($0, "\($0)") })

    static let estadosDoAspirador: [Int: String] = [0: "Dormindo", 1: "Em espera", 2: "Pausado", 3: "Voltando à base", 4: "Carregando", 5: "Limpando", 6: "Aspirando e passando pano", 7: "Passando pano", 8: "Atualizando", 9: "Mapeando", 10: "Carga completa"]

    /// Peças de desgaste: serviço, nome e a propriedade de vida útil em porcentagem.
    static let pecasDoAspirador: [(siid: Int, nome: String, piidVida: Int, piidHoras: Int)] = [(15, "Filtro", 1, 2), (16, "Escova principal", 2, 1), (17, "Escova lateral", 2, 1), (18, "Pano de limpeza", 1, 2)]
    static let idiomasDoMapa: [(String, String)] = [("pt_BR", "Português do Brasil"), ("en_US", "Inglês"), ("zh_CN", "Chinês")]

    private func inteiro(_ v: Any?) -> Int? { (v as? NSNumber)?.intValue }

    /// Lê várias propriedades miot (em blocos pequenos); devolve "serviço.propriedade" → valor, só das que responderam.
    func lerPropriedades(_ a: AspiradorXiaomi, _ ids: [(Int, Int)]) async -> [String: Any] {
        var saida: [String: Any] = [:]
        var inicio = 0
        while inicio < ids.count {
            let parte = Array(ids[inicio..<min(inicio + 8, ids.count)]); inicio += 8
            let pedidos: [[String: Any]] = parte.map { ["did": "0", "siid": $0.0, "piid": $0.1] }
            guard let r = try? await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "get_properties", parametros: pedidos),
                  let itens = r["result"] as? [[String: Any]] else { continue }
            for i in itens where (i["code"] as? Int) == 0 {
                if let s = i["siid"] as? Int, let p = i["piid"] as? Int, let v = i["value"] { saida["\(s).\(p)"] = v }
            }
        }
        return saida
    }

    /// Grava uma propriedade e diz se o aspirador aceitou; em caso de recusa guarda o motivo no aviso.
    func gravar(_ a: AspiradorXiaomi, siid: Int, piid: Int, valor: Any) async -> Bool {
        do {
            let r = try await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "set_properties",
                                          parametros: [["did": "0", "siid": siid, "piid": piid, "value": valor]])
            HistoricoXiaomi.shared.registrar("Comando: gravar \(siid).\(piid) = \(valor). Resposta: \(HistoricoXiaomi.compacto(r["result"]))")
            if let itens = r["result"] as? [[String: Any]], let c = itens.first?["code"] as? Int, c != 0 { throw Miio.Falha.resposta("código \(c)") }
            return true
        } catch { HistoricoXiaomi.shared.registrar("Comando: gravar \(siid).\(piid) falhou: \(error)"); aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }

    /// Envia uma ação miot com entradas "piid → valor" e devolve a resposta; lança se o aparelho recusar.
    func executarAcaoMiot(_ a: AspiradorXiaomi, siid: Int, aiid: Int, entradas: [[String: Any]], segundos: Int = 3) async throws -> [String: Any] {
        let r: [String: Any]
        do { r = try await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "action", parametros: ["did": "0", "siid": siid, "aiid": aiid, "in": entradas], segundos: segundos) }
        catch { HistoricoXiaomi.shared.registrar("Comando: ação \(siid).\(aiid) entradas \(HistoricoXiaomi.compacto(entradas)) falhou: \(error)"); throw error }
        HistoricoXiaomi.shared.registrar("Comando: ação \(siid).\(aiid) entradas \(HistoricoXiaomi.compacto(entradas)). Resposta: \(HistoricoXiaomi.compacto(r["result"]))")
        if let res = r["result"] as? [String: Any], let c = res["code"] as? Int, c != 0 { throw Miio.Falha.resposta("código \(c)") }
        return r
    }

    /// Cômodos do mapa atual, como o aspirador os informa; nil quando ele não informa nenhum.
    func comodos(_ a: AspiradorXiaomi) async -> [ComodoXiaomi]? {
        let mapa = inteiro(await lerPropriedades(a, [(10, 2)])["10.2"]) ?? 0
        guard let r = try? await executarAcaoMiot(a, siid: 10, aiid: 13, entradas: [["piid": 2, "value": mapa]], segundos: 12) else { return nil }
        let achados = Xiaomi.interpretarComodos(r["result"] as Any)
        return achados.isEmpty ? nil : achados
    }

    /// Teste: ação 10.12 (trajeto atual) pela rede local, com as três formas de entrada que o aspirador pode aceitar; mostra o início e o fim da resposta.
    func testarTrajeto(_ a: AspiradorXiaomi) async -> [String] {
        let mapa = inteiro(await lerPropriedades(a, [(10, 2)])["10.2"]) ?? 0
        var linhas = ["Mapa atual \(mapa)."]
        let tentativas: [(String, [[String: Any]])] = [("sem entradas", []), ("com o mapa na entrada 6", [["piid": 6, "value": mapa]]), ("com o mapa na entrada 2", [["piid": 2, "value": mapa]])]
        for (nome, entradas) in tentativas {
            do {
                let r = try await executarAcaoMiot(a, siid: 10, aiid: 12, entradas: entradas, segundos: 8)
                let t = HistoricoXiaomi.compacto(r["result"])
                linhas.append("Ação 10.12 \(nome): respondeu com \(t.count) caracteres. Início: \(t.prefix(500)). Fim: \(t.suffix(300)).")
            } catch { linhas.append("Ação 10.12 \(nome): \(error).") }
        }
        return linhas
    }

    /// A lista vem como texto no formato [{id:10,name:'Sala'}]; aceita aspas simples, duplas ou nenhuma.
    static func interpretarComodos(_ resultado: Any) -> [ComodoXiaomi] {
        guard let d = try? JSONSerialization.data(withJSONObject: resultado, options: [.fragmentsAllowed]), var t = String(data: d, encoding: .utf8) else { return [] }
        t = t.replacingOccurrences(of: "\\\"", with: "\"").replacingOccurrences(of: "\\", with: "")
        guard let re = try? NSRegularExpression(pattern: #"id\s*[:=]\s*"?(\d+)"?\s*,\s*"?name"?\s*[:=]\s*["']?([^"'}\]]*)["']?"#) else { return [] }
        var vistos = Set<Int>()
        return re.matches(in: t, range: NSRange(t.startIndex..., in: t)).compactMap { m -> ComodoXiaomi? in
            guard let a = Range(m.range(at: 1), in: t), let b = Range(m.range(at: 2), in: t), let id = Int(t[a]), vistos.insert(id).inserted else { return nil }
            let nome = t[b].trimmingCharacters(in: .whitespaces)
            return ComodoXiaomi(id: id, nome: nome.isEmpty ? "Cômodo \(id)" : nome)
        }
    }

    /// Pede ao aspirador para apagar os mapas e confere quantos restam; devolve nil se o aspirador recusou os dois comandos.
    func apagarMapas(_ a: AspiradorXiaomi) async -> Int? {
        func restantes() async -> Int? { (await lerPropriedades(a, [(10, 3)])["10.3"] as? NSNumber)?.intValue }
        var aceitou = false
        for aiid in [10, 16] {
            if (try? await executarAcaoMiot(a, siid: 10, aiid: aiid, entradas: [])) != nil {
                aceitou = true
                try? await Task.sleep(nanoseconds: 2_000_000_000)
                if let n = await restantes(), n == 0 { return 0 }
            }
        }
        guard aceitou else { aviso = "O aspirador recusou o comando de apagar mapas."; UIAccessibility.post(notification: .announcement, argument: aviso); return nil }
        return await restantes() ?? 0
    }

    func renomear(comodo id: Int, mapa: Int, nome: String, em a: AspiradorXiaomi) async -> Bool {
        do { _ = try await executarAcaoMiot(a, siid: 10, aiid: 7, entradas: [["piid": 6, "value": mapa], ["piid": 9, "value": id], ["piid": 10, "value": nome]]); return true }
        catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }

    /// Define o horário de não perturbe (ação do serviço 12); o fuso precisa ser o mesmo que o aspirador usa.
    func salvarNaoPerturbe(_ a: AspiradorXiaomi, ativo: Bool, inicio: (Int, Int), fim: (Int, Int), fuso: Int?) async -> Bool {
        var entradas: [[String: Any]] = [["piid": 1, "value": ativo ? 1 : 0], ["piid": 2, "value": inicio.0], ["piid": 3, "value": inicio.1], ["piid": 4, "value": fim.0], ["piid": 5, "value": fim.1]]
        if let f = fuso { entradas.append(["piid": 6, "value": f]) }
        do { _ = try await executarAcaoMiot(a, siid: 12, aiid: 1, entradas: entradas); return true }
        catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }

    /// Inicia a limpeza só dos cômodos escolhidos (serviço de limpeza, ação "selecionar cômodos").
    func limpar(comodos ids: [Int], em a: AspiradorXiaomi) async -> Bool {
        do {
            _ = try await executarAcaoMiot(a, siid: 7, aiid: 3, entradas: [["piid": 24, "value": ids.map(String.init).joined(separator: ",")], ["piid": 25, "value": 0], ["piid": 26, "value": 1]])
            return true
        } catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }
}

/// Estado e ações de um aspirador miot, compartilhados pela tela principal e pela tela de mais ajustes.
@MainActor
final class ControleDoAspirador: ObservableObject {
    let aspirador: AspiradorXiaomi
    private let xiaomi: Xiaomi
    @Published var valores: [String: Int] = [:]
    @Published var voz = ""
    @Published var carregou = false
    @Published var comodos: [ComodoXiaomi] = []
    @Published var escolhidos: Set<Int> = []
    @Published var buscandoComodos = true
    @Published var resultado = ""
    /// Verdadeiro entre pedir o mapeamento e o aspirador terminar o percurso; a tela usa para dizer que está mapeando.
    @Published var mapeando = false
    private var falhasSeguidas = 0
    private var falhaAvisada = 0
    private var alarmeConferido = false
    @Published var idiomaDoMapa = ""
    @Published var naoPerturbeCarregado = false
    @Published var naoPerturbeAtivo = false
    @Published var naoPerturbeInicio = Date()
    @Published var naoPerturbeFim = Date()

    /// Diferença entre o fuso guardado no aspirador (segundos, com o sinal invertido: -28800 é UTC+8) e o do iPhone.
    var fusoDoIPhone: Int { -TimeZone.current.secondsFromGMT() }
    var fusoDiferente: Bool { if let f = valores["7.20"] { return f != fusoDoIPhone } else { return false } }

    init(_ a: AspiradorXiaomi, _ x: Xiaomi) { aspirador = a; xiaomi = x }

    /// Leitura do mapa durante a limpeza: avisa por voz quando o aspirador muda de cômodo.
    private lazy var mapaAoVivo = MapaDoAspirador(aspirador, xiaomi)
    @Published var posicaoTexto: String?
    @Published var areaAlvo: Double?

    func acompanharComodo() async {
        await mapaAoVivo.ler(silencioso: true)
        guard let m = mapaAoVivo.mapa else { return }
        let d = UserDefaults.standard
        if let a = m.atual {
            let onde = mapaAoVivo.comodoDoAspirador().map { "No cômodo \($0), o aspirador está " } ?? "O aspirador está "
            posicaoTexto = onde + DescricaoDoMapa.posicao(a.x, a.y, mapa: m, inverter: d.bool(forKey: "jackbridge.mapa.inverterFrente"), espelhar: d.bool(forKey: "jackbridge.mapa.inverterLados"))
        }
        // A porcentagem só vale quando todos os cômodos da limpeza têm área conhecida.
        let alvo = escolhidos.isEmpty ? m.comodos : m.comodos.filter { escolhidos.contains($0.id) }
        let areas = alvo.map { $0.area }
        areaAlvo = (!alvo.isEmpty && !areas.contains { $0 == nil }) ? areas.compactMap { $0 }.reduce(0, +) : nil
    }

    /// Fora da limpeza o aviso de posição e o progresso saem da tela, e o próximo percurso volta a anunciar o primeiro cômodo.
    func encerrarAcompanhamento() {
        if posicaoTexto != nil { posicaoTexto = nil; areaAlvo = nil }
        mapaAoVivo.esquecerAnuncio()
    }

    /// Tempo, área limpa e porcentagem estimada, mais a posição do aspirador, enquanto ele limpa.
    var progressoDaLimpeza: String? {
        guard limpando else { return nil }
        var p: [String] = []
        if let m = valores["7.22"] { p.append("Limpando há \(ControleDoAspirador.duracao(m))") }
        if let a = valores["7.23"] {
            var t = "\(a) metros quadrados limpos"
            if let total = areaAlvo, total > 0 { t += ", cerca de \(min(100, Int((Double(a) / total * 100).rounded()))) por cento de \(Int(total.rounded())) metros quadrados" }
            p.append(t)
        }
        if let pos = posicaoTexto { p.append(pos) }
        return p.isEmpty ? nil : p.joined(separator: ". ") + "."
    }

    /// Texto da tela principal: durante a limpeza troca o tempo e a área do estado pelo progresso completo.
    var textoNaTela: String {
        guard let p = progressoDaLimpeza, let e = estado else { return textoDoEstado }
        var partes = [Xiaomi.estadosDoAspirador[e] ?? "código \(e)"]
        if let b = valores["3.1"] { partes.append("bateria \(b) por cento") }
        return partes.joined(separator: ", ") + ". " + p
    }

    var estado: Int? { valores["2.1"] }
    var limpando: Bool { [5, 6, 7, 9].contains(estado ?? -1) }
    var textoDoEstado: String {
        guard let e = estado else { return "Sem informação do aspirador" }
        let nome = Xiaomi.estadosDoAspirador[e] ?? "código \(e)"
        var partes = [nome]
        if let b = valores["3.1"] { partes.append("bateria \(b) por cento") }
        // Tempo e área da limpeza em andamento (ou pausada), como o app da Xiaomi mostra.
        if [2, 3, 5, 6, 7, 9].contains(e), let m = valores["7.22"], let area = valores["7.23"], m > 0 || area > 0 {
            partes.append("tempo de limpeza \(ControleDoAspirador.duracao(m))")
            partes.append("\(area) metros quadrados")
        }
        return partes.joined(separator: ", ")
    }
    /// Duração em horas e minutos no formato do StudioLibre: 45min e 1h05min.
    static func duracao(_ minutos: Int) -> String {
        minutos < 60 ? "\(minutos)min" : "\(minutos / 60)h" + String(format: "%02d", minutos % 60) + "min"
    }
    /// Código de falha informado pelo aspirador (0 quando não há).
    var falha: Int { valores["2.2"] ?? 0 }
    /// Erro que vale mostrar: parado fora da base, ou código baixo fora de carga. Códigos altos (2xxx) ficam guardados no aparelho depois de resolvidos e não são erro atual.
    var falhaAtiva: Bool { falha != 0 && (([1, 2].contains(estado ?? -1)) || (falha < 1000 && ![4, 10].contains(estado ?? -1))) }
    var iniciarVisivel: Bool { !limpando }
    /// Limpeza interrompida: pausada, ou em espera fora da base com tempo e área já acumulados.
    var interrompida: Bool { estado == 2 || (estado == 1 && ((valores["7.22"] ?? 0) > 0 || (valores["7.23"] ?? 0) > 0)) }
    var rotuloDeIniciar: String { interrompida ? (retomadaFalhou ? "Iniciar limpeza nova" : "Continuar a limpeza") : "Iniciar limpeza" }
    var pausarVisivel: Bool { limpando || estado == 3 }
    /// Fora da base e parado (em espera, dormindo ou pausado) ou limpando: faz sentido mandar voltar.
    var voltarVisivel: Bool { limpando || [0, 1, 2].contains(estado ?? -1) }
    var resumoDosComodos: String {
        let nomes = comodos.filter { escolhidos.contains($0.id) }.map { $0.nome }
        return nomes.isEmpty ? "Casa toda" : nomes.joined(separator: ", ")
    }
    func vale(_ aj: OpcaoDeAjuste) -> Bool {
        guard valores[aj.chave] != nil else { return false }
        // A vazão de água só importa quando o modo inclui passar pano.
        if aj.id == "agua", let m = valores["2.4"], m == 0 { return false }
        return true
    }

    func atualizar(completo: Bool = false) async {
        var ids: [(Int, Int)] = [(2, 1), (2, 2), (3, 1), (7, 22), (7, 23), (10, 14), (2, 8)]
        if completo || !carregou {
            ids += [(4, 1), (4, 2), (10, 2), (10, 3), (7, 20), (7, 21), (12, 1), (12, 2), (12, 3), (12, 4), (12, 5)]
            ids += Xiaomi.ajustesDeLimpeza.map { ($0.siid, $0.piid) }
            ids += Xiaomi.pecasDoAspirador.flatMap { [($0.siid, $0.piidVida), ($0.siid, $0.piidHoras)] }
        }
        let lidos = await xiaomi.lerPropriedades(aspirador, ids)
        if lidos.isEmpty {
            // Sem resposta: o endereço pode ter mudado. Procura o aspirador de novo na rede (na 2ª falha seguida e depois a cada 4ª) e troca o endereço sozinho.
            falhasSeguidas += 1
            if falhasSeguidas == 2 || (falhasSeguidas > 2 && falhasSeguidas % 4 == 0) { _ = await xiaomi.redescobrir(aspirador) }
            return
        }
        falhasSeguidas = 0
        let eraEmTrajeto = limpando || estado == 3   // limpando ou voltando à base
        let antes = valores
        for (k, v) in lidos { if !(v is String), let n = (v as? NSNumber)?.intValue { valores[k] = n } }
        // Registra mudanças feitas por fora (pelo app da Xiaomi, pelos botões do aspirador ou por ele mesmo).
        let mudou = ["2.1", "2.2", "2.8", "10.14"].filter { antes[$0] != valores[$0] && valores[$0] != nil }
        if carregou, !mudou.isEmpty {
            HistoricoXiaomi.shared.registrar("Mudança observada: " + mudou.map { "\($0) \(antes[$0].map(String.init) ?? "?") → \(valores[$0]!)" }.joined(separator: "; ") + ". " + textoDoEstado)
        }
        if !falhaAtiva { falhaAvisada = 0 }
        else if !carregou { falhaAvisada = falha }
        else if falha != falhaAvisada {
            falhaAvisada = falha
            aviso("O aspirador informou o erro \(falha). Libere o sensor ou a peça indicada; depois use Continuar a limpeza ou Voltar à base.")
        }
        // Terminou o percurso (parado na base ou em espera): o mapa novo pode ter ficado pronto, então busca os cômodos de novo.
        if eraEmTrajeto, [0, 1, 4, 10].contains(estado ?? -1) {
            mapeando = false
            await carregarComodos()
        }
        if limpando || [4, 10].contains(estado ?? -1) { retomadaFalhou = false }
        if let t = lidos["7.21"] as? String { idiomaDoMapa = t }
        if !naoPerturbeCarregado, let ativo = valores["12.1"], let h1 = valores["12.2"], let m1 = valores["12.3"], let h2 = valores["12.4"], let m2 = valores["12.5"] {
            let c = Calendar.current
            naoPerturbeAtivo = ativo == 1
            naoPerturbeInicio = c.date(bySettingHour: h1, minute: m1, second: 0, of: Date()) ?? Date()
            naoPerturbeFim = c.date(bySettingHour: h2, minute: m2, second: 0, of: Date()) ?? Date()
            naoPerturbeCarregado = true
        }
        // O alarme é um sinal sonoro que não deve ficar ligado: um teste de Localizar anterior pode tê-lo deixado assim.
        if !alarmeConferido, valores["4.1"] == 1, estado != nil {
            alarmeConferido = true
            _ = await xiaomi.gravar(aspirador, siid: 4, piid: 1, valor: false)
            valores["4.1"] = 0
        }
        carregou = true
    }

    func carregarComodos() async {
        buscandoComodos = true
        // O aspirador nem sempre informa a lista pela rede local (mapa ainda não salvo); nesse caso vale a do último mapa lido.
        comodos = (await xiaomi.comodos(aspirador)) ?? ComodosGuardados.ler(aspirador.ip)
        escolhidos = escolhidos.filter { id in comodos.contains { $0.id == id } }
        buscandoComodos = false
    }

    /// Grava o ajuste e confere lendo de volta no aspirador; se ele aceitou mas não guardou, mostra o valor real em vez do escolhido.
    func definir(_ aj: OpcaoDeAjuste, _ novo: Int) async {
        HistoricoXiaomi.shared.registrar("Botão: \(aj.titulo) para \(novo)")
        let antes = valores[aj.chave]
        valores[aj.chave] = novo
        let todas = aj.opcoes + aj.extras
        func nome(_ v: Int) -> String { todas.first { $0.0 == v }?.1 ?? "valor \(v)" }
        guard await xiaomi.gravar(aspirador, siid: aj.siid, piid: aj.piid, valor: novo) else { valores[aj.chave] = antes; return }
        try? await Task.sleep(nanoseconds: 1_000_000_000)
        func ler() async -> Int? { (await xiaomi.lerPropriedades(aspirador, [(aj.siid, aj.piid)])[aj.chave] as? NSNumber)?.intValue }
        var lido = await ler()
        HistoricoXiaomi.shared.registrar("Conferência 1 s depois: \(aj.chave) lido \(lido.map(String.init) ?? "sem resposta"), esperado \(novo)")
        if let l = lido, l != novo {
            // Alguns ajustes demoram a valer; confere de novo depois de alguns segundos antes de dizer que não foi guardado.
            try? await Task.sleep(nanoseconds: 5_000_000_000)
            lido = await ler()
            HistoricoXiaomi.shared.registrar("Conferência 6 s depois: \(aj.chave) lido \(lido.map(String.init) ?? "sem resposta"), esperado \(novo)")
            if let pacote = (await xiaomi.lerPropriedades(aspirador, [(7, 45)])["7.45"] as? String) { HistoricoXiaomi.shared.registrar("Pacote de ajustes 7.45: \(pacote)") }
        }
        if let l = lido, l != novo {
            valores[aj.chave] = l
            aviso("O aspirador aceitou o comando, mas não guardou: \(aj.titulo) continua em \(nome(l)).")
        } else if lido != nil {
            aviso("\(aj.titulo): \(nome(novo)), confirmado pelo aspirador.")
        } else {
            aviso("\(aj.titulo): \(nome(novo)) enviado, mas o aspirador não respondeu à conferência.")
        }
    }

    private func depoisDeAgir() async {
        try? await Task.sleep(nanoseconds: 2_500_000_000)
        await atualizar()
        registrarEstado()
    }

    /// Anota no histórico o que o aspirador informa de fato neste momento.
    func registrarEstado() {
        let v = valores
        HistoricoXiaomi.shared.registrar("Estado real: \(textoDoEstado); estado \(v["2.1"].map(String.init) ?? "?"), erro \(v["2.2"].map(String.init) ?? "?"), tipo de limpeza \(v["2.8"].map(String.init) ?? "?"), construção de mapa \(v["10.14"].map(String.init) ?? "?")")
    }
    func botao(_ nome: String) {
        HistoricoXiaomi.shared.registrar("Botão: \(nome)")
        registrarEstado()
    }

    /// Pausa (oper 2) ou início/retomada (oper 1) pelo serviço de limpeza por cômodos; sem cômodos vale a casa toda.
    /// Devolve falso se o aspirador recusou o comando. A ação "parar limpeza" do serviço principal encerra a tarefa (vai a Em espera), por isso não serve de pausa.
    private func operar(_ oper: Int) async -> Bool {
        let ok = (try? await xiaomi.executarAcaoMiot(aspirador, siid: 7, aiid: 3, entradas: [["piid": 24, "value": ""], ["piid": 25, "value": 0], ["piid": 26, "value": oper]])) != nil
        try? await Task.sleep(nanoseconds: 2_500_000_000)
        await atualizar()
        registrarEstado()
        return ok
    }

    /// Verdadeiro depois que o aspirador não retomou uma limpeza interrompida; o botão passa a oferecer uma limpeza nova.
    @Published var retomadaFalhou = false

    func iniciar() async {
        botao(rotuloDeIniciar)
        let ids = comodos.map { $0.id }.filter { escolhidos.contains($0) }
        if interrompida, !retomadaFalhou, ids.isEmpty {
            // Retoma de onde parou, sem usar o comando de iniciar (que recomeça a limpeza geral).
            let ok = await operar(1)
            if limpando { aviso("Limpeza retomada. \(textoDoEstado).") }
            else {
                retomadaFalhou = true
                aviso(ok ? "O aspirador aceitou o comando, mas não retomou a limpeza anterior: \(textoDoEstado). Use Iniciar limpeza nova para começar do zero."
                         : "O aspirador recusou o comando de retomar. Use Iniciar limpeza nova para começar do zero.")
            }
            return
        }
        retomadaFalhou = false
        if ids.isEmpty { await xiaomi.executar(.iniciar, em: aspirador) }
        else if await xiaomi.limpar(comodos: ids, em: aspirador) { aviso("Limpeza iniciada: \(resumoDosComodos).") }
        await depoisDeAgir()
    }

    func pausar() async {
        botao("Pausar")
        let ok = await operar(2)
        if estado == 2 { aviso("Limpeza pausada. Use Continuar a limpeza para retomar.") }
        else if limpando { aviso(ok ? "O aspirador aceitou a pausa, mas continua limpando: \(textoDoEstado)." : "O aspirador recusou o comando de pausa e continua limpando.") }
        else { aviso("O aspirador não ficou em pausa: \(textoDoEstado).") }
    }
    func voltar() async { botao("Voltar à base"); await xiaomi.executar(.voltar, em: aspirador); await depoisDeAgir() }
    func localizar() async {
        await xiaomi.executar(.localizar, em: aspirador)
        // Desliga o alarme depois de alguns segundos para o sinal não ficar preso.
        try? await Task.sleep(nanoseconds: 5_000_000_000)
        _ = await xiaomi.gravar(aspirador, siid: 4, piid: 1, valor: false)
    }

    func acertarFuso() async {
        guard await xiaomi.gravar(aspirador, siid: 7, piid: 20, valor: fusoDoIPhone) else { return }
        let novo = await xiaomi.lerPropriedades(aspirador, [(7, 20)])["7.20"] as? NSNumber
        if let n = novo?.intValue { valores["7.20"] = n }
        aviso(valores["7.20"] == fusoDoIPhone ? "O relógio do aspirador foi acertado para o fuso do iPhone." : "O aspirador aceitou o comando, mas manteve o fuso anterior.")
    }

    func salvarNaoPerturbe() async {
        let c = Calendar.current
        let i = c.dateComponents([.hour, .minute], from: naoPerturbeInicio), f = c.dateComponents([.hour, .minute], from: naoPerturbeFim)
        if await xiaomi.salvarNaoPerturbe(aspirador, ativo: naoPerturbeAtivo, inicio: (i.hour ?? 0, i.minute ?? 0), fim: (f.hour ?? 0, f.minute ?? 0), fuso: valores["7.20"]) {
            aviso(naoPerturbeAtivo ? "Não perturbe salvo." : "Não perturbe desligado.")
        }
    }

    func definirIdiomaDoMapa(_ novo: String) async {
        let antes = idiomaDoMapa
        idiomaDoMapa = novo
        if await xiaomi.gravar(aspirador, siid: 7, piid: 21, valor: novo) { aviso("Idioma do mapa alterado.") } else { idiomaDoMapa = antes }
    }

    /// Tenta, em ordem e parando na primeira que o aspirador confirmar (estado Mapeando ou construção de mapa ativa), as maneiras de iniciar o mapeamento; cada passo vai para o histórico.
    func mapear() async {
        botao("Mapear a casa")
        let h = HistoricoXiaomi.shared
        func confirmado() async -> Bool { await atualizar(); registrarEstado(); return estado == 9 || valores["10.14"] == 1 }
        let tipoAntes = valores["2.8"]
        var ok = false
        h.registrar("Tentativa 1: pedido de mapa novo (ação 10.11), esperando até 12 s pela resposta")
        _ = try? await xiaomi.executarAcaoMiot(aspirador, siid: 10, aiid: 11, entradas: [["piid": 14, "value": 1]], segundos: 12)
        try? await Task.sleep(nanoseconds: 3_000_000_000)
        ok = await confirmado()
        if !ok {
            h.registrar("Tentativa 2: pedido de mapa novo, versão II (ação 10.17)")
            _ = try? await xiaomi.executarAcaoMiot(aspirador, siid: 10, aiid: 17, entradas: [["piid": 14, "value": 1]], segundos: 12)
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            ok = await confirmado()
        }
        if !ok {
            h.registrar("Tentativa 3: tipo de limpeza Explorar (2.8 = 6) e início da limpeza")
            if await xiaomi.gravar(aspirador, siid: 2, piid: 8, valor: 6) {
                try? await xiaomi.enviarAcao(.iniciar, em: aspirador)
                try? await Task.sleep(nanoseconds: 4_000_000_000)
                ok = await confirmado()
                if !ok { try? await Task.sleep(nanoseconds: 4_000_000_000); ok = await confirmado() }
            }
        }
        if !ok, let t = tipoAntes, valores["2.8"] != t {
            h.registrar("Devolvendo o tipo de limpeza ao valor anterior (\(t))")
            _ = await xiaomi.gravar(aspirador, siid: 2, piid: 8, valor: t)
        }
        mapeando = ok
        if ok {
            aviso("Mapeamento iniciado e confirmado pelo aspirador. Quando ele voltar à base, os cômodos aparecem na escolha de onde limpar.")
        } else if limpando {
            aviso("O aspirador está limpando, mas não entrou no modo de mapeamento: \(textoDoEstado). Veja o histórico em Informações técnicas.")
        } else {
            aviso("O aspirador não começou a mapear: \(textoDoEstado). Veja o histórico em Informações técnicas.")
        }
    }
    func apagarMapa() async {
        guard let restam = await xiaomi.apagarMapas(aspirador) else { return }
        if restam == 0 { comodos = []; escolhidos = []; aviso("Mapas apagados.") }
        else { aviso("O aspirador aceitou o comando, mas ainda guarda \(restam) mapa\(restam == 1 ? "" : "s"). Este modelo não permite apagar mapas pela rede local.") }
        await atualizar(completo: true)
    }
    func renomear(_ id: Int, _ nome: String) async -> Bool {
        let ok = await xiaomi.renomear(comodo: id, mapa: valores["10.2"] ?? 0, nome: nome, em: aspirador)
        if ok { aviso("Cômodo renomeado para \(nome)."); await carregarComodos() }
        return ok
    }
    func aviso(_ t: String) { HistoricoXiaomi.shared.registrar("Aviso ao usuário: \(t)"); resultado = t; UIAccessibility.post(notification: .announcement, argument: t) }
}

/// Lista suspensa de um ajuste de limpeza.
struct SeletorDeAjuste: View {
    @ObservedObject var c: ControleDoAspirador
    let aj: OpcaoDeAjuste

    var body: some View {
        let atual = c.valores[aj.chave]
        let todas = aj.opcoes + aj.extras.filter { $0.0 == atual }
        if aj.id == "tapete" {
            // O aspirador aceita a gravação (código 0) mas nunca guarda o valor: não oferece a troca.
            Text("\(aj.titulo): \(todas.first { $0.0 == atual }?.1 ?? "sem informação"). Este aspirador não aceita a mudança pela rede local; altere no app da Xiaomi.").foregroundColor(Cor.texto)
        } else {
        Picker(aj.titulo, selection: Binding(get: { atual ?? -1 }, set: { novo in Task { await c.definir(aj, novo) } })) {
            if let a = atual, !todas.contains(where: { $0.0 == a }) { Text("Valor \(a)").tag(a) }
            ForEach(todas, id: \.0) { Text($0.1).tag($0.0) }
        }.pickerStyle(.menu).foregroundColor(Cor.texto)
        }
    }
}

/// Escolha de onde limpar: a casa toda ou um ou mais cômodos.
struct EscolherComodosView: View {
    @ObservedObject var c: ControleDoAspirador

    var body: some View {
        List {
            Section("Locais") {
                Button { c.escolhidos = [] } label: {
                    HStack { Text("Casa toda").foregroundColor(Cor.texto); Spacer(); if c.escolhidos.isEmpty { Image(systemName: "checkmark").foregroundColor(Cor.acento) } }
                }.accessibilityAddTraits(c.escolhidos.isEmpty ? .isSelected : [])
                ForEach(c.comodos) { cm in
                    let marcado = c.escolhidos.contains(cm.id)
                    Button { if marcado { c.escolhidos.remove(cm.id) } else { c.escolhidos.insert(cm.id) } } label: {
                        HStack { Text(cm.nome).foregroundColor(Cor.texto); Spacer(); if marcado { Image(systemName: "checkmark").foregroundColor(Cor.acento) } }
                    }.accessibilityAddTraits(marcado ? .isSelected : [])
                }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Onde limpar")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Mais ajustes de um aspirador: trajeto do pano, tapetes, volume, localizar, mapa, nomes dos cômodos e desgaste das peças.
struct AspiradorXiaomiView: View {
    @ObservedObject var c: ControleDoAspirador
    let aspirador: AspiradorXiaomi
    @EnvironmentObject var xiaomi: Xiaomi
    @Environment(\.dismiss) private var dismiss
    @State private var confirmandoRemover = false
    @State private var confirmandoMapa = false
    @State private var confirmandoApagar = false
    @State private var comodoParaRenomear = -1
    @State private var novoNome = ""
    @State private var trajeto: [String] = []
    @State private var testandoTrajeto = false

    var body: some View {
        List {
            if !c.resultado.isEmpty { Section { Text(c.resultado).foregroundColor(Cor.texto).accessibilityAddTraits(.updatesFrequently) }.grupoStudio() }
            let extras = Xiaomi.ajustesDeLimpeza.filter { !["modo", "succao", "agua"].contains($0.id) && c.valores[$0.chave] != nil }
            if !extras.isEmpty || c.valores[Xiaomi.ajusteDeVolume.chave] != nil {
                Section("Preferências") {
                    ForEach(extras) { SeletorDeAjuste(c: c, aj: $0) }
                    if c.valores[Xiaomi.ajusteDeVolume.chave] != nil { SeletorDeAjuste(c: c, aj: Xiaomi.ajusteDeVolume) }
                }.grupoStudio()
            }
            if c.valores["7.20"] != nil {
                Section("Relógio do aspirador") {
                    if c.fusoDiferente {
                        Text("O relógio do aspirador está em outro fuso horário. O não perturbe e as agendas seguem o relógio dele.").foregroundColor(Cor.suave)
                        Button("Acertar o fuso do aspirador") { Task { await c.acertarFuso() } }.botaoStudio(.principal).listRowBackground(Color.clear)
                    } else { Text("O fuso do aspirador é o mesmo do iPhone.").foregroundColor(Cor.suave) }
                }.grupoStudio()
            }
            if c.naoPerturbeCarregado {
                Section("Não perturbe") {
                    Toggle("Não perturbe", isOn: $c.naoPerturbeAtivo).foregroundColor(Cor.texto)
                    DatePicker("Das", selection: $c.naoPerturbeInicio, displayedComponents: .hourAndMinute).foregroundColor(Cor.texto)
                    DatePicker("Até", selection: $c.naoPerturbeFim, displayedComponents: .hourAndMinute).foregroundColor(Cor.texto)
                    Button("Salvar não perturbe") { Task { await c.salvarNaoPerturbe() } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }.grupoStudio()
            }
            if !c.idiomaDoMapa.isEmpty {
                Section("Idioma do mapa") {
                    Picker("Idioma dos nomes no mapa", selection: Binding(get: { c.idiomaDoMapa }, set: { novo in Task { await c.definirIdiomaDoMapa(novo) } })) {
                        if !Xiaomi.idiomasDoMapa.contains(where: { $0.0 == c.idiomaDoMapa }) { Text(c.idiomaDoMapa).tag(c.idiomaDoMapa) }
                        ForEach(Xiaomi.idiomasDoMapa, id: \.0) { Text($0.1).tag($0.0) }
                    }.pickerStyle(.menu).foregroundColor(Cor.texto)
                }.grupoStudio()
            }
            Section("Aspirador") {
                Button("Localizar o aspirador") { Task { await c.localizar() } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                if !c.voz.isEmpty { Text("Voz instalada: \(c.voz)").foregroundColor(Cor.texto) }
            }.grupoStudio()
            Section("Mapa da casa") {
                NavigationLink("Mapa e cômodos") { MapaDoAspiradorView(aspirador: aspirador, xiaomi: xiaomi) }
                Text("Mapas guardados no aspirador: \(c.valores["10.3"] ?? 0)").foregroundColor(Cor.texto)
                if c.mapeando || c.estado == 9 { Text("Mapeando a casa neste momento.").foregroundColor(Cor.suave).accessibilityAddTraits(.updatesFrequently) }
                else { Button("Mapear a casa") { confirmandoMapa = true }.botaoStudio(.secundario).disabled(c.limpando).listRowBackground(Color.clear) }
                if true {
                    Button("Apagar os mapas do aspirador", role: .destructive) { confirmandoApagar = true }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
            }.grupoStudio()
            Section("Posição pelo trajeto (teste)") {
                Text("Pede ao aspirador, pela rede Wi-Fi, o trajeto da limpeza atual, para ver se ele informa a posição sem ler o mapa. Rode com o aspirador limpando e copie o resultado. Não altera nada no aspirador.").foregroundColor(Cor.suave)
                Button(testandoTrajeto ? "Testando, aguarde" : "Testar o trajeto") {
                    testandoTrajeto = true; trajeto = []
                    Task { trajeto = await xiaomi.testarTrajeto(aspirador); testandoTrajeto = false; falar("Teste do trajeto terminado.") }
                }.botaoStudio(.secundario).disabled(testandoTrajeto).listRowBackground(Color.clear)
                ForEach(Array(trajeto.enumerated()), id: \.offset) { _, t in Text(t).font(.footnote).foregroundColor(Cor.texto) }
                if !trajeto.isEmpty {
                    Button("Copiar o resultado") { UIPasteboard.general.string = trajeto.joined(separator: "\n") }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
            }.grupoStudio()
            if !c.comodos.isEmpty {
                Section("Renomear cômodo") {
                    Picker("Escolha um cômodo", selection: $comodoParaRenomear) {
                        Text("Nenhum").tag(-1)
                        ForEach(c.comodos) { Text($0.nome).tag($0.id) }
                    }.pickerStyle(.menu).foregroundColor(Cor.texto)
                    TextField("Novo nome do cômodo", text: $novoNome).textInputAutocapitalization(.sentences)
                    Button("Renomear") {
                        let nome = novoNome.trimmingCharacters(in: .whitespacesAndNewlines)
                        Task { if await c.renomear(comodoParaRenomear, nome) { novoNome = ""; comodoParaRenomear = -1 } }
                    }.botaoStudio(.secundario).disabled(comodoParaRenomear < 0 || novoNome.trimmingCharacters(in: .whitespaces).isEmpty).listRowBackground(Color.clear)
                }.grupoStudio()
            }
            let pecas = Xiaomi.pecasDoAspirador.filter { c.valores["\($0.siid).\($0.piidVida)"] != nil }
            if !pecas.isEmpty {
                Section("Desgaste das peças") {
                    ForEach(pecas, id: \.siid) { p in
                        let horas = c.valores["\(p.siid).\(p.piidHoras)"].map { ", cerca de \($0) horas restantes" } ?? ""
                        Text("\(p.nome): \(c.valores["\(p.siid).\(p.piidVida)"] ?? 0) por cento de vida útil\(horas)").foregroundColor(Cor.texto)
                    }
                }.grupoStudio()
            }
            Section("Este aspirador") {
                BotaoRenomear(id: "xiaomi-" + aspirador.ip, original: aspirador.nome)
                Button("Remover aspirador", role: .destructive) { confirmandoRemover = true }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }.grupoStudio()
        }
        .confirmationDialog("Remover \(aspirador.nome)?", isPresented: $confirmandoRemover, titleVisibility: .visible) {
            Button("Remover aspirador", role: .destructive) { xiaomi.remover(aspirador); dismiss() }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("O aspirador sai do Jackbridge e precisa ser adicionado de novo para voltar.") }
        .temaStudio()
        .task { await c.atualizar(completo: true) }
        .mapearEApagar(c: c, confirmandoMapa: $confirmandoMapa, confirmandoApagar: $confirmandoApagar)
        .navigationTitle("Mais ajustes")
        .navigationBarTitleDisplayMode(.inline)
    }
}

extension View {
    /// Confirmações de mapear a casa e de apagar o mapa, iguais na tela principal e em mais ajustes.
    func mapearEApagar(c: ControleDoAspirador, confirmandoMapa: Binding<Bool>, confirmandoApagar: Binding<Bool>) -> some View {
        self
            .confirmationDialog("Mapear a casa?", isPresented: confirmandoMapa, titleVisibility: .visible) {
                Button("Mapear a casa") { Task { await c.mapear() } }
                Button("Cancelar", role: .cancel) {}
            } message: { Text("O aspirador começa a limpar e percorre a casa para criar o mapa. Deixe as portas abertas e o chão livre de fios e objetos.") }
            .confirmationDialog("Apagar os mapas do aspirador?", isPresented: confirmandoApagar, titleVisibility: .visible) {
                Button("Apagar os mapas", role: .destructive) { Task { await c.apagarMapa() } }
                Button("Cancelar", role: .cancel) {}
            } message: { Text("Todos os mapas e cômodos guardados no aspirador serão apagados, e será preciso mapear a casa de novo.") }
    }
}

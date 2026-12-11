import Foundation
import SwiftUI
import UIKit

/// Cômodo do mapa do aspirador, em metros (o ponto zero é o do próprio mapa).
struct ComodoDoMapa: Identifiable, Hashable {
    let id: Int
    var nomeDoAspirador: String
    var xMin: Double, xMax: Double, yMin: Double, yMax: Double
    var area: Double?
    var centro: (x: Double, y: Double) { ((xMin + xMax) / 2, (yMin + yMax) / 2) }
    var largura: Double { xMax - xMin }
    var profundidade: Double { yMax - yMin }
    static func == (a: ComodoDoMapa, b: ComodoDoMapa) -> Bool { a.id == b.id && a.nomeDoAspirador == b.nomeDoAspirador }
    func hash(into h: inout Hasher) { h.combine(id) }
}

struct MapaXiaomi {
    var idDoMapa: Int
    var comodos: [ComodoDoMapa]
    var base: (x: Double, y: Double, angulo: Double)?
    var atual: (x: Double, y: Double)?
    var bruto: Data
    /// Grade de células (largura por altura, linha a linha): 0 desconhecido, 127 piso e 128 obstáculo (valores observados, ainda não confirmados).
    var grade: Data = Data()
    var largura = 0, altura = 0
    var minX = 0.0, minY = 0.0, maxX = 0.0, maxY = 0.0
}

/// Trecho do mapa que o aspirador conhece mas não colocou em nenhum cômodo (por exemplo, um lavabo atrás de uma porta).
struct AreaForaDosComodos {
    var xMin: Double, xMax: Double, yMin: Double, yMax: Double
    var celulasDePiso: Int, celulasDeObstaculo: Int
    var area: Double { Double(celulasDePiso) * 0.0025 }
    var centro: (x: Double, y: Double) { ((xMin + xMax) / 2, (yMin + yMax) / 2) }
}

/// Nomes que a pessoa dá aos cômodos; ficam guardados neste iPhone, por aspirador, e valem mesmo que o aspirador não guarde o nome.
enum NomesDosComodos {
    private static func chave(_ did: String) -> String { "xiaomi.comodos.\(did)" }
    static func ler(_ did: String) -> [Int: String] {
        guard let t = Cofre.ler(chave(did)), let d = t.data(using: .utf8),
              let j = try? JSONDecoder().decode([String: String].self, from: d) else { return [:] }
        return Dictionary(uniqueKeysWithValues: j.compactMap { k, v in Int(k).map { ($0, v) } })
    }
    static func gravar(_ did: String, _ id: Int, _ nome: String) {
        var atual = ler(did)
        atual[id] = nome
        let j = Dictionary(uniqueKeysWithValues: atual.map { (String($0.key), $0.value) })
        if let d = try? JSONEncoder().encode(j) { Cofre.gravar(chave(did), String(decoding: d, as: UTF8.self)) }
    }
}

/// Cômodos do último mapa lido, guardados no iPhone por aspirador: "Onde limpar" os usa quando o aspirador não informa a lista pela rede local.
enum ComodosGuardados {
    private static func chave(_ ip: String) -> String { "xiaomi.comodosmapa.\(ip)" }
    static func ler(_ ip: String) -> [ComodoXiaomi] {
        guard let t = Cofre.ler(chave(ip)), let d = t.data(using: .utf8), let j = try? JSONDecoder().decode([String: String].self, from: d) else { return [] }
        return j.compactMap { k, v in Int(k).map { ComodoXiaomi(id: $0, nome: v) } }.sorted { $0.id < $1.id }
    }
    static func gravar(_ ip: String, _ itens: [(Int, String)]) {
        let j = Dictionary(uniqueKeysWithValues: itens.map { (String($0.0), $0.1) })
        if let d = try? JSONEncoder().encode(j) { Cofre.gravar(chave(ip), String(decoding: d, as: UTF8.self)) }
    }
}

/// Texto dos números e das posições do mapa, em português e sem coordenadas soltas.
enum DescricaoDoMapa {
    static func metros(_ v: Double) -> String { String(format: "%.1f", v).replacingOccurrences(of: ".", with: ",") }

    /// A frente é a direção oposta à parede em que a base está encostada (a base fica rente a uma parede do cômodo onde está); sem cômodo, usa o ângulo da base.
    static func eixoDeFrente(_ m: MapaXiaomi, base b: (x: Double, y: Double, angulo: Double)) -> (Double, Double) {
        guard let c = m.comodos.first(where: { b.x >= $0.xMin && b.x <= $0.xMax && b.y >= $0.yMin && b.y <= $0.yMax }) else { return (cos(b.angulo), sin(b.angulo)) }
        let paredes: [(Double, (Double, Double))] = [(b.x - c.xMin, (1, 0)), (c.xMax - b.x, (-1, 0)), (b.y - c.yMin, (0, 1)), (c.yMax - b.y, (0, -1))]
        return paredes.min { $0.0 < $1.0 }?.1 ?? (cos(b.angulo), sin(b.angulo))
    }

    /// "2,1 m à frente e 1,3 m à esquerda da base": a frente é a direção oposta à parede em que a base está encostada; as duas chaves corrigem a orientação, se preciso.
    static func posicao(_ x: Double, _ y: Double, mapa: MapaXiaomi, inverter: Bool, espelhar: Bool) -> String {
        guard let b = mapa.base else { return "sem base de carga no mapa para servir de referência" }
        var (fx, fy) = eixoDeFrente(mapa, base: b)
        if inverter { fx = -fx; fy = -fy }
        let dx = x - b.x, dy = y - b.y
        let frente = dx * fx + dy * fy
        var direita = dx * fy - dy * fx
        if espelhar { direita = -direita }
        var p: [String] = []
        if abs(frente) >= 0.15 { p.append("\(metros(abs(frente))) m \(frente > 0 ? "à frente" : "atrás")") }
        if abs(direita) >= 0.15 { p.append("\(metros(abs(direita))) m à \(direita > 0 ? "direita" : "esquerda")") }
        return p.isEmpty ? "junto da base" : p.joined(separator: " e ") + " da base"
    }

    /// Nome para mostrar: o escolhido pela pessoa; senão o do aspirador, trocando o padrão chinês "房间N" por "Cômodo N".
    static func nome(_ c: ComodoDoMapa, escolhidos: [Int: String]) -> String {
        if let n = escolhidos[c.id], !n.isEmpty { return n }
        let t = c.nomeDoAspirador
        if t.hasPrefix("房间") { let n = t.dropFirst(2); return n.isEmpty ? "Cômodo \(c.id)" : "Cômodo \(n)" }
        if t.contains(where: { $0.isLetter && $0.isASCII }) { return t }
        return "Cômodo \(c.id)"
    }

    static func tamanho(_ c: ComodoDoMapa) -> String {
        var t = "cerca de \(metros(max(c.largura, c.profundidade))) m por \(metros(min(c.largura, c.profundidade))) m"
        if let a = c.area { t += ", área aproximada de \(Int(a.rounded())) metros quadrados" }
        return t
    }

    /// Grupos de células conhecidas (piso ou obstáculo) fora dos retângulos dos cômodos, com pelo menos 8 células de piso ou 20 no total.
    static func areasForaDosComodos(_ m: MapaXiaomi) -> [AreaForaDosComodos] {
        guard m.largura > 0, m.altura > 0, m.grade.count >= m.largura * m.altura else { return [] }
        let w = m.largura, h = m.altura
        let cw = (m.maxX - m.minX) / Double(w), ch = (m.maxY - m.minY) / Double(h)
        func x(_ c: Int) -> Double { m.minX + (Double(c) + 0.5) * cw }
        func y(_ l: Int) -> Double { m.minY + (Double(l) + 0.5) * ch }
        let g = [UInt8](m.grade)
        var livre = [Bool](repeating: false, count: w * h)
        for l in 0..<h { for c in 0..<w where g[l * w + c] != 0 {
            let px = x(c), py = y(l)
            livre[l * w + c] = !m.comodos.contains { px >= $0.xMin - 0.03 && px <= $0.xMax + 0.03 && py >= $0.yMin - 0.03 && py <= $0.yMax + 0.03 }
        } }
        var visto = [Bool](repeating: false, count: w * h)
        var achadas: [AreaForaDosComodos] = []
        for inicio in 0..<(w * h) where livre[inicio] && !visto[inicio] {
            var pilha = [inicio]; visto[inicio] = true
            var piso = 0, obst = 0, c0 = w, c1 = 0, l0 = h, l1 = 0
            while let i = pilha.popLast() {
                let c = i % w, l = i / w
                if g[i] == 127 { piso += 1 } else { obst += 1 }
                c0 = min(c0, c); c1 = max(c1, c); l0 = min(l0, l); l1 = max(l1, l)
                for dl in -1...1 { for dc in -1...1 where dc != 0 || dl != 0 {
                    let nc = c + dc, nl = l + dl
                    guard nc >= 0, nc < w, nl >= 0, nl < h, livre[nl * w + nc], !visto[nl * w + nc] else { continue }
                    visto[nl * w + nc] = true; pilha.append(nl * w + nc)
                } }
            }
            guard piso >= 8 || piso + obst >= 20 else { continue }
            achadas.append(AreaForaDosComodos(xMin: x(c0), xMax: x(c1), yMin: y(l0), yMax: y(l1), celulasDePiso: piso, celulasDeObstaculo: obst))
        }
        return achadas.sorted { $0.celulasDePiso > $1.celulasDePiso }
    }

    static func descricao(_ a: AreaForaDosComodos, _ m: MapaXiaomi, escolhidos: [Int: String], inverter: Bool, espelhar: Bool) -> String {
        var t = "Trecho de cerca de \(metros(a.xMax - a.xMin)) m por \(metros(a.yMax - a.yMin)) m, com uns \(metros(a.area)) metros quadrados de piso e \(a.celulasDeObstaculo) células de parede ou obstáculo, a \(posicao(a.centro.x, a.centro.y, mapa: m, inverter: inverter, espelhar: espelhar))"
        let perto = m.comodos.filter { c in a.xMin - 0.2 <= c.xMax && c.xMin - 0.2 <= a.xMax && a.yMin - 0.2 <= c.yMax && c.yMin - 0.2 <= a.yMax }.map { nome($0, escolhidos: escolhidos) }
        if !perto.isEmpty { t += ", encostado em " + perto.joined(separator: " e ") }
        return t + "."
    }

    static func comodoEm(_ x: Double, _ y: Double, _ m: MapaXiaomi) -> ComodoDoMapa? {
        m.comodos.first { x >= $0.xMin && x <= $0.xMax && y >= $0.yMin && y <= $0.yMax }
    }

    static func baseDentro(_ c: ComodoDoMapa, _ m: MapaXiaomi) -> Bool {
        guard let b = m.base else { return false }
        return b.x >= c.xMin && b.x <= c.xMax && b.y >= c.yMin && b.y <= c.yMax
    }

    /// Cômodos encostados neste (menos de 20 cm de folga entre os retângulos).
    static func vizinhos(_ c: ComodoDoMapa, _ m: MapaXiaomi) -> [ComodoDoMapa] {
        m.comodos.filter { o in
            o.id != c.id && o.xMin - 0.2 <= c.xMax && c.xMin - 0.2 <= o.xMax && o.yMin - 0.2 <= c.yMax && c.yMin - 0.2 <= o.yMax
        }
    }

    /// Descrição completa, para copiar e conferir.
    static func texto(_ m: MapaXiaomi, escolhidos: [Int: String], inverter: Bool, espelhar: Bool) -> [String] {
        var l: [String] = ["Mapa \(m.idDoMapa) com \(m.comodos.count) cômodos."]
        for c in m.comodos {
            var s = "\(nome(c, escolhidos: escolhidos)): \(tamanho(c)); centro a \(posicao(c.centro.x, c.centro.y, mapa: m, inverter: inverter, espelhar: espelhar))"
            if baseDentro(c, m) { s += "; a base de carga está neste cômodo" }
            let v = vizinhos(c, m).map { nome($0, escolhidos: escolhidos) }
            if !v.isEmpty { s += "; encosta em " + v.joined(separator: ", ") }
            l.append(s + ".")
        }
        let fora = areasForaDosComodos(m)
        l.append(fora.isEmpty ? "Nenhuma área conhecida fora dos cômodos." : "Áreas fora dos cômodos: " + fora.map { descricao($0, m, escolhidos: escolhidos, inverter: inverter, espelhar: espelhar) }.joined(separator: " "))
        if let a = m.atual { l.append("Aspirador: \(posicao(a.x, a.y, mapa: m, inverter: inverter, espelhar: espelhar)).") }
        return l
    }
}

/// Lê, guarda e altera o mapa de um aspirador; as telas só mostram o que ele publica.
@MainActor
final class MapaDoAspirador: ObservableObject {
    let aspirador: AspiradorXiaomi
    private let xiaomi: Xiaomi
    @Published var mapa: MapaXiaomi?
    @Published var lendo = false
    @Published var aviso = ""
    @Published var resultado = ""
    @Published var nomes: [Int: String] = [:]
    var did: String { didDaConta }
    private var didDaConta = ""

    init(_ a: AspiradorXiaomi, _ x: Xiaomi) { aspirador = a; xiaomi = x }

    func carregarNomes() { if !didDaConta.isEmpty { nomes = NomesDosComodos.ler(didDaConta) } }

    /// Nome do cômodo onde o aspirador está, quando o mapa mostra a posição dele.
    func comodoDoAspirador() -> String? {
        guard let m = mapa, let a = m.atual, let c = DescricaoDoMapa.comodoEm(a.x, a.y, m) else { return nil }
        return DescricaoDoMapa.nome(c, escolhidos: nomes)
    }
    private var ultimoAnunciado: String?
    func esquecerAnuncio() { ultimoAnunciado = nil }

    /// Guarda a lista de cômodos (com os nomes escolhidos) para a tela Onde limpar.
    func guardarParaLimpeza() {
        guard let m = mapa else { return }
        ComodosGuardados.gravar(aspirador.ip, m.comodos.map { ($0.id, DescricaoDoMapa.nome($0, escolhidos: nomes)) })
    }

    /// Pede o mapa à nuvem (o aspirador o envia a ela) e abre o arquivo; só leitura. Em modo silencioso (acompanhar a posição) só fala quando o aspirador muda de cômodo.
    func ler(silencioso: Bool = false) async {
        guard !lendo else { return }
        lendo = true; aviso = ""
        if !silencioso { resultado = ""; falar("Lendo o mapa, aguarde.") }
        let r = await XiaomiNuvem.lerMapa(ip: aspirador.ip)
        lendo = false
        if let m = r.mapa {
            mapa = m; didDaConta = r.did; carregarNomes()
            if !silencioso { guardarCopia(m.bruto) }
            guardarParaLimpeza()
            if silencioso {
                if let c = comodoDoAspirador(), c != ultimoAnunciado { ultimoAnunciado = c; falar("O aspirador está em: \(c).") }
            } else {
                ultimoAnunciado = comodoDoAspirador()
                falar("Mapa lido, \(m.comodos.count) cômodos.")
            }
        } else {
            aviso = r.aviso
            if !silencioso { falar(r.aviso) }
        }
    }

    /// Antes de qualquer alteração fica uma cópia do mapa neste iPhone (as cinco mais recentes).
    func guardarCopia(_ dados: Data) {
        guard let base = try? FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: true) else { return }
        let pasta = base.appendingPathComponent("mapas", isDirectory: true)
        try? FileManager.default.createDirectory(at: pasta, withIntermediateDirectories: true)
        let f = DateFormatter(); f.dateFormat = "yyyyMMdd-HHmmss"
        try? dados.write(to: pasta.appendingPathComponent("\(didDaConta)-\(f.string(from: Date())).mapa"))
        let todos = ((try? FileManager.default.contentsOfDirectory(at: pasta, includingPropertiesForKeys: nil)) ?? []).filter { $0.lastPathComponent.hasPrefix(didDaConta + "-") }.sorted { $0.lastPathComponent < $1.lastPathComponent }
        for velho in todos.dropLast(5) { try? FileManager.default.removeItem(at: velho) }
    }

    func limparResultado() { resultado = "" }

    /// Renomeia um cômodo: guarda o nome neste iPhone e pede ao aspirador (ação 10.7); depois lê o mapa de novo para dizer se ele guardou.
    func renomear(_ c: ComodoDoMapa, para novo: String) async {
        let nome = novo.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !nome.isEmpty, let m = mapa else { return }
        resultado = ""
        if let b = mapa?.bruto { guardarCopia(b) }
        NomesDosComodos.gravar(didDaConta, c.id, nome)
        carregarNomes()
        guardarParaLimpeza()
        HistoricoXiaomi.shared.registrar("Mapa: renomear cômodo \(c.id) para \(nome)")
        var partes = ["O nome \(nome) ficou guardado neste iPhone."]
        let local = await xiaomi.lerPropriedades(aspirador, [(10, 2)])
        let idMapa = (local["10.2"] as? NSNumber)?.intValue ?? m.idDoMapa
        do {
            _ = try await xiaomi.executarAcaoMiot(aspirador, siid: 10, aiid: 7,
                                                 entradas: [["piid": 6, "value": idMapa], ["piid": 9, "value": c.id], ["piid": 10, "value": nome]], segundos: 12)
            partes.append("O aspirador aceitou o pedido de renomear.")
        } catch {
            partes.append("O aspirador não aceitou o pedido (\(error)). O nome vale só neste iPhone.")
        }
        resultado = partes.joined(separator: " ")
        falar(resultado)
        // Confere no mapa que o aspirador publica depois do pedido.
        try? await Task.sleep(nanoseconds: 2_000_000_000)
        let r = await XiaomiNuvem.lerMapa(ip: aspirador.ip)
        if let novoMapa = r.mapa {
            mapa = novoMapa
            let guardou = novoMapa.comodos.first { $0.id == c.id }?.nomeDoAspirador == nome
            resultado += guardou ? " O mapa do aspirador já mostra o novo nome." : " O mapa do aspirador ainda mostra o nome antigo; o nome continua valendo neste iPhone."
            falar(guardou ? "O aspirador também guardou o nome." : "O aspirador ainda mostra o nome antigo.")
        }
    }
}

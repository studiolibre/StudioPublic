import Foundation
import SwiftUI

/// Mapa do aspirador visto da base de carga: eixo da frente e eixo da direita, em células de 5 cm (a mesma orientação de "Mapa e cômodos").
struct GradeDaBase {
    /// 0 sem informação, 1 piso, 2 obstáculo; linha a linha ao longo da frente.
    var classes: [UInt8]
    var nf: Int, nr: Int
    /// Índice (relativo à base) da primeira linha e da primeira coluna.
    var fmin: Int, rmin: Int
    var passo: Double
    var eixoF: (Double, Double), eixoR: (Double, Double)
    var base: (x: Double, y: Double)

    func classe(f: Int, r: Int) -> UInt8 {
        let i = f - fmin, j = r - rmin
        guard i >= 0, i < nf, j >= 0, j < nr else { return 0 }
        return classes[i * nr + j]
    }

    /// Ponto do mapa (em metros) a `f` metros à frente e `r` metros à direita da base.
    func mundo(f: Double, r: Double) -> (x: Double, y: Double) {
        (base.x + f * eixoF.0 + r * eixoR.0, base.y + f * eixoF.1 + r * eixoR.1)
    }
}

struct ObjetoDoMapa: Identifiable {
    var id: Int
    var celulas: Int
    var f0: Int, f1: Int, r0: Int, r1: Int
    var passo: Double
    var x: Double, y: Double
    var distancia: Double
    var nome: String?
    var largura: Double { Double(r1 - r0 + 1) * passo }
    var profundidade: Double { Double(f1 - f0 + 1) * passo }
    var contorno: Bool { max(largura, profundidade) >= 3.0 }
}

/// Nome que a pessoa deu a um objeto do mapa (sofá, escada...), preso à posição dele no mapa.
struct NomeDeObjeto: Codable {
    var nome: String
    var x: Double
    var y: Double
    var mapa: Int
}

/// Nomes dos objetos ficam neste iPhone, por aspirador, e só valem para o mesmo mapa.
enum ObjetosNomeados {
    private static func chave(_ did: String) -> String { "xiaomi.objetos.\(did)" }

    private static func todos(_ did: String) -> [NomeDeObjeto] {
        guard let t = Cofre.ler(chave(did)), let d = t.data(using: .utf8),
              let l = try? JSONDecoder().decode([NomeDeObjeto].self, from: d) else { return [] }
        return l
    }

    static func ler(_ did: String, mapa: Int) -> [NomeDeObjeto] { todos(did).filter { $0.mapa == mapa } }

    /// Guarda o nome do objeto que está em (x, y); nome vazio ou nulo apaga o nome daquele objeto.
    static func gravar(_ did: String, mapa: Int, x: Double, y: Double, nome: String?) {
        var l = todos(did).filter { !($0.mapa == mapa && hypot($0.x - x, $0.y - y) < 0.30) }
        if let n = nome, !n.isEmpty { l.append(NomeDeObjeto(nome: n, x: x, y: y, mapa: mapa)) }
        if let d = try? JSONEncoder().encode(l) { Cofre.gravar(chave(did), String(decoding: d, as: UTF8.self)) }
    }
}

/// Tabela do mapa em linhas e colunas de 50 cm, e a lista de objetos.
enum TabelaDoMapa {
    static let celulasPorFaixa = 10

    /// Medida legível: "0", "60 cm", "1,5 m", "1,25 m".
    static func dist(_ v: Double) -> String {
        let a = abs(v)
        if a < 0.005 { return "0" }
        if a < 1 { return "\(Int((a * 100).rounded())) cm" }
        var s = String(format: "%.2f", a)
        while s.hasSuffix("0") { s.removeLast() }
        if s.hasSuffix(".") { s.removeLast() }
        return s.replacingOccurrences(of: ".", with: ",") + " m"
    }

    /// Reorganiza a grade do mapa no sistema da base. `trocar` inverte o que é piso e o que é obstáculo, caso a leitura esteja ao contrário.
    static func grade(_ m: MapaXiaomi, inverter: Bool, espelhar: Bool, trocar: Bool) -> GradeDaBase? {
        guard let b = m.base, m.largura > 0, m.altura > 0, m.grade.count >= m.largura * m.altura else { return nil }
        var (fx, fy) = DescricaoDoMapa.eixoDeFrente(m, base: b)
        if inverter { fx = -fx; fy = -fy }
        var rx = fy, ry = -fx
        if espelhar { rx = -rx; ry = -ry }
        let w = m.largura, h = m.altura
        let cw = (m.maxX - m.minX) / Double(w), ch = (m.maxY - m.minY) / Double(h)
        let g = [UInt8](m.grade)
        var celulas: [(Int, Int, UInt8)] = []
        var f0 = Int.max, f1 = Int.min, r0 = Int.max, r1 = Int.min
        for l in 0..<h {
            for c in 0..<w {
                let v = g[l * w + c]
                if v == 0 { continue }
                let dx = m.minX + (Double(c) + 0.5) * cw - b.x
                let dy = m.minY + (Double(l) + 0.5) * ch - b.y
                let fi = Int(((dx * fx + dy * fy) / cw).rounded(.down))
                let ri = Int(((dx * rx + dy * ry) / cw).rounded(.down))
                var k: UInt8 = v == 128 ? 2 : 1
                if trocar { k = 3 - k }
                celulas.append((fi, ri, k))
                f0 = min(f0, fi); f1 = max(f1, fi); r0 = min(r0, ri); r1 = max(r1, ri)
            }
        }
        guard !celulas.isEmpty else { return nil }
        let nf = f1 - f0 + 1, nr = r1 - r0 + 1
        var cls = [UInt8](repeating: 0, count: nf * nr)
        for (fi, ri, k) in celulas { cls[(fi - f0) * nr + (ri - r0)] = k }
        return GradeDaBase(classes: cls, nf: nf, nr: nr, fmin: f0, rmin: r0, passo: cw, eixoF: (fx, fy), eixoR: (rx, ry), base: (b.x, b.y))
    }

    private static func divisao(_ x: Int, _ d: Int) -> Int { Int((Double(x) / Double(d)).rounded(.down)) }

    /// Tabela do mapa: cada linha é uma faixa de 50 cm à frente (ou atrás) da base e cada coluna uma faixa de 50 cm à esquerda ou à direita. Células: 0 sem informação, 1 piso livre, 2 obstáculo.
    struct Tabela {
        var linhas: [Int]      // índices das faixas, da mais à frente para a mais atrás
        var colunas: [Int]     // índices das faixas, da esquerda para a direita
        var valores: [[UInt8]] // [linha][coluna]
        var passo: Double
        func ehBase(_ k: Int, _ c: Int) -> Bool { k == 0 && (c == -1 || c == 0) }
    }

    static func tabela(_ g: GradeDaBase) -> Tabela? {
        let n = celulasPorFaixa
        var linhas = Array((divisao(g.fmin, n)...divisao(g.fmin + g.nf - 1, n)).reversed())
        var colunas = Array(divisao(g.rmin, n)...divisao(g.rmin + g.nr - 1, n))
        func valor(_ k: Int, _ c: Int) -> UInt8 {
            var p = 0, o = 0
            for f in (k * n)..<((k + 1) * n) {
                for r in (c * n)..<((c + 1) * n) {
                    let v = g.classe(f: f, r: r)
                    if v == 2 { o += 1 } else if v == 1 { p += 1 }
                }
            }
            return o >= 5 ? 2 : (p >= n ? 1 : 0)
        }
        var v = linhas.map { k in colunas.map { c in valor(k, c) } }
        // Tira as bordas sem nenhuma informação.
        while let p = v.first, p.allSatisfy({ $0 == 0 }), v.count > 1 { v.removeFirst(); linhas.removeFirst() }
        while let u = v.last, u.allSatisfy({ $0 == 0 }), v.count > 1 { v.removeLast(); linhas.removeLast() }
        while colunas.count > 1, v.allSatisfy({ $0.first == 0 }) { for i in v.indices { v[i].removeFirst() }; colunas.removeFirst() }
        while colunas.count > 1, v.allSatisfy({ $0.last == 0 }) { for i in v.indices { v[i].removeLast() }; colunas.removeLast() }
        guard !v.isEmpty, !colunas.isEmpty, v.contains(where: { $0.contains { $0 != 0 } }) else { return nil }
        return Tabela(linhas: linhas, colunas: colunas, valores: v, passo: g.passo)
    }

    private static func borda(_ k: Int, _ passo: Double) -> (perto: Double, longe: Double) {
        let l = Double(celulasPorFaixa) * passo
        return k >= 0 ? (Double(k) * l, Double(k + 1) * l) : (Double(-k - 1) * l, Double(-k) * l)
    }

    /// Cabeçalho curto da linha: a borda mais distante da faixa, como "Frente 1 m".
    static func cabecalhoLinha(_ k: Int, _ passo: Double) -> String { (k >= 0 ? "Frente " : "Atrás ") + dist(borda(k, passo).longe) }
    static func cabecalhoColuna(_ c: Int, _ passo: Double) -> String { (c >= 0 ? "Dir. " : "Esq. ") + dist(borda(c, passo).longe) }

    /// Descrição falada da faixa, como "à frente, de 50 cm a 1 m".
    static func faixaFalada(_ k: Int, _ passo: Double, frente: Bool) -> String {
        let b = borda(k, passo)
        let lado = frente ? (k >= 0 ? "à frente" : "atrás") : (k >= 0 ? "à direita" : "à esquerda")
        return "\(lado), de \(dist(b.perto)) a \(dist(b.longe))"
    }

    static func nomeDaClasse(_ k: UInt8) -> String { k == 2 ? "obstáculo" : (k == 1 ? "livre" : "sem informação") }

    /// Texto curto da célula na tela.
    static func celulaCurta(_ t: Tabela, _ i: Int, _ j: Int) -> String {
        if t.ehBase(t.linhas[i], t.colunas[j]) { return "Base" }
        switch t.valores[i][j] { case 2: return "Obst."; case 1: return "Livre"; default: return "-" }
    }

    /// Texto completo da célula para o VoiceOver.
    static func celulaFalada(_ t: Tabela, _ i: Int, _ j: Int) -> String {
        let k = t.linhas[i], c = t.colunas[j]
        let base = t.ehBase(k, c) ? ", onde fica a base de carga" : ""
        return faixaFalada(k, t.passo, frente: true) + ", " + faixaFalada(c, t.passo, frente: false) + ": " + nomeDaClasse(t.valores[i][j]) + base
    }

    /// A tabela em texto, com colunas separadas por tabulação, para copiar.
    static func linhas(_ g: GradeDaBase) -> [String] {
        guard let t = tabela(g) else { return [] }
        var out = ["\t" + t.colunas.map { cabecalhoColuna($0, t.passo) }.joined(separator: "\t")]
        for (i, k) in t.linhas.enumerated() {
            out.append(cabecalhoLinha(k, t.passo) + "\t" + t.colunas.indices.map { celulaCurta(t, i, $0) }.joined(separator: "\t"))
        }
        return out
    }

    // MARK: Objetos

    /// Grupos de obstáculos ligados entre si, com nome quando a pessoa já deu um. Os contornos grandes (paredes) vão por último.
    static func objetos(_ g: GradeDaBase, nomeados: [NomeDeObjeto]) -> [ObjetoDoMapa] {
        let n = g.nf * g.nr
        var visto = [Bool](repeating: false, count: n)
        var achados: [ObjetoDoMapa] = []
        for inicio in 0..<n where g.classes[inicio] == 2 && !visto[inicio] {
            var pilha = [inicio]
            visto[inicio] = true
            var cont = 0, i0 = g.nf, i1 = 0, j0 = g.nr, j1 = 0, somaI = 0, somaJ = 0
            while let p = pilha.popLast() {
                let i = p / g.nr, j = p % g.nr
                cont += 1; somaI += i; somaJ += j
                i0 = min(i0, i); i1 = max(i1, i); j0 = min(j0, j); j1 = max(j1, j)
                for di in -1...1 {
                    for dj in -1...1 where di != 0 || dj != 0 {
                        let a = i + di, b = j + dj
                        guard a >= 0, a < g.nf, b >= 0, b < g.nr, g.classes[a * g.nr + b] == 2, !visto[a * g.nr + b] else { continue }
                        visto[a * g.nr + b] = true
                        pilha.append(a * g.nr + b)
                    }
                }
            }
            guard cont >= 3 else { continue }
            let cf = (Double(somaI) / Double(cont) + Double(g.fmin) + 0.5) * g.passo
            let cr = (Double(somaJ) / Double(cont) + Double(g.rmin) + 0.5) * g.passo
            let p = g.mundo(f: cf, r: cr)
            achados.append(ObjetoDoMapa(id: 0, celulas: cont, f0: i0 + g.fmin, f1: i1 + g.fmin, r0: j0 + g.rmin, r1: j1 + g.rmin, passo: g.passo, x: p.x, y: p.y, distancia: hypot(cf, cr), nome: nil))
        }
        var livres = Set(achados.indices)
        for nome in nomeados {
            let melhor = livres.min { hypot(achados[$0].x - nome.x, achados[$0].y - nome.y) < hypot(achados[$1].x - nome.x, achados[$1].y - nome.y) }
            if let i = melhor, hypot(achados[i].x - nome.x, achados[i].y - nome.y) < 0.30 {
                achados[i].nome = nome.nome
                livres.remove(i)
            }
        }
        var ordem = achados.sorted { a, b in a.contorno != b.contorno ? !a.contorno : a.distancia < b.distancia }
        for i in ordem.indices { ordem[i].id = i + 1 }
        return ordem
    }

    private static func intervalo(_ lo: Double, _ hi: Double, mais: String, menos: String) -> String {
        if lo >= 0 { return "de \(dist(lo)) a \(dist(hi)) \(mais)" }
        if hi <= 0 { return "de \(dist(-hi)) a \(dist(-lo)) \(menos)" }
        return "de \(dist(-lo)) \(menos) até \(dist(hi)) \(mais)"
    }

    static func descricao(_ o: ObjetoDoMapa) -> String {
        var t: String
        if o.contorno {
            t = "Contorno de cerca de \(dist(max(o.largura, o.profundidade))) por \(dist(min(o.largura, o.profundidade))), com as paredes do cômodo e talvez móveis encostados"
        } else {
            t = "Cerca de \(dist(o.largura)) de largura por \(dist(o.profundidade)) de profundidade"
        }
        let f0 = Double(o.f0) * o.passo, f1 = Double(o.f1 + 1) * o.passo
        let r0 = Double(o.r0) * o.passo, r1 = Double(o.r1 + 1) * o.passo
        return t + ". Ocupa " + intervalo(f0, f1, mais: "à frente", menos: "atrás") + " e " + intervalo(r0, r1, mais: "à direita", menos: "à esquerda") + " da base."
    }
}

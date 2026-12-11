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

/// Trecho seguido de células da mesma classe, dentro de uma faixa. `inicio` e `tamanho` em células.
struct TrechoDaFaixa {
    var classe: UInt8
    var inicio: Int
    var tamanho: Int
}

/// Faixa de 50 cm (cinco decímetros) do mapa: ao longo da frente da base ou, no modo colunas, ao longo da direita.
struct FaixaDoMapa: Identifiable {
    var indice: Int
    var trechos: [TrechoDaFaixa]
    var porColunas: Bool
    var id: Int { indice }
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

/// Tabela do mapa em texto: faixas de 50 cm com trechos de piso, obstáculo e sem informação, e a lista de objetos.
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

    /// Une células vizinhas iguais em trechos; vãos de uma célula entre duas iguais (ruído) são absorvidos, e as pontas sem informação saem.
    private static func agrupar(_ seq: [UInt8], inicio: Int) -> [TrechoDaFaixa] {
        var s = seq
        if s.count > 2 {
            for i in 1..<(s.count - 1) where s[i] != 2 && s[i - 1] == s[i + 1] && s[i] != s[i - 1] { s[i] = s[i - 1] }
        }
        var t: [TrechoDaFaixa] = []
        for (i, k) in s.enumerated() {
            if let u = t.last, u.classe == k { t[t.count - 1].tamanho += 1 } else { t.append(TrechoDaFaixa(classe: k, inicio: inicio + i, tamanho: 1)) }
        }
        while let p = t.first, p.classe == 0 { t.removeFirst() }
        while let u = t.last, u.classe == 0 { t.removeLast() }
        return t
    }

    /// Faixas de 50 cm. Na leitura por faixas, cada faixa é uma distância à frente (ou atrás) da base e os trechos vão da esquerda para a direita; por colunas, cada faixa é uma distância à direita (ou à esquerda) e os trechos vão de trás para a frente.
    static func faixas(_ g: GradeDaBase, porColunas: Bool) -> [FaixaDoMapa] {
        let aMin = porColunas ? g.rmin : g.fmin
        let aMax = porColunas ? g.rmin + g.nr - 1 : g.fmin + g.nf - 1
        let bMin = porColunas ? g.fmin : g.rmin
        let bMax = porColunas ? g.fmin + g.nf - 1 : g.rmin + g.nr - 1
        func cl(_ a: Int, _ b: Int) -> UInt8 { porColunas ? g.classe(f: b, r: a) : g.classe(f: a, r: b) }
        var saida: [FaixaDoMapa] = []
        for k in divisao(aMin, celulasPorFaixa)...divisao(aMax, celulasPorFaixa) {
            var seq: [UInt8] = []
            for b in bMin...bMax {
                var p = 0, o = 0
                for a in (k * celulasPorFaixa)..<((k + 1) * celulasPorFaixa) {
                    let v = cl(a, b)
                    if v == 2 { o += 1 } else if v == 1 { p += 1 }
                }
                seq.append(o >= 1 ? 2 : (p >= 3 ? 1 : 0))
            }
            let trechos = agrupar(seq, inicio: bMin)
            if !trechos.isEmpty { saida.append(FaixaDoMapa(indice: k, trechos: trechos, porColunas: porColunas)) }
        }
        return saida
    }

    private static func nomeDaClasse(_ k: UInt8) -> String { k == 2 ? "obstáculo" : (k == 1 ? "piso livre" : "sem informação") }

    /// Título e detalhe de uma faixa, para ler de uma vez.
    static func texto(_ f: FaixaDoMapa, passo: Double) -> (titulo: String, detalhe: String) {
        let largura = Double(celulasPorFaixa) * passo
        let k = f.indice
        let perto = Double(k >= 0 ? k : -k - 1) * largura
        let lado: String
        if f.porColunas { lado = k >= 0 ? "à direita" : "à esquerda" } else { lado = k >= 0 ? "à frente" : "atrás" }
        let titulo = "De \(dist(perto)) a \(dist(perto + largura)) \(lado) da base"

        // Separa o trecho que cruza a linha da base (posição zero) em dois, para marcá-la.
        var pecas: [TrechoDaFaixa] = []
        for t in f.trechos {
            if t.inicio < 0 && t.inicio + t.tamanho > 0 {
                pecas.append(TrechoDaFaixa(classe: t.classe, inicio: t.inicio, tamanho: -t.inicio))
                pecas.append(TrechoDaFaixa(classe: t.classe, inicio: 0, tamanho: t.inicio + t.tamanho))
            } else { pecas.append(t) }
        }
        guard let primeiro = pecas.first else { return (titulo, "Sem informação.") }
        let comeco = Double(primeiro.inicio) * passo
        let negativo = f.porColunas ? "atrás da base" : "à esquerda da base"
        let positivo = f.porColunas ? "à frente da base" : "à direita da base"
        let onde = primeiro.inicio == 0 ? "na linha da base" : "a \(dist(comeco)) \(comeco < 0 ? negativo : positivo)"
        var itens: [String] = []
        for (i, p) in pecas.enumerated() {
            if p.inicio == 0 && i > 0 { itens.append("linha da base") }
            itens.append("\(nomeDaClasse(p.classe)) \(dist(Double(p.tamanho) * passo))")
        }
        let sentido = f.porColunas ? "De trás para a frente" : "Da esquerda para a direita"
        return (titulo, "\(sentido), começando \(onde): " + itens.joined(separator: "; ") + ".")
    }

    /// A tabela inteira em linhas de texto, na ordem da tela: primeiro à frente (ou à direita), depois atrás (ou à esquerda).
    static func linhas(_ g: GradeDaBase, porColunas: Bool) -> [String] {
        let todas = faixas(g, porColunas: porColunas)
        let ordem = todas.filter { $0.indice >= 0 } + todas.filter { $0.indice < 0 }.sorted { $0.indice > $1.indice }
        return ordem.map { f in let t = texto(f, passo: g.passo); return t.titulo + ". " + t.detalhe }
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

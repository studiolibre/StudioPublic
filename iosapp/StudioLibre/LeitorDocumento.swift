import Foundation
import CryptoKit
import PDFKit
import UIKit
import Vision

/// Lê o texto de um documento no próprio aparelho: PDF com texto pelo PDFKit e, quando o PDF é imagem ou o arquivo é uma foto, pelo reconhecimento de texto do iOS (Vision).
/// Nada sai do aparelho; o texto segue para o leitor por regras do motor local.
enum LeitorDocumento {
    struct Texto { let texto: String; let ocr: Bool }

    static func hash(_ dados: Data) -> String { SHA256.hash(data: dados).map { String(format: "%02x", $0) }.joined() }

    static func texto(de dados: Data, nome: String) async throws -> Texto {
        if let pdf = PDFDocument(data: dados) {
            let direto = (0..<min(pdf.pageCount, 40)).compactMap { pdf.page(at: $0)?.string }.joined(separator: "\n")
            let palavras = direto.split(whereSeparator: { $0.isWhitespace }).count
            if palavras >= 15 || (palavras >= 6 && direto.count >= 80) { return Texto(texto: direto, ocr: false) }
            var linhas: [String] = []
            for i in 0..<min(pdf.pageCount, 20) {
                guard let pagina = pdf.page(at: i) else { continue }
                let caixa = pagina.bounds(for: .mediaBox)
                let escala = min(3.0, 2400 / max(caixa.width, caixa.height))
                let imagem = pagina.thumbnail(of: CGSize(width: caixa.width * escala, height: caixa.height * escala), for: .mediaBox)
                linhas += try await reconhecer(imagem)
            }
            return try validar(linhas.joined(separator: "\n"))
        }
        guard let imagem = UIImage(data: dados) else { throw ErroPainel.recusado("Não consegui abrir o arquivo. Envie um PDF ou uma foto do documento.") }
        return try validar(try await reconhecer(imagem).joined(separator: "\n"))
    }

    private static func validar(_ t: String) throws -> Texto {
        if t.split(whereSeparator: { $0.isWhitespace }).count < 3 {
            throw ErroPainel.recusado("Não consegui ler texto neste documento. Tente de novo com uma foto mais nítida e com boa luz.")
        }
        return Texto(texto: t, ocr: true)
    }

    /// Linhas de texto da imagem; o que está na mesma altura (colunas de uma tabela) fica na mesma linha, separado por espaços.
    private static func reconhecer(_ imagem: UIImage) async throws -> [String] {
        guard let cg = imagem.cgImage else { return [] }
        return try await withCheckedThrowingContinuation { c in
            let pedido = VNRecognizeTextRequest { req, erro in
                if let erro = erro { c.resume(throwing: erro); return }
                let obs = (req.results as? [VNRecognizedTextObservation]) ?? []
                c.resume(returning: agrupar(obs.compactMap { o in o.topCandidates(1).first.map { (o.boundingBox, $0.string) } }))
            }
            pedido.recognitionLevel = .accurate
            pedido.recognitionLanguages = ["pt-BR"]
            pedido.usesLanguageCorrection = true
            DispatchQueue.global(qos: .userInitiated).async {
                do { try VNImageRequestHandler(cgImage: cg, orientation: CGImagePropertyOrientation(imagem.imageOrientation)).perform([pedido]) } catch { c.resume(throwing: error) }
            }
        }
    }

    static func agrupar(_ itens: [(CGRect, String)]) -> [String] {
        var ordenados = itens.sorted { $0.0.midY > $1.0.midY }   // origem embaixo: maior Y é mais acima
        var linhas: [[(CGRect, String)]] = []
        while !ordenados.isEmpty {
            let primeiro = ordenados.removeFirst()
            var linha = [primeiro]
            let tolerancia = max(primeiro.0.height * 0.6, 0.004)
            ordenados.removeAll { x in
                if abs(x.0.midY - primeiro.0.midY) <= tolerancia { linha.append(x); return true }
                return false
            }
            linhas.append(linha.sorted { $0.0.minX < $1.0.minX })
        }
        return linhas.map { $0.map { $0.1 }.joined(separator: "   ") }
    }

    // MARK: arquivo original (para rever o documento no aparelho)

    private static var pasta: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("documentos", isDirectory: true)
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        return base
    }

    private static func arquivo(_ id: Int, _ ext: String) -> URL { pasta.appendingPathComponent(String(format: "%05d.%@", id, ext)) }

    static func guardarOriginal(_ dados: Data, id: Int, nome: String) {
        let ext = (nome as NSString).pathExtension.lowercased()
        let url = arquivo(id, ext.isEmpty ? "pdf" : ext)
        try? dados.write(to: url, options: [.atomic, .completeFileProtection])
    }

    static func original(id: Int) -> Data? {
        let nomes = (try? FileManager.default.contentsOfDirectory(atPath: pasta.path)) ?? []
        guard let n = nomes.first(where: { $0.hasPrefix(String(format: "%05d.", id)) }) else { return nil }
        return try? Data(contentsOf: pasta.appendingPathComponent(n))
    }
}

private extension CGImagePropertyOrientation {
    init(_ o: UIImage.Orientation) {
        switch o {
        case .up: self = .up
        case .down: self = .down
        case .left: self = .left
        case .right: self = .right
        case .upMirrored: self = .upMirrored
        case .downMirrored: self = .downMirrored
        case .leftMirrored: self = .leftMirrored
        case .rightMirrored: self = .rightMirrored
        @unknown default: self = .up
        }
    }
}

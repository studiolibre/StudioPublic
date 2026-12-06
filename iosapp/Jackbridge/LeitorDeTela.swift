import SwiftUI
import VisionKit
import Vision
import UIKit

/// Câmera que lê o texto da tela da televisão (endereço, pedido de permissão), para quem não enxerga a tela.
/// A leitura é única, por toque: uma foto é tirada e o texto é reconhecido no próprio iPhone. Nada é lido em tempo real, para o leitor de tela
/// não ficar interrompido por texto que muda. Nenhuma imagem é guardada nem enviada.
@MainActor
final class ControladorDaCamera: ObservableObject {
    weak var scanner: DataScannerViewController?

    /// Tira uma foto e devolve as linhas de texto de cima para baixo, na ordem de leitura.
    func lerAgora() async -> [String] {
        guard let s = scanner, let foto = try? await s.capturePhoto(), let cg = foto.cgImage else { return [] }
        return await Task.detached(priority: .userInitiated) { () -> [String] in
            let pedido = VNRecognizeTextRequest()
            pedido.recognitionLevel = .accurate
            pedido.recognitionLanguages = ["pt-BR", "en-US"]
            pedido.usesLanguageCorrection = false
            try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([pedido])
            let itens = (pedido.results ?? []).compactMap { o -> (String, CGRect)? in
                guard let t = o.topCandidates(1).first?.string else { return nil }
                return (t, o.boundingBox)
            }
            // Vision mede de baixo para cima: maior minY é mais acima. Linhas na mesma altura seguem da esquerda para a direita.
            let ordenados = itens.sorted { a, b in
                abs(a.1.midY - b.1.midY) > 0.02 ? a.1.midY > b.1.midY : a.1.minX < b.1.minX
            }
            return ordenados.map { $0.0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { $0.count >= 2 }
        }.value
    }
}

struct CameraDeTexto: UIViewControllerRepresentable {
    @ObservedObject var controlador: ControladorDaCamera

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let v = DataScannerViewController(recognizedDataTypes: [.text()], qualityLevel: .accurate,
                                          recognizesMultipleItems: true, isHighFrameRateTrackingEnabled: false,
                                          isPinchToZoomEnabled: true, isGuidanceEnabled: false, isHighlightingEnabled: false)
        controlador.scanner = v
        return v
    }

    func updateUIViewController(_ v: DataScannerViewController, context: Context) {
        if !v.isScanning { try? v.startScanning() }
    }
}

struct LerTelaDaTVView: View {
    @EnvironmentObject var tv: Televisao
    @StateObject private var camera = ControladorDaCamera()
    @State private var linhas: [String] = []
    @State private var lendo = false
    @State private var jaLeu = false
    @State private var enderecoLido: String?

    private static let ipv4 = try! NSRegularExpression(pattern: #"\b(?:\d{1,3}\.){3}\d{1,3}\b"#)

    private func ler() async {
        lendo = true
        enderecoLido = nil
        let achadas = await camera.lerAgora()
        lendo = false
        jaLeu = true
        linhas = achadas
        for t in achadas {
            let r = NSRange(t.startIndex..., in: t)
            if let m = Self.ipv4.firstMatch(in: t, range: r), let faixa = Range(m.range, in: t) {
                let ip = String(t[faixa])
                if ConfiaNaTV.redeLocal(ip) { enderecoLido = ip; break }
            }
        }
        // Um único aviso por leitura, curto, em vez de ler cada linha que muda.
        var fala = achadas.isEmpty ? "Nenhum texto foi lido. Aproxime a câmera da tela e leia de novo." : "Leitura concluída, \(achadas.count) linhas."
        if let ip = enderecoLido { fala += " Endereço da televisão encontrado: \(ip)." }
        UIAccessibility.post(notification: .announcement, argument: fala)
    }

    var body: some View {
        VStack(spacing: 0) {
            if DataScannerViewController.isSupported && DataScannerViewController.isAvailable {
                CameraDeTexto(controlador: camera)
                    .frame(height: 260)
                    .accessibilityHidden(true)
            } else {
                Text("A câmera não está disponível ou o acesso a ela não foi permitido. Permita em Ajustes do iPhone, Jackbridge, Câmera.")
                    .foregroundColor(Cor.erro).padding()
            }
            List {
                Section {
                    Text("Aponte a câmera para a tela da televisão e use Ler a tela agora. O texto é lido uma vez e fica na lista abaixo, sem mudar sozinho.")
                        .foregroundColor(Cor.suave).grupoStudio()
                    Button(lendo ? "Lendo a tela" : (jaLeu ? "Ler de novo" : "Ler a tela agora")) { Task { await ler() } }
                        .botaoStudio(.principal).disabled(lendo).listRowBackground(Color.clear)
                }
                if let ip = enderecoLido {
                    Section {
                        Button("Usar este endereço: \(ip)") { Task { await tv.usarEndereco(ip) } }.botaoStudio(.secundario)
                            .listRowBackground(Color.clear)
                    }
                }
                if !tv.aviso.isEmpty {
                    Text(tv.aviso).foregroundColor(Cor.erro).grupoStudio()
                }
                if jaLeu {
                    Section("Texto lido") {
                        if linhas.isEmpty {
                            Text("Nenhum texto foi lido.").foregroundColor(Cor.suave)
                        } else {
                            ForEach(Array(linhas.enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) }
                        }
                    }.grupoStudio()
                }
            }
            .temaStudio()
        }
        .navigationTitle("Ler a tela da televisão")
        .navigationBarTitleDisplayMode(.inline)
    }
}

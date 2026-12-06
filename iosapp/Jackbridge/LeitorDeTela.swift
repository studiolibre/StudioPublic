import SwiftUI
import VisionKit
import UIKit

/// Câmera que lê em voz alta o texto que aparece na tela da TV (endereço, pedido de permissão), para quem não enxerga a tela.
/// O reconhecimento de texto acontece no próprio iPhone; nenhuma imagem é guardada nem enviada.
struct CameraDeTexto: UIViewControllerRepresentable {
    let aoLer: ([String]) -> Void

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let v = DataScannerViewController(recognizedDataTypes: [.text()], qualityLevel: .balanced,
                                          recognizesMultipleItems: true, isHighFrameRateTrackingEnabled: false,
                                          isPinchToZoomEnabled: true, isGuidanceEnabled: false, isHighlightingEnabled: true)
        v.delegate = context.coordinator
        return v
    }

    func updateUIViewController(_ v: DataScannerViewController, context: Context) {
        if !v.isScanning { try? v.startScanning() }
    }

    func makeCoordinator() -> Coordenador { Coordenador(aoLer) }

    final class Coordenador: NSObject, DataScannerViewControllerDelegate {
        let aoLer: ([String]) -> Void
        init(_ f: @escaping ([String]) -> Void) { aoLer = f }

        private func emitir(_ itens: [RecognizedItem]) {
            let textos: [String] = itens.compactMap { if case .text(let t) = $0 { return t.transcript } else { return nil } }
            aoLer(textos)
        }
        func dataScanner(_ s: DataScannerViewController, didAdd itens: [RecognizedItem], allItems: [RecognizedItem]) { emitir(allItems) }
        func dataScanner(_ s: DataScannerViewController, didUpdate itens: [RecognizedItem], allItems: [RecognizedItem]) { emitir(allItems) }
    }
}

struct LerTelaDaTVView: View {
    @EnvironmentObject var tv: Televisao
    @State private var linhas: [String] = []
    @State private var faladas: Set<String> = []
    @State private var enderecoLido: String?

    private static let ipv4 = try! NSRegularExpression(pattern: #"\b(?:\d{1,3}\.){3}\d{1,3}\b"#)

    private func achar(_ textos: [String]) {
        var novas: [String] = []
        for t in textos {
            let limpo = t.trimmingCharacters(in: .whitespacesAndNewlines)
            if limpo.count < 2 || faladas.contains(limpo) { continue }
            faladas.insert(limpo)
            novas.append(limpo)
            let r = NSRange(limpo.startIndex..., in: limpo)
            if let m = Self.ipv4.firstMatch(in: limpo, range: r), let faixa = Range(m.range, in: limpo) {
                let ip = String(limpo[faixa])
                if ConfiaNaTV.redeLocal(ip), enderecoLido != ip {
                    enderecoLido = ip
                    UIAccessibility.post(notification: .announcement, argument: "Endereço da TV encontrado: \(ip). Use o botão Usar este endereço.")
                }
            }
        }
        guard !novas.isEmpty else { return }
        linhas.append(contentsOf: novas)
        UIAccessibility.post(notification: .announcement, argument: novas.prefix(4).joined(separator: ". "))
    }

    var body: some View {
        VStack(spacing: 0) {
            if DataScannerViewController.isSupported && DataScannerViewController.isAvailable {
                CameraDeTexto(aoLer: achar)
                    .frame(height: 260)
                    .accessibilityHidden(true)
            } else {
                Text("A câmera não está disponível ou o acesso a ela não foi permitido. Permita em Ajustes do iPhone, Jackbridge, Câmera.")
                    .foregroundColor(Cor.erro).padding()
            }
            List {
                Section {
                    Text("Aponte a câmera para a tela da TV. O Jackbridge lê em voz alta o que aparecer, como o endereço da rede ou o pedido de permissão.")
                        .foregroundColor(Cor.suave).grupoStudio()
                }
                if let ip = enderecoLido {
                    Section {
                        Button("Usar este endereço: \(ip)") { Task { await tv.usarEndereco(ip) } }.botaoStudio(.principal)
                            .listRowBackground(Color.clear)
                    }
                }
                if !tv.aviso.isEmpty {
                    Text(tv.aviso).foregroundColor(Cor.erro).grupoStudio()
                }
                Section("Texto lido") {
                    ForEach(linhas, id: \.self) { Text($0).foregroundColor(Cor.texto) }.grupoStudio()
                }
            }
            .temaStudio()
        }
        .navigationTitle("Ler a tela da TV")
        .navigationBarTitleDisplayMode(.inline)
    }
}

import SwiftUI
import VisionKit
import UIKit

/// Fila de fala da leitura contínua: entrega ao leitor de tela um trecho por vez e só envia o próximo quando o anterior termina,
/// para o VoiceOver nunca ficar interrompido por texto que muda. Sem VoiceOver ligado, nada é falado (o texto continua na lista).
@MainActor
final class NarradorDaTela: ObservableObject {
    @Published private(set) var historico: [String] = []
    @Published private(set) var pausado = false

    private var fila: [String] = []
    private var falando = false
    private var espera: Task<Void, Never>?
    private var observador: NSObjectProtocol?

    private static let maxLinhasPorFala = 3
    private static let maxCaracteresPorFala = 200
    private static let maxNaFila = 20
    private static let tempoMaximoDeUmaFala: UInt64 = 8_000_000_000

    init() {
        observador = NotificationCenter.default.addObserver(forName: UIAccessibility.announcementDidFinishNotification, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor in self?.terminouDeFalar() }
        }
    }

    deinit { if let o = observador { NotificationCenter.default.removeObserver(o) } }

    /// Linhas novas: entram no histórico (só acrescenta) e na fila de fala.
    func acrescentar(_ linhas: [String], urgente: Bool = false) {
        guard !linhas.isEmpty else { return }
        historico.append(contentsOf: linhas)
        if historico.count > 300 { historico.removeFirst(historico.count - 300) }
        guard UIAccessibility.isVoiceOverRunning else { return }
        if urgente { fila.insert(contentsOf: linhas, at: 0) } else { fila.append(contentsOf: linhas) }
        if fila.count > Self.maxNaFila { fila.removeFirst(fila.count - Self.maxNaFila) }   // o que ficou velho demais deixa de ser dito
        falarProximo()
    }

    func pausar(_ p: Bool) {
        pausado = p
        if p { fila.removeAll(); espera?.cancel(); falando = false } else { falarProximo() }
    }

    func limparFila() { fila.removeAll(); espera?.cancel(); falando = false }

    private func falarProximo() {
        guard !pausado, !falando, !fila.isEmpty else { return }
        var lote: [String] = []
        var tamanho = 0
        while let l = fila.first, lote.count < Self.maxLinhasPorFala, lote.isEmpty || tamanho + l.count <= Self.maxCaracteresPorFala {
            lote.append(l); tamanho += l.count; fila.removeFirst()
        }
        falando = true
        UIAccessibility.post(notification: .announcement, argument: lote.joined(separator: ". "))
        espera?.cancel()
        espera = Task { [weak self] in   // se o sistema não avisar o fim da fala, a fila não trava
            try? await Task.sleep(nanoseconds: Self.tempoMaximoDeUmaFala)
            if !Task.isCancelled { await MainActor.run { self?.terminouDeFalar() } }
        }
    }

    private func terminouDeFalar() {
        espera?.cancel()
        falando = false
        falarProximo()
    }
}

/// Câmera que lê continuamente o texto da tela da televisão (endereço, pedido de permissão, nome da rede), para quem não enxerga a tela.
/// O texto é reconhecido no próprio iPhone; nenhuma imagem é guardada nem enviada. Uma linha só é dita depois de ficar estável por um instante
/// e não se repete enquanto continuar na tela; ao sumir e voltar, é dita de novo.
@MainActor
final class ControladorDaCamera: NSObject, ObservableObject, DataScannerViewControllerDelegate {
    weak var scanner: DataScannerViewController?
    let narrador: NarradorDaTela
    @Published private(set) var enderecoLido: String?

    private var atuais: [UUID: (texto: String, caixa: CGRect)] = [:]
    private var anteriores: Set<String> = []          // chaves vistas no instante anterior (para exigir estabilidade)
    private var ditas: [String: Int] = [:]            // chave -> instantes seguidos sem aparecer
    private var tarefa: Task<Void, Never>?

    private static let ipv4 = try! NSRegularExpression(pattern: #"\b(?:\d{1,3}\.){3}\d{1,3}\b"#)
    private static let instantesParaEsquecer = 3

    init(narrador: NarradorDaTela) { self.narrador = narrador }

    func comecar() {
        tarefa?.cancel()
        tarefa = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 1_000_000_000)
                self?.instante()
            }
        }
    }

    func parar() { tarefa?.cancel(); tarefa = nil }

    /// Esquece o que já foi dito e volta a ler tudo o que está na tela agora.
    func lerTudoDeNovo() {
        ditas.removeAll()
        anteriores.removeAll()
        narrador.limparFila()
    }

    // MARK: DataScannerViewControllerDelegate
    func dataScanner(_ s: DataScannerViewController, didAdd itens: [RecognizedItem], allItems: [RecognizedItem]) { atualizar(allItems) }
    func dataScanner(_ s: DataScannerViewController, didUpdate itens: [RecognizedItem], allItems: [RecognizedItem]) { atualizar(allItems) }
    func dataScanner(_ s: DataScannerViewController, didRemove itens: [RecognizedItem], allItems: [RecognizedItem]) { atualizar(allItems) }

    private func atualizar(_ todos: [RecognizedItem]) {
        var novo: [UUID: (texto: String, caixa: CGRect)] = [:]
        for i in todos {
            if case .text(let t) = i {
                let b = i.bounds
                novo[i.id] = (t.transcript.trimmingCharacters(in: .whitespacesAndNewlines), CGRect(x: b.topLeft.x, y: b.topLeft.y, width: abs(b.topRight.x - b.topLeft.x), height: abs(b.bottomLeft.y - b.topLeft.y)))
            }
        }
        atuais = novo
    }

    static func chave(_ t: String) -> String {
        t.lowercased().split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
    }

    /// De cima para baixo; na mesma altura, da esquerda para a direita.
    private func linhasNaTela() -> [String] {
        let ordenadas = atuais.values.sorted { a, b in
            abs(a.caixa.midY - b.caixa.midY) > 12 ? a.caixa.midY < b.caixa.midY : a.caixa.minX < b.caixa.minX
        }
        return ordenadas.map { $0.texto }.filter { $0.count >= 2 }
    }

    private func instante() {
        let linhas = linhasNaTela()
        let chavesAgora = Set(linhas.map(Self.chave))
        // esquece o que sumiu da tela por alguns instantes seguidos
        for k in Array(ditas.keys) where !chavesAgora.contains(k) {
            ditas[k, default: 0] += 1
            if ditas[k]! >= Self.instantesParaEsquecer { ditas.removeValue(forKey: k) }
        }
        for k in chavesAgora where ditas[k] != nil { ditas[k] = 0 }
        // só o que ficou estável (visto também no instante anterior) e ainda não foi dito
        var novas: [String] = []
        for l in linhas {
            let k = Self.chave(l)
            guard anteriores.contains(k), ditas[k] == nil else { continue }
            ditas[k] = 0
            novas.append(l)
        }
        anteriores = chavesAgora
        guard !novas.isEmpty else { return }
        for t in novas where enderecoLido == nil {
            let r = NSRange(t.startIndex..., in: t)
            if let m = Self.ipv4.firstMatch(in: t, range: r), let faixa = Range(m.range, in: t) {
                let ip = String(t[faixa])
                if ConfiaNaTV.redeLocal(ip) {
                    enderecoLido = ip
                    narrador.acrescentar(["Endereço da televisão encontrado: \(ip). Use o botão Usar este endereço."], urgente: true)
                    break
                }
            }
        }
        narrador.acrescentar(novas)
    }
}

struct CameraDeTexto: UIViewControllerRepresentable {
    let controlador: ControladorDaCamera

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let v = DataScannerViewController(recognizedDataTypes: [.text()], qualityLevel: .accurate,
                                          recognizesMultipleItems: true, isHighFrameRateTrackingEnabled: false,
                                          isPinchToZoomEnabled: true, isGuidanceEnabled: false, isHighlightingEnabled: false)
        v.delegate = controlador
        controlador.scanner = v
        return v
    }

    func updateUIViewController(_ v: DataScannerViewController, context: Context) {
        if !v.isScanning { try? v.startScanning() }
    }
}

struct LerTelaDaTVView: View {
    @EnvironmentObject var tv: Televisao
    @StateObject private var narrador: NarradorDaTela
    @StateObject private var camera: ControladorDaCamera

    init() {
        let n = NarradorDaTela()
        _narrador = StateObject(wrappedValue: n)
        _camera = StateObject(wrappedValue: ControladorDaCamera(narrador: n))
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
                    Text("Aponte a câmera para a tela da televisão. O texto é lido sozinho, uma parte de cada vez, e o app só passa para a próxima depois que o leitor de tela termina de falar.")
                        .foregroundColor(Cor.suave)
                    Button(narrador.pausado ? "Continuar a leitura" : "Pausar a leitura") { narrador.pausar(!narrador.pausado) }
                        .botaoStudio(.principal).listRowBackground(Color.clear)
                    Button("Ler tudo de novo") { camera.lerTudoDeNovo() }
                        .botaoStudio(.secundario).listRowBackground(Color.clear)
                }.grupoStudio()
                if let ip = camera.enderecoLido {
                    Section {
                        Button("Usar este endereço: \(ip)") { Task { await tv.usarEndereco(ip) } }.botaoStudio(.secundario)
                            .listRowBackground(Color.clear)
                    }
                }
                if !tv.aviso.isEmpty {
                    Text(tv.aviso).foregroundColor(Cor.erro).grupoStudio()
                }
                Section("Texto lido") {
                    if narrador.historico.isEmpty {
                        Text("Nada lido ainda. Aproxime a câmera da tela da televisão.").foregroundColor(Cor.suave)
                    } else {
                        ForEach(Array(narrador.historico.enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) }
                    }
                }.grupoStudio()
            }
            .temaStudio()
        }
        .navigationTitle("Ler a tela da televisão")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { camera.comecar() }
        .onDisappear { camera.parar(); narrador.limparFila() }
    }
}

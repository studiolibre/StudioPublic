import SwiftUI
import AVFoundation
import UIKit

/// Situação da luz vista pela câmera.
enum SituacaoDaLuz: String {
    case procurando = "Procurando a luz. Aponte a câmera para a lâmpada."
    case apagada = "Luz apagada"
    case acesa = "Luz acesa"
    case piscando = "Luz piscando"
}

/// Usa a câmera para dizer se a lâmpada está apagada, acesa ou piscando, para quem não enxerga a luz.
/// Mede o brilho da parte mais clara da imagem, 15 vezes por segundo, e decide pela variação nos últimos 3 segundos.
/// Nada é guardado nem enviado: as imagens são descartadas assim que medidas.
@MainActor
final class DetectorDeLuz: NSObject, ObservableObject {
    @Published private(set) var situacao: SituacaoDaLuz = .procurando
    @Published private(set) var rodando = false
    @Published private(set) var semPermissao = false
    @Published var tomLigado = true

    let sessao = AVCaptureSession()
    private let saida = AVCaptureVideoDataOutput()
    private let fila = DispatchQueue(label: "detector.luz")
    private var amostras: [(t: TimeInterval, v: Double)] = []
    private var ultimaMedida: TimeInterval = 0
    private var configurada = false
    private var tom: TomDeBrilho?
    private var candidata: SituacaoDaLuz = .procurando
    private var desde: TimeInterval = 0

    func iniciar() async {
        let ok: Bool
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: ok = true
        case .notDetermined: ok = await AVCaptureDevice.requestAccess(for: .video)
        default: ok = false
        }
        guard ok else { semPermissao = true; return }
        if !configurada {
            guard let cam = AVCaptureDevice.default(for: .video), let entrada = try? AVCaptureDeviceInput(device: cam) else { return }
            sessao.beginConfiguration()
            sessao.sessionPreset = .low
            if sessao.canAddInput(entrada) { sessao.addInput(entrada) }
            saida.setSampleBufferDelegate(self, queue: fila)
            saida.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
            saida.alwaysDiscardsLateVideoFrames = true
            if sessao.canAddOutput(saida) { sessao.addOutput(saida) }
            sessao.commitConfiguration()
            configurada = true
        }
        amostras = []; situacao = .procurando; candidata = .procurando
        let s = sessao
        DispatchQueue.global().async { s.startRunning() }
        rodando = true
        if tomLigado { tom = TomDeBrilho(); tom?.iniciar() }
        UIAccessibility.post(notification: .announcement, argument: SituacaoDaLuz.procurando.rawValue)
    }

    func parar() {
        let s = sessao
        DispatchQueue.global().async { s.stopRunning() }
        rodando = false
        tom?.parar(); tom = nil
    }

    func alternarTom() {
        tomLigado.toggle()
        if !tomLigado { tom?.parar(); tom = nil } else if rodando { tom = TomDeBrilho(); tom?.iniciar() }
    }

    /// Recebe o brilho (0 a 1) da parte mais clara da imagem e decide a situação.
    fileprivate func medir(_ v: Double, em t: TimeInterval) {
        tom?.definir(brilho: v)
        amostras.append((t, v))
        amostras.removeAll { t - $0.t > 3 }
        guard amostras.count >= 15 else { return }
        let valores = amostras.map(\.v)
        let maior = valores.max() ?? 0, menor = valores.min() ?? 0
        let meio = (maior + menor) / 2
        var viradas = 0
        var acima = valores[0] > meio
        for x in valores.dropFirst() {
            let a = x > meio + 0.04 ? true : (x < meio - 0.04 ? false : acima)
            if a != acima { viradas += 1; acima = a }
        }
        let nova: SituacaoDaLuz
        if maior - menor > 0.2 && viradas >= 2 { nova = .piscando }
        else if menor > 0.55 { nova = .acesa }
        else if maior < 0.35 { nova = .apagada }
        else { nova = situacao == .procurando ? .procurando : situacao }
        // Só muda depois de se manter por meio segundo, para não falar a cada oscilação.
        if nova != candidata { candidata = nova; desde = t }
        if nova != situacao && t - desde >= 0.5 {
            situacao = nova
            UIAccessibility.post(notification: .announcement, argument: nova.rawValue)
        }
    }
}

extension DetectorDeLuz: AVCaptureVideoDataOutputSampleBufferDelegate {
    nonisolated func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        let agora = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sampleBuffer))
        guard let img = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        CVPixelBufferLockBaseAddress(img, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(img, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(img) else { return }
        let largura = CVPixelBufferGetWidth(img), altura = CVPixelBufferGetHeight(img)
        let linha = CVPixelBufferGetBytesPerRow(img)
        let formato = CVPixelBufferGetPixelFormatType(img)
        let bytes = base.assumingMemoryBound(to: UInt8.self)
        // Média dos 2% pixels mais claros: a lâmpada ocupa pouco da imagem e o resto do quarto não deve diluir a medida.
        var histograma = [Int](repeating: 0, count: 256)
        let passo = 4
        var total = 0
        for y in stride(from: 0, to: altura, by: passo) {
            for x in stride(from: 0, to: largura, by: passo) {
                let l: UInt8
                if formato == kCVPixelFormatType_32BGRA {
                    let p = y * linha + x * 4
                    l = UInt8((Int(bytes[p]) + Int(bytes[p + 1]) * 2 + Int(bytes[p + 2])) / 4)
                } else { l = bytes[y * linha + x] }
                histograma[Int(l)] += 1; total += 1
            }
        }
        guard total > 0 else { return }
        var restante = max(1, total / 50), soma = 0
        for nivel in stride(from: 255, through: 0, by: -1) where restante > 0 {
            let n = min(restante, histograma[nivel]); soma += n * nivel; restante -= n
        }
        let v = Double(soma) / Double(max(1, total / 50)) / 255
        Task { @MainActor [weak self] in
            guard let self, agora - self.ultimaMedida >= 1.0 / 15 else { return }
            self.ultimaMedida = agora
            self.medir(v, em: agora)
        }
    }
}

/// Tom contínuo cuja altura sobe com o brilho: dá para acompanhar o piscar de ouvido, sem esperar o anúncio.
final class TomDeBrilho: @unchecked Sendable {
    private let motor = AVAudioEngine()
    private var fonte: AVAudioSourceNode?
    private var frequencia: Double = 220
    private var fase: Double = 0

    func iniciar() {
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .default, options: [.mixWithOthers])
        try? AVAudioSession.sharedInstance().setActive(true)
        let taxa = motor.outputNode.outputFormat(forBus: 0).sampleRate
        let no = AVAudioSourceNode { [weak self] _, _, quadros, lista in
            guard let self else { return noErr }
            let buffers = UnsafeMutableAudioBufferListPointer(lista)
            let f = self.frequencia
            for i in 0..<Int(quadros) {
                let amostra = Float(sin(self.fase) * 0.15)
                self.fase += 2 * .pi * f / taxa
                if self.fase > 2 * .pi { self.fase -= 2 * .pi }
                for b in buffers { b.mData?.assumingMemoryBound(to: Float.self)[i] = amostra }
            }
            return noErr
        }
        fonte = no
        motor.attach(no)
        motor.connect(no, to: motor.mainMixerNode, format: nil)
        try? motor.start()
    }

    func definir(brilho: Double) { frequencia = 200 + brilho * 1000 }
    func parar() { motor.stop() }
}

/// Tela de verificação da luz: a câmera fica apontada para a lâmpada e a situação é anunciada.
struct VerificarLuzView: View {
    @StateObject private var detector = DetectorDeLuz()

    var body: some View {
        List {
            Section("Verificar a luz") {
                Text("Aponte a câmera de trás para a lâmpada, a uns 50 centímetros. O app diz quando a luz está apagada, acesa ou piscando. O tom fica mais agudo quanto mais forte a luz.")
                    .foregroundColor(Cor.suave)
                Text(detector.situacao.rawValue).font(.title3).foregroundColor(Cor.texto)
                    .accessibilityAddTraits(.updatesFrequently)
                if detector.semPermissao {
                    Text("Sem permissão da câmera. Permita o acesso em Ajustes do iPhone, Privacidade e Segurança, Câmera.").foregroundColor(Cor.suave)
                }
                Button(detector.tomLigado ? "Desligar o tom" : "Ligar o tom") { detector.alternarTom() }.botaoStudio(.secundario)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Verificar a luz")
        .task { await detector.iniciar() }
        .onDisappear { detector.parar() }
    }
}

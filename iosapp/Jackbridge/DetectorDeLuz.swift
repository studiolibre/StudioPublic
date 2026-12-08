import SwiftUI
import AVFoundation
import UIKit

/// Situação da luz vista pela câmera.
enum SituacaoDaLuz: String {
    case procurando = "Procurando a luz. Aponte a câmera para a lâmpada."
    case apagada = "Luz apagada"
    case acesa = "Luz acesa"
    case piscandoRapido = "Luz piscando rápido"
    case piscandoDevagar = "Luz piscando devagar"
}

/// Usa a câmera para dizer se a lâmpada está apagada, acesa, piscando rápido ou piscando devagar, para quem não enxerga a luz.
/// Mede o brilho da parte mais clara da imagem, 15 vezes por segundo, e decide pela variação nos últimos 5 segundos. Piscar rápido tem meio ciclo de cerca de 0,25 s e devagar de cerca de 1 s.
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

    private var ultimoAviso: TimeInterval = 0

    /// Recebe o brilho (0 a 1) da parte mais clara da imagem e decide a situação.
    fileprivate func medir(_ v: Double, em t: TimeInterval) {
        tom?.definir(brilho: v)
        amostras.append((t, v))
        amostras.removeAll { t - $0.t > 5 }
        guard amostras.count >= 8, t - (amostras.first?.t ?? t) >= 1 else { return }
        let valores = amostras.map(\.v)
        let maior = valores.max() ?? 0, menor = valores.min() ?? 0
        let meio = (maior + menor) / 2
        // Instantes em que a luz passou de clara para escura ou o contrário.
        var viradas: [TimeInterval] = []
        var acima = valores[0] > meio
        for (i, x) in valores.enumerated().dropFirst() {
            let a = x > meio + 0.04 ? true : (x < meio - 0.04 ? false : acima)
            if a != acima { viradas.append(amostras[i].t); acima = a }
        }
        let nova: SituacaoDaLuz
        let pisca = maior - menor > 0.2 && viradas.count >= 2 && t - (viradas.last ?? 0) < 2.5
        if pisca {
            let intervalos = zip(viradas.dropFirst(), viradas).map { $0 - $1 }.sorted()
            let meioCiclo = intervalos[intervalos.count / 2]
            nova = meioCiclo < 0.6 ? .piscandoRapido : .piscandoDevagar
        } else {
            let recentes = amostras.filter { t - $0.t <= 2 }.map(\.v)
            let menorRecente = recentes.min() ?? 0, maiorRecente = recentes.max() ?? 0
            if menorRecente > 0.55 { nova = .acesa }
            else if maiorRecente < 0.35 { nova = .apagada }
            else { nova = situacao == .procurando ? .procurando : situacao }
        }
        // Só muda depois de um terço de segundo estável, para não falar a cada oscilação.
        if nova != candidata { candidata = nova; desde = t }
        if nova != situacao && t - desde >= 0.35 {
            situacao = nova
            ultimoAviso = t
            UIAccessibility.post(notification: .announcement, argument: nova.rawValue)
        } else if situacao != .procurando && t - ultimoAviso >= 3 {
            // Repete a situação a cada 3 segundos, para quem não vê a luz acompanhar sem esperar uma mudança.
            ultimoAviso = t
            UIAccessibility.post(notification: .announcement, argument: situacao.rawValue)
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

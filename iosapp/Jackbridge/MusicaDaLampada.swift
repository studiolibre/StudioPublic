import Foundation
import AVFoundation

/// Modo música: o iPhone escuta o som do ambiente e manda à lâmpada a cor e a intensidade, cerca de quatro vezes por segundo.
/// Só funciona com o app aberto, só enquanto houver lâmpada com o modo ligado, e o som nunca é gravado nem enviado.
final class MusicaDaLampada: ObservableObject {
    @Published private(set) var ativas: Set<String> = []
    @Published var aviso = ""
    private let motor = AVAudioEngine()
    private var nivel: Float = 0
    private var matiz = 0
    private var relogio: Timer?
    private weak var tuya: Tuya?

    func ligada(_ id: String) -> Bool { ativas.contains(id) }

    func alternar(_ l: LampadaTuya, tuya: Tuya, ligar: Bool) {
        self.tuya = tuya
        if l.musicaNativa {
            // A própria lâmpada escuta o som: basta trocar o modo, sem microfone do iPhone.
            if ligar { ativas.insert(l.id) } else { ativas.remove(l.id) }
            tuya.modoMusica(l, ligar)
            return
        }
        if !ligar {
            ativas.remove(l.id); tuya.modoMusica(l, false)
            if ativas.isEmpty { parar() }
            return
        }
        AVAudioSession.sharedInstance().requestRecordPermission { [weak self] ok in
            DispatchQueue.main.async {
                guard let self else { return }
                guard ok else { self.aviso = "Sem permissão para ouvir o som. Libere o microfone para o Jackbridge em Ajustes do iPhone."; return }
                tuya.modoMusica(l, true)
                self.ativas.insert(l.id)
                self.iniciar()
            }
        }
    }

    private func iniciar() {
        guard !motor.isRunning else { return }
        do {
            try AVAudioSession.sharedInstance().setCategory(.record, mode: .measurement, options: [.mixWithOthers])
            try AVAudioSession.sharedInstance().setActive(true)
            let entrada = motor.inputNode
            entrada.removeTap(onBus: 0)
            entrada.installTap(onBus: 0, bufferSize: 1024, format: entrada.outputFormat(forBus: 0)) { [weak self] buffer, _ in
                guard let dados = buffer.floatChannelData?[0] else { return }
                let n = Int(buffer.frameLength)
                var soma: Float = 0
                for i in 0..<n { soma += dados[i] * dados[i] }
                let rms = sqrt(soma / Float(max(n, 1)))
                self?.nivel = max(rms, (self?.nivel ?? 0) * 0.85)
            }
            try motor.start()
        } catch {
            aviso = "Não foi possível ouvir o som do ambiente."; ativas.removeAll(); return
        }
        relogio = Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { [weak self] _ in
            guard let self, let tuya = self.tuya else { return }
            let intensidade = Int(min(1, self.nivel * 12) * 100)
            self.matiz = (self.matiz + 12 + intensidade / 8) % 360
            self.nivel *= 0.7
            for id in self.ativas { tuya.enviarMusica(id, matiz: self.matiz, intensidade: intensidade) }
        }
    }

    func parar() {
        relogio?.invalidate(); relogio = nil
        motor.inputNode.removeTap(onBus: 0); motor.stop()
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    /// Desliga o modo em todas as lâmpadas (ao sair do app ou da tela).
    func pararTudo(tuya: Tuya) {
        // Na lâmpada com som próprio, o modo continua depois de sair do app.
        for l in tuya.lampadas where ativas.contains(l.id) && !l.musicaNativa { tuya.modoMusica(l, false) }
        ativas = ativas.filter { id in tuya.lampadas.first { $0.id == id }?.musicaNativa == true }
        if !ativas.isEmpty { return }
        parar()
    }
}

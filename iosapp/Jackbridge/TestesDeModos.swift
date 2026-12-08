import SwiftUI

/// Um envio de teste para um modo cujo formato não está confirmado.
struct TesteDeModo: Identifiable {
    let id: Int
    let grupo: String
    let nome: String
    let codigo: String
    let valor: String
}

enum TestesDeModos {
    private static func hex(_ b: [Int]) -> String { b.map { String(format: "%02x", $0) }.joined() }

    private static func agora(_ extra: Int) -> (hora: Int, minuto: Int, minutos: Int) {
        let c = Calendar.current.dateComponents([.hour, .minute], from: Date().addingTimeInterval(Double(extra * 60)))
        let h = c.hour ?? 0, m = c.minute ?? 0
        return (h, m, h * 60 + m)
    }

    private static func doisBytes(_ n: Int) -> [Int] { [(n >> 8) & 0xff, n & 0xff] }

    /// Matiz em duas partes: centenas e depois dezenas e unidades.
    private static func matiz(_ h: Int) -> [Int] { [h / 100, h % 100] }

    static func lista() -> [TesteDeModo] {
        var t: [TesteDeModo] = []
        func add(_ grupo: String, _ nome: String, _ codigo: String, _ valor: String) {
            t.append(TesteDeModo(id: t.count + 1, grupo: grupo, nome: nome, codigo: codigo, valor: valor))
        }
        let p = agora(2), f = agora(6)

        add("Vela", "Vela, um byte ligado", "candle_mode_data", hex([1]))
        add("Vela", "Vela, um byte desligado", "candle_mode_data", hex([0]))
        add("Vela", "Vela, versão e ligado", "candle_mode_data", hex([0, 1]))
        add("Vela", "Vela, versão, ligado e intensidade 50", "candle_mode_data", hex([0, 1, 50]))
        add("Vela", "Vela, ligado, intensidade 50 e velocidade 50", "candle_mode_data", hex([1, 50, 50]))

        add("Vela", "Vela, 10 bytes, só ligada", "candle_mode_data", hex([1, 0, 0, 0, 0, 0, 0, 0, 0, 0]))
        for posicao in 1...9 {
            var bytes = [1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
            bytes[posicao] = 100
            add("Vela", "Vela, 10 bytes, byte \(posicao + 1) em 100", "candle_mode_data", hex(bytes))
        }

        let corRitmo = [1, p.hora, p.minuto] + matiz(120) + [100, 60, 0, 0]
        let brancoRitmo = [1, p.hora, p.minuto] + matiz(0) + [0, 0, 60, 50]
        add("Ritmo", "Ritmo, um nó de cor", "rhythm_mode", hex([0, 1, 0, 0x7f, 1] + corRitmo))
        add("Ritmo", "Ritmo, um nó de branco", "rhythm_mode", hex([0, 1, 0, 0x7f, 1] + brancoRitmo))
        add("Ritmo", "Ritmo, versão 1 com cor, brilho e temperatura", "rhythm_mode", hex([1, 1, 0, 0x7f, 3, 1] + corRitmo))
        add("Ritmo", "Ritmo, desativar", "rhythm_mode", hex([0, 0, 0, 0x7f, 1, 0, p.hora, p.minuto, 0, 0, 0, 0, 0, 0]))

        let brancoCiclo = matiz(0) + [0, 0, 60, 50]
        func ciclo(_ chave: Int) -> String {
            hex([0, 16, chave, 0] + doisBytes(p.minutos) + doisBytes(f.minutos) + doisBytes(1) + doisBytes(1) + brancoCiclo)
        }
        add("Ciclo", "Ciclo, chave 1 (liga 1 minuto, desliga 1 minuto)", "cycle_timing", ciclo(1))
        add("Ciclo", "Ciclo, chave 3", "cycle_timing", ciclo(3))
        add("Ciclo", "Ciclo, limpar", "cycle_timing", hex([0, 0, 0]))

        func aleatorio(_ chave: Int) -> String {
            hex([0, 12, chave, 0] + doisBytes(p.minutos) + doisBytes(f.minutos) + brancoCiclo)
        }
        add("Aleatório", "Aleatório, chave 1", "random_timing", aleatorio(1))
        add("Aleatório", "Aleatório, chave 3", "random_timing", aleatorio(3))
        add("Aleatório", "Aleatório, limpar", "random_timing", hex([0, 0, 0]))
        return t
    }
}

/// Registro dos testes, guardado em um arquivo do app para ser analisado depois.
final class RegistroDeTestes: ObservableObject {
    @Published private(set) var texto = ""
    private let url = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("testes_de_modos.txt")

    init() { texto = (try? String(contentsOf: url, encoding: .utf8)) ?? "" }

    func anotar(_ linhas: [String]) {
        texto += linhas.joined(separator: "\n") + "\n\n"
        try? texto.write(to: url, atomically: true, encoding: .utf8)
    }

    func anotarLinha(_ linha: String) {
        texto += linha + "\n"
        try? texto.write(to: url, atomically: true, encoding: .utf8)
    }

    func apagar() {
        texto = ""
        try? FileManager.default.removeItem(at: url)
    }
}

/// Envia, uma de cada vez, tentativas de formato para modos que a Tuya não documenta por completo. Cada resultado é gravado.
struct TestesDeModosView: View {
    @EnvironmentObject var tuya: Tuya
    let lampada: LampadaTuya
    @StateObject private var registro = RegistroDeTestes()
    @State private var resultado = ""
    @State private var copiado = false
    @State private var apagando = false
    @State private var enviando = false
    @StateObject private var detector = DetectorDeLuz()
    @State private var acompanhando = false
    @State private var tarefa: Task<Void, Never>?

    private let testes = TestesDeModos.lista()

    var body: some View {
        List {
            Section("Último resultado") {
                Text(resultado.isEmpty ? "Nenhum teste enviado ainda." : resultado).foregroundColor(Cor.texto)
            }.grupoStudio()
            Section("Observar a lâmpada") {
                Button(detector.rodando ? "Desligar a câmera" : "Ligar a câmera para observar") {
                    if detector.rodando { detector.parar() } else {
                        detector.tomLigado = false
                        Task { await detector.iniciar(); detector.marcarInicio() }
                    }
                }.botaoStudio(.secundario)
                if detector.rodando {
                    Text("Aponte a câmera de trás para a lâmpada, a uns 50 centímetros, e deixe o iPhone parado. Cada resultado traz o que a câmera mediu: brilho, oscilação e cor.")
                        .foregroundColor(Cor.suave)
                }
                if detector.semPermissao {
                    Text("Sem permissão da câmera. Permita o acesso em Ajustes do iPhone, Privacidade e Segurança, Câmera.").foregroundColor(Cor.suave)
                }
                Button(acompanhando ? "Parar o acompanhamento" : "Acompanhar por 6 minutos") {
                    if acompanhando { tarefa?.cancel() } else { acompanhar(minutos: 6) }
                }.botaoStudio(.secundario)
                if acompanhando {
                    Text("Acompanhando. A cada 10 segundos o app grava o estado informado pela lâmpada e, com a câmera ligada, o que ela mediu. Mantenha o app aberto e o iPhone parado.")
                        .foregroundColor(Cor.suave)
                }
            }.grupoStudio()
            ForEach(["Vela", "Ritmo", "Ciclo", "Aleatório"], id: \.self) { grupo in
                let itens = testes.filter { $0.grupo == grupo }
                if let primeiro = itens.first {
                    Section(grupo) {
                        Text("Comando: " + tuya.descricaoDoComando(lampada.id, primeiro.codigo)).foregroundColor(Cor.suave)
                        ForEach(itens) { t in
                            Button(t.nome) { enviar(t) }
                                .disabled(enviando || !tuya.aceitaComando(lampada.id, t.codigo))
                        }
                    }.grupoStudio()
                }
            }
            Section("Registro") {
                Button(copiado ? "Copiado" : "Copiar registro") {
                    UIPasteboard.general.string = registro.texto
                    copiado = true
                }.disabled(registro.texto.isEmpty)
                Button("Apagar registro", role: .destructive) { apagando = true }.disabled(registro.texto.isEmpty)
                Text(registro.texto.isEmpty ? "O registro está vazio." : registro.texto).foregroundColor(Cor.texto)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Testes de modos")
        .navigationBarTitleDisplayMode(.inline)
        .confirmationDialog("Apagar o registro dos testes?", isPresented: $apagando, titleVisibility: .visible) {
            Button("Apagar registro", role: .destructive) { registro.apagar() }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("O registro guardado no app é apagado e não volta.") }
    }

    /// Grava, a cada 10 segundos, o estado informado pela lâmpada e o resumo da câmera, para ver depois o que ela fez sozinha.
    private func acompanhar(minutos: Int) {
        acompanhando = true
        copiado = false
        let inicio = Date()
        registro.anotarLinha("Acompanhamento de \(minutos) minutos começou às \(ISO8601DateFormatter().string(from: inicio)); câmera " + (detector.rodando ? "ligada" : "desligada"))
        UIApplication.shared.isIdleTimerDisabled = true
        if detector.rodando { detector.marcarInicio() }
        tarefa = Task { @MainActor in
            for i in 1...(minutos * 6) {
                try? await Task.sleep(nanoseconds: 10_000_000_000)
                if Task.isCancelled { break }
                var linha = "+\(i * 10) s | " + tuya.estadoResumido(lampada.id)
                if detector.rodando { linha += " | " + detector.resumo(ultimosSegundos: 10) }
                registro.anotarLinha(linha)
            }
            registro.anotarLinha("Acompanhamento terminou às \(ISO8601DateFormatter().string(from: Date())).\n")
            UIApplication.shared.isIdleTimerDisabled = false
            acompanhando = false
            resultado = "Acompanhamento terminado. O registro tem uma linha a cada 10 segundos."
            UIAccessibility.post(notification: .announcement, argument: resultado)
        }
    }

    private func enviar(_ t: TesteDeModo) {
        enviando = true
        copiado = false
        resultado = "Enviando \(t.nome)."
        if detector.rodando { detector.marcarInicio() }
        tuya.enviarTeste(lampada.id, codigo: t.codigo, valor: t.valor) { original in
            let texto = detector.rodando ? original + " " + detector.resumo(ultimosSegundos: 4) + "." : original
            enviando = false
            resultado = t.nome + ": " + texto
            let data = ISO8601DateFormatter().string(from: Date())
            registro.anotar([
                "\(data) | teste \(t.id) | \(t.nome)",
                "Lâmpada: " + tuya.identificacao(lampada.id),
                "Comando \(t.codigo) (" + tuya.descricaoDoComando(lampada.id, t.codigo) + ")",
                "Enviado: \(t.valor)",
                "Resultado: \(texto)"
            ])
            UIAccessibility.post(notification: .announcement, argument: resultado)
        }
    }
}

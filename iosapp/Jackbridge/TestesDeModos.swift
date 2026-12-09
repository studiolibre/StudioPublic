import SwiftUI
import AVFoundation

/// Um envio de teste para um modo cujo formato não está confirmado.
struct TesteDeModo: Identifiable {
    let id: Int
    let grupo: String
    let nome: String
    let codigo: String
    let valor: String
    /// Segundos de observação depois do envio na sequência completa.
    let espera: Int
}

/// Fala em português, para acompanhar a sequência de testes sem olhar a tela.
final class Fala {
    static let compartilhada = Fala()
    private let sintetizador = AVSpeechSynthesizer()

    func dizer(_ texto: String) {
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio, options: [.mixWithOthers])
        try? AVAudioSession.sharedInstance().setActive(true)
        let u = AVSpeechUtterance(string: texto)
        u.voice = AVSpeechSynthesisVoice(language: "pt-BR")
        sintetizador.speak(u)
    }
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

    /// Segunda rodada da vela: cada byte em 255 e pares de bytes como número de 2 bytes, para achar cor, velocidade e brilho.
    static func mapaDaVela() -> [TesteDeModo] {
        var t: [TesteDeModo] = []
        func add(_ nome: String, _ bytes: [Int]) {
            t.append(TesteDeModo(id: t.count + 1, grupo: "Vela", nome: nome, codigo: "candle_mode_data", valor: hex(bytes), espera: 20))
        }
        func base() -> [Int] { [1, 0, 0, 0, 0, 0, 0, 0, 0, 0] }
        add("Vela, base, só ligada", base())
        for i in 1...9 { var b = base(); b[i] = 255; add("Vela, byte \(i + 1) em 255", b) }
        for (a, nome) in [(1, "2 e 3"), (3, "4 e 5"), (5, "6 e 7"), (7, "8 e 9")] {
            for (v, rotulo) in [(120, "120"), (240, "240")] {
                var b = base(); b[a] = (v >> 8) & 0xff; b[a + 1] = v & 0xff
                add("Vela, bytes \(nome) valendo \(rotulo)", b)
            }
        }
        add("Vela, todos em 255", [1] + Array(repeating: 255, count: 9))
        add("Vela, todos em 25", [1] + Array(repeating: 25, count: 9))
        add("Vela, base, só ligada, de novo", base())
        return t
    }

    static func lista(inicio: Int = 2, fim: Int = 6) -> [TesteDeModo] {
        var t: [TesteDeModo] = []
        func add(_ grupo: String, _ nome: String, _ codigo: String, _ valor: String, espera: Int = 6) {
            t.append(TesteDeModo(id: t.count + 1, grupo: grupo, nome: nome, codigo: codigo, valor: valor, espera: espera))
        }
        let p = agora(inicio), f = agora(fim)

        add("Vela", "Vela, um byte ligado", "candle_mode_data", hex([1]), espera: 15)
        add("Vela", "Vela, um byte desligado", "candle_mode_data", hex([0]), espera: 15)
        add("Vela", "Vela, versão e ligado", "candle_mode_data", hex([0, 1]), espera: 15)
        add("Vela", "Vela, versão, ligado e intensidade 50", "candle_mode_data", hex([0, 1, 50]), espera: 15)
        add("Vela", "Vela, ligado, intensidade 50 e velocidade 50", "candle_mode_data", hex([1, 50, 50]), espera: 15)

        add("Vela", "Vela, 10 bytes, só ligada", "candle_mode_data", hex([1, 0, 0, 0, 0, 0, 0, 0, 0, 0]), espera: 15)
        for posicao in 1...9 {
            var bytes = [1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
            bytes[posicao] = 100
            add("Vela", "Vela, 10 bytes, byte \(posicao + 1) em 100", "candle_mode_data", hex(bytes), espera: 15)
        }
        add("Vela", "Vela, 10 bytes, todos em 100", "candle_mode_data", hex([1] + Array(repeating: 100, count: 9)), espera: 15)
        add("Vela", "Vela, 10 bytes, todos em 50", "candle_mode_data", hex([1] + Array(repeating: 50, count: 9)), espera: 15)

        let corRitmo = [1, p.hora, p.minuto] + matiz(120) + [100, 60, 0, 0]
        let brancoRitmo = [1, p.hora, p.minuto] + matiz(0) + [0, 0, 60, 50]
        add("Ritmo", "Ritmo, um nó de cor", "rhythm_mode", hex([0, 1, 0, 0x7f, 1] + corRitmo), espera: 150)
        add("Ritmo", "Ritmo, um nó de branco", "rhythm_mode", hex([0, 1, 0, 0x7f, 1] + brancoRitmo), espera: 150)
        add("Ritmo", "Ritmo, versão 1 com cor, brilho e temperatura", "rhythm_mode", hex([1, 1, 0, 0x7f, 3, 1] + corRitmo), espera: 150)
        add("Ritmo", "Ritmo, desativar", "rhythm_mode", hex([0, 0, 0, 0x7f, 1, 0, p.hora, p.minuto, 0, 0, 0, 0, 0, 0]))

        let brancoCiclo = matiz(0) + [0, 0, 60, 50]
        func ciclo(_ chave: Int) -> String {
            hex([0, 16, chave, 0] + doisBytes(p.minutos) + doisBytes(f.minutos) + doisBytes(1) + doisBytes(1) + brancoCiclo)
        }
        add("Ciclo", "Ciclo, chave 1 (liga 1 minuto, desliga 1 minuto)", "cycle_timing", ciclo(1), espera: 240)
        add("Ciclo", "Ciclo, chave 3", "cycle_timing", ciclo(3), espera: 240)
        add("Ciclo", "Ciclo, limpar", "cycle_timing", hex([0, 0, 0]))

        func aleatorio(_ chave: Int) -> String {
            hex([0, 12, chave, 0] + doisBytes(p.minutos) + doisBytes(f.minutos) + brancoCiclo)
        }
        add("Aleatório", "Aleatório, chave 1", "random_timing", aleatorio(1), espera: 240)
        add("Aleatório", "Aleatório, chave 3", "random_timing", aleatorio(3), espera: 240)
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
    @State private var sequencia = false
    @State private var tarefa: Task<Void, Never>?

    private let testes = TestesDeModos.lista()

    var body: some View {
        List {
            Section("Último resultado") {
                Text(resultado.isEmpty ? "Nenhum teste enviado ainda." : resultado).foregroundColor(Cor.texto)
            }.grupoStudio()
            Section("Teste completo") {
                Button(sequencia ? "Parar o teste completo" : "Iniciar o teste completo") {
                    if sequencia { tarefa?.cancel() } else { executarTodos() }
                }.botaoStudio(.principal)
                Text("Executa todos os testes em sequência, em cerca de 35 minutos, e fala cada teste e o resultado. Deixe o iPhone parado, com a câmera de trás voltada para a lâmpada, e a tela pode ficar para baixo. No fim, volte aqui e copie o registro.")
                    .foregroundColor(Cor.suave)
                Button("Mapear a vela, segunda rodada") {
                    if !sequencia { executar(TestesDeModos.mapaDaVela(), nome: "Mapa da vela") }
                }
                .botaoStudio(.secundario)
                .disabled(sequencia)
                Button("Repetir só a vela e o último teste") {
                    if !sequencia { executar(pendentes(), nome: "Repetição dos pendentes") }
                }
                .botaoStudio(.secundario)
                .disabled(sequencia)
                if sequencia {
                    Text("Em andamento. Não pare antes de ouvir que os testes terminaram.").foregroundColor(Cor.suave)
                }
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
                                .disabled(enviando || sequencia || !tuya.aceitaComando(lampada.id, t.codigo))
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
        .onAppear { detector.anunciar = false }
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

    private func enviarEsperando(_ t: TesteDeModo) async -> String {
        await withCheckedContinuation { c in
            tuya.enviarTeste(lampada.id, codigo: t.codigo, valor: t.valor) { c.resume(returning: $0) }
        }
    }

    private func tempoFalado(_ segundos: Int) -> String {
        let m = segundos / 60, s = segundos % 60
        if m == 0 { return "\(s) segundos" }
        return s == 0 ? "\(m) minuto" + (m > 1 ? "s" : "") : "\(m) minuto" + (m > 1 ? "s" : "") + " e \(s) segundos"
    }

    /// Executa todos os testes um depois do outro, falando o andamento e gravando tudo no registro.
    private func executarTodos() { executar(TestesDeModos.lista(inicio: 1, fim: 3), nome: "Teste completo") }

    /// Os testes da vela e o que fecha o aleatório, que ficaram de fora ou não deram resultado claro.
    private func pendentes() -> [TesteDeModo] {
        TestesDeModos.lista(inicio: 1, fim: 3).filter { $0.grupo == "Vela" || $0.nome == "Aleatório, limpar" }
    }

    private func executar(_ selecionados: [TesteDeModo], nome: String) {
        sequencia = true
        copiado = false
        UIApplication.shared.isIdleTimerDisabled = true
        let fala = Fala.compartilhada
        let ident = ISO8601DateFormatter()
        tarefa = Task { @MainActor in
            if !detector.rodando {
                detector.tomLigado = false
                await detector.iniciar()
            }
            detector.marcarInicio()
            tuya.ligar(lampada, true)
            let total = selecionados.count
            let previsto = selecionados.reduce(0) { $0 + max($1.espera, 6) + 14 }
            registro.anotarLinha("=== \(nome) começou às \(ident.string(from: Date())), \(total) testes, câmera " + (detector.semPermissao ? "sem permissão" : "ligada"))
            fala.dizer("Testes começando. São \(total) testes e leva cerca de \(previsto / 60) minutos. Deixe o iPhone parado, com a câmera voltada para a lâmpada.")
            try? await Task.sleep(nanoseconds: 8_000_000_000)
            for indice in 0..<total {
                if Task.isCancelled { break }
                let t = selecionados[indice]
                resultado = "Teste \(indice + 1) de \(total): \(t.nome)."
                fala.dizer("Teste \(indice + 1) de \(total)" + (indice + 1 == total ? ", o último" : "") + ". \(t.nome).")
                try? await Task.sleep(nanoseconds: 3_000_000_000)
                detector.marcarInicio()
                let original = await enviarEsperando(t)
                registro.anotarLinha("--- \(ident.string(from: Date())) | teste \(indice + 1) de \(total) (número \(t.id)) | \(t.nome)")
                registro.anotarLinha("Lâmpada: " + tuya.identificacao(lampada.id) + " | comando \(t.codigo) (" + tuya.descricaoDoComando(lampada.id, t.codigo) + ")")
                registro.anotarLinha("Enviado: \(t.valor)")
                registro.anotarLinha("Resultado: \(original)")
                var decorrido = 3
                while decorrido < t.espera && !Task.isCancelled {
                    let passo = min(10, t.espera - decorrido)
                    try? await Task.sleep(nanoseconds: UInt64(passo) * 1_000_000_000)
                    decorrido += passo
                    registro.anotarLinha("+\(decorrido) s | " + tuya.estadoResumido(lampada.id) + (detector.rodando ? " | " + detector.resumo(ultimosSegundos: 10) : ""))
                    if decorrido % 60 == 0 && t.espera - decorrido >= 30 {
                        fala.dizer("Faltam \(tempoFalado(t.espera - decorrido)) neste teste.")
                    }
                }
                if Task.isCancelled { break }
                registro.anotarLinha("Resumo da câmera na janela inteira: " + detector.resumo(ultimosSegundos: Double(t.espera)))
                registro.anotarLinha("")
                let aceito = original.hasPrefix("Aceito")
                fala.dizer((aceito ? "Aceito pela lâmpada. " : "Recusado pela lâmpada. ") + (detector.rodando ? detector.resumoFalado(ultimosSegundos: Double(min(t.espera, 30))) : ""))
                try? await Task.sleep(nanoseconds: 6_000_000_000)
            }
            let cancelado = Task.isCancelled
            registro.anotarLinha("=== \(nome) " + (cancelado ? "interrompido" : "terminou") + " às \(ident.string(from: Date()))\n")
            UIApplication.shared.isIdleTimerDisabled = false
            sequencia = false
            resultado = cancelado ? "Teste interrompido. O registro guarda o que já foi feito." : "Testes terminados. Copie o registro."
            fala.dizer(cancelado ? "Teste interrompido." : "Todos os testes terminaram. Volte ao app e copie o registro.")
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

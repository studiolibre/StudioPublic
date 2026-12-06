import SwiftUI

/// Terminal do dono: executa comandos no Mac pelo servidor (o app não executa nada no aparelho). A saída é texto simples, lido pelo VoiceOver;
/// ao terminar um comando o app anuncia a situação e o começo da saída, e o resultado completo fica na seção Última saída.
struct TerminalView: View {
    @EnvironmentObject var sessao: Sessao
    @State private var estado: EstadoTerminal?
    @State private var comando = ""
    @State private var resposta = ""
    @State private var erro = ""
    @State private var rodandoAntes = false
    @State private var confirmaLimpar = false
    @State private var confirmaReiniciar = false
    @State private var enviando = false

    private var rodando: Bool { estado?.rodando ?? false }
    private var ultimo: BlocoTerminal? { estado?.blocos.last }

    var body: some View {
        List {
            if !erro.isEmpty {
                Section { Text(erro).foregroundColor(Cor.erro).accessibilityAddTraits(.isStaticText) }.grupoStudio()
            }
            Section("Comando") {
                if let p = estado?.pasta { Text("Pasta: \(p)").foregroundColor(Cor.suave) }
                TextField("Comando", text: $comando, axis: .vertical)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.send)
                    .onSubmit { Task { await executar() } }
                    .disabled(rodando)
                Button("Executar") { Task { await executar() } }
                    .botaoStudio()
                    .disabled(rodando || enviando || comando.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }.grupoStudio()

            if rodando {
                Section("Em execução") {
                    TextField("Resposta ao programa", text: $resposta)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .submitLabel(.send)
                        .onSubmit { Task { await responder() } }
                    Button("Enviar resposta") { Task { await responder() } }.botaoStudio()
                    Button("Interromper") { Task { await interromper() } }.botaoStudio()
                }.grupoStudio()
            }

            if let b = ultimo {
                Section {
                    Text(b.situacao).foregroundColor(Cor.suave)
                    SaidaEmLinhas(saida: b.saida, vazio: b.rodando ? "Sem saída até agora." : "Sem saída.")
                    Button("Copiar a saída") { UIPasteboard.general.string = b.saida }.botaoStudio().disabled(b.saida.isEmpty)
                } header: { Text("Última saída: \(b.comando)").accessibilityAddTraits(.isHeader) }
                .grupoStudio()
            } else if estado != nil {
                Section("Última saída") { Text("Nenhum comando executado ainda. Digite um comando acima e use Executar.").foregroundColor(Cor.suave) }.grupoStudio()
            }

            if let blocos = estado?.blocos, blocos.count > 1 {
                ForEach(blocos.dropLast().reversed()) { b in
                    Section {
                        Text(b.situacao).foregroundColor(Cor.suave)
                        SaidaEmLinhas(saida: b.saida, vazio: "Sem saída.")
                    } header: { Text("Comando: \(b.comando)").accessibilityAddTraits(.isHeader) }
                    .grupoStudio()
                }
            }

            Section("Limpeza") {
                Button("Limpar as saídas") { confirmaLimpar = true }.botaoStudio()
                Button("Reiniciar o shell") { confirmaReiniciar = true }.botaoStudio()
            }.grupoStudio()
        }
        .task { await acompanhar() }
        .refreshable { await atualizar() }
        .confirmationDialog("Limpar as saídas?", isPresented: $confirmaLimpar, titleVisibility: .visible) {
            Button("Limpar", role: .destructive) { Task { await agir("limpar") } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("As saídas anteriores saem da tela. O shell continua aberto.") }
        .confirmationDialog("Reiniciar o shell?", isPresented: $confirmaReiniciar, titleVisibility: .visible) {
            Button("Reiniciar", role: .destructive) { Task { await agir("reiniciar") } }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("O programa em execução é encerrado e a pasta e as variáveis voltam ao começo.") }
    }

    /// Consulta o estado ao abrir e, enquanto um comando roda, a cada segundo.
    private func acompanhar() async {
        await atualizar()
        while !Task.isCancelled {
            try? await Task.sleep(nanoseconds: 1_000_000_000)
            if rodando { await atualizar() }
        }
    }

    private func atualizar() async {
        do {
            let novo: EstadoTerminal = try await sessao.buscar("terminal")
            let terminou = rodandoAntes && !novo.rodando
            estado = novo
            rodandoAntes = novo.rodando
            erro = ""
            if terminou, let b = novo.blocos.last { anunciar(b) }
        } catch {
            if estado == nil || !(error is CancellationError) { erro = (error as? LocalizedError)?.errorDescription ?? "Não foi possível ler o terminal." }
        }
    }

    /// Um só anúncio por comando: a situação e o começo da saída; o resto fica na seção Última saída.
    private func anunciar(_ b: BlocoTerminal) {
        let inicio = b.saida.trimmingCharacters(in: .whitespacesAndNewlines)
        let corte = inicio.count > 400 ? String(inicio.prefix(400)) + ". A saída continua na tela." : inicio
        let texto = b.situacao.prefix(1).uppercased() + b.situacao.dropFirst() + (corte.isEmpty ? ". Sem saída." : ". Saída: " + corte)
        UIAccessibility.post(notification: .announcement, argument: texto)
    }

    private func executar() async {
        let c = comando.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !c.isEmpty, !rodando, !enviando else { return }
        enviando = true
        defer { enviando = false }
        do {
            try await sessao.terminal("executar", ["comando": c])
            comando = ""
            erro = ""
            rodandoAntes = true
            await atualizar()
        } catch { erro = (error as? LocalizedError)?.errorDescription ?? "Não foi possível executar." }
    }

    private func responder() async {
        do {
            try await sessao.terminal("entrada", ["texto": resposta])
            resposta = ""
            erro = ""
            await atualizar()
        } catch { erro = (error as? LocalizedError)?.errorDescription ?? "Não foi possível enviar a resposta." }
    }

    private func interromper() async { await agir("interromper") }

    private func agir(_ acao: String) async {
        do {
            try await sessao.terminal(acao)
            erro = ""
            await atualizar()
        } catch { erro = (error as? LocalizedError)?.errorDescription ?? "Não foi possível concluir." }
    }
}

/// A saída de um comando, uma linha por linha da lista (como no terminal): o VoiceOver lê cada linha como um item e dá para pular pelo meio.
/// Linhas em branco não viram item. O título do comando fica no cabeçalho da seção, para navegar pelos títulos.
struct SaidaEmLinhas: View {
    let saida: String
    let vazio: String

    var body: some View {
        let linhas = saida.split(separator: "\n", omittingEmptySubsequences: true).map(String.init).filter { !$0.trimmingCharacters(in: .whitespaces).isEmpty }
        if linhas.isEmpty {
            Text(vazio).foregroundColor(Cor.suave)
        } else {
            ForEach(Array(linhas.enumerated()), id: \.offset) { _, l in
                Text(l).font(.system(.body, design: .monospaced)).foregroundColor(Cor.texto).textSelection(.enabled)
            }
        }
    }
}

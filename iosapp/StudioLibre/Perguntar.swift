import SwiftUI

/// Perguntar: pergunta em texto sobre os dados de saúde da pessoa, respondida pelo servidor só com base nesses dados.

struct PerguntaResposta: Codable, Identifiable {
    let pergunta: String
    let texto: String
    let avisos: String
    let quando: String
    var id: String { quando + pergunta }
}

struct PerguntaPendente: Decodable { let pergunta: String }

struct RespostaPerguntar: Decodable {
    let pensando: [PerguntaPendente]
    let erro: String
    let respostas: [PerguntaResposta]
}

extension Painel {
    static func historicoPerguntas() async throws -> RespostaPerguntar {
        let dados = try await chamar("perguntar")
        guard let r = try? JSONDecoder().decode(RespostaPerguntar.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    static func perguntar(_ texto: String) async throws {
        _ = try await chamar("perguntar", corpo: ["pergunta": texto])
    }
}

/// Botão do topo, à direita, que abre o Perguntar em uma janela.
struct BotaoPerguntar: View {
    @State private var aberto = false
    var body: some View {
        Button { aberto = true } label: { Image(systemName: "questionmark.bubble") }
            .accessibilityLabel("Perguntar")
            .sheet(isPresented: $aberto) { PerguntarView() }
    }
}

struct PerguntarView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var historico: [PerguntaResposta] = []
    @State private var locais: [PerguntaResposta] = PerguntarLocal.historico()
    @State private var pensando: [PerguntaPendente] = []
    @State private var carregou = false
    @State private var texto = ""
    @State private var enviando = false
    @State private var erro: String?
    @FocusState private var campoEmFoco: Bool

    var body: some View {
        NavigationStack {
            ScrollViewReader { leitor in
                List {
                    if let erro = erro { Section { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
                    if carregou && historico.isEmpty && pensando.isEmpty && erro == nil {
                        Section { Text("Nenhuma pergunta ainda. Pergunte sobre o seu sono, a sua atividade, os seus exames ou as suas consultas; a resposta usa só os dados do seu Studio Health.") }.grupoStudio()
                    }
                    // Mais antigas em cima, mais recentes embaixo, junto do campo.
                    ForEach(Array(locais.reversed())) { h in
                        Section(h.quando) {
                            Text("Pergunta: \(h.pergunta)")
                            Text("Resposta: \(h.texto)")
                            if !h.avisos.isEmpty { Text(h.avisos) }
                        }.grupoStudio()
                    }
                    ForEach(Array(historico.reversed())) { h in
                        Section(h.quando) {
                            Text("Pergunta: \(h.pergunta)")
                            Text("Resposta: \(h.texto)")
                            if !h.avisos.isEmpty { Text(h.avisos).foregroundColor(Cor.erro) }
                        }.grupoStudio()
                    }
                    ForEach(Array(pensando.enumerated()), id: \.offset) { _, p in
                        Section("Pensando") { Text("Pergunta: \(p.pergunta)"); Text("Preparando a resposta, aguarde.") }.grupoStudio()
                    }
                    Color.clear.frame(height: 1).id("fim").accessibilityHidden(true)
                        .listRowBackground(Color.clear).listRowSeparator(.hidden).listRowInsets(EdgeInsets())
                }
                .temaStudio()
                .environment(\.defaultMinListRowHeight, 1)
                .onChange(of: historico.count) { _ in withAnimation { leitor.scrollTo("fim") } }
                .onChange(of: pensando.count) { _ in withAnimation { leitor.scrollTo("fim") } }
            }
            .safeAreaInset(edge: .bottom) { campo }
            .navigationTitle("Perguntar")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Fechar") { dismiss() } } }
            .task { await acompanhar() }
            .onAppear { DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { campoEmFoco = true } }
        }
    }

    private var campo: some View {
        VStack(alignment: .leading, spacing: 8) {
            TextField("Faça sua pergunta", text: $texto, axis: .vertical)
                .lineLimit(1...4)
                .textFieldStyle(.roundedBorder)
                .focused($campoEmFoco)
                .submitLabel(.send)
                .onSubmit { Task { await enviar() } }
                .accessibilityLabel("Faça sua pergunta")
            Button(enviando ? "Enviando, aguarde" : "Perguntar") { Task { await enviar() } }
                .botaoStudio(.principal)
                .disabled(enviando || texto.trimmingCharacters(in: .whitespacesAndNewlines).count < 3)
        }
        .padding()
        .background(Cor.fundo)
    }

    /// Lê o histórico ao abrir e, enquanto houver pergunta sendo respondida, de 3 em 3 segundos. Anuncia a resposta nova.
    private func acompanhar() async {
        var vistas = -1
        while !Task.isCancelled {
            do {
                let r = try await Painel.historicoPerguntas()
                if vistas >= 0 && r.respostas.count > vistas, let nova = r.respostas.first { anunciar("Resposta: \(nova.texto)") }
                vistas = r.respostas.count
                historico = r.respostas
                pensando = r.pensando
                if !r.erro.isEmpty { erro = r.erro } else if erro != nil && enviando == false { erro = nil }
            } catch {
                erro = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            }
            carregou = true
            try? await Task.sleep(nanoseconds: pensando.isEmpty ? 6_000_000_000 : 3_000_000_000)
        }
    }

    private func enviar() async {
        let q = texto.trimmingCharacters(in: .whitespacesAndNewlines)
        guard q.count >= 3, !enviando else { return }
        enviando = true
        anunciar("Enviando a pergunta.")
        defer { enviando = false }
        do {
            try await Painel.perguntar(q)
            texto = ""
            erro = nil
            pensando = [PerguntaPendente(pergunta: q)]
        } catch {
            // Servidor fora do ar: o aparelho monta o contexto e a nuvem só redige. Aparelho não reconhecido (token recusado) não cai aqui.
            if case ErroPainel.tokenRecusado = error { erro = (error as? LocalizedError)?.errorDescription; anunciar(erro ?? ""); return }
            do {
                let r = try await PerguntarLocal.responder(q)
                texto = ""; erro = nil; locais = PerguntarLocal.historico()
                anunciar("Resposta: \(r.texto)")
            } catch {
                let m = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
                erro = m
                anunciar(m)
            }
        }
    }
}

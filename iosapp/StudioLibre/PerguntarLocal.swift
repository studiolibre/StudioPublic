import Foundation

/// Perguntar sem o servidor: quando o servidor não responde, o aparelho monta o contexto com os relatórios que ele mesmo calculou
/// (Hoje, Semana, Sono, Atividade, Recuperação, Coração, Oxigênio, Alertas) e a nuvem só redige a resposta.
enum PerguntarLocal {
    private static let chaves = ["hoje", "semana", "sono", "atividade", "recuperacao", "coracao", "oxigenio", "alertas"]
    private static let guarda = "perguntar_local"

    /// Os relatórios do assunto da pergunta vêm primeiro: a janela do modelo do aparelho é pequena e só o começo do contexto cabe.
    static func ordenar(_ pergunta: String) -> [String] {
        let p = pergunta.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_BR"))
        let temas: [(String, [String])] = [
            ("recuperacao", ["hrv", "variabilidade", "recuper", "estresse", "readiness", "descans"]),
            ("coracao", ["hrv", "variabilidade", "coracao", "batiment", "frequencia", "fc ", "pulso", "arritm"]),
            ("sono", ["sono", "dormi", "acord", "inson", "cama"]),
            ("atividade", ["passo", "treino", "atividade", "caminh", "corrida", "exercic", "calorias"]),
            ("oxigenio", ["oxigen", "spo2", "saturac"]),
            ("alertas", ["alerta", "anormal", "fora do normal"])]
        let primeiros = temas.filter { $0.1.contains(where: { p.contains($0) }) }.map { $0.0 }
        return primeiros + chaves.filter { !primeiros.contains($0) }
    }

    static func contexto(_ pergunta: String = "") async -> String {
        var partes: [String] = []
        for k in ordenar(pergunta) {
            if let r = try? await Painel.buscar(k) {
                let t = r.texto.trimmingCharacters(in: .whitespacesAndNewlines)
                if !t.isEmpty { partes.append("## \(k.uppercased())\n\(t)") }
            }
        }
        // Documentos e exames já conferidos, lidos do banco do aparelho (sem servidor).
        if let d = try? await Painel.chamar("perguntar_documentos"), let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
           let t = (j["texto"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty { partes.append("# DOCUMENTOS E EXAMES CONFERIDOS\n" + String(t.prefix(9000))) }
        return String(partes.joined(separator: "\n\n").prefix(23000))
    }

    /// Pedido para explicar um laudo, exame ou documento: a interpretação sai só da nuvem, com o modelo grande, e sempre com o aviso de que não é oficial nem diagnóstico.
    static func pedeInterpretacao(_ pergunta: String) -> Bool {
        let t = pergunta.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "pt_BR"))
        return ["laudo", "interpret", "o que significa", "o que quer dizer", "o que diz", "explique", "explica", "entender meu", "entender o meu", "resultado do meu", "resultados do meu", "interacao", "interacoes", "tomar junto", "tomar com", "misturar", "combinar remedio", "combinar os remedio"].contains { t.contains($0) }
    }

    /// Responde pela nuvem com os dados do aparelho e guarda no histórico local.
    static func responder(_ pergunta: String) async throws -> PerguntaResposta {
        let dados = await contexto(pergunta)
        if dados.isEmpty { throw ErroPainel.recusado("Ainda não há dados de saúde neste aparelho para responder. Abra o app para coletar e tente de novo.") }
        let anteriores = Array(historico().prefix(4).reversed())   // dá sentido a perguntas de continuação
        let conversa = anteriores.isEmpty ? "" : "\n\n## Conversa recente\n" + anteriores.map { "Pergunta: \($0.pergunta)\nResposta: \(String($0.texto.prefix(500)))" }.joined(separator: "\n")
        let ctx = String(dados.prefix(22000)) + conversa
        // Primeiro o modelo do aparelho (nada sai dele); se não houver ou não responder, o modelo leve da nuvem.
        let interpretar = pedeInterpretacao(pergunta)
        var texto = interpretar ? "" : (await Redator.responder(pergunta, contexto: dados, conversa: String(conversa.suffix(1200))) ?? "")
        var onde = "pelo modelo do aparelho"
        if texto.isEmpty {
            var corpo: [String: Any] = ["pergunta": pergunta, "contexto": ctx]
            if interpretar { corpo["modo"] = "interpretar" }
            let dados = try await Painel.chamar("modelo", corpo: corpo)
            guard let j = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], let t = j["texto"] as? String, !t.isEmpty else { throw ErroPainel.formato }
            texto = t; onde = interpretar ? "pela nuvem, com o modelo grande" : "pela nuvem"
        }
        let aviso = Redator.numerosConferem(texto, ctx + " " + pergunta)
            ? "Respondido \(onde), com os dados deste aparelho; inclui os documentos e exames já conferidos."
            : "Confira os valores desta resposta: alguns números não estão nos seus dados e podem ser conta ou erro do modelo."
        let f = DateFormatter(); f.locale = Locale(identifier: "pt_BR"); f.dateFormat = "dd/MM/yyyy HH:mm"
        let item = PerguntaResposta(pergunta: pergunta, texto: texto, avisos: aviso, quando: f.string(from: Date()))
        var lista = historico()
        lista.insert(item, at: 0)
        if let d = try? JSONEncoder().encode(Array(lista.prefix(10))) { UserDefaults.standard.set(d, forKey: guarda) }
        return item
    }

    static func historico() -> [PerguntaResposta] {
        guard let d = UserDefaults.standard.data(forKey: guarda), let l = try? JSONDecoder().decode([PerguntaResposta].self, from: d) else { return [] }
        return l
    }
}

import SwiftUI
#if canImport(FoundationModels)
import FoundationModels
#endif

/// Redação opcional dos resumos de gráficos pelo Apple Intelligence, no próprio aparelho (nada sai dele). Só existe em iPhones compatíveis com o
/// recurso ligado e com o iOS 26 ou mais novo; nos demais, e quando a pessoa não ligou, vale o resumo em texto feito por regra no servidor.
/// Os números nunca vêm do modelo: se o texto redigido trouxer qualquer número que não esteja no resumo original, ele é descartado.
enum Redator {
    static var disponivel: Bool {
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *) {
            if case .available = SystemLanguageModel.default.availability { return true }
        }
        #endif
        return false
    }

    static var ligado: Bool { UserDefaults.standard.bool(forKey: "redacaoIA") && disponivel }

    private static let instrucoes = "Reescreva o resumo em português do Brasil, em até três frases curtas, em linguagem simples, para ser ouvido por um leitor de tela. "
        + "Use somente os números e as datas que estão no texto, sem acrescentar, converter, arredondar nem calcular nada. Não faça diagnóstico nem dê conselho médico."

    @MainActor private static var guardados: [String: String] = [:]

    @MainActor
    static func redigir(_ resumo: String) async -> String? {
        guard ligado else { return nil }
        if let g = guardados[resumo] { return g }
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *) {
            do {
                let sessao = LanguageModelSession(instructions: instrucoes)
                let resposta = try await sessao.respond(to: resumo)
                let texto = resposta.content.trimmingCharacters(in: .whitespacesAndNewlines)
                guard !texto.isEmpty, numerosConferem(texto, resumo) else { return nil }
                guardados[resumo] = texto
                return texto
            } catch {
                return nil
            }
        }
        #endif
        return nil
    }

    private static let instrucoesPergunta = "Você responde perguntas de uma pessoa sobre a própria saúde, em português do Brasil, de forma clara e curta, em linguagem simples. Para perguntas sobre os dados dela, use somente o CONTEXTO: nunca invente números, datas ou fatos que não estejam nele; se o contexto não tiver a resposta, diga que não encontrou nos dados. Para perguntas que pedem a explicação de um conceito ou de uma medida de saúde (por exemplo, o que é a variabilidade da frequência cardíaca e por que ela importa), explique com conhecimento geral confiável, sem citar números, faixas ou valores que não estejam no CONTEXTO, e depois, se o CONTEXTO trouxer o valor dela, diga como ele aparece nos dados. Não faça diagnóstico, não indique dose nem mude medicamento: quando for o caso, oriente conversar com o médico."

    /// Responde uma pergunta com o modelo do aparelho (nada sai dele). Nil se o recurso não estiver ligado ou disponível, ou se a resposta trouxer número sem base.
    static func responder(_ pergunta: String, contexto: String, conversa: String = "") async -> String? {
        guard ligado else { return nil }
        #if canImport(FoundationModels)
        if #available(iOS 26.0, *) {
            let base = String(contexto.prefix(5000)) + conversa   // a janela do modelo do aparelho é pequena; a conversa recente vai inteira, no fim
            do {
                let sessao = LanguageModelSession(instructions: instrucoesPergunta)
                let r = try await sessao.respond(to: "CONTEXTO:\n\(base)\n\nPERGUNTA: \(pergunta)")
                let texto = r.content.trimmingCharacters(in: .whitespacesAndNewlines)
                return texto.isEmpty || !numerosConferem(texto, base + " " + pergunta) ? nil : texto
            } catch { return nil }
        }
        #endif
        return nil
    }

    /// Todo número do texto redigido precisa existir no resumo original ("7,5" e "7.5" contam como o mesmo, "03" e "3" também).
    static func numerosConferem(_ saida: String, _ origem: String) -> Bool {
        numeros(saida).isSubset(of: numeros(origem))
    }

    static func numeros(_ texto: String) -> Set<String> {
        guard let re = try? NSRegularExpression(pattern: "\\d+(?:[.,]\\d+)?") else { return [] }
        let t = texto as NSString
        var s = Set<String>()
        for m in re.matches(in: texto, range: NSRange(location: 0, length: t.length)) {
            let bruto = t.substring(with: m.range).replacingOccurrences(of: ",", with: ".")
            s.insert(Double(bruto).map { String(format: "%g", $0) } ?? bruto)
        }
        return s
    }
}

/// Texto do resumo: aparece na hora como veio do servidor e, se o Apple Intelligence estiver ligado e disponível, é trocado pela versão redigida.
struct TextoResumo: View {
    let base: String
    @State private var redigido: String?

    var body: some View {
        Text(redigido ?? base)
            .task(id: base) { redigido = await Redator.redigir(base) }
    }
}

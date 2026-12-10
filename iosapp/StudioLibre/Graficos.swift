import SwiftUI
import Charts

/// Gráficos de linha das medidas de saúde. O texto que resume a série vem do servidor (feito por regra, sem modelo) e é lido antes do gráfico;
/// o gráfico em si usa o Swift Charts, que oferece ao VoiceOver o gráfico de áudio e a leitura dos pontos.

struct SerieApp: Decodable {
    let metrica: String
    let titulo: String
    let dias: Int
    let pontos: [PontoExame]
    let resumo: String
}

extension Painel {
    static func serie(_ metrica: String, dias: Int = 30) async throws -> SerieApp {
        let dados = try await chamar("serie?metrica=\(metrica.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? metrica)&dias=\(dias)")
        guard let r = try? JSONDecoder().decode(SerieApp.self, from: dados) else { throw ErroPainel.formato }
        return r
    }
}

/// Resumo da última noite de sono, feito no servidor por regra.
struct NoiteApp: Decodable {
    struct Linha: Decodable { let rotulo: String; let valor: String }
    let linhas: [Linha]
    let motivos: [String]
}

extension Painel {
    static func noiteDeSono() async throws -> NoiteApp? {
        let dados = try await chamar("noite")
        guard let n = try? JSONDecoder().decode(NoiteApp.self, from: dados), !n.linhas.isEmpty else { return nil }
        return n
    }
}

enum GraficosDaSecao {
    /// Medidas com gráfico em cada subaba (a chave é a da API do painel).
    static func metricas(para chave: String) -> [String] {
        switch chave {
        case "tendencias": return ["sono_total", "fc_repouso", "passos"]
        case "sono": return ["sono_total"]
        case "recuperacao": return ["hrv", "fc_repouso", "resp"]
        case "atividade": return ["passos", "energia"]
        case "coracao": return ["fc_repouso"]
        case "oxigenio": return ["spo2", "resp"]
        default: return []
        }
    }

    /// Busca as séries da subaba; medida sem pelo menos dois pontos ou com erro fica de fora (o gráfico é um complemento do texto).
    static func carregar(_ chave: String) async -> [SerieApp] {
        var achadas: [SerieApp] = []
        for m in metricas(para: chave) {
            if let s = try? await Painel.serie(m), s.pontos.count >= 2 { achadas.append(s) }
        }
        return achadas
    }
}

struct GraficoView: View {
    let serie: SerieApp

    private static let formato: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    var body: some View {
        let s = serie
        VStack(alignment: .leading, spacing: 8) {
            TextoResumo(base: s.resumo)
            Chart {
                ForEach(Array(s.pontos.enumerated()), id: \.offset) { _, p in
                    if let d = Self.formato.date(from: p.dia) {
                        LineMark(x: .value("Dia", d), y: .value(s.titulo, valor(p.valor, s.metrica)))
                            .foregroundStyle(Cor.acento)
                    }
                }
            }
            .chartYAxisLabel(s.metrica == "sono_total" ? "horas" : s.titulo)
            .frame(height: 180)
        }
    }

    /// O sono vem em minutos; o gráfico mostra horas.
    private func valor(_ v: Double, _ metrica: String) -> Double { metrica == "sono_total" ? v / 60 : v }
}

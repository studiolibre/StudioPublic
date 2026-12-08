import SwiftUI
import WidgetKit
import Security

/// Widgets do Painel de Saúde (pequeno, médio e grande): os principais dados da noite e do dia, lidos do servidor com o mesmo token do app.

struct ItemWidget: Decodable, Identifiable {
    let chave: String
    let rotulo: String
    let unidade: String
    let valor: String?
    let tipico: String?
    let acumula: Bool
    let situacao: String?
    let quando: String?
    var id: String { chave }

    /// Valor com a unidade, como aparece na tela.
    var texto: String { guard let v = valor else { return "sem dado" }; return unidade.isEmpty ? v : v + " " + unidade }
    /// Frase lida pelo leitor de tela: o rótulo, o valor e, quando há histórico, o dia típico.
    var fala: String {
        var f = rotulo + ": " + texto
        if let q = quando { f += ", de " + q }
        if let t = tipico { f += ", típico " + (unidade.isEmpty ? t : t + " " + unidade) }
        if let s = situacao, s != "igual" { f += ", " + s + " do típico" }
        return f
    }
}

struct DadosWidget: Decodable {
    let dia: String
    let noite: [ItemWidget]
    let diaAtual: [ItemWidget]
    enum CodingKeys: String, CodingKey { case dia, noite, diaAtual = "dia_atual" }

    func item(_ chave: String) -> ItemWidget? { (noite + diaAtual).first { $0.chave == chave } }
}

enum SituacaoWidget { case ok, guardado(Date), semEntrada, semDados }

struct EntradaPainel: TimelineEntry {
    let date: Date
    let dados: DadosWidget?
    let situacao: SituacaoWidget
}

enum Leitura {
    private static let servico = "io.studiolibre.studio"
    private static let conta = "token-painel"
    private static let endereco = "https://health.studiolibre.io/api/app/v1/widget"
    private static let chaveDados = "ultimo-painel"
    private static let chaveHora = "ultimo-painel-em"

    private static func token() -> String? {
        let consulta: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: servico,
            kSecAttrAccount as String: conta,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var item: CFTypeRef?
        guard SecItemCopyMatching(consulta as CFDictionary, &item) == errSecSuccess, let dados = item as? Data else { return nil }
        return String(data: dados, encoding: .utf8)
    }

    static func entrada() async -> EntradaPainel {
        let agora = Date()
        guard let token = token(), let url = URL(string: endereco) else { return EntradaPainel(date: agora, dados: nil, situacao: .semEntrada) }
        var pedido = URLRequest(url: url, timeoutInterval: 20)
        pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        do {
            let (dados, resposta) = try await URLSession.shared.data(for: pedido)
            let codigo = (resposta as? HTTPURLResponse)?.statusCode ?? 0
            if codigo == 401 { return EntradaPainel(date: agora, dados: nil, situacao: .semEntrada) }
            if (200..<300).contains(codigo), let d = try? JSONDecoder().decode(DadosWidget.self, from: dados) {
                UserDefaults.standard.set(dados, forKey: chaveDados)
                UserDefaults.standard.set(agora, forKey: chaveHora)
                return EntradaPainel(date: agora, dados: d, situacao: .ok)
            }
        } catch {}
        if let guardado = UserDefaults.standard.data(forKey: chaveDados), let d = try? JSONDecoder().decode(DadosWidget.self, from: guardado) {
            let em = (UserDefaults.standard.object(forKey: chaveHora) as? Date) ?? agora
            return EntradaPainel(date: agora, dados: d, situacao: .guardado(em))
        }
        return EntradaPainel(date: agora, dados: nil, situacao: .semDados)
    }
}

struct Provedor: TimelineProvider {
    func placeholder(in context: Context) -> EntradaPainel { EntradaPainel(date: Date(), dados: Amostra.dados, situacao: .ok) }

    func getSnapshot(in context: Context, completion: @escaping (EntradaPainel) -> Void) {
        if context.isPreview { completion(placeholder(in: context)); return }
        Task { completion(await Leitura.entrada()) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<EntradaPainel>) -> Void) {
        Task {
            let e = await Leitura.entrada()
            let proxima = Date().addingTimeInterval(30 * 60)
            completion(Timeline(entries: [e], policy: .after(proxima)))
        }
    }
}

/// Dados de exemplo da galeria de widgets (o painel real só aparece depois da entrada no app).
enum Amostra {
    static let dados: DadosWidget = {
        let json = """
        {"dia":"2026-12-07","noite":[
        {"chave":"sono_total","rotulo":"Sono","unidade":"","valor":"7h32min","tipico":"7h10min","acumula":false,"situacao":"acima"},
        {"chave":"sono_profundo","rotulo":"Sono profundo","unidade":"","valor":"1h20min","tipico":"1h15min","acumula":false,"situacao":"igual"},
        {"chave":"sono_rem","rotulo":"Sono REM","unidade":"","valor":"1h40min","tipico":"1h35min","acumula":false,"situacao":"igual"},
        {"chave":"fc_repouso","rotulo":"Pulso em repouso","unidade":"bpm","valor":"58","tipico":"60","acumula":false,"situacao":"abaixo"},
        {"chave":"hrv","rotulo":"Variabilidade (HRV)","unidade":"ms","valor":"52","tipico":"48","acumula":false,"situacao":"acima"},
        {"chave":"resp","rotulo":"Respiração no sono","unidade":"rpm","valor":"14,5","tipico":"14,6","acumula":false,"situacao":"igual"},
        {"chave":"spo2","rotulo":"Oxigênio no sangue","unidade":"%","valor":"97","tipico":"97","acumula":false,"situacao":"igual"}],
        "dia_atual":[
        {"chave":"passos","rotulo":"Passos","unidade":"","valor":"4.210","tipico":"6.800","acumula":true,"situacao":"abaixo"},
        {"chave":"x:apple_exercise_time","rotulo":"Exercício","unidade":"min","valor":"22","tipico":"30","acumula":true,"situacao":"abaixo"},
        {"chave":"energia","rotulo":"Energia ativa","unidade":"kcal","valor":"310","tipico":"480","acumula":true,"situacao":"abaixo"}]}
        """
        return (try? JSONDecoder().decode(DadosWidget.self, from: Data(json.utf8))) ?? DadosWidget(dia: "", noite: [], diaAtual: [])
    }()
}

extension View {
    /// Fundo do widget: no iOS 17 em diante pelo container, antes dele como fundo comum.
    @ViewBuilder func fundoDoWidget() -> some View {
        if #available(iOS 17.0, *) { self.containerBackground(Cor.fundo, for: .widget) } else { self.background(Cor.fundo) }
    }
}

struct LinhaMedida: View {
    let item: ItemWidget
    var comTipico = true

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 0) {
                Text(item.quando.map { item.rotulo + " (" + $0 + ")" } ?? item.rotulo).font(.caption).foregroundColor(Cor.suave).lineLimit(1).minimumScaleFactor(0.7)
                if comTipico, let t = item.tipico {
                    Text("típico " + t).font(.caption2).foregroundColor(Cor.suave).lineLimit(1).minimumScaleFactor(0.7)
                }
            }
            Spacer(minLength: 4)
            Text(item.texto).font(.callout.bold()).foregroundColor(Cor.texto).lineLimit(1).minimumScaleFactor(0.6)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.fala)
    }
}

struct Destaque: View {
    let item: ItemWidget

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(item.quando.map { item.rotulo + " (" + $0 + ")" } ?? item.rotulo).font(.caption).foregroundColor(Cor.suave)
            Text(item.texto).font(.title.bold()).foregroundColor(Cor.texto).lineLimit(1).minimumScaleFactor(0.5)
            if let t = item.tipico { Text("típico " + t).font(.caption2).foregroundColor(Cor.suave).lineLimit(1) }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.fala)
    }
}

struct TituloSecao: View {
    let texto: String
    var body: some View { Text(texto).font(.caption.bold()).foregroundColor(Cor.mae).accessibilityAddTraits(.isHeader) }
}

struct VistaPainel: View {
    let entrada: EntradaPainel
    @Environment(\.widgetFamily) private var familia

    var body: some View {
        Group {
            if let d = entrada.dados { conteudo(d) } else { mensagem }
        }
        .fundoDoWidget()
    }

    @ViewBuilder private func conteudo(_ d: DadosWidget) -> some View {
        switch familia {
        case .systemSmall: pequeno(d)
        case .systemMedium: medio(d)
        default: grande(d)
        }
    }

    private func linhas(_ d: DadosWidget, _ chaves: [String], tipico: Bool = true) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(chaves, id: \.self) { c in
                if let i = d.item(c) { LinhaMedida(item: i, comTipico: tipico) }
            }
        }
    }

    private func pequeno(_ d: DadosWidget) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            TituloSecao(texto: "Noite")
            if let s = d.item("sono_total") { Destaque(item: s) }
            Spacer(minLength: 0)
            linhas(d, ["fc_repouso", "passos"], tipico: false)
        }
    }

    private func medio(_ d: DadosWidget) -> some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                TituloSecao(texto: "Noite")
                linhas(d, ["sono_total", "fc_repouso", "hrv"])
            }
            VStack(alignment: .leading, spacing: 4) {
                TituloSecao(texto: "Dia")
                linhas(d, ["passos", "x:apple_exercise_time", "energia"])
            }
        }
    }

    private func grande(_ d: DadosWidget) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            TituloSecao(texto: "Noite")
            linhas(d, ["sono_total", "sono_profundo", "sono_rem", "fc_repouso", "hrv", "resp", "spo2"])
            TituloSecao(texto: "Dia")
            linhas(d, ["passos", "x:apple_exercise_time", "energia"])
            Spacer(minLength: 0)
            rodape
        }
    }

    @ViewBuilder private var rodape: some View {
        switch entrada.situacao {
        case .guardado(let em): Text("Sem conexão. Dados de " + Self.hora(em) + ".").font(.caption2).foregroundColor(Cor.suave)
        default: Text("Atualizado às " + Self.hora(entrada.date) + ".").font(.caption2).foregroundColor(Cor.suave)
        }
    }

    private var mensagem: some View {
        VStack(alignment: .leading, spacing: 6) {
            TituloSecao(texto: "Painel de Saúde")
            switch entrada.situacao {
            case .semEntrada: Text("Abra o Studio Health e entre para ver o seu painel de saúde.").font(.callout).foregroundColor(Cor.texto)
            default: Text("Sem conexão com o servidor. O painel volta quando houver conexão.").font(.callout).foregroundColor(Cor.texto)
            }
        }
    }

    private static func hora(_ d: Date) -> String {
        let f = DateFormatter(); f.locale = Locale(identifier: "pt_BR"); f.dateFormat = "HH'h'mm"; return f.string(from: d)
    }
}

struct PainelWidget: Widget {
    let kind = "PainelDeSaude"

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: kind, provider: Provedor()) { entrada in VistaPainel(entrada: entrada) }
            .configurationDisplayName("Painel de Saúde")
            .description("Os principais dados da noite e do dia: sono, pulso em repouso, variabilidade, passos e exercício.")
            .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}

@main
struct PacoteWidgets: WidgetBundle {
    var body: some Widget { PainelWidget() }
}

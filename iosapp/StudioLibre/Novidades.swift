import SwiftUI

/// Uma entrada do histórico de mudanças do app. `id` cresce a cada entrega; o app lembra a última que a pessoa viu.
struct EntradaNovidade: Decodable, Identifiable, Equatable {
    let id: Int
    let data: String
    let titulo: String
    let tipo: String
    let itens: [String]
    var versaoBase: String? = nil   // piso opcional: a contagem recomeça desta versão (mesma regra do envio)

    enum CodingKeys: String, CodingKey { case id, data, titulo, tipo, itens, versaoBase = "versao_base" }
}

/// Histórico de mudanças do app, lido de Novidades.json (um por aplicativo, dentro do pacote do app).
enum Novidades {
    private static let chaveVista = "novidades_ultima_vista"
    private static let chaveVersaoVista = "novidades_versao_vista"
    private static var versaoAtual: String { (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "" }

    /// Texto padrão de mercado para a versão que não traz nada digno de nota.
    static let textoPadrao = "Correção de bugs e melhorias"
    static var entradaPadrao: EntradaNovidade {
        EntradaNovidade(id: 0, data: "", titulo: textoPadrao, tipo: "correcao", itens: ["\(textoPadrao)."])
    }

    /// Mais recentes primeiro.
    static func todas() -> [EntradaNovidade] {
        guard let url = Bundle.main.url(forResource: "Novidades", withExtension: "json"),
              let dados = try? Data(contentsOf: url),
              let lista = try? JSONDecoder().decode([EntradaNovidade].self, from: dados) else { return [] }
        return lista.sorted { $0.id > $1.id }
    }

    /// Versão em que cada entrada chegou, pela mesma regra do envio (scripts/versao_do_app.py): grande sobe a 1ª casa, recurso a 2ª, correção a 3ª.
    static func versoes(_ lista: [EntradaNovidade]) -> [Int: String] {
        var maior = 1, menor = 0, ajuste = 0
        var saida: [Int: String] = [:]
        for e in lista.sorted(by: { $0.id < $1.id }) {
            if let base = e.versaoBase {
                let p = base.split(separator: ".").compactMap { Int($0) }
                if p.count == 3 { maior = p[0]; menor = p[1]; ajuste = p[2] }
            }
            switch e.tipo {
            case "grande": maior += 1; menor = 0; ajuste = 0
            case "recurso": menor += 1; ajuste = 0
            default: ajuste += 1
            }
            saida[e.id] = "\(maior).\(menor).\(ajuste)"
        }
        return saida
    }

    static var versaoTexto: String {
        let i = Bundle.main.infoDictionary ?? [:]
        return "Versão \(i["CFBundleShortVersionString"] as? String ?? "?"), compilação \(i["CFBundleVersion"] as? String ?? "?")"
    }

    /// O que ainda não foi mostrado. Na primeira abertura depois de instalar só a entrada mais recente aparece, para não despejar o histórico inteiro.
    static func pendentes() -> [EntradaNovidade] {
        let lista = todas()
        guard let ultima = UserDefaults.standard.object(forKey: chaveVista) as? Int else { return Array(lista.prefix(1)) }
        return lista.filter { $0.id > ultima }
    }

    /// O que mostrar depois de uma atualização: as entradas novas ou, quando a versão mudou sem nada digno de nota, "Correção de bugs e melhorias". Vazio se a pessoa já viu esta versão.
    static func aMostrar() -> [EntradaNovidade] {
        let novas = pendentes()
        if !novas.isEmpty { return novas }
        let vista = UserDefaults.standard.string(forKey: chaveVersaoVista)
        return (vista != nil && vista != versaoAtual && !versaoAtual.isEmpty) ? [entradaPadrao] : []
    }

    static func marcarVistas() {
        if let maior = todas().first?.id { UserDefaults.standard.set(maior, forKey: chaveVista) }
        UserDefaults.standard.set(versaoAtual, forKey: chaveVersaoVista)
    }
}

/// Lista de novidades: com `somentePendentes`, só o que mudou desde a última vez; sem ele, o histórico completo (botão Novidades do menu Conta).
struct NovidadesView: View {
    var somentePendentes = false
    /// Lista já definida por quem abriu a tela (a janela de depois da atualização guarda o que ia mostrar antes de marcar como visto).
    var entradas: [EntradaNovidade]? = nil

    var body: some View {
        let lista = entradas ?? (somentePendentes ? Novidades.pendentes() : Novidades.todas())
        let versoes = Novidades.versoes(Novidades.todas())
        List {
            Section("Este app") {
                Text(Novidades.versaoTexto).foregroundColor(Cor.suave)
            }.grupoStudio()
            if lista.isEmpty {
                Section { Text("\(Novidades.textoPadrao).").foregroundColor(Cor.suave) }.grupoStudio()
            }
            ForEach(lista) { e in
                Section("Versão \(versoes[e.id] ?? "?"), \(e.titulo), \(e.data)") {
                    ForEach(e.itens, id: \.self) { Text($0).foregroundColor(Cor.texto) }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Novidades")
    }
}

/// Conteúdo da janela de depois da atualização; identificável para a janela abrir sempre com a lista certa.
private struct JanelaNovidades: Identifiable {
    let id = UUID()
    let entradas: [EntradaNovidade]
}

private struct NovidadesAoAbrir: ViewModifier {
    let ativo: Bool
    @State private var janela: JanelaNovidades?

    func body(content: Content) -> some View {
        content
            .task(id: ativo) {
                guard ativo, janela == nil else { return }
                let novas = Novidades.aMostrar()
                // Marca como visto ao mostrar, não ao fechar: a janela aparece uma só vez por atualização, mesmo que o app seja encerrado com ela aberta.
                Novidades.marcarVistas()
                if novas.isEmpty { return }
                janela = JanelaNovidades(entradas: novas)
            }
            .sheet(item: $janela) { j in
                NavigationStack {
                    NovidadesView(entradas: j.entradas)
                        .toolbar { ToolbarItem(placement: .navigationBarTrailing) { Button("Fechar") { janela = nil } } }
                }.tint(Cor.acento)
            }
    }
}

extension View {
    /// Mostra as novidades uma vez depois de cada atualização do app (quando `ativo`; o Health espera os primeiros passos terminarem).
    func novidadesAoAbrir(ativo: Bool = true) -> some View { modifier(NovidadesAoAbrir(ativo: ativo)) }
}

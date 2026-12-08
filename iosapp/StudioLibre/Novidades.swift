import SwiftUI

/// Uma entrada do histórico de mudanças do app. `id` cresce a cada entrega; o app lembra a última que a pessoa viu.
struct EntradaNovidade: Decodable, Identifiable, Equatable {
    let id: Int
    let data: String
    let titulo: String
    let tipo: String
    let itens: [String]
}

/// Histórico de mudanças do app, lido de Novidades.json (um por aplicativo, dentro do pacote do app).
enum Novidades {
    private static let chaveVista = "novidades_ultima_vista"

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

    static func marcarVistas() {
        if let maior = todas().first?.id { UserDefaults.standard.set(maior, forKey: chaveVista) }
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
                Section { Text("Ainda não há novidades registradas.").foregroundColor(Cor.suave) }.grupoStudio()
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

private struct NovidadesAoAbrir: ViewModifier {
    let ativo: Bool
    @State private var mostrar = false
    @State private var lista: [EntradaNovidade] = []

    func body(content: Content) -> some View {
        content
            .task(id: ativo) {
                guard ativo, !mostrar else { return }
                let novas = Novidades.pendentes()
                if novas.isEmpty { return }
                // Marca como visto ao mostrar, não ao fechar: assim a janela aparece uma só vez por atualização, mesmo que o app seja encerrado com ela aberta.
                lista = novas
                Novidades.marcarVistas()
                mostrar = true
            }
            .sheet(isPresented: $mostrar) {
                NavigationStack {
                    NovidadesView(entradas: lista)
                        .toolbar { ToolbarItem(placement: .navigationBarTrailing) { Button("Fechar") { mostrar = false } } }
                }.tint(Cor.acento)
            }
    }
}

extension View {
    /// Mostra as novidades uma vez depois de cada atualização do app (quando `ativo`; o Health espera os primeiros passos terminarem).
    func novidadesAoAbrir(ativo: Bool = true) -> some View { modifier(NovidadesAoAbrir(ativo: ativo)) }
}

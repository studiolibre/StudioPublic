import SwiftUI

/// Uma entrada do histórico de mudanças do app. `id` cresce a cada entrega; o app lembra a última que a pessoa viu.
struct EntradaNovidade: Decodable, Identifiable, Equatable {
    let id: Int
    let data: String
    let titulo: String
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

    var body: some View {
        let lista = somentePendentes ? Novidades.pendentes() : Novidades.todas()
        List {
            Section("Este app") {
                Text(Novidades.versaoTexto).foregroundColor(Cor.suave)
            }.grupoStudio()
            if lista.isEmpty {
                Section { Text("Ainda não há novidades registradas.").foregroundColor(Cor.suave) }.grupoStudio()
            }
            ForEach(lista) { e in
                Section("\(e.titulo), \(e.data)") {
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

    func body(content: Content) -> some View {
        content
            .task(id: ativo) {
                if ativo && !Novidades.pendentes().isEmpty { mostrar = true }
            }
            .sheet(isPresented: $mostrar, onDismiss: { Novidades.marcarVistas() }) {
                NavigationStack {
                    NovidadesView(somentePendentes: true)
                        .toolbar { ToolbarItem(placement: .navigationBarTrailing) { Button("Fechar") { mostrar = false } } }
                }.tint(Cor.acento)
            }
    }
}

extension View {
    /// Mostra as novidades uma vez depois de cada atualização do app (quando `ativo`; o Health espera os primeiros passos terminarem).
    func novidadesAoAbrir(ativo: Bool = true) -> some View { modifier(NovidadesAoAbrir(ativo: ativo)) }
}

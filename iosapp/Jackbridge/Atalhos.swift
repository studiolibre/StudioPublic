import SwiftUI
import UIKit

/// Aparelho controlado por um atalho do app Atalhos da Apple: serve para lâmpadas e aspiradores cujo app da marca (por exemplo Elgin Smart e Xiaomi Home)
/// oferece ações no Atalhos mas que não entram na Apple Casa. O Jackbridge guarda só o nome do atalho e o abre; nenhuma senha ou chave da marca passa por ele.
struct AtalhoDaCasa: Identifiable, Codable, Equatable {
    var id = UUID()
    var aparelho: String
    var tipo: String        // "luz" ou "aspirador"
    var acao: String        // Ligar, Desligar, Iniciar limpeza...
    var atalho: String      // nome exato do atalho no app Atalhos
}

enum TipoDeAtalho {
    static let luz = "luz"
    static let aspirador = "aspirador"

    static func acoes(_ tipo: String) -> [String] {
        tipo == aspirador ? ["Iniciar limpeza", "Pausar", "Voltar à base"] : ["Ligar", "Desligar"]
    }
    static func nome(_ tipo: String) -> String { tipo == aspirador ? "Aspirador" : "Lâmpada" }
}

@MainActor
final class Atalhos: ObservableObject {
    @Published private(set) var itens: [AtalhoDaCasa] = []
    @Published var aviso = ""
    private let chave = "jackbridge.atalhos"

    init() {
        if let d = UserDefaults.standard.data(forKey: chave), let l = try? JSONDecoder().decode([AtalhoDaCasa].self, from: d) { itens = l }
    }

    private func gravar() {
        if let d = try? JSONEncoder().encode(itens) { UserDefaults.standard.set(d, forKey: chave) }
    }

    func adicionar(_ a: AtalhoDaCasa) { itens.append(a); gravar() }

    func remover(_ a: AtalhoDaCasa) { itens.removeAll { $0.id == a.id }; gravar() }

    /// Nomes de aparelho de um tipo, na ordem em que foram cadastrados.
    func aparelhos(_ tipo: String) -> [String] {
        var vistos: [String] = []
        for i in itens where i.tipo == tipo && !vistos.contains(i.aparelho) { vistos.append(i.aparelho) }
        return vistos
    }

    /// Abre o app Atalhos e executa o atalho; ao terminar, o Atalhos volta para o Jackbridge.
    func executar(_ nomeDoAtalho: String) {
        var c = URLComponents()
        c.scheme = "shortcuts"
        c.host = "x-callback-url"
        c.path = "/run-shortcut"
        c.queryItems = [URLQueryItem(name: "name", value: nomeDoAtalho),
                        URLQueryItem(name: "x-success", value: "jackbridge://atalho?resultado=ok"),
                        URLQueryItem(name: "x-cancel", value: "jackbridge://atalho?resultado=cancelado"),
                        URLQueryItem(name: "x-error", value: "jackbridge://atalho?resultado=erro")]
        guard let url = c.url else { aviso = "O nome do atalho não pôde ser usado."; return }
        aviso = ""
        UIApplication.shared.open(url) { ok in
            if !ok { Task { @MainActor in self.aviso = "Não foi possível abrir o app Atalhos. Confira se ele está instalado." } }
        }
    }

    /// Resposta do app Atalhos ao voltar (jackbridge://atalho?resultado=...).
    func retorno(_ url: URL) {
        guard url.host == "atalho" else { return }
        let r = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "resultado" })?.value
        let texto: String
        switch r {
        case "ok": texto = "Atalho executado."
        case "cancelado": texto = "O atalho foi cancelado."
        default: texto = "O atalho não pôde ser executado. Confira se ele existe e se o app da marca está conectado."
        }
        aviso = r == "ok" ? "" : texto
        UIAccessibility.post(notification: .announcement, argument: texto)
    }
}

/// Adicionar uma lâmpada ou um aspirador: explica o caminho pela Apple Casa e, se o aparelho não aparece lá, cadastra um atalho para cada ação.
struct AdicionarAtalhoView: View {
    @EnvironmentObject var atalhos: Atalhos
    @EnvironmentObject var casa: Casa
    let tipo: String
    @State private var aparelho = ""
    @State private var acao = ""
    @State private var nomeDoAtalho = ""
    @State private var removendo: AtalhoDaCasa?
    @State private var salvo = ""

    private var rotuloTipo: String { TipoDeAtalho.nome(tipo) }
    private var cadastrados: [AtalhoDaCasa] { atalhos.itens.filter { $0.tipo == tipo } }

    var body: some View {
        List {
            Section("Como adicionar") {
                Text("1. Se o aparelho funciona com a Apple Casa (Matter ou HomeKit), use Adicionar aparelho da Apple Casa na aba Adicionar.")
                Text("2. Se não, o app da marca costuma oferecer ações no app Atalhos da Apple. Abra o app Atalhos, crie um atalho para cada ação (procure o nome da marca na lista de apps) e informe abaixo o nome de cada atalho.")
                Text("3. Se o app da marca não aparece no Atalhos, este aparelho ainda não é compatível com o Jackbridge.")
            }.foregroundColor(Cor.texto).grupoStudio()
            Section("Novo atalho de \(rotuloTipo.lowercased())") {
                TextField("Nome do aparelho (por exemplo, o cômodo)", text: $aparelho)
                Picker("Escolha a ação", selection: $acao) {
                    Text("Escolha").tag("")
                    ForEach(TipoDeAtalho.acoes(tipo), id: \.self) { Text($0).tag($0) }
                }
                TextField("Nome exato do atalho no app Atalhos", text: $nomeDoAtalho).textInputAutocapitalization(.never).autocorrectionDisabled()
                Button("Testar o atalho") { atalhos.executar(nomeDoAtalho) }.botaoStudio(.secundario).disabled(nomeDoAtalho.trimmingCharacters(in: .whitespaces).isEmpty)
                Button("Salvar") { salvar() }.botaoStudio(.principal).disabled(!podeSalvar)
                if !salvo.isEmpty { Text(salvo).foregroundColor(Cor.texto) }
                if !atalhos.aviso.isEmpty { Text(atalhos.aviso).foregroundColor(Cor.erro) }
            }.grupoStudio()
            Section("Atalhos cadastrados") {
                if cadastrados.isEmpty { Text("Nenhum atalho cadastrado ainda.").foregroundColor(Cor.suave) }
                ForEach(cadastrados) { a in
                    VStack(alignment: .leading) {
                        Text("\(a.aparelho): \(a.acao)").foregroundColor(Cor.texto)
                        Text("Atalho: \(a.atalho)").font(.footnote).foregroundColor(Cor.suave)
                        Button("Remover") { removendo = a }.botaoStudio(.destrutivo)
                    }
                }
            }.grupoStudio()
        }
        .confirmationDialog(removendo.map { "Remover \($0.aparelho): \($0.acao)?" } ?? "", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
            if let a = removendo {
                Button("Remover", role: .destructive) { atalhos.remover(a); removendo = nil }
                Button("Cancelar", role: .cancel) { removendo = nil }
            }
        } message: { Text("O atalho continua no app Atalhos; só deixa de aparecer no Jackbridge.") }
    }

    private var podeSalvar: Bool {
        !aparelho.trimmingCharacters(in: .whitespaces).isEmpty && !acao.isEmpty && !nomeDoAtalho.trimmingCharacters(in: .whitespaces).isEmpty
    }

    private func salvar() {
        atalhos.adicionar(AtalhoDaCasa(aparelho: aparelho.trimmingCharacters(in: .whitespaces), tipo: tipo, acao: acao, atalho: nomeDoAtalho.trimmingCharacters(in: .whitespaces)))
        salvo = "Salvo: \(aparelho), \(acao)."
        UIAccessibility.post(notification: .announcement, argument: salvo)
        acao = ""; nomeDoAtalho = ""
    }
}

/// Na lista de Aparelhos: cada aparelho por atalho com um botão por ação.
struct SecaoDeAtalhos: View {
    @EnvironmentObject var atalhos: Atalhos

    var body: some View {
        ForEach([TipoDeAtalho.luz, TipoDeAtalho.aspirador], id: \.self) { tipo in
            ForEach(atalhos.aparelhos(tipo), id: \.self) { nome in
                Section(nome) {
                    ForEach(atalhos.itens.filter { $0.tipo == tipo && $0.aparelho == nome }) { a in
                        Button(a.acao) { atalhos.executar(a.atalho) }.botaoStudio()
                    }
                    Text(TipoDeAtalho.nome(tipo) + ", controlado pelo app Atalhos").font(.footnote).foregroundColor(Cor.suave)
                }.grupoStudio()
            }
        }
        if !atalhos.aviso.isEmpty { Text(atalhos.aviso).foregroundColor(Cor.erro).grupoStudio() }
    }
}

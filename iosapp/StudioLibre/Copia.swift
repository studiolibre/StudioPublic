import SwiftUI
import UIKit

/// Cópia de segurança do banco do aparelho na área própria do app no iCloud Drive do próprio usuário.
/// O arquivo fica na raiz do contêiner (fora de Documents), por isso não aparece no app Arquivos; só em
/// Ajustes do iPhone, iCloud, Gerenciar armazenamento. Nada passa pelo servidor do StudioLibre.
enum Copia {
    static let nomeArquivo = "StudioHealth.sqlite"
    private static let chaveUltima = "copiaUltima"
    private static let chaveAtiva = "copiaAtiva"
    private static let identificador = "iCloud.io.studiolibre.studio"

    static var ultima: Date? { UserDefaults.standard.object(forKey: chaveUltima) as? Date }
    static var ativa: Bool {
        get { UserDefaults.standard.object(forKey: chaveAtiva) as? Bool ?? true }
        set { UserDefaults.standard.set(newValue, forKey: chaveAtiva) }
    }

    enum Erro: LocalizedError {
        case semICloud, semCopia, demora
        var errorDescription: String? {
            switch self {
            case .semICloud: return "O iCloud Drive não está disponível para o Studio Health. Entre no iCloud e ative o Studio Health em Ajustes do iPhone, seu nome, iCloud."
            case .semCopia: return "Não há cópia no iCloud desta conta."
            case .demora: return "A cópia ainda está sendo baixada do iCloud. Tente de novo em instantes."
            }
        }
    }

    /// Raiz do contêiner do app no iCloud. Precisa rodar fora da thread principal na primeira chamada.
    private static func raiz() async -> URL? {
        await Task.detached(priority: .utility) {
            FileManager.default.url(forUbiquityContainerIdentifier: identificador)
        }.value
    }

    private static func alvo(_ raiz: URL) -> URL { raiz.appendingPathComponent(nomeArquivo) }

    /// Grava um retrato do banco (um só arquivo, sempre o mais recente).
    static func fazer() async throws {
        guard let raiz = await raiz() else { throw Erro.semICloud }
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent("retrato-\(UUID().uuidString).sqlite")
        defer { try? FileManager.default.removeItem(at: temp) }
        try await BancoLocal.compartilhado.exportar(para: temp)
        let destino = alvo(raiz)
        try await Task.detached(priority: .utility) {
            var erro: NSError?
            var falha: Error?
            NSFileCoordinator().coordinate(writingItemAt: destino, options: .forReplacing, error: &erro) { url in
                do {
                    if FileManager.default.fileExists(atPath: url.path) { try FileManager.default.removeItem(at: url) }
                    try FileManager.default.copyItem(at: temp, to: url)
                } catch { falha = error }
            }
            if let e = erro ?? falha { throw e }
        }.value
        UserDefaults.standard.set(Date(), forKey: chaveUltima)
    }

    /// Depois de cada coleta: refaz a cópia se já passou um dia, sem barulho (o erro só aparece em Ajustes).
    static func fazerSeDevida() async {
        guard ativa else { return }
        if let u = ultima, Date().timeIntervalSince(u) < 20 * 3600 { return }
        try? await fazer()
    }

    /// Data da cópia que está no iCloud (ou nil se não houver).
    static func dataNoICloud() async -> Date? {
        guard let raiz = await raiz() else { return nil }
        let url = alvo(raiz)
        let atributos = try? FileManager.default.attributesOfItem(atPath: url.path)
        if let d = atributos?[.modificationDate] as? Date { return d }
        // Em aparelho novo o arquivo pode estar só como marcador, ainda não baixado.
        let marcador = raiz.appendingPathComponent(".\(nomeArquivo).icloud")
        return FileManager.default.fileExists(atPath: marcador.path) ? Date.distantPast : nil
    }

    /// Troca o banco do aparelho pela cópia do iCloud.
    static func restaurar() async throws {
        guard let raiz = await raiz() else { throw Erro.semICloud }
        let url = alvo(raiz)
        let marcador = raiz.appendingPathComponent(".\(nomeArquivo).icloud")
        guard FileManager.default.fileExists(atPath: url.path) || FileManager.default.fileExists(atPath: marcador.path) else { throw Erro.semCopia }
        try? FileManager.default.startDownloadingUbiquitousItem(at: url)
        var tentativas = 0
        while !FileManager.default.fileExists(atPath: url.path) {
            tentativas += 1
            if tentativas > 60 { throw Erro.demora }
            try await Task.sleep(nanoseconds: 500_000_000)
        }
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent("restaurar-\(UUID().uuidString).sqlite")
        defer { try? FileManager.default.removeItem(at: temp) }
        try await Task.detached(priority: .utility) {
            var erro: NSError?
            var falha: Error?
            NSFileCoordinator().coordinate(readingItemAt: url, options: [], error: &erro) { lido in
                do { try FileManager.default.copyItem(at: lido, to: temp) } catch { falha = error }
            }
            if let e = erro ?? falha { throw e }
        }.value
        try await BancoLocal.compartilhado.restaurar(de: temp)
    }
}

/// Seção de Ajustes > Dados: situação da cópia no iCloud e restauração.
struct SecaoCopia: View {
    @State private var ativa = Copia.ativa
    @State private var ultima = Copia.ultima
    @State private var noICloud: Date?
    @State private var confirmandoRestauracao = false
    @State private var ocupado = false
    @State private var aviso: String?
    @State private var erro: String?

    var body: some View {
        Section("Cópia de segurança") {
            Toggle("Cópia diária no iCloud", isOn: Binding(
                get: { ativa },
                set: { ativa = $0; Copia.ativa = $0 }))
            Text(resumo)
            if let erro = erro { Text(erro).foregroundColor(Cor.erro) }
            if let aviso = aviso { Text(aviso) }
            Button(ocupado ? "Restaurando, aguarde" : "Restaurar do iCloud") { confirmandoRestauracao = true }
                .botaoStudio(.secundario).disabled(ocupado)
        }.grupoStudio()
        .task { noICloud = await Copia.dataNoICloud() }
        .confirmationDialog("Restaurar a cópia do iCloud substitui os dados de saúde guardados neste aparelho pelos da cópia. Continuar?", isPresented: $confirmandoRestauracao, titleVisibility: .visible) {
            Button("Restaurar e substituir os dados do aparelho", role: .destructive) { restaurar() }
            Button("Cancelar", role: .cancel) {}
        }
    }

    private var resumo: String {
        guard ativa else { return "A cópia automática está desligada." }
        var partes: [String] = ["Uma cópia dos seus dados de saúde é guardada uma vez por dia na área do app no seu iCloud."]
        if let u = ultima { partes.append("Última cópia: " + u.formatted(date: .numeric, time: .shortened) + ".") }
        else { partes.append("A primeira cópia sai na próxima coleta.") }
        if let n = noICloud, n != .distantPast, ultima == nil { partes.append("Há uma cópia no iCloud de " + n.formatted(date: .numeric, time: .shortened) + ".") }
        return partes.joined(separator: " ")
    }

    private func restaurar() {
        Task {
            ocupado = true; defer { ocupado = false }
            do {
                try await Copia.restaurar()
                falar(aviso: "Cópia restaurada. Os relatórios já usam os dados dela.")
            } catch { falar(erro: (error as? LocalizedError)?.errorDescription ?? error.localizedDescription) }
        }
    }

    private func falar(aviso a: String? = nil, erro e: String? = nil) {
        aviso = a; erro = e
        UIAccessibility.post(notification: .announcement, argument: a ?? e)
    }
}

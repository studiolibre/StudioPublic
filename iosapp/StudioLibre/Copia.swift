import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// Cópia de segurança do banco do aparelho numa pasta que a pessoa escolhe no app Arquivos (iCloud Drive, Google Drive, OneDrive ou outra),
/// cifrada com uma senha que só ela conhece. Nada passa pelo servidor do StudioLibre.
enum Copia {
    private static let chavePasta = "copiaPasta"
    private static let chaveUltima = "copiaUltima"
    static let contaSenha = "senha-copia"
    static let nomeArquivo = "StudioHealth.copia"

    static var ultima: Date? { UserDefaults.standard.object(forKey: chaveUltima) as? Date }
    static var temSenha: Bool { Cofre.ler(contaSenha) != nil }
    static var nomeDaPasta: String? { resolverPasta()?.lastPathComponent }
    static var configurada: Bool { UserDefaults.standard.data(forKey: chavePasta) != nil && temSenha }

    enum Erro: LocalizedError {
        case semPasta, semSenha, acesso
        var errorDescription: String? {
            switch self {
            case .semPasta: return "Escolha antes a pasta da cópia."
            case .semSenha: return "Defina antes a senha da cópia."
            case .acesso: return "Sem acesso à pasta da cópia. Escolha a pasta de novo."
            }
        }
    }

    static func guardarPasta(_ url: URL) throws {
        let acesso = url.startAccessingSecurityScopedResource()
        defer { if acesso { url.stopAccessingSecurityScopedResource() } }
        UserDefaults.standard.set(try url.bookmarkData(), forKey: chavePasta)
    }

    private static func resolverPasta() -> URL? {
        guard let dados = UserDefaults.standard.data(forKey: chavePasta) else { return nil }
        var velho = false
        guard let url = try? URL(resolvingBookmarkData: dados, options: [], relativeTo: nil, bookmarkDataIsStale: &velho) else { return nil }
        if velho, let novo = try? url.bookmarkData() { UserDefaults.standard.set(novo, forKey: chavePasta) }
        return url
    }

    /// Cifra um retrato do banco e grava na pasta escolhida (um só arquivo, sempre o mais recente).
    static func fazer() async throws {
        guard let pasta = resolverPasta() else { throw Erro.semPasta }
        guard let senha = Cofre.ler(contaSenha) else { throw Erro.semSenha }
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent("retrato-\(UUID().uuidString).sqlite")
        defer { try? FileManager.default.removeItem(at: temp) }
        try await BancoLocal.compartilhado.exportar(para: temp)
        let cifrado = try CopiaCripto.cifrar(try Data(contentsOf: temp), senha: senha)
        guard pasta.startAccessingSecurityScopedResource() else { throw Erro.acesso }
        defer { pasta.stopAccessingSecurityScopedResource() }
        try cifrado.write(to: pasta.appendingPathComponent(nomeArquivo), options: .atomic)
        UserDefaults.standard.set(Date(), forKey: chaveUltima)
    }

    /// Depois de cada coleta: refaz a cópia se já passou um dia, sem barulho (o erro só aparece em Ajustes, quando a pessoa pede).
    static func fazerSeDevida() async {
        guard configurada else { return }
        if let u = ultima, Date().timeIntervalSince(u) < 20 * 3600 { return }
        try? await fazer()
    }

    /// Troca o banco do aparelho pelo da cópia escolhida.
    static func restaurar(arquivo: URL, senha: String) async throws {
        let acesso = arquivo.startAccessingSecurityScopedResource()
        defer { if acesso { arquivo.stopAccessingSecurityScopedResource() } }
        let dados = try CopiaCripto.decifrar(try Data(contentsOf: arquivo), senha: senha)
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent("restaurar-\(UUID().uuidString).sqlite")
        defer { try? FileManager.default.removeItem(at: temp) }
        try dados.write(to: temp)
        try await BancoLocal.compartilhado.restaurar(de: temp)
    }
}

/// Seção de Ajustes > Dados: pasta, senha, cópia agora e restauração.
struct SecaoCopia: View {
    @State private var senha = ""
    @State private var pasta = Copia.nomeDaPasta
    @State private var ultima = Copia.ultima
    @State private var temSenha = Copia.temSenha
    @State private var escolhendoPasta = false
    @State private var escolhendoArquivo = false
    @State private var confirmandoRestauracao = false
    @State private var arquivoRestauracao: URL?
    @State private var ocupado = false
    @State private var aviso: String?
    @State private var erro: String?

    var body: some View {
        Section("Cópia de segurança") {
            Text(resumo)
            if let erro = erro { Text(erro).foregroundColor(Cor.erro) }
            if let aviso = aviso { Text(aviso) }
            Button(pasta == nil ? "Escolher a pasta da cópia" : "Trocar a pasta da cópia") { escolhendoPasta = true }.botaoStudio(.secundario)
            SecureField("Senha da cópia", text: $senha)
            Button(temSenha ? "Trocar a senha da cópia" : "Salvar a senha da cópia") {
                guard senha.count >= 8 else { falar(erro: "A senha precisa ter pelo menos 8 caracteres."); return }
                Cofre.gravar(senha, Copia.contaSenha); senha = ""; temSenha = true
                falar(aviso: "Senha salva. Guarde-a: sem ela não é possível restaurar a cópia.")
            }.botaoStudio(.secundario)
            Button(ocupado ? "Fazendo a cópia, aguarde" : "Fazer a cópia agora") {
                Task {
                    ocupado = true; defer { ocupado = false }
                    do { try await Copia.fazer(); ultima = Copia.ultima; falar(aviso: "Cópia feita.") }
                    catch { falar(erro: (error as? LocalizedError)?.errorDescription ?? error.localizedDescription) }
                }
            }.botaoStudio(.principal).disabled(ocupado || pasta == nil || !temSenha)
            Button("Restaurar de uma cópia") { escolhendoArquivo = true }.botaoStudio(.secundario).disabled(ocupado)
        }.grupoStudio()
        .fileImporter(isPresented: $escolhendoPasta, allowedContentTypes: [.folder]) { r in
            if case .success(let url) = r {
                do { try Copia.guardarPasta(url); pasta = Copia.nomeDaPasta; falar(aviso: "Pasta escolhida: \(url.lastPathComponent).") }
                catch { falar(erro: "Não foi possível usar esta pasta. Escolha outra.") }
            }
        }
        .fileImporter(isPresented: $escolhendoArquivo, allowedContentTypes: [.data]) { r in
            if case .success(let url) = r { arquivoRestauracao = url; confirmandoRestauracao = true }
        }
        .confirmationDialog("Restaurar esta cópia substitui os dados de saúde guardados neste aparelho pelos da cópia. Continuar?", isPresented: $confirmandoRestauracao, titleVisibility: .visible) {
            Button("Restaurar e substituir os dados do aparelho", role: .destructive) { restaurar() }
            Button("Cancelar", role: .cancel) { arquivoRestauracao = nil }
        }
    }

    private var resumo: String {
        var partes: [String] = []
        partes.append(pasta.map { "Pasta: \($0)." } ?? "Nenhuma pasta escolhida.")
        partes.append(temSenha ? "Senha definida." : "Senha ainda não definida.")
        if let u = ultima { partes.append("Última cópia: " + u.formatted(date: .numeric, time: .shortened) + ".") }
        else if Copia.configurada { partes.append("A primeira cópia sai na próxima coleta.") }
        return partes.joined(separator: " ")
    }

    private func restaurar() {
        guard let url = arquivoRestauracao else { return }
        let digitada = senha.isEmpty ? (Cofre.ler(Copia.contaSenha) ?? "") : senha
        guard !digitada.isEmpty else { falar(erro: "Digite a senha da cópia no campo e tente de novo."); return }
        Task {
            ocupado = true; defer { ocupado = false; arquivoRestauracao = nil }
            do {
                try await Copia.restaurar(arquivo: url, senha: digitada)
                if senha.count >= 8 { Cofre.gravar(senha, Copia.contaSenha); temSenha = true }
                senha = ""
                falar(aviso: "Cópia restaurada. Os relatórios já usam os dados dela.")
            } catch { falar(erro: (error as? LocalizedError)?.errorDescription ?? error.localizedDescription) }
        }
    }

    private func falar(aviso a: String? = nil, erro e: String? = nil) {
        aviso = a; erro = e
        UIAccessibility.post(notification: .announcement, argument: a ?? e)
    }
}

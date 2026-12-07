import SwiftUI

/// Primeira abertura: libera o acesso aos dados de saúde e preenche o perfil. As permissões vêm antes porque o perfil
/// usa a ficha de saúde do aparelho (sexo, nascimento e tipo sanguíneo), que só pode ser lida depois da permissão.
struct PrimeirosPassosView: View {
    @EnvironmentObject private var estado: Estado
    @State private var saudeOk = false
    @State private var perfilOk = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text("Para começar, libere o acesso aos dados de saúde do aparelho e preencha o seu perfil. Com isso, os relatórios e as sugestões já nascem com os seus dados.")
                }.grupoStudio()
                Section("Passo 1 de 2") {
                    NavigationLink {
                        Form { SecaoPermissoes() }.temaStudio().navigationTitle("Permissões")
                    } label: {
                        LabeledContent("Permissões", value: saudeOk ? "Em ordem" : "Falta liberar")
                    }
                }.grupoStudio()
                Section("Passo 2 de 2") {
                    NavigationLink { PerfilView() } label: {
                        LabeledContent("Perfil de saúde", value: perfilOk ? "Preenchido" : "Falta preencher")
                    }
                }.grupoStudio()
                Section {
                    Button("Concluir") { estado.primeirosPassosConcluidos = true }.botaoStudio(.principal)
                }.grupoStudio()
            }
            .temaStudio()
            .navigationTitle("Primeiros passos")
            .onAppear { Task { await conferir() } }
        }
    }

    private func conferir() async {
        saudeOk = await Permissoes.saudeEmOrdem()
        if let r = try? await Painel.perfil() {
            perfilOk = !(r.perfil.nome ?? "").isEmpty && !r.perfil.nascimento.isEmpty
        }
    }
}

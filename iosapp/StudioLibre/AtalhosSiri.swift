import AppIntents

/// Perguntar por voz: "Ei Siri, pergunte ao Studio Health". A Siri pede a pergunta, o app responde no próprio aparelho (sem servidor) e a Siri lê a resposta.
@available(iOS 16.0, *)
struct PerguntarAoStudioHealth: AppIntent {
    static var title: LocalizedStringResource = "Perguntar ao Studio Health"
    static var description = IntentDescription("Faz uma pergunta sobre os seus dados de saúde e ouve a resposta.")
    static var openAppWhenRun: Bool = false

    @Parameter(title: "Pergunta", requestValueDialog: IntentDialog("Qual é a sua pergunta?"))
    var pergunta: String

    func perform() async throws -> some IntentResult & ProvidesDialog {
        do {
            let r = try await PerguntarLocal.responder(pergunta)
            return .result(dialog: IntentDialog(stringLiteral: r.texto))
        } catch {
            let m = (error as? LocalizedError)?.errorDescription ?? "Não consegui responder agora. Abra o Studio Health e tente de novo."
            return .result(dialog: IntentDialog(stringLiteral: m))
        }
    }
}

@available(iOS 16.0, *)
struct AtalhosStudio: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: PerguntarAoStudioHealth(),
                    phrases: ["Perguntar ao \(.applicationName)", "Pergunte ao \(.applicationName)", "Fazer uma pergunta ao \(.applicationName)"],
                    shortTitle: "Perguntar", systemImageName: "questionmark.bubble")
    }
}

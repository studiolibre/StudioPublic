import SwiftUI
import UserNotifications

@main
struct StudioApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var estado = Estado.compartilhado

    var body: some Scene {
        WindowGroup {
            RaizView().environmentObject(estado).tint(Cor.acento)
        }
    }
}

final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    // Os observadores do app Saúde precisam existir já na abertura, inclusive quando o iOS
    // acorda o app em segundo plano para entregar dados novos.
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        Lembretes.registrarCategorias()
        Task { await Lembretes.reagendar() }
        if Estado.compartilhado.envioAutomatico {
            Saude.compartilhado.iniciarObservadores()
        }
        if Estado.compartilhado.notificacoes {
            Task { await Avisos.renovarRegistro() }
        }
        return true
    }

    /// Com o app aberto, a notificação também aparece como faixa.
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }

    /// O toque na notificação leva direto à tela da informação (o servidor manda `destino`; o app abre a aba e a subaba certas).
    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let conteudo = response.notification.request.content
        let acao = response.actionIdentifier
        if acao == "tomei" || acao == "adiar" || acao == "adiar5" {
            // Botão da notificação de remédio: resolve em segundo plano, sem abrir o app.
            var tarefa = UIBackgroundTaskIdentifier.invalid
            tarefa = UIApplication.shared.beginBackgroundTask { UIApplication.shared.endBackgroundTask(tarefa) }
            Task {
                await Lembretes.responder(acao, conteudo.userInfo, conteudo)
                UIApplication.shared.endBackgroundTask(tarefa)
                completionHandler()
            }
            return
        }
        if conteudo.userInfo["destino"] as? String == "app_saude" {
            Task { @MainActor in Estado.compartilhado.destino = "resumo"; if let u = URL(string: "x-apple-health://") { UIApplication.shared.open(u) } }
            completionHandler()
            return
        }
        if let d = conteudo.userInfo["destino"] as? String {
            Task { @MainActor in Estado.compartilhado.destino = d }
        }
        completionHandler()
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        let hex = deviceToken.map { String(format: "%02x", $0) }.joined()
        Avisos.tokenAparelho = hex
        guard Estado.compartilhado.notificacoes else { return }
        Task { try? await Painel.registrarAparelho(hex) }
    }
}

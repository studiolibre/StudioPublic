import SwiftUI
import UIKit
import UserNotifications

/// Tela que o toque numa notificação abre (o servidor manda `destino`: resumo, servicos, usuarios ou suporte).
@MainActor
final class DestinoAviso: ObservableObject {
    static let compartilhado = DestinoAviso()
    @Published var chave: String?
}

/// Registro do aparelho para as notificações do Controls (avisos de serviço fora do ar, suporte e usuários).
/// A chave do serviço de notificações é da equipe; aqui só se pede a permissão, se registra o aparelho e se entrega o token ao servidor.
enum Avisos {
    static var tokenAparelho: String?
    private static let chaveAvisada = "avisos_permissao_pedida"

    /// Pede a permissão uma única vez (depois do login) e registra o aparelho; nas aberturas seguintes só renova o registro.
    static func ativar(_ sessao: Sessao) async {
        let centro = UNUserNotificationCenter.current()
        let situacao = await centro.notificationSettings().authorizationStatus
        if situacao == .notDetermined {
            guard (try? await centro.requestAuthorization(options: [.alert, .sound, .badge])) == true else { return }
        } else if situacao != .authorized && situacao != .provisional && situacao != .ephemeral {
            return
        }
        UIApplication.shared.registerForRemoteNotifications()
        if let t = tokenAparelho { await sessao.registrarAparelho(t) }
    }
}

extension Sessao {
    /// Entrega ao servidor o token de notificação deste aparelho; falha de rede é silenciosa (o registro se renova na próxima abertura).
    func registrarAparelho(_ token: String) async {
        guard temToken else { return }
        #if DEBUG
        let ambiente = "teste"
        #else
        let ambiente = "producao"
        #endif
        _ = try? await acao("aparelho", ["token": token, "ambiente": ambiente])
    }

    /// Ao sair, o aparelho deixa de receber os avisos desta conta.
    func removerAparelho() async {
        guard let t = Avisos.tokenAparelho else { return }
        _ = try? await acao("aparelho", ["token": t, "acao": "remover"])
    }
}

final class AppDelegateControls: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        let hex = deviceToken.map { String(format: "%02x", $0) }.joined()
        Avisos.tokenAparelho = hex
        NotificationCenter.default.post(name: .tokenDeAvisos, object: hex)
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        if let d = response.notification.request.content.userInfo["destino"] as? String {
            Task { @MainActor in DestinoAviso.compartilhado.chave = d }
        }
        completionHandler()
    }
}

extension Notification.Name {
    static let tokenDeAvisos = Notification.Name("studio.controls.tokenDeAvisos")
}

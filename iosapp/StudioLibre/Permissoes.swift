import SwiftUI
import HealthKit
import EventKit
import AVFoundation
import UserNotifications
import UIKit

/// Confere e pede de uma vez todas as permissões que o Studio Health usa, mostrando a situação de cada uma.
struct SecaoPermissoes: View {
    @State private var linhas: [(String, String)] = []
    @State private var ocupado = false

    private func texto(_ ok: Bool?, falta: String = "Ainda não pedida") -> String {
        guard let ok else { return falta }
        return ok ? "Permitida" : "Negada. Libere em Ajustes do iPhone."
    }

    private func situacaoAgenda(_ tipo: EKEntityType) -> String {
        let s = EKEventStore.authorizationStatus(for: tipo)
        if s == .notDetermined { return "Ainda não pedido" }
        var completo = s == .authorized
        if #available(iOS 17.0, *) { completo = s == .fullAccess }
        return completo ? "Permitido" : "Sem acesso completo. Libere em Ajustes do iPhone."
    }

    private func conferir() async {
        var l: [(String, String)] = []
        if HKHealthStore.isHealthDataAvailable() {
            let tipos = Saude.compartilhado.tiposParaConferir
            let r = try? await HKHealthStore().statusForAuthorizationRequest(toShare: [], read: tipos)
            l.append(("App Saúde", r == .unnecessary ? "Todos os dados permitidos ou já respondidos" : "Falta responder a alguns dados. Toque em Pedir permissões."))
        } else {
            l.append(("App Saúde", "Indisponível neste aparelho"))
        }
        let n = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
        l.append(("Notificações", n == .authorized || n == .provisional ? "Permitidas" : (n == .notDetermined ? "Ainda não pedidas" : "Negadas. Libere em Ajustes do iPhone.")))
        l.append(("Calendário", situacaoAgenda(.event)))
        l.append(("Lembretes", situacaoAgenda(.reminder)))
        let cam = AVCaptureDevice.authorizationStatus(for: .video)
        l.append(("Câmera", cam == .authorized ? "Permitida" : (cam == .notDetermined ? "Ainda não pedida" : "Negada. Libere em Ajustes do iPhone.")))
        linhas = l
    }

    private func pedirTodas() async {
        ocupado = true
        UIAccessibility.post(notification: .announcement, argument: "Pedindo permissões.")
        try? await Saude.compartilhado.pedirPermissao()
        _ = await Avisos.pedirPermissao()
        let loja = EKEventStore()
        if #available(iOS 17.0, *) {
            _ = try? await loja.requestFullAccessToEvents()
            _ = try? await loja.requestFullAccessToReminders()
        } else {
            _ = try? await loja.requestAccess(to: .event)
            _ = try? await loja.requestAccess(to: .reminder)
        }
        _ = await AVCaptureDevice.requestAccess(for: .video)
        await conferir()
        ocupado = false
        let faltam = linhas.filter { !($0.1.hasPrefix("Permitid") || $0.1.hasPrefix("Todos")) }.count
        UIAccessibility.post(notification: .announcement, argument: faltam == 0 ? "Todas as permissões estão em ordem." : "Ainda faltam \(faltam) permissões. Veja a lista.")
    }

    var body: some View {
        Section("Permissões") {
            ForEach(linhas, id: \.0) { rotulo, situacao in LabeledContent(rotulo, value: situacao) }
            Button(ocupado ? "Pedindo permissões" : "Pedir permissões") { Task { await pedirTodas() } }
                .botaoStudio(.principal).disabled(ocupado)
            Button("Abrir Ajustes do iPhone") {
                if let u = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(u) }
            }.botaoStudio(.secundario)
            Button("Abrir o app Saúde") {
                if let u = URL(string: "x-apple-health://") { UIApplication.shared.open(u) }
            }.botaoStudio(.secundario)
        }
        .grupoStudio()
        .task { await conferir() }
    }
}

enum Permissoes {
    /// Todos os dados de saúde que o app lê já foram permitidos ou respondidos.
    static func saudeEmOrdem() async -> Bool {
        guard HKHealthStore.isHealthDataAvailable() else { return true }
        let r = try? await HKHealthStore().statusForAuthorizationRequest(toShare: [], read: Saude.compartilhado.tiposParaConferir)
        return r == .unnecessary
    }
}

import BackgroundTasks
import Foundation
import SwiftUI
import UIKit
import UserNotifications

/// Um aviso da casa, antes de virar notificação local.
struct AvisoCasa: Equatable {
    enum Tipo: String { case novo, foraDoAr, devolta }
    let tipo: Tipo
    let id: UUID
    let titulo: String
    let texto: String
}

/// Compara os aparelhos de agora com o que foi visto antes e diz o que merece aviso: aparelho novo, aparelho que ficou fora do ar
/// por mais de FORA_MINIMO segundos e aparelho que voltou depois de avisado. A primeira leitura só grava o ponto de partida (sem avisos).
/// A lógica é pura (recebe o estado e a hora) para poder ser testada sem o HomeKit.
struct VigiaCasa {
    struct Visto: Codable, Equatable {
        var nome: String
        var foraDesde: Double?
        var avisado: Bool
    }

    static let FORA_MINIMO: Double = 180
    var vistos: [String: Visto]
    var iniciado: Bool

    mutating func conferir(_ atuais: [Aparelho], agora: Date) -> [AvisoCasa] {
        var avisos: [AvisoCasa] = []
        var novos: [String: Visto] = [:]
        for a in atuais {
            let chave = a.id.uuidString
            var v = vistos[chave] ?? Visto(nome: a.nome, foraDesde: nil, avisado: false)
            v.nome = a.nome
            if iniciado && vistos[chave] == nil {
                avisos.append(AvisoCasa(tipo: .novo, id: a.id, titulo: "Novo dispositivo detectado",
                                        texto: "\(a.nome) (\(a.comodo)) foi encontrado na casa."))
            }
            if a.alcancavel {
                if v.avisado {
                    avisos.append(AvisoCasa(tipo: .devolta, id: a.id, titulo: "Dispositivo de volta", texto: "\(a.nome) voltou a responder."))
                }
                v.foraDesde = nil
                v.avisado = false
            } else {
                if v.foraDesde == nil { v.foraDesde = agora.timeIntervalSince1970 }
                if !v.avisado, let desde = v.foraDesde, agora.timeIntervalSince1970 - desde >= Self.FORA_MINIMO {
                    v.avisado = true
                    avisos.append(AvisoCasa(tipo: .foraDoAr, id: a.id, titulo: "Dispositivo fora do ar",
                                            texto: "\(a.nome) (\(a.comodo)) deixou de responder."))
                }
            }
            novos[chave] = v
        }
        vistos = novos
        iniciado = true
        return avisos
    }
}

/// Guarda o ponto de partida no aparelho, envia as notificações locais e agenda a conferência em segundo plano.
/// O iOS decide quando a conferência em segundo plano roda (em geral a cada algumas dezenas de minutos); com o app aberto ela roda a cada leitura da casa.
/// Cobre só o que a Apple Casa enxerga: televisão, Xiaomi, Tuya e Google ligados por outro caminho não entram nesta conferência.
enum AvisosCasa {
    static let tarefa = "io.studiolibre.jackbridge.verificar"
    private static let chaveVistos = "vigia_casa_vistos"
    private static let chaveIniciado = "vigia_casa_iniciado"

    private static func carregar() -> VigiaCasa {
        let d = UserDefaults.standard
        let vistos = (d.data(forKey: chaveVistos)).flatMap { try? JSONDecoder().decode([String: VigiaCasa.Visto].self, from: $0) } ?? [:]
        return VigiaCasa(vistos: vistos, iniciado: d.bool(forKey: chaveIniciado))
    }

    private static func gravar(_ v: VigiaCasa) {
        let d = UserDefaults.standard
        if let dados = try? JSONEncoder().encode(v.vistos) { d.set(dados, forKey: chaveVistos) }
        d.set(v.iniciado, forKey: chaveIniciado)
    }

    /// Pede a permissão de notificação uma única vez; o sistema só a mostra na primeira chamada.
    static func pedirPermissao() async {
        let centro = UNUserNotificationCenter.current()
        if await centro.notificationSettings().authorizationStatus == .notDetermined {
            _ = try? await centro.requestAuthorization(options: [.alert, .sound])
        }
    }

    /// Confere a lista atual e notifica o que mudou. Só confere com a casa pronta (lista vazia por carregamento não pode virar "tudo sumiu").
    static func conferir(_ aparelhos: [Aparelho]) {
        var v = carregar()
        let avisos = v.conferir(aparelhos, agora: Date())
        gravar(v)
        for a in avisos { notificar(a) }
    }

    private static func notificar(_ a: AvisoCasa) {
        let c = UNMutableNotificationContent()
        c.title = a.titulo
        c.body = a.texto
        c.sound = .default
        c.threadIdentifier = "casa"
        c.interruptionLevel = a.tipo == .foraDoAr ? .timeSensitive : .active
        let pedido = UNNotificationRequest(identifier: "casa-\(a.tipo.rawValue)-\(a.id.uuidString)", content: c, trigger: nil)
        UNUserNotificationCenter.current().add(pedido)
    }

    static func agendar() {
        let p = BGAppRefreshTaskRequest(identifier: tarefa)
        p.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
        try? BGTaskScheduler.shared.submit(p)
    }

    /// Conferência em segundo plano: abre a casa, espera ficar pronta (até 20 s), relê, confere e agenda a próxima.
    static func rodarEmSegundoPlano(_ t: BGAppRefreshTask) {
        agendar()
        let trabalho = Task { @MainActor in
            let casa = Casa()
            for _ in 0..<40 where casa.situacao != .pronta {
                try? await Task.sleep(nanoseconds: 500_000_000)
            }
            if casa.situacao == .pronta {
                await casa.reler()
            }
            t.setTaskCompleted(success: casa.situacao == .pronta)
        }
        t.expirationHandler = { trabalho.cancel(); t.setTaskCompleted(success: false) }
    }
}

final class AppDelegateJackbridge: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        BGTaskScheduler.shared.register(forTaskWithIdentifier: AvisosCasa.tarefa, using: nil) { t in
            guard let t = t as? BGAppRefreshTask else { return }
            AvisosCasa.rodarEmSegundoPlano(t)
        }
        return true
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }
}

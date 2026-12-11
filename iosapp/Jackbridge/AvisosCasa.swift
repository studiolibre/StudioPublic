import BackgroundTasks
import Foundation
import SwiftUI
import UIKit
import UserNotifications

/// Um aviso da casa, antes de virar notificação local.
struct AvisoCasa: Equatable {
    enum Tipo: String { case novo, foraDoAr, devolta }
    let tipo: Tipo
    let id: String
    let titulo: String
    let texto: String
}

/// Um dispositivo de qualquer fonte (Apple Casa, Tuya, Google Home, televisão, aspirador Xiaomi), como o vigia o enxerga.
struct Dispositivo: Equatable {
    let chave: String
    let nome: String
    let local: String
    let alcancavel: Bool
}

/// Compara os dispositivos de agora com o que foi visto antes e diz o que merece aviso: aparelho novo, aparelho que ficou fora do ar
/// por mais de FORA_MINIMO segundos e aparelho que voltou depois de avisado. A primeira leitura só grava o ponto de partida (sem avisos).
/// A lógica é pura (recebe o estado e a hora) para poder ser testada sem o HomeKit.
struct VigiaCasa {
    struct Visto: Codable, Equatable {
        var nome: String
        var foraDesde: Double?
        var avisado: Bool
        /// Quando o aparelho foi conferido pela última vez (qualquer resultado); serve para não herdar uma falha antiga.
        var ultima: Double?
    }

    static let FORA_MINIMO: Double = 180
    /// Se a conferência anterior é mais velha que isto, uma falha antiga não conta como queda contínua: a contagem recomeça.
    static let LACUNA_MAXIMA: Double = 1800
    var vistos: [String: Visto]
    var iniciado: Bool

    /// `foraMinimo`: segundos fora do ar antes de avisar. Quem some de uma lista (carregando, sem rede) mantém o último estado, para não virar "novo" ao voltar.
    mutating func conferir(_ atuais: [Dispositivo], agora: Date, foraMinimo: Double = VigiaCasa.FORA_MINIMO) -> [AvisoCasa] {
        var avisos: [AvisoCasa] = []
        var novos = vistos
        for a in atuais {
            let chave = a.chave
            var v = vistos[chave] ?? Visto(nome: a.nome, foraDesde: nil, avisado: false)
            v.nome = a.nome
            if iniciado && vistos[chave] == nil {
                avisos.append(AvisoCasa(tipo: .novo, id: chave, titulo: "Novo dispositivo detectado",
                                        texto: "\(a.nome) (\(a.local)) foi encontrado na casa."))
            }
            if a.alcancavel {
                if v.avisado {
                    avisos.append(AvisoCasa(tipo: .devolta, id: chave, titulo: "Dispositivo de volta", texto: "\(a.nome) voltou a responder."))
                }
                v.foraDesde = nil
                v.avisado = false
            } else {
                if let u = v.ultima, agora.timeIntervalSince1970 - u > VigiaCasa.LACUNA_MAXIMA { v.foraDesde = nil }
                if v.foraDesde == nil { v.foraDesde = agora.timeIntervalSince1970 }
                if !v.avisado, let desde = v.foraDesde, agora.timeIntervalSince1970 - desde >= foraMinimo {
                    v.avisado = true
                    avisos.append(AvisoCasa(tipo: .foraDoAr, id: chave, titulo: "Dispositivo fora do ar",
                                            texto: "\(a.nome) (\(a.local)) deixou de responder."))
                }
            }
            v.ultima = agora.timeIntervalSince1970
            novos[chave] = v
        }
        vistos = novos
        iniciado = true
        return avisos
    }
}

/// Guarda o ponto de partida no aparelho, envia as notificações locais e agenda a conferência em segundo plano.
/// O iOS decide quando a conferência em segundo plano roda (em geral a cada algumas dezenas de minutos); com o app aberto ela roda a cada leitura da casa.
/// Fontes: Apple Casa, Tuya, Google Home, televisão e aspiradores Xiaomi. Em segundo plano rodam Apple Casa, Xiaomi (rede local) e televisão; Tuya e Google só
/// são conferidos com o app aberto, porque dependem da sessão da conta.
enum AvisosCasa {
    static let tarefa = "io.studiolibre.jackbridge.verificar"
    /// Fontes vigiadas e quanto tempo fora do ar antes de avisar. A televisão leva horas: em espera ou desligada da tomada ela deixa de responder sem estar com defeito.
    static let LIMITE_TV: Double = 4 * 3600
    /// O aspirador perde o Wi-Fi por alguns minutos ao limpar longe do roteador ou ao dormir: só avisa depois de 10 minutos.
    static let LIMITE_ASPIRADOR: Double = 600

    private static func chaveVistos(_ f: String) -> String { f == "apple" ? "vigia_casa_vistos" : "vigia_\(f)_vistos" }
    private static func chaveIniciado(_ f: String) -> String { f == "apple" ? "vigia_casa_iniciado" : "vigia_\(f)_iniciado" }

    private static func carregar(_ fonte: String) -> VigiaCasa {
        let d = UserDefaults.standard
        let vistos = (d.data(forKey: chaveVistos(fonte))).flatMap { try? JSONDecoder().decode([String: VigiaCasa.Visto].self, from: $0) } ?? [:]
        return VigiaCasa(vistos: vistos, iniciado: d.bool(forKey: chaveIniciado(fonte)))
    }

    private static func gravar(_ v: VigiaCasa, _ fonte: String) {
        let d = UserDefaults.standard
        if let dados = try? JSONEncoder().encode(v.vistos) { d.set(dados, forKey: chaveVistos(fonte)) }
        d.set(v.iniciado, forKey: chaveIniciado(fonte))
    }

    /// Pede a permissão de notificação uma única vez; o sistema só a mostra na primeira chamada.
    static func pedirPermissao() async {
        let centro = UNUserNotificationCenter.current()
        if await centro.notificationSettings().authorizationStatus == .notDetermined {
            _ = try? await centro.requestAuthorization(options: [.alert, .sound])
        }
    }

    /// Confere a lista de uma fonte ("apple", "tuya", "google", "tv", "xiaomi") e notifica o que mudou.
    static func conferir(fonte: String, _ lidos: [Dispositivo]) {
        // Os avisos usam o nome personalizado que a pessoa deu ao aparelho, quando houver.
        let dispositivos = lidos.map { d in
            Dispositivo(chave: d.chave, nome: Apelidos.shared.mapa[d.chave] ?? Apelidos.shared.mapa["apple-" + d.chave] ?? d.nome, local: d.local, alcancavel: d.alcancavel)
        }
        var v = carregar(fonte)
        let avisos = v.conferir(dispositivos, agora: Date(), foraMinimo: fonte == "tv" ? LIMITE_TV : (fonte == "xiaomi" ? LIMITE_ASPIRADOR : VigiaCasa.FORA_MINIMO))
        gravar(v, fonte)
        for a in avisos { notificar(a, fonte: fonte) }
    }

    /// Apple Casa: converte os aparelhos da leitura atual.
    static func conferir(_ aparelhos: [Aparelho]) {
        conferir(fonte: "apple", aparelhos.map { Dispositivo(chave: $0.id.uuidString, nome: $0.nome, local: $0.comodo, alcancavel: $0.alcancavel) })
    }

    private static func notificar(_ a: AvisoCasa, fonte: String) {
        HistoricoAvisos.registrar(titulo: a.titulo, texto: a.texto, fonte: fonte)
        let c = UNMutableNotificationContent()
        c.title = a.titulo
        c.body = a.texto
        c.sound = .default
        c.threadIdentifier = "casa"
        c.interruptionLevel = a.tipo == .foraDoAr ? .timeSensitive : .active
        let pedido = UNNotificationRequest(identifier: "casa-\(a.tipo.rawValue)-\(a.id)", content: c, trigger: nil)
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
            await Xiaomi().verificarPresenca()
            await Televisao.verificarSalva()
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

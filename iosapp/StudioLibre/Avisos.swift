import Foundation
import UserNotifications
import UIKit

/// Avisos locais do próprio app (sem servidor): falha de coleta e coleta parada há mais de 24 horas.
enum Avisos {
    private static var centro: UNUserNotificationCenter { UNUserNotificationCenter.current() }

    static func pedirPermissao() async -> Bool {
        (try? await centro.requestAuthorization(options: [.alert, .sound])) ?? false
    }

    /// Reprograma o aviso de "coleta parada": cada coleta bem-sucedida empurra o aviso para 24 horas depois.
    static func agendarParado() async {
        centro.removePendingNotificationRequests(withIdentifiers: ["parado"])
        let conteudo = UNMutableNotificationContent()
        conteudo.title = "Coleta de saúde parada"
        conteudo.body = "Nenhum dado de saúde foi coletado nas últimas 24 horas. Abra o Studio Health para conferir."
        conteudo.sound = .default
        let gatilho = UNTimeIntervalNotificationTrigger(timeInterval: 24 * 3600, repeats: false)
        try? await centro.add(UNNotificationRequest(identifier: "parado", content: conteudo, trigger: gatilho))
    }

    /// Resumo do dia e alerta calculados no aparelho (uma vez por dia cada, entre 7h e 21h), depois de cada coleta. Funciona sem servidor.
    static func avisosDoDia() async {
        guard await Estado.compartilhado.avisos else { return }
        let hora = Calendar.current.component(.hour, from: Date())
        guard (7...21).contains(hora), let r = try? await BancoLocal.compartilhado.avisoDoDia(), r.dados else { return }
        let padroes = UserDefaults.standard
        if padroes.string(forKey: "avisoLocalResumo") != r.hoje {
            padroes.set(r.hoje, forKey: "avisoLocalResumo")
            let redigido = await Redator.redigir(r.resumo)   // só se a IA do aparelho estiver ligada e os números conferirem; senão, o texto das regras
            await avisar(id: "resumoDia", titulo: "Saúde: resumo do dia", corpo: redigido ?? r.resumo, destino: "resumo")
        }
        if let motivo = r.alerta, padroes.string(forKey: "avisoLocalAlerta") != r.hoje {
            padroes.set(r.hoje, forKey: "avisoLocalAlerta")
            await avisar(id: "alertaDia", titulo: "Saúde: sinal fora do seu normal", corpo: motivo, destino: "alertas")
        }
    }

    /// Avisos de retorno ao app, agendados no aparelho ao sair do app (sem servidor): documentos lidos aguardando conferência (daqui a 2 dias)
    /// e tempo sem abrir o app (daqui a 3 e a 7 dias), sempre às 10h. Cada saída do app refaz o agendamento com os números do momento.
    static func agendarRetorno() async {
        centro.removePendingNotificationRequests(withIdentifiers: ["retornoDocs", "retornoAusente3", "retornoAusente7"])
        guard await Estado.compartilhado.avisos,
              let d = try? await Painel.chamar("presenca"),
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { return }
        let pend = (j["pendentes"] as? Int) ?? 0, abertas = (j["abertas"] as? Int) ?? 0
        if pend > 0 {
            await agendarEm(dias: 2, id: "retornoDocs",
                            titulo: pend == 1 ? "Studio Health: documento aguardando conferência" : "Studio Health: \(pend) documentos aguardando conferência",
                            corpo: pend == 1 ? "Toque para conferir o documento lido e guardá-lo no prontuário." : "\(pend) documentos lidos aguardam a sua conferência. Toque para conferir.",
                            destino: "documentos")
        }
        var partes: [String] = []
        if abertas > 0 { partes.append(abertas == 1 ? "1 sugestão de acompanhamento aguarda você" : "\(abertas) sugestões de acompanhamento aguardam você") }
        if pend > 0 { partes.append("\(pend) documento(s) para conferir") }
        partes.append("veja o resumo e as tendências dos últimos dias")
        var corpo = partes.count > 1 ? partes.dropLast().joined(separator: ", ") + " e " + partes.last! : partes[0]
        corpo = corpo.prefix(1).uppercased() + corpo.dropFirst() + "."
        for dias in [3, 7] {
            await agendarEm(dias: dias, id: "retornoAusente\(dias)", titulo: "Studio Health: faz \(dias) dias que você não abre o app", corpo: corpo, destino: "resumo")
        }
    }

    private static func agendarEm(dias: Int, id: String, titulo: String, corpo: String, destino: String) async {
        var c = Calendar.current.dateComponents([.year, .month, .day], from: Calendar.current.date(byAdding: .day, value: dias, to: Date()) ?? Date())
        c.hour = 10; c.minute = 0
        let conteudo = UNMutableNotificationContent()
        conteudo.title = titulo; conteudo.body = corpo; conteudo.sound = .default
        conteudo.userInfo = ["destino": destino]
        try? await centro.add(UNNotificationRequest(identifier: id, content: conteudo, trigger: UNCalendarNotificationTrigger(dateMatching: c, repeats: false)))
    }

    private static func avisar(id: String, titulo: String, corpo: String, destino: String) async {
        let c = UNMutableNotificationContent()
        c.title = titulo; c.body = corpo; c.sound = .default
        c.userInfo = ["destino": destino]
        try? await centro.add(UNNotificationRequest(identifier: id, content: c, trigger: nil))
    }

    /// Texto em português para o erro de permissão do app Saúde (o texto técnico do sistema vem em inglês).
    static func explicarPermissao(_ motivo: String, notificacao: Bool = true) -> String? {
        let m = motivo.lowercased()
        guard m.contains("authorization") || m.contains("not determined") || m.contains("denied") || m.contains("permiss") else { return nil }
        let base = "O Studio Health ainda não tem permissão para ler os seus dados do app Saúde."
        return notificacao ? base + " Toque aqui para abrir o app Saúde e permitir o acesso." : base + " Abra o app Saúde e permita o acesso."
    }

    /// Falha na coleta em segundo plano: no máximo um aviso a cada 6 horas.
    static func falhou(_ motivo: String) async {
        let chave = "ultimoAvisoFalha"
        if let ultimo = UserDefaults.standard.object(forKey: chave) as? Date, Date().timeIntervalSince(ultimo) < 6 * 3600 { return }
        UserDefaults.standard.set(Date(), forKey: chave)
        let conteudo = UNMutableNotificationContent()
        conteudo.title = "Falha na coleta de saúde"
        if let p = explicarPermissao(motivo) {
            conteudo.body = p
            conteudo.userInfo = ["destino": "app_saude"]
        } else {
            let fim = motivo.hasSuffix(".") ? motivo : motivo + "."
            conteudo.body = "A coleta automática não funcionou: \(fim) Abra o Studio Health para tentar de novo."
        }
        conteudo.sound = .default
        try? await centro.add(UNNotificationRequest(identifier: "falha", content: conteudo, trigger: nil))
    }

    // MARK: Notificações do servidor (APNs)

    /// Código do aparelho para o servidor enviar avisos a este iPhone (muda de tempos em tempos; o app registra de novo a cada abertura).
    static var tokenAparelho: String? {
        get { UserDefaults.standard.string(forKey: "codigoAparelho") }
        set { UserDefaults.standard.set(newValue, forKey: "codigoAparelho") }
    }

    #if DEBUG
    static let ambiente = "teste"
    #else
    static let ambiente = "producao"
    #endif

    /// Pede a permissão e liga o recebimento dos avisos do StudioLibre neste aparelho.
    static func ativarNotificacoes() async -> Bool {
        let ok = (try? await centro.requestAuthorization(options: [.alert, .sound, .badge])) ?? false
        if ok { await MainActor.run { UIApplication.shared.registerForRemoteNotifications() } }
        return ok
    }

    /// Reativa o registro quando a pessoa já permitiu (o código do aparelho pode ter mudado).
    static func renovarRegistro() async {
        let s = await centro.notificationSettings()
        if s.authorizationStatus == .authorized || s.authorizationStatus == .provisional {
            await MainActor.run { UIApplication.shared.registerForRemoteNotifications() }
        }
    }

    static func desativarNotificacoes() async {
        await Painel.removerAparelho()
        await MainActor.run { UIApplication.shared.unregisterForRemoteNotifications() }
    }

    static func cancelarTodos() {
        centro.removePendingNotificationRequests(withIdentifiers: ["parado", "falha", "retornoDocs", "retornoAusente3", "retornoAusente7"])
    }
}

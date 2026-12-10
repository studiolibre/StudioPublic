import Foundation
import WidgetKit
import UIKit

enum Envio {
    enum Origem { case manual, automatica }

    /// Evita duas coletas ao mesmo tempo (o iOS pode acordar o app várias vezes seguidas).
    private static let trava = NSLock()
    private static var emAndamento = false

    private static func tentarIniciar() -> Bool {
        trava.lock(); defer { trava.unlock() }
        if emAndamento { return false }
        emAndamento = true
        return true
    }
    private static func terminar() { trava.lock(); emAndamento = false; trava.unlock() }

    /// Quantos dias ler do app Saúde: 3 no mínimo; depois de um período sem envio, os dias desde o último mais 2, até 30.
    static func diasParaEnviar(ultimoEnvio: Date?, agora: Date = Date()) -> Int {
        guard let ultimo = ultimoEnvio else { return 14 }
        let desde = Calendar.current.dateComponents([.day], from: ultimo, to: agora).day ?? 0
        return min(30, max(3, desde + 2))
    }

    static func sincronizar(origem: Origem) async {
        guard tentarIniciar() else { return }
        defer { terminar() }
        let estado = await Estado.compartilhado
        await MainActor.run { estado.enviando = true; estado.erro = nil; estado.mensagem = nil }
        do {
            guard let token = await estado.tokenPainel else { throw ErroStudio.semToken }
            guard let url = URL(string: Estado.enderecoPainelPadrao + "/api/app/v1/coletar") else { throw ErroStudio.enderecoInvalido }
            // No mínimo os 3 últimos dias; depois de um período sem envio (servidor fora do ar, por exemplo), volta até o último envio, no máximo 30 dias.
            // A coleta repete o que já foi lido e o servidor não duplica.
            let dias = Envio.diasParaEnviar(ultimoEnvio: await estado.ultimoEnvio)
            let metricas = try await Saude.compartilhado.metricas(dias: dias)
            guard !metricas.isEmpty else { throw ErroStudio.semDados }
            let treinos = (try? await Saude.compartilhado.treinos(dias: dias)) ?? []
            let ecgs = (try? await Saude.compartilhado.ecgs(dias: dias)) ?? []
            let avisosRelogio = (try? await Saude.compartilhado.avisosDoRelogio(dias: dias)) ?? []
            let registros = await Saude.compartilhado.registrosDiarios(dias: dias)
            var conteudo: [String: Any] = ["metrics": metricas, "workouts": treinos]
            for (chave, linhas) in registros where !linhas.isEmpty { conteudo[chave] = linhas }
            if !ecgs.isEmpty { conteudo["ecg"] = ecgs }
            if !avisosRelogio.isEmpty { conteudo["heartRateNotifications"] = avisosRelogio }
            // O banco do aparelho recebe a mesma coleta antes do envio: os relatórios locais funcionam com o servidor fora do ar.
            try? await BancoLocal.compartilhado.ingerir(["data": conteudo])
            Task.detached(priority: .utility) { await BancoLocal.compartilhado.carregarHistorico(); await Avisos.avisosDoDia(); await Copia.fazerSeDevida() }
            let corpo = try JSONSerialization.data(withJSONObject: ["data": conteudo])
            var pedido = URLRequest(url: url, timeoutInterval: 30)
            pedido.httpMethod = "POST"
            pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
            pedido.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
            pedido.httpBody = corpo
            let (dados, resposta) = try await URLSession.shared.data(for: pedido)
            let codigo = (resposta as? HTTPURLResponse)?.statusCode ?? 0
            if codigo == 401 {
                // O login deste aparelho expirou ou foi revogado: volta para a tela de entrada, sem pedir token.
                await MainActor.run { estado.removerTokenPainel() }
                throw ErroStudio.sessaoExpirada
            }
            guard (200..<300).contains(codigo) else { throw ErroStudio.recusado(codigo) }
            if let json = try? JSONSerialization.jsonObject(with: dados) as? [String: Any], (json["ok"] as? Bool) == false {
                throw ErroStudio.tokenRecusado((json["motivo"] as? String) ?? "resposta negativa")
            }
            await MainActor.run {
                estado.ultimoEnvio = Date()
                estado.enviando = false
                // Só a coleta que o usuário pediu fala e mostra aviso; o automático (ao abrir o app, em segundo plano) é silencioso.
                if origem == .manual {
                    estado.mensagem = "Dados coletados."
                    UIAccessibility.post(notification: .announcement, argument: "Dados coletados.")
                }
            }
            // Dados novos no servidor: os widgets do Painel de Saúde se atualizam.
            WidgetCenter.shared.reloadAllTimelines()
            if await estado.avisos { await Avisos.agendarParado() }
        } catch {
            let texto = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            await MainActor.run {
                estado.erro = texto
                estado.mensagem = nil
                estado.enviando = false
                if origem == .manual { UIAccessibility.post(notification: .announcement, argument: texto) }
            }
            // Sem aviso quando é só permissão do Saúde em segundo plano: a próxima coleta tenta de novo e a tela de Ajustes explica.
            if origem == .automatica, await estado.avisos, Avisos.explicarPermissao(texto) == nil { await Avisos.falhou(texto) }
        }
    }
}

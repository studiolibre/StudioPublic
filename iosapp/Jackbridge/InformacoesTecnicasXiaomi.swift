import SwiftUI
import UIKit

/// Informações técnicas de um aspirador Xiaomi: verifica a conversa com o aparelho passo a passo e lista os recursos que ele oferece.
extension Xiaomi {
    private func resumo(_ valor: Any?) -> String {
        guard let v = valor else { return "sem valor" }
        if let d = try? JSONSerialization.data(withJSONObject: v, options: [.fragmentsAllowed]), let t = String(data: d, encoding: .utf8) {
            return t.count > 160 ? String(t.prefix(160)) + "…" : t
        }
        return "\(v)"
    }

    /// Passo a passo da conversa com o aspirador e o que ele informa. Nada aqui altera o aparelho.
    func informacoesTecnicas(_ a: AspiradorXiaomi) async -> [String] {
        var l: [String] = []
        l.append("Nome: \(a.nome)")
        l.append("Endereço na rede: \(a.ip)")
        l.append("Protocolo guardado: \(a.protocolo == "legado" ? "legado (app_start)" : "miot (action)")")
        l.append("Modelo informado pela conta Xiaomi: \((a.modelo ?? "").isEmpty ? "não informado" : a.modelo!)")
        l.append("Chave de acesso (token) guardada: \(token(a).count == 32 ? "sim" : "não")")
        l.append("")
        l.append("1. Contato com o aspirador")
        var contato = await Miio.cumprimentar(ip: a.ip)
        for _ in 0..<2 where contato == nil { try? await Task.sleep(nanoseconds: 1_000_000_000); contato = await Miio.cumprimentar(ip: a.ip) }
        var achadosNaRede: [String] = []
        if contato == nil { achadosNaRede = await Miio.procurar().map { $0.ip } }
        if contato == nil && !achadosNaRede.contains(a.ip), let novo = await redescobrir(a) {
            l.append("O aspirador mudou de endereço: de \(a.ip) para \(novo.ip). O Jackbridge atualizou o endereço sozinho. Rode a verificação de novo.")
            return l
        }
        if contato == nil && !achadosNaRede.contains(a.ip) {
            l.append("Sem resposta no endereço \(a.ip) depois de 3 tentativas. O aspirador não está acessível por este endereço: desligado, em outra rede, ou com endereço novo.")
            l.append("Procura na rede Wi-Fi atual: \(achadosNaRede.isEmpty ? "nenhum aparelho Xiaomi respondeu. Confira se o iPhone está no mesmo Wi-Fi e se o acesso à rede local está permitido para o Jackbridge" : "aparelhos Xiaomi em " + achadosNaRede.joined(separator: ", "))")
            return l
        }
        let oi = contato ?? (id: 0, carimbo: 0)
        if contato == nil { l.append("O contato direto não respondeu, mas a procura na rede encontrou o aspirador neste endereço. Seguindo com a verificação.") }
        if contato != nil { l.append("Respondeu. Identificador \(String(oi.id, radix: 16)), tempo ligado \(oi.carimbo) segundos.") }
        l.append("")
        l.append("2. Chave de acesso e informações do aparelho")
        let t = token(a)
        var modelo = a.modelo ?? ""
        do {
            let r = try await Miio.chamar(ip: a.ip, tokenHex: t, metodo: "miIO.info", parametros: [])
            let res = r["result"] as? [String: Any] ?? [:]
            l.append("A chave abre a conversa.")
            for (rot, k) in [("Modelo", "model"), ("Versão do programa", "fw_ver"), ("Versão do equipamento", "hw_ver"), ("Endereço físico", "mac")] {
                if let v = res[k] { l.append("\(rot): \(v)") }
            }
            if let m = res["model"] as? String { modelo = m }
        } catch Miio.Falha.tokenInvalido {
            l.append("A chave não abre a conversa. Provavelmente o aspirador foi pareado de novo. Conecte a conta Xiaomi para buscar a chave nova.")
            return l
        } catch Miio.Falha.semResposta {
            l.append("O aparelho respondeu ao contato, mas não ao comando. Tente de novo.")
            return l
        } catch {
            l.append("A chave abre a conversa, mas o aparelho recusou miIO.info: \(error).")
        }
        l.append("")
        l.append("3. Comandos de leitura (só leitura, não mexem no aspirador)")
        do {
            let r = try await Miio.chamar(ip: a.ip, tokenHex: t, metodo: "get_properties", parametros: [["did": "0", "siid": 2, "piid": 1]])
            l.append("Formato miot (get_properties): aceito. Resposta: \(resumo(r["result"]))")
        } catch { l.append("Formato miot (get_properties): não aceito (\(error)).") }
        var legadoAceito = false
        for metodo in ["get_status", "get_consumable", "get_clean_summary", "get_sound_volume", "get_custom_mode", "get_timer", "get_dnd_timer", "get_carpet_mode", "get_serial_number", "get_room_mapping", "get_multi_maps_list", "get_water_box_custom_mode"] {
            do {
                let r = try await Miio.chamar(ip: a.ip, tokenHex: t, metodo: metodo, parametros: [])
                if metodo == "get_status" { legadoAceito = true }
                l.append("\(metodo): aceito. \(resumo(r["result"]))")
            } catch Miio.Falha.semResposta { l.append("\(metodo): sem resposta.") }
            catch { l.append("\(metodo): não aceito.") }
        }
        l.append("")
        l.append("4. Resumo")
        l.append(legadoAceito ? "Este modelo aceita os comandos legados (app_start, app_pause, app_charge, find_me)." : "Este modelo não aceitou o formato legado; os comandos precisam seguir a descrição miot abaixo.")
        l.append("")
        l.append("5. Recursos miot encontrados no aparelho (varredura local, sem consultar a internet)")
        if modelo.isEmpty == false { l.append("Modelo: \(modelo)") }
        var achou = 0
        for siid in 1...18 {
            let ultimo = siid == 7 ? 60 : 24
            var inicio = 1
            while inicio <= ultimo {
                let pedidos: [[String: Any]] = (inicio..<min(inicio + 12, ultimo + 1)).map { ["did": "0", "siid": siid, "piid": $0] }
                inicio += 12
                guard let r = try? await Miio.chamar(ip: a.ip, tokenHex: t, metodo: "get_properties", parametros: pedidos), let itens = r["result"] as? [[String: Any]] else { continue }
                for i in itens where (i["code"] as? Int) == 0 {
                    achou += 1
                    l.append("  Serviço \(siid), propriedade \(i["piid"] ?? "?"): valor \(resumo(i["value"]))")
                }
            }
        }
        l.append(achou == 0 ? "Nenhuma propriedade miot respondeu. Este modelo usa os comandos legados listados acima." : "\(achou) propriedades de leitura responderam. Elas mostram o que dá para ler e, em muitos casos, controlar: estado, bateria, modo de sucção, água, filtros e escovas.")
        l.append("")
        l.append("6. Cômodos do mapa atual (leitura)")
        if let r = try? await executarAcaoMiot(a, siid: 10, aiid: 13, entradas: [["piid": 2, "value": 0]]) {
            let achados = Xiaomi.interpretarComodos(r["result"] as Any)
            l.append("Resposta: \(resumo(r["result"]))")
            l.append(achados.isEmpty ? "Nenhum cômodo reconhecido nessa resposta." : "Cômodos reconhecidos: " + achados.map { "\($0.id) (\($0.nome))" }.joined(separator: ", "))
        } else { l.append("O aspirador não respondeu à lista de cômodos.") }
        return l
    }

    /// Só leitura: pergunta ao aspirador o que ele informa do mapa guardado (lista de mapas, cômodos e trajeto), com espera longa.
    func explorarMapa(_ a: AspiradorXiaomi) async -> [String] {
        var l: [String] = []
        let p = await lerPropriedades(a, [(10, 1), (10, 2), (10, 3), (10, 5), (10, 14), (10, 19)])
        let nomes = [(10, 1, "lembrar estado"), (10, 2, "número do mapa atual"), (10, 3, "quantidade de mapas"), (10, 5, "trajeto atual"), (10, 14, "construção de mapa"), (10, 19, "mapa novo aguardando nome")]
        for (s, i, n) in nomes { l.append("\(n): \(resumo(p["\(s).\(i)"]))") }
        let mapa = (p["10.2"] as? NSNumber)?.intValue ?? 0
        let pedidos: [(String, Int, [[String: Any]])] = [
            ("lista de mapas", 1, []),
            ("cômodos do mapa \(mapa)", 13, [["piid": 2, "value": mapa]]),
            ("trajeto atual", 12, [["piid": 15, "value": 0], ["piid": 16, "value": 0]])]
        for (nome, aiid, entradas) in pedidos {
            do {
                let r = try await executarAcaoMiot(a, siid: 10, aiid: aiid, entradas: entradas, segundos: 12)
                l.append("\(nome) (ação 10.\(aiid)): \(resumo(r["result"] ?? r))")
            } catch { l.append("\(nome) (ação 10.\(aiid)): \(error)") }
        }
        return l
    }
}

struct InformacoesTecnicasXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    let aspirador: AspiradorXiaomi
    @State private var linhas: [String] = []
    @State private var mapaLinhas: [String] = []
    @State private var lendoMapa = false
    @State private var nuvemLinhas: [String] = []
    @State private var lendoNuvem = false
    @State private var usuarioNuvem = ""
    @State private var senhaNuvem = ""
    @State private var copiouNuvem = false
    @State private var verificandoNuvem = false
    @State private var urlNuvem: URL?
    @State private var jaVerificouNuvem = false
    @State private var consultaNuvem = 0
    @State private var avisoNuvem = ""

    private func consultarNuvem() {
        lendoNuvem = true; copiouNuvem = false
        let u = usuarioNuvem.trimmingCharacters(in: .whitespaces), s = senhaNuvem, depois = jaVerificouNuvem
        Task {
            let r = await XiaomiNuvem.explorarMapa(usuario: u, senha: s, ip: aspirador.ip, depoisDaVerificacao: depois)
            nuvemLinhas = r.linhas
            lendoNuvem = false
            if let url = r.verificacao, !depois {
                urlNuvem = url; verificandoNuvem = true
                UIAccessibility.post(notification: .announcement, argument: "A Xiaomi pediu verificação. Conclua na janela que abriu.")
            } else {
                senhaNuvem = ""; jaVerificouNuvem = false
                UIAccessibility.post(notification: .announcement, argument: "Consulta à nuvem concluída.")
            }
        }
    }
    @State private var lendo = false
    @State private var copiado = false
    @State private var copiouHistorico = false
    @State private var confirmandoApagar = false
    @ObservedObject private var historico = HistoricoXiaomi.shared

    var body: some View {
        List {
            Section {
                Button(lendo ? "Verificando" : (linhas.isEmpty ? "Verificar o aspirador" : "Verificar de novo")) {
                    lendo = true; copiado = false
                    Task { linhas = await xiaomi.informacoesTecnicas(aspirador); lendo = false; UIAccessibility.post(notification: .announcement, argument: "Verificação concluída.") }
                }.botaoStudio(.principal).disabled(lendo).listRowBackground(Color.clear)
                if !linhas.isEmpty {
                    Button(copiado ? "Copiado" : "Copiar informações") {
                        UIPasteboard.general.string = (linhas + [""] + mapaLinhas + [""] + nuvemLinhas).joined(separator: "\n"); copiado = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
            }
            Section("Mapa guardado no aspirador") {
                Text("Só leitura: pergunta ao aspirador a lista de mapas, os cômodos e o trajeto. Não move o aspirador nem altera o mapa; a resposta pode levar até meio minuto.").foregroundColor(Cor.suave)
                Button(lendoMapa ? "Lendo o mapa" : "Explorar o mapa") {
                    lendoMapa = true
                    Task { mapaLinhas = await xiaomi.explorarMapa(aspirador); lendoMapa = false; UIAccessibility.post(notification: .announcement, argument: "Leitura do mapa concluída.") }
                }.botaoStudio(.secundario).disabled(lendoMapa).listRowBackground(Color.clear)
                if !mapaLinhas.isEmpty {
                    Button("Copiar leitura do mapa") { UIPasteboard.general.string = mapaLinhas.joined(separator: "\n") }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
                ForEach(Array(mapaLinhas.enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) }
            }.grupoStudio()
            Section("Mapa pela nuvem da Xiaomi") {
                Text("Só leitura: entra na sua conta Xiaomi uma vez e pergunta à nuvem se ela entrega o mapa e os cômodos. A senha não é guardada e o aspirador não se move.").foregroundColor(Cor.suave)
                TextField("E-mail ou número da conta Xiaomi", text: $usuarioNuvem)
                    .textContentType(.username).textInputAutocapitalization(.never).autocorrectionDisabled()
                SecureField("Senha da conta Xiaomi", text: $senhaNuvem).textContentType(.password)
                Button(lendoNuvem ? "Consultando a nuvem" : "Explorar a nuvem") { consultarNuvem() }
                    .botaoStudio(.secundario).disabled(lendoNuvem || usuarioNuvem.isEmpty || senhaNuvem.isEmpty).listRowBackground(Color.clear)
                if !nuvemLinhas.isEmpty {
                    Button(copiouNuvem ? "Copiado" : "Copiar resultado da nuvem") {
                        UIPasteboard.general.string = nuvemLinhas.joined(separator: "\n"); copiouNuvem = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
                ForEach(Array(nuvemLinhas.enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) }
            }.grupoStudio()
            Section("Histórico de comandos") {
                if historico.linhas.isEmpty {
                    Text("Ainda não há registros. Cada botão tocado, comando enviado, resposta do aspirador e estado real lido depois aparece aqui, do mais recente ao mais antigo.").foregroundColor(Cor.suave)
                } else {
                    Button(copiouHistorico ? "Copiado" : "Copiar histórico") {
                        UIPasteboard.general.string = historico.linhas.joined(separator: "\n"); copiouHistorico = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    Button("Apagar histórico", role: .destructive) { confirmandoApagar = true }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    ForEach(Array(historico.linhas.suffix(80).reversed().enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) }
                }
            }.grupoStudio()
            if !linhas.isEmpty {
                Section("O que o aspirador informa") {
                    ForEach(Array(linhas.enumerated()), id: \.offset) { _, l in
                        if l.isEmpty { EmptyView() } else { Text(l).foregroundColor(Cor.texto) }
                    }
                }.grupoStudio()
            }
        }
        .confirmationDialog("Apagar o histórico de comandos? Os registros não podem ser recuperados.", isPresented: $confirmandoApagar, titleVisibility: .visible) {
            Button("Apagar", role: .destructive) { historico.apagar(); copiouHistorico = false }
            Button("Cancelar", role: .cancel) {}
        }
        .temaStudio()
        .sheet(isPresented: $verificandoNuvem) {
            NavigationStack {
                if let u = urlNuvem {
                    VStack(spacing: 0) {
                        if !avisoNuvem.isEmpty {
                            Text(avisoNuvem).foregroundColor(Cor.erro).padding().accessibilityAddTraits(.updatesFrequently)
                        }
                        VerificacaoXiaomiWeb(url: u, usuario: usuarioNuvem.trimmingCharacters(in: .whitespaces), pedirConsulta: consultaNuvem, aoConcluir: {
                            verificandoNuvem = false; avisoNuvem = ""; jaVerificouNuvem = true
                            UIAccessibility.post(notification: .announcement, argument: "Verificação concluída. Continuando a consulta.")
                            consultarNuvem()
                        }, aoFalhar: { texto in
                            avisoNuvem = texto
                            UIAccessibility.post(notification: .announcement, argument: texto)
                        })
                    }
                    .navigationTitle("Verificação da Xiaomi")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { verificandoNuvem = false; avisoNuvem = "" } }
                        ToolbarItem(placement: .confirmationAction) { Button("Concluí a verificação") { avisoNuvem = ""; consultaNuvem += 1 } }
                    }
                }
            }
        }
        .navigationTitle("Informações técnicas")
        .navigationBarTitleDisplayMode(.inline)
    }
}

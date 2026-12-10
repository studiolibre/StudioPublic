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

    private func baixar(_ endereco: String) async -> Data? {
        guard let u = URL(string: endereco) else { return nil }
        var req = URLRequest(url: u); req.timeoutInterval = 20
        return try? await URLSession.shared.data(for: req).0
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
        guard let oi = await Miio.cumprimentar(ip: a.ip) else {
            l.append("Sem resposta no endereço \(a.ip). O aspirador não está acessível por este endereço: desligado, em outra rede, ou com endereço novo.")
            let achados = await Miio.procurar()
            l.append("Procura na rede Wi-Fi atual: \(achados.isEmpty ? "nenhum aparelho Xiaomi respondeu. Confira se o iPhone está no mesmo Wi-Fi e se o acesso à rede local está permitido para o Jackbridge" : "aparelhos Xiaomi em " + achados.map { $0.ip }.joined(separator: ", "))")
            return l
        }
        l.append("Respondeu. Identificador \(String(oi.id, radix: 16)), tempo ligado \(oi.carimbo) segundos.")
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
        l.append("5. Recursos do modelo (descrição pública miot)")
        guard !modelo.isEmpty else { l.append("Modelo desconhecido; não foi possível buscar a descrição de recursos."); return l }
        guard let lista = await baixar("https://miot-spec.org/miot-spec-v2/instances?status=released"),
              let obj = try? JSONSerialization.jsonObject(with: lista) as? [String: Any],
              let instancias = obj["instances"] as? [[String: Any]] else { l.append("Não foi possível consultar o catálogo de recursos (sem internet ou serviço fora do ar)."); return l }
        let candidatas = instancias.filter { ($0["model"] as? String) == modelo }
        guard let escolhida = candidatas.max(by: { (($0["version"] as? Int) ?? 0) < (($1["version"] as? Int) ?? 0) }), let urn = escolhida["type"] as? String,
              let ficha = await baixar("https://miot-spec.org/miot-spec-v2/instance?type=" + (urn.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? urn)),
              let spec = try? JSONSerialization.jsonObject(with: ficha) as? [String: Any],
              let servicos = spec["services"] as? [[String: Any]] else {
            l.append("O catálogo público não traz a descrição do modelo \(modelo).")
            return l
        }
        l.append("Modelo \(modelo), \(spec["description"] as? String ?? "sem descrição").")
        for s in servicos {
            l.append("Serviço \(s["iid"] ?? "?"): \(s["description"] as? String ?? s["type"] as? String ?? "")")
            for p in (s["properties"] as? [[String: Any]]) ?? [] {
                let acesso = ((p["access"] as? [String]) ?? []).map { ["read": "leitura", "write": "escrita", "notify": "aviso"][$0] ?? $0 }.joined(separator: ", ")
                l.append("  Propriedade \(p["iid"] ?? "?"): \(p["description"] as? String ?? ""), \(acesso)")
            }
            for ac in (s["actions"] as? [[String: Any]]) ?? [] {
                l.append("  Ação \(ac["iid"] ?? "?"): \(ac["description"] as? String ?? "")")
            }
        }
        return l
    }

    /// Envia uma ação e conta exatamente o que o aspirador respondeu.
    func testar(_ acao: Acao, em a: AspiradorXiaomi) async -> String {
        do {
            let r = try await enviarAcao(acao, em: a)
            return "\(Xiaomi.rotulo(acao)): o aspirador aceitou. Resposta: \(resumo(r["result"] ?? r))"
        } catch { return "\(Xiaomi.rotulo(acao)): \(descrever(error, a))" }
    }
}

struct InformacoesTecnicasXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    let aspirador: AspiradorXiaomi
    @State private var linhas: [String] = []
    @State private var testes: [String] = []
    @State private var lendo = false
    @State private var copiado = false

    var body: some View {
        List {
            Section {
                Button(lendo ? "Verificando" : (linhas.isEmpty ? "Verificar o aspirador" : "Verificar de novo")) {
                    lendo = true; copiado = false
                    Task { linhas = await xiaomi.informacoesTecnicas(aspirador); lendo = false; UIAccessibility.post(notification: .announcement, argument: "Verificação concluída.") }
                }.botaoStudio(.principal).disabled(lendo).listRowBackground(Color.clear)
                if !linhas.isEmpty {
                    Button(copiado ? "Copiado" : "Copiar informações") {
                        UIPasteboard.general.string = (linhas + [""] + testes).joined(separator: "\n"); copiado = true
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
            }
            Section("Testar um comando") {
                Text("Cada botão envia o comando de verdade e mostra a resposta do aspirador. Iniciar limpeza faz o aspirador começar a limpar.").foregroundColor(Cor.suave)
                ForEach(Xiaomi.Acao.allCases, id: \.self) { acao in
                    Button(Xiaomi.rotulo(acao)) {
                        Task { let t = await xiaomi.testar(acao, em: aspirador); testes.append(t); UIAccessibility.post(notification: .announcement, argument: t) }
                    }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
                ForEach(Array(testes.enumerated()), id: \.offset) { _, t in Text(t).foregroundColor(Cor.texto) }
            }.grupoStudio()
            if !linhas.isEmpty {
                Section("O que o aspirador informa") {
                    ForEach(Array(linhas.enumerated()), id: \.offset) { _, l in
                        if l.isEmpty { EmptyView() } else { Text(l).foregroundColor(Cor.texto) }
                    }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Informações técnicas")
        .navigationBarTitleDisplayMode(.inline)
    }
}

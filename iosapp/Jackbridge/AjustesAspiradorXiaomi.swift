import SwiftUI
import UIKit

/// Ajuste de limpeza de um aspirador Xiaomi miot: uma propriedade com uma lista fixa de opções.
struct OpcaoDeAjuste: Identifiable {
    let id: String
    let titulo: String
    let siid: Int
    let piid: Int
    let opcoes: [(Int, String)]
    var extras: [(Int, String)] = []   // valores que o aparelho pode informar, mas que o app não oferece
    var chave: String { "\(siid).\(piid)" }
}

struct ComodoXiaomi: Identifiable, Hashable {
    let id: Int
    let nome: String
}

extension Xiaomi {
    /// Valores conforme a descrição pública do modelo (Xiaomi Robot Vacuum S20).
    static let ajustesDeLimpeza: [OpcaoDeAjuste] = [
        OpcaoDeAjuste(id: "modo", titulo: "Modo de limpeza", siid: 2, piid: 4, opcoes: [(0, "Aspirar"), (1, "Aspirar e passar pano"), (2, "Passar pano"), (3, "Aspirar e depois passar pano")]),
        OpcaoDeAjuste(id: "succao", titulo: "Potência de sucção", siid: 2, piid: 11, opcoes: [(0, "Silenciosa"), (1, "Normal"), (3, "Turbo")], extras: [(2, "Forte")]),
        OpcaoDeAjuste(id: "agua", titulo: "Vazão de água", siid: 7, piid: 6, opcoes: [(0, "Baixa"), (1, "Média"), (2, "Alta")]),
        OpcaoDeAjuste(id: "rota", titulo: "Trajeto do pano", siid: 7, piid: 7, opcoes: [(0, "Em S"), (1, "Em Y")]),
        OpcaoDeAjuste(id: "tapete", titulo: "Reforço de sucção em tapetes", siid: 7, piid: 44, opcoes: [(0, "Desligado"), (1, "Ligado")]),
        OpcaoDeAjuste(id: "repetir", titulo: "Limpar duas vezes", siid: 7, piid: 1, opcoes: [(0, "Desligado"), (1, "Ligado")]),
    ]
    static let ajusteDeVolume = OpcaoDeAjuste(id: "volume", titulo: "Volume do aspirador", siid: 4, piid: 2, opcoes: (0...10).map { ($0, "\($0)") })

    static let estadosDoAspirador: [Int: String] = [0: "Dormindo", 1: "Em espera", 2: "Pausado", 3: "Voltando à base", 4: "Carregando", 5: "Limpando", 6: "Aspirando e passando pano", 7: "Passando pano", 8: "Atualizando", 9: "Mapeando", 10: "Carga completa"]

    /// Peças de desgaste: serviço, nome e a propriedade de vida útil em porcentagem.
    static let pecasDoAspirador: [(siid: Int, nome: String, piidVida: Int)] = [(15, "Filtro", 1), (16, "Escova principal", 2), (17, "Escova lateral", 2), (18, "Pano de limpeza", 1)]

    private func inteiro(_ v: Any?) -> Int? { (v as? NSNumber)?.intValue }

    /// Lê várias propriedades miot (em blocos pequenos); devolve "serviço.propriedade" → valor, só das que responderam.
    func lerPropriedades(_ a: AspiradorXiaomi, _ ids: [(Int, Int)]) async -> [String: Any] {
        var saida: [String: Any] = [:]
        var inicio = 0
        while inicio < ids.count {
            let parte = Array(ids[inicio..<min(inicio + 8, ids.count)]); inicio += 8
            let pedidos: [[String: Any]] = parte.map { ["did": "0", "siid": $0.0, "piid": $0.1] }
            guard let r = try? await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "get_properties", parametros: pedidos),
                  let itens = r["result"] as? [[String: Any]] else { continue }
            for i in itens where (i["code"] as? Int) == 0 {
                if let s = i["siid"] as? Int, let p = i["piid"] as? Int, let v = i["value"] { saida["\(s).\(p)"] = v }
            }
        }
        return saida
    }

    /// Grava uma propriedade e diz se o aspirador aceitou; em caso de recusa guarda o motivo no aviso.
    func gravar(_ a: AspiradorXiaomi, siid: Int, piid: Int, valor: Any) async -> Bool {
        do {
            let r = try await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "set_properties",
                                          parametros: [["did": "0", "siid": siid, "piid": piid, "value": valor]])
            if let itens = r["result"] as? [[String: Any]], let c = itens.first?["code"] as? Int, c != 0 { throw Miio.Falha.resposta("código \(c)") }
            return true
        } catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }

    /// Envia uma ação miot com entradas "piid → valor" e devolve a resposta; lança se o aparelho recusar.
    func executarAcaoMiot(_ a: AspiradorXiaomi, siid: Int, aiid: Int, entradas: [[String: Any]]) async throws -> [String: Any] {
        let r = try await Miio.chamar(ip: a.ip, tokenHex: token(a), metodo: "action", parametros: ["did": "0", "siid": siid, "aiid": aiid, "in": entradas])
        if let res = r["result"] as? [String: Any], let c = res["code"] as? Int, c != 0 { throw Miio.Falha.resposta("código \(c)") }
        return r
    }

    /// Cômodos do mapa atual, como o aspirador os informa; nil quando ele não informa nenhum.
    func comodos(_ a: AspiradorXiaomi) async -> [ComodoXiaomi]? {
        let mapa = inteiro(await lerPropriedades(a, [(10, 2)])["10.2"]) ?? 0
        guard let r = try? await executarAcaoMiot(a, siid: 10, aiid: 13, entradas: [["piid": 2, "value": mapa]]) else { return nil }
        let achados = Xiaomi.interpretarComodos(r["result"] as Any)
        return achados.isEmpty ? nil : achados
    }

    /// A lista vem como texto no formato [{id:10,name:'Sala'}]; aceita aspas simples, duplas ou nenhuma.
    static func interpretarComodos(_ resultado: Any) -> [ComodoXiaomi] {
        guard let d = try? JSONSerialization.data(withJSONObject: resultado, options: [.fragmentsAllowed]), var t = String(data: d, encoding: .utf8) else { return [] }
        t = t.replacingOccurrences(of: "\\\"", with: "\"").replacingOccurrences(of: "\\", with: "")
        guard let re = try? NSRegularExpression(pattern: #"id\s*[:=]\s*"?(\d+)"?\s*,\s*"?name"?\s*[:=]\s*["']?([^"'}\]]*)["']?"#) else { return [] }
        var vistos = Set<Int>()
        return re.matches(in: t, range: NSRange(t.startIndex..., in: t)).compactMap { m -> ComodoXiaomi? in
            guard let a = Range(m.range(at: 1), in: t), let b = Range(m.range(at: 2), in: t), let id = Int(t[a]), vistos.insert(id).inserted else { return nil }
            let nome = t[b].trimmingCharacters(in: .whitespaces)
            return ComodoXiaomi(id: id, nome: nome.isEmpty ? "Cômodo \(id)" : nome)
        }
    }

    /// Pede um mapa novo (ele passa a valer na próxima limpeza completa) e inicia a limpeza para o aspirador percorrer a casa.
    func mapear(_ a: AspiradorXiaomi) async -> Bool {
        do {
            _ = try await executarAcaoMiot(a, siid: 10, aiid: 11, entradas: [["piid": 14, "value": 1]])
            try await enviarAcao(.iniciar, em: a)
            return true
        } catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }

    /// Apaga todos os mapas guardados no aspirador.
    func apagarMapas(_ a: AspiradorXiaomi) async -> Bool {
        do { _ = try await executarAcaoMiot(a, siid: 10, aiid: 10, entradas: []); return true }
        catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }

    func renomear(comodo id: Int, mapa: Int, nome: String, em a: AspiradorXiaomi) async -> Bool {
        do { _ = try await executarAcaoMiot(a, siid: 10, aiid: 7, entradas: [["piid": 6, "value": mapa], ["piid": 9, "value": id], ["piid": 10, "value": nome]]); return true }
        catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }

    /// Inicia a limpeza só dos cômodos escolhidos (serviço de limpeza, ação "selecionar cômodos").
    func limpar(comodos ids: [Int], em a: AspiradorXiaomi) async -> Bool {
        do {
            _ = try await executarAcaoMiot(a, siid: 7, aiid: 3, entradas: [["piid": 24, "value": ids.map(String.init).joined(separator: ",")], ["piid": 25, "value": 0], ["piid": 26, "value": 1]])
            return true
        } catch { aviso = descrever(error, a); UIAccessibility.post(notification: .announcement, argument: aviso); return false }
    }
}

/// Tela de um aspirador Xiaomi miot: situação, ajustes de limpeza em listas suspensas, cômodos e desgaste das peças.
struct AspiradorXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    let aspirador: AspiradorXiaomi
    @State private var valores: [String: Int] = [:]
    @State private var voz = ""
    @State private var carregou = false
    @State private var comodos: [ComodoXiaomi] = []
    @State private var escolhidos: Set<Int> = []
    @State private var buscandoComodos = true
    @State private var resultado = ""
    @State private var confirmandoMapa = false
    @State private var confirmandoApagar = false
    @State private var comodoParaRenomear = -1
    @State private var novoNome = ""

    var body: some View {
        List {
            if !resultado.isEmpty { Section { Text(resultado).foregroundColor(Cor.texto).accessibilityAddTraits(.updatesFrequently) }.grupoStudio() }
            Section("Situação") {
                if let e = valores["2.1"] { Text("Estado: \(Xiaomi.estadosDoAspirador[e] ?? "código \(e)")").foregroundColor(Cor.texto) }
                if let b = valores["3.1"] { Text("Bateria: \(b) por cento").foregroundColor(Cor.texto) }
                if !voz.isEmpty { Text("Voz instalada: \(voz)").foregroundColor(Cor.texto) }
                if valores.isEmpty && carregou { Text("O aspirador não informou a situação. Confira se ele está ligado e na mesma rede Wi-Fi.").foregroundColor(Cor.suave) }
            }.grupoStudio()
            Section("Ajustes da limpeza") {
                ForEach(Xiaomi.ajustesDeLimpeza.filter { valores[$0.chave] != nil }) { seletor($0) }
                if Xiaomi.ajustesDeLimpeza.allSatisfy({ valores[$0.chave] == nil }) && carregou { Text("Este aspirador não informou ajustes de limpeza.").foregroundColor(Cor.suave) }
            }.grupoStudio()
            if valores[Xiaomi.ajusteDeVolume.chave] != nil {
                Section("Som") { seletor(Xiaomi.ajusteDeVolume) }.grupoStudio()
            }
            Section("Limpar cômodos") {
                if buscandoComodos { Text("Procurando os cômodos do mapa.").foregroundColor(Cor.suave) }
                else if comodos.isEmpty {
                    Text("O aspirador não informou cômodos. Crie o mapa e a divisão em cômodos no app da Xiaomi; o Jackbridge usa o que o aspirador informa pela rede Wi-Fi.").foregroundColor(Cor.suave)
                } else {
                    ForEach(comodos) { c in
                        Toggle(c.nome, isOn: Binding(get: { escolhidos.contains(c.id) }, set: { if $0 { escolhidos.insert(c.id) } else { escolhidos.remove(c.id) } })).foregroundColor(Cor.texto)
                    }
                    Button("Limpar os cômodos escolhidos") {
                        let ids = comodos.map { $0.id }.filter { escolhidos.contains($0) }
                        Task {
                            if await xiaomi.limpar(comodos: ids, em: aspirador) { resultado = "Limpeza iniciada em \(ids.count) cômodo\(ids.count == 1 ? "" : "s")."; UIAccessibility.post(notification: .announcement, argument: resultado) }
                        }
                    }.botaoStudio(.principal).disabled(escolhidos.isEmpty).listRowBackground(Color.clear)
                }
            }.grupoStudio()
            if !comodos.isEmpty {
                Section("Renomear cômodo") {
                    Picker("Escolha um cômodo", selection: $comodoParaRenomear) {
                        Text("Nenhum").tag(-1)
                        ForEach(comodos) { Text($0.nome).tag($0.id) }
                    }.pickerStyle(.menu).foregroundColor(Cor.texto)
                    TextField("Novo nome do cômodo", text: $novoNome).textInputAutocapitalization(.sentences)
                    Button("Renomear") {
                        let nome = novoNome.trimmingCharacters(in: .whitespacesAndNewlines)
                        Task {
                            if await xiaomi.renomear(comodo: comodoParaRenomear, mapa: valores["10.2"] ?? 0, nome: nome, em: aspirador) {
                                resultado = "Cômodo renomeado para \(nome)."; UIAccessibility.post(notification: .announcement, argument: resultado)
                                novoNome = ""; comodoParaRenomear = -1
                                comodos = (await xiaomi.comodos(aspirador)) ?? comodos
                            }
                        }
                    }.botaoStudio(.secundario).disabled(comodoParaRenomear < 0 || novoNome.trimmingCharacters(in: .whitespaces).isEmpty).listRowBackground(Color.clear)
                }.grupoStudio()
            }
            Section("Mapa da casa") {
                if let n = valores["10.3"] { Text("Mapas guardados no aspirador: \(n)").foregroundColor(Cor.texto) }
                Button("Mapear a casa") { confirmandoMapa = true }.botaoStudio(.secundario).listRowBackground(Color.clear)
                Button("Apagar o mapa", role: .destructive) { confirmandoApagar = true }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }.grupoStudio()
            if Xiaomi.pecasDoAspirador.contains(where: { valores["\($0.siid).\($0.piidVida)"] != nil }) {
                Section("Desgaste das peças") {
                    ForEach(Xiaomi.pecasDoAspirador.filter { valores["\($0.siid).\($0.piidVida)"] != nil }, id: \.siid) { p in
                        Text("\(p.nome): \(valores["\(p.siid).\(p.piidVida)"] ?? 0) por cento de vida útil").foregroundColor(Cor.texto)
                    }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .confirmationDialog("Mapear a casa?", isPresented: $confirmandoMapa, titleVisibility: .visible) {
            Button("Mapear a casa") {
                Task { if await xiaomi.mapear(aspirador) { resultado = "Mapeamento iniciado. O aspirador vai percorrer a casa; quando terminar e voltar à base, os cômodos aparecem aqui."; UIAccessibility.post(notification: .announcement, argument: resultado) } }
            }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("O aspirador começa a limpar e percorre a casa para criar o mapa. Deixe as portas abertas e o chão livre de fios e objetos.") }
        .confirmationDialog("Apagar o mapa do aspirador?", isPresented: $confirmandoApagar, titleVisibility: .visible) {
            Button("Apagar o mapa", role: .destructive) {
                Task { if await xiaomi.apagarMapas(aspirador) { comodos = []; resultado = "Mapa apagado." ; UIAccessibility.post(notification: .announcement, argument: resultado) } }
            }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("Todos os mapas e cômodos guardados no aspirador serão apagados, e será preciso mapear a casa de novo.") }
        .navigationTitle(aspirador.nome)
        .navigationBarTitleDisplayMode(.inline)
        .task {
            guard !carregou else { return }
            var ids: [(Int, Int)] = [(2, 1), (3, 1), (4, 2), (10, 2), (10, 3)]
            ids += Xiaomi.ajustesDeLimpeza.map { ($0.siid, $0.piid) }
            ids += Xiaomi.pecasDoAspirador.map { ($0.siid, $0.piidVida) }
            ids.append((14, 2))
            let lidos = await xiaomi.lerPropriedades(aspirador, ids)
            for (k, v) in lidos { if let n = (v as? NSNumber)?.intValue, !(v is String) { valores[k] = n } }
            if let t = lidos["14.2"] as? String { voz = t }
            carregou = true
            comodos = (await xiaomi.comodos(aspirador)) ?? []
            buscandoComodos = false
        }
    }

    private func seletor(_ aj: OpcaoDeAjuste) -> some View {
        let atual = valores[aj.chave]
        let todas = aj.opcoes + aj.extras.filter { $0.0 == atual }
        return Picker(aj.titulo, selection: Binding(get: { atual ?? -1 }, set: { novo in
            let antes = valores[aj.chave]
            valores[aj.chave] = novo
            Task {
                if await xiaomi.gravar(aspirador, siid: aj.siid, piid: aj.piid, valor: novo) {
                    UIAccessibility.post(notification: .announcement, argument: "\(aj.titulo): \(todas.first { $0.0 == novo }?.1 ?? "")")
                } else { valores[aj.chave] = antes }
            }
        })) {
            if let a = atual, !todas.contains(where: { $0.0 == a }) { Text("Valor \(a)").tag(a) }
            ForEach(todas, id: \.0) { Text($0.1).tag($0.0) }
        }.pickerStyle(.menu).foregroundColor(Cor.texto)
    }
}

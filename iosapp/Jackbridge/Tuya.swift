import Foundation
import SwiftUI
import UIKit
import ThingSmartHomeKit
import ThingSmartActivatorKit
import ThingSmartBLEKit
import NetworkExtension

/// Lâmpada da conta Tuya do Jackbridge (aparelhos como a linha Elgin Smart).
struct LampadaTuya: Identifiable, Equatable {
    let id: String
    var nome: String
    var online: Bool
    /// A lâmpada está ligada à nuvem da Tuya e/ou responde pela rede local (Wi-Fi da casa).
    var nuvem = false
    var local = false
    var ligada: Bool?
    var brilho: Int?
    /// "white" ou "colour"; nil quando a lâmpada não troca de modo.
    var modo: String?
    /// Matiz 0 a 360 e saturação 0 a 100 (só lâmpadas coloridas).
    var matiz: Int?
    var saturacao: Int?
    /// Temperatura do branco, de 0 (quente) a 100 (fria).
    var temperatura: Int?
    /// A lâmpada tem o modo música da Tuya (a luz acompanha o som que o iPhone escuta).
    var aceitaMusica = false
    /// O modo música roda na própria lâmpada (ela escuta o som); sem isso, o iPhone escuta e envia as cores.
    var musicaNativa = false
    var aceitaCor: Bool { matiz != nil }
    var aceitaTemperatura: Bool { temperatura != nil }

    /// Cor atual em palavras ("Azul", "Branco quente"); nil quando a lâmpada só liga e desliga.
    var corTexto: String? {
        CoresDaLampada.descricao(modo: modo, matiz: matiz, saturacao: saturacao, temperatura: temperatura)
    }

    /// Frase falada pelo leitor de tela: nome, estado, brilho e cor.
    var resumo: String {
        var partes = [nome]
        if !online { partes.append("sem conexão"); return partes.joined(separator: ", ") }
        if !nuvem && local { partes.append("só pela rede local") }
        if let l = ligada { partes.append(l ? "ligada" : "desligada") }
        if ligada == true {
            if let b = brilho { partes.append("brilho \(b) por cento") }
            if let c = corTexto { partes.append(c.lowercased()) }
        }
        return partes.joined(separator: ", ")
    }
}

/// Conta, pareamento e controle de aparelhos Tuya direto no iPhone, sem Mac e sem app de terceiros.
final class Tuya: NSObject, ObservableObject, ThingSmartActivatorDelegate, ThingSmartHomeDelegate, ThingSmartBLEManagerDelegate, ThingSmartBLEWifiActivatorDelegate {
    @Published var logado = false
    @Published var email = ""
    @Published var aviso = ""
    @Published var lampadas: [LampadaTuya] = []
    @Published var ocupado = false
    @Published var pareando = false
    @Published var codigoEnviado = false
    @Published var statusPareamento = ""
    /// Sobe a cada lâmpada adicionada com sucesso; as telas de adicionar observam para se fechar.
    @Published var pareadas = 0

    private var home: ThingSmartHome?
    private var ativador: ThingSmartActivator?
    private let pais = "55"

    private var iniciado = false
    private let chaveLogado = "tuya.logado"

    override init() {
        super.init()
        // O SDK só inicia quando a pessoa usa os aparelhos (o aviso em inglês do SDK de desenvolvimento aparece ao iniciar).
        if UserDefaults.standard.bool(forKey: chaveLogado) { iniciar() }
    }

    @discardableResult
    private func iniciar() -> Bool {
        if iniciado { return true }
        let info = Bundle.main.infoDictionary
        let chave = info?["TuyaAppKey"] as? String ?? ""
        let segredo = info?["TuyaAppSecret"] as? String ?? ""
        guard !chave.isEmpty, !chave.hasPrefix("$("), !segredo.isEmpty else {
            avisar("Esta versão do app foi gerada sem as chaves de acesso aos aparelhos. Atualize o app.")
            return false
        }
        ThingSmartSDK.sharedInstance().start(withAppKey: chave, secretKey: segredo)
        iniciado = true
        logado = ThingSmartUser.sharedInstance().isLogin
        email = ThingSmartUser.sharedInstance().email ?? ""
        guardarLogado(logado)
        if logado { Task { await carregarCasa() } }
        return true
    }

    private func guardarLogado(_ v: Bool) { UserDefaults.standard.set(v, forKey: chaveLogado) }

    /// Mostra o aviso na tela e o anuncia ao leitor de tela.
    private func avisar(_ texto: String) {
        DispatchQueue.main.async {
            self.aviso = texto
            if !texto.isEmpty { UIAccessibility.post(notification: .announcement, argument: texto) }
        }
    }

    private func entrouNaConta(_ email: String) {
        DispatchQueue.main.async {
            self.ocupado = false; self.logado = true; self.email = email
            self.guardarLogado(true)
            Task { await self.carregarCasa() }
        }
    }

    private func erro(_ e: Error?) -> String {
        guard let e = e as NSError? else { return "Não foi possível concluir. Tente de novo." }
        let t = e.localizedDescription
        return t.isEmpty ? "Não foi possível concluir. Tente de novo." : t
    }

    // MARK: Conta

    func enviarCodigo(email: String) {
        guard iniciar() else { return }
        ocupado = true; codigoEnviado = false; avisar("Enviando o código.")
        ThingSmartUser.sharedInstance().sendVerifyCode(withUserName: email, countryCode: pais, type: 1, success: { [weak self] in
            DispatchQueue.main.async { self?.ocupado = false; self?.codigoEnviado = true }
            self?.avisar("Código enviado para \(email). Confira também a caixa de spam.")
        }, failure: { [weak self] e in
            DispatchQueue.main.async { self?.ocupado = false }
            self?.avisar("Não foi possível enviar o código. " + (self?.erro(e) ?? ""))
        })
    }

    func criarConta(nome: String, email: String, senha: String, codigo: String) {
        guard iniciar() else { return }
        ocupado = true; avisar("Criando a conta.")
        ThingSmartUser.sharedInstance().register(byEmail: pais, email: email, password: senha, code: codigo, success: { [weak self] in
            ThingSmartUser.sharedInstance().updateNickname(nome, success: {}, failure: { _ in })
            self?.entrouNaConta(email)
            self?.avisar("Conta criada. Você já está conectado.")
        }, failure: { [weak self] e in
            DispatchQueue.main.async { self?.ocupado = false }
            self?.avisar("A conta não foi criada. " + (self?.erro(e) ?? ""))
        })
    }

    func entrar(email: String, senha: String) {
        guard iniciar() else { return }
        ocupado = true; avisar("Entrando.")
        ThingSmartUser.sharedInstance().login(byEmail: pais, email: email, password: senha, success: { [weak self] in
            self?.entrouNaConta(email)
            self?.avisar("Conectado.")
        }, failure: { [weak self] e in
            DispatchQueue.main.async { self?.ocupado = false }
            self?.avisar("Não foi possível entrar. " + (self?.erro(e) ?? ""))
        })
    }

    func sair() {
        ThingSmartUser.sharedInstance().loginOut({ [weak self] in
            DispatchQueue.main.async { self?.logado = false; self?.lampadas = []; self?.home = nil; self?.guardarLogado(false) }
        }, failure: { [weak self] e in
            DispatchQueue.main.async { self?.aviso = self?.erro(e) ?? "" }
        })
    }

    // MARK: Casa e aparelhos

    @MainActor func carregarCasa() async {
        guard logado else { return }
        let gerente = ThingSmartHomeManager()
        let id: Long? = await withCheckedContinuation { c in
            gerente.getHomeList(success: { casas in
                if let primeira = casas?.first { c.resume(returning: primeira.homeId) }
                else {
                    gerente.addHome(withName: "Casa", geoName: "Brasil", rooms: [], latitude: 0, longitude: 0, success: { novo in c.resume(returning: novo) },
                                    failure: { _ in c.resume(returning: nil) })
                }
            }, failure: { _ in c.resume(returning: nil) })
        }
        guard let id else { aviso = "Não foi possível abrir a casa da conta."; return }
        let h = ThingSmartHome(homeId: id)
        h?.delegate = self
        home = h
        await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in
            // O método não aparece na interface Swift do SDK; chamada pelo nome original.
            guard let h else { c.resume(); return }
            var concluido = false
            let fim = { if !concluido { concluido = true; c.resume() } }
            let ok: @convention(block) (AnyObject?) -> Void = { _ in fim() }
            let falha: @convention(block) (NSError?) -> Void = { _ in fim() }
            h.perform(NSSelectorFromString("getHomeDataWithSuccess:failure:"),
                      with: unsafeBitCast(ok, to: AnyObject.self), with: unsafeBitCast(falha, to: AnyObject.self))
        }
        atualizarLista()
    }

    /// Lâmpadas em ordem: as ligadas primeiro e, dentro de cada grupo, por nome. Se todas têm o mesmo estado, fica só a ordem alfabética.
    var lampadasOrdenadas: [LampadaTuya] {
        lampadas.sorted { a, b in
            let la = a.ligada == true, lb = b.ligada == true
            if la != lb { return la }
            return a.nome.localizedCaseInsensitiveCompare(b.nome) == .orderedAscending
        }
    }

    /// Pede à nuvem o estado real de cada lâmpada. Uma lâmpada recém-pareada chega com valores de fábrica até informar o que está acontecendo.
    func sincronizarEstados(_ ids: [String]? = nil) {
        let alvo = ids ?? (home?.deviceList.map(\.devId) ?? [])
        for id in alvo {
            ThingSmartDevice(deviceId: id)?.syncWithCloud({ [weak self] in self?.atualizarLista() },
                                                          failure: { [weak self] _ in self?.atualizarLista() })
        }
    }

    /// Depois do pareamento, relê a lista e o estado de cada lâmpada em intervalos, até ela informar o brilho e a cor reais.
    private func acompanharLampadaNova() {
        for s in [1.0, 3, 6, 10, 20] {
            DispatchQueue.main.asyncAfter(deadline: .now() + s) { [weak self] in
                self?.home?.syncHomeDeviceList(success: { self?.sincronizarEstados() }, failure: { _ in self?.sincronizarEstados() })
            }
        }
    }

    func atualizarLista() {
        let lista = home?.deviceList ?? []
        DispatchQueue.main.async {
            self.lampadas = lista.map { m in
                var l = LampadaTuya(id: m.devId, nome: m.name ?? "Lâmpada", online: m.isOnline || m.isLocalOnline || m.isCloudOnline, ligada: nil, brilho: nil)
                l.nuvem = m.isCloudOnline
                l.local = m.isLocalOnline
                let dps = m.dps ?? [:]
                if let d = self.dpId(m, "switch_led") ?? self.dpId(m, "switch_1") { l.ligada = dps[d] as? Bool }
                if let d = self.dpId(m, "bright_value_v2") ?? self.dpId(m, "bright_value"), let v = dps[d] as? Int {
                    let max = (self.faixa(m, d)?.max ?? 1000)
                    l.brilho = Int((Double(v) / max * 100).rounded())
                }
                let modos = self.opcoes(m, "work_mode")
                let temDados = self.dpId(m, "music_data") != nil
                l.musicaNativa = modos.contains("music") && !temDados
                l.aceitaMusica = temDados || l.musicaNativa
                if let d = self.dpId(m, "work_mode"), let modo = dps[d] as? String { l.modo = modo }
                if let d = self.dpId(m, "colour_data_v2") ?? self.dpId(m, "colour_data") {
                    let bruto = dps[d]
                    if let hex = bruto as? String, hex.count == 12, !hex.hasPrefix("{") {
                        // Formato antigo (colour_data): matiz, saturação e valor em 4 dígitos hexadecimais cada.
                        let partes = stride(from: 0, to: 12, by: 4).map { i -> Int? in
                            let a = hex.index(hex.startIndex, offsetBy: i)
                            return Int(hex[a..<hex.index(a, offsetBy: 4)], radix: 16)
                        }
                        if let h = partes[0], let sv = partes[1] {
                            l.matiz = h
                            l.saturacao = Int((Double(sv) / 1000 * 100).rounded())
                        }
                    } else {
                        let json: [String: Any]? = (bruto as? String).flatMap { $0.data(using: .utf8) }.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? (bruto as? [String: Any])
                        if let h = (json?["h"] as? NSNumber)?.doubleValue { l.matiz = Int(h.rounded()) }
                        if let sv = (json?["s"] as? NSNumber)?.doubleValue { l.saturacao = Int((sv / 1000 * 100).rounded()) }
                    }
                    if l.matiz == nil { l.matiz = 0; l.saturacao = 100 }
                }
                if let d = self.dpId(m, "temp_value_v2") ?? self.dpId(m, "temp_value"), let v = dps[d] as? Int {
                    let max = (self.faixa(m, d)?.max ?? 1000)
                    l.temperatura = Int((Double(v) / max * 100).rounded())
                } else if self.dpId(m, "temp_value_v2") ?? self.dpId(m, "temp_value") != nil {
                    l.temperatura = 50
                }
                return l
            }
            self.anotarConexao(self.lampadas)
            AvisosCasa.conferir(fonte: "tuya", self.lampadas.map { Dispositivo(chave: "tuya-" + $0.id, nome: $0.nome, local: "Lâmpada Tuya", alcancavel: $0.online) })
        }
    }

    // MARK: Conexão: nuvem e rede local

    private var conexaoAnterior: [String: String] = [:]
    private let chaveHistorico = "tuya.historicoConexaoPorLampada"
    private var idDoComando = ""

    /// Registros "id<TAB>linha" de todas as lâmpadas; cada tela mostra só os da lâmpada dela.
    private var registros: [String] { UserDefaults.standard.stringArray(forKey: chaveHistorico) ?? [] }

    /// Linhas com a hora de cada mudança de conexão (nuvem e rede local) de uma lâmpada, da mais recente para a mais antiga.
    func historicoConexao(de id: String) -> [String] {
        registros.compactMap { r -> String? in
            let p = r.split(separator: "\t", maxSplits: 1, omittingEmptySubsequences: false)
            return p.count == 2 && String(p[0]) == id ? String(p[1]) : nil
        }.reversed()
    }

    func apagarHistoricoConexao(de id: String) {
        UserDefaults.standard.set(registros.filter { !$0.hasPrefix(id + "\t") }, forKey: chaveHistorico)
        objectWillChange.send()
    }

    private func gravarRegistro(_ id: String, _ texto: String) {
        let f = DateFormatter(); f.dateFormat = "dd/MM HH:mm:ss"
        var r = registros
        r.append("\(id)\t\(f.string(from: Date())) \(texto)")
        if r.count > 300 { r.removeFirst(r.count - 300) }
        UserDefaults.standard.set(r, forKey: chaveHistorico)
    }

    private func anotarConexao(_ lista: [LampadaTuya]) {
        for l in lista {
            let agora = "nuvem \(l.nuvem ? "sim" : "não"), rede local \(l.local ? "sim" : "não")"
            guard let antes = conexaoAnterior[l.id] else { conexaoAnterior[l.id] = agora; if !l.online { gravarRegistro(l.id, "ao abrir o app, \(agora)") }; continue }
            if antes != agora { gravarRegistro(l.id, "era \(antes); agora \(agora)"); conexaoAnterior[l.id] = agora }
        }
    }

    /// Envia comandos pelo melhor caminho: pela rede local quando a lâmpada responde nela (funciona com a nuvem fora do ar) e, se falhar, pelo outro caminho.
    private func publicarComFallback(_ id: String, _ dps: [String: Any], depois: ((Error?) -> Void)? = nil) {
        idDoComando = id
        guard let d = ThingSmartDevice(deviceId: id) else { depois?(nil); return }
        let local = home?.deviceList.first(where: { $0.devId == id })?.isLocalOnline ?? false
        let pelaRede: (@escaping (Error?) -> Void) -> Void = { fim in
            d.publishDps(dps, communicationTypes: [NSNumber(value: 0)], success: { fim(nil) }, failure: { e in fim(e) })
        }
        let padrao: (@escaping (Error?) -> Void) -> Void = { fim in
            d.publishDps(dps, success: { fim(nil) }, failure: { e in fim(e) })
        }
        let (primeiro, segundo) = local ? (pelaRede, padrao) : (padrao, pelaRede)
        let nomes = local ? ("rede local", "nuvem") : ("nuvem", "rede local")
        primeiro { e1 in
            if e1 == nil { depois?(nil); return }
            segundo { e2 in
                if let e2 { self.detalheDaFalha = "\(nomes.0): \(self.erro(e1)). \(nomes.1): \(self.erro(e2))." }
                depois?(e2)
            }
        }
    }

    /// O que cada caminho respondeu no último comando que falhou; aparece no aviso e no histórico de conexão.
    private var detalheDaFalha = ""

    private func opcoes(_ m: ThingSmartDeviceModel, _ codigo: String) -> [String] {
        (m.schemaArray?.first(where: { $0.code == codigo })?.property?.range as? [String]) ?? []
    }

    /// Tudo o que a lâmpada informa ao app: modelo, comandos aceitos, faixas e valores atuais. Para diagnóstico.
    func diagnostico(_ l: LampadaTuya) -> [String] {
        guard let m = home?.deviceList.first(where: { $0.devId == l.id }) else { return ["Lâmpada não encontrada na conta."] }
        var linhas = ["Nome: \(m.name ?? "sem nome")", "Produto: \(m.productId ?? "desconhecido")", "Conexão: \(m.isOnline ? "ligada" : "sem conexão")", "Nuvem da Tuya: \(m.isCloudOnline ? "conectada" : "sem conexão")", "Rede local: \(m.isLocalOnline ? "responde" : "não responde")", "Endereço público da conexão (informado pela Tuya): \((m.ip ?? "").isEmpty ? "desconhecido" : m.ip!)"]
        let dps = m.dps ?? [:]
        let modos = opcoes(m, "work_mode")
        linhas.append(modos.isEmpty ? "Modos de funcionamento: não informa" : "Modos de funcionamento: " + modos.joined(separator: ", "))
        linhas.append("Modo música: " + (l.musicaNativa ? "na própria lâmpada, ela escuta o som" : (l.aceitaMusica ? "pelo app, o iPhone escuta o som e envia as cores" : "a lâmpada não informa esse recurso")))
        let suspeitos = (m.schemaArray ?? []).filter { s in ["mic", "sound", "sens", "music"].contains { (s.code ?? "").lowercased().contains($0) } }.compactMap { $0.code }
        linhas.append(suspeitos.isEmpty ? "Recursos de som ou microfone: nenhum informado" : "Recursos de som ou microfone: " + suspeitos.joined(separator: ", "))
        linhas.append("Comandos que a lâmpada informa, com o valor atual:")
        for s in (m.schemaArray ?? []).sorted(by: { (Int($0.dpId ?? "0") ?? 0) < (Int($1.dpId ?? "0") ?? 0) }) {
            var faixa = ""
            if let p = s.property {
                if let r = p.range as? [String], !r.isEmpty { faixa = ", opções " + r.joined(separator: " ou ") }
                else if p.max > p.min { faixa = ", de \(Int(p.min)) a \(Int(p.max))" }
            }
            let valor = dps[s.dpId ?? ""].map { "\($0)" } ?? "sem valor"
            linhas.append("\(s.code ?? "sem código") (número \(s.dpId ?? "?"), \(s.mode ?? "?")\(faixa)): \(valor)")
        }
        return linhas
    }

    private func dpId(_ m: ThingSmartDeviceModel, _ codigo: String) -> String? {
        m.schemaArray?.first(where: { $0.code == codigo })?.dpId
    }

    private func faixa(_ m: ThingSmartDeviceModel, _ dp: String) -> (min: Double, max: Double)? {
        guard let s = m.schemaArray?.first(where: { $0.dpId == dp }), let p = s.property else { return nil }
        return (p.min, p.max)
    }

    /// O comando antigo de cor (colour_data) é um texto hexadecimal; o novo (colour_data_v2) é um JSON. Em ambos a escala é 0 a 1000.
    private func corEmTextoHexa(_ m: ThingSmartDeviceModel, _ dp: String) -> Bool {
        m.schemaArray?.first(where: { $0.dpId == dp })?.code == "colour_data"
    }

    private func comandarVarios(_ l: LampadaTuya, _ dps: [String: Any]) {
        publicarComFallback(l.id, dps) { [weak self] e in self?.fimDoComando(e) }
    }

    private func fimDoComando(_ e: Error?) {
        if e == nil { atualizarLista(); return }
        gravarRegistro(idDoComando, "comando não entregue. \(detalheDaFalha)")
        avisar("A lâmpada não respondeu nem pela nuvem nem pela rede local. Confira se ela está energizada e no mesmo Wi-Fi do iPhone. \(detalheDaFalha)")
        atualizarLista()
    }

    private func comandar(_ l: LampadaTuya, _ codigos: [String], _ valor: Any) {
        guard let m = home?.deviceList.first(where: { $0.devId == l.id }) else { return }
        guard let dp = codigos.compactMap({ dpId(m, $0) }).first else { aviso = "Este aparelho não aceita esse comando."; return }
        publicarComFallback(l.id, [dp: valor]) { [weak self] e in self?.fimDoComando(e) }
    }

    func ligar(_ l: LampadaTuya, _ ligada: Bool) { comandar(l, ["switch_led", "switch_1"], ligada) }

    func definirBrilho(_ l: LampadaTuya, _ percentual: Int) {
        guard let m = home?.deviceList.first(where: { $0.devId == l.id }),
              let d = dpId(m, "bright_value_v2") ?? dpId(m, "bright_value"), let f = faixa(m, d) else { return }
        let valor = Int(max(f.min, (f.max * Double(percentual) / 100).rounded()))
        comandar(l, ["bright_value_v2", "bright_value"], valor)
    }

    /// Troca para o modo colorido com o matiz e a saturação pedidos, mantendo o brilho atual.
    func definirCor(_ l: LampadaTuya, matiz: Int, saturacao: Int) {
        guard let m = home?.deviceList.first(where: { $0.devId == l.id }),
              let dc = dpId(m, "colour_data_v2") ?? dpId(m, "colour_data") else { aviso = "Este aparelho não aceita cor."; return }
        let h = ((matiz % 360) + 360) % 360
        let s = Int((Double(saturacao) / 100 * 1000).rounded())
        let v = Int((Double(max(l.brilho ?? 100, 10)) / 100 * 1000).rounded())
        let texto = corEmTextoHexa(m, dc) ? String(format: "%04x%04x%04x", h, s, v) : "{\"h\":\(h),\"s\":\(s),\"v\":\(v)}"
        var dps: [String: Any] = [dc: texto]
        if let dm = dpId(m, "work_mode") { dps[dm] = "colour" }
        comandarVarios(l, dps)
    }

    /// Troca para o branco, com a temperatura de 0 (quente) a 100 (fria).
    func definirTemperatura(_ l: LampadaTuya, _ percentual: Int) {
        guard let m = home?.deviceList.first(where: { $0.devId == l.id }),
              let dt = dpId(m, "temp_value_v2") ?? dpId(m, "temp_value"), let f = faixa(m, dt) else { aviso = "Este aparelho não aceita temperatura de branco."; return }
        let valor = Int((f.min + (f.max - f.min) * Double(percentual) / 100).rounded())
        var dps: [String: Any] = [dt: valor]
        if let dm = dpId(m, "work_mode") { dps[dm] = "white" }
        comandarVarios(l, dps)
    }

    // MARK: Ajustes da lâmpada (temporizador, memória ao religar e transição)

    private func dpsDe(_ id: String) -> (m: ThingSmartDeviceModel, dps: [AnyHashable: Any])? {
        guard let m = home?.deviceList.first(where: { $0.devId == id }) else { return nil }
        return (m, m.dps ?? [:])
    }

    private func dpDoTemporizador(_ m: ThingSmartDeviceModel) -> String? { dpId(m, "countdown") ?? dpId(m, "countdown_1") }

    func aceitaTemporizador(_ id: String) -> Bool { dpsDe(id).map { dpDoTemporizador($0.m) != nil } ?? false }
    func aceitaMemoria(_ id: String) -> Bool { dpsDe(id).map { dpId($0.m, "power_memory") != nil } ?? false }
    func aceitaTransicao(_ id: String) -> Bool { dpsDe(id).map { dpId($0.m, "switch_gradient") != nil } ?? false }

    /// Segundos que faltam para a lâmpada desligar sozinha (0 quando não há temporizador).
    func temporizador(_ id: String) -> Int {
        guard let (m, dps) = dpsDe(id), let d = dpDoTemporizador(m) else { return 0 }
        return (dps[d] as? Int) ?? 0
    }

    func definirTemporizador(_ id: String, segundos: Int) {
        guard let (m, _) = dpsDe(id), let d = dpDoTemporizador(m) else { aviso = "Este aparelho não aceita temporizador."; return }
        let f = faixa(m, d)
        let v = Int(min(max(Double(segundos), f?.min ?? 0), f?.max ?? 86400))
        publicar(id, [d: v])
    }

    /// Como a lâmpada volta quando a energia retorna: 0 padrão de fábrica, 1 último estado, 2 personalizado.
    func memoriaAoReligar(_ id: String) -> Int? {
        guard let (m, dps) = dpsDe(id), let d = dpId(m, "power_memory"), let t = dps[d] as? String, t.count >= 4 else { return nil }
        return Int(t.dropFirst(2).prefix(2), radix: 16)
    }

    func definirMemoria(_ id: String, modo: Int) {
        guard let (m, dps) = dpsDe(id), let d = dpId(m, "power_memory") else { aviso = "Este aparelho não aceita essa opção."; return }
        let atual = (dps[d] as? String) ?? ""
        // Mantém a versão e os valores atuais; troca só o modo (segundo byte).
        let resto = atual.count >= 24 ? String(atual.dropFirst(4)) : String(format: "%04x%04x%04x%04x%04x", 0, 1000, 1000, 1000, 1000)
        publicar(id, [d: String(format: "00%02x", modo) + resto])
    }

    /// Tempo, em milissegundos, de acender e apagar aos poucos (0 quando é de uma vez).
    func transicaoMs(_ id: String) -> Int? {
        guard let (m, dps) = dpsDe(id), let d = dpId(m, "switch_gradient"), let t = dps[d] as? String, t.count >= 14 else { return nil }
        return Int(t.dropFirst(2).prefix(6), radix: 16)
    }

    func definirTransicao(_ id: String, ms: Int) {
        guard let (m, _) = dpsDe(id), let d = dpId(m, "switch_gradient") else { aviso = "Este aparelho não aceita essa opção."; return }
        let v = max(0, min(60000, ms))
        publicar(id, [d: String(format: "00%06x%06x", v, v)])
    }

    private func publicar(_ id: String, _ dps: [String: Any]) {
        publicarComFallback(id, dps) { [weak self] e in self?.fimDoComando(e) }
    }

    // MARK: Dormir e acordar (rotinas da própria lâmpada)

    enum TipoDeRotina: String {
        case dormir = "sleep_mode", acordar = "wakeup_mode"
    }

    struct RotinaDaLampada: Equatable {
        var ativa = false
        /// Bits dos dias da semana: domingo é o bit 0 e sábado o bit 6; zero é uma vez só.
        var dias = 0x7f
        var hora = 23
        var minuto = 0
        /// Duração da mudança gradual, em passos de 5 minutos (1 a 24).
        var passos = 6
    }

    func aceitaRotina(_ id: String, _ tipo: TipoDeRotina) -> Bool { dpsDe(id).map { dpId($0.m, tipo.rawValue) != nil } ?? false }

    func rotina(_ id: String, _ tipo: TipoDeRotina) -> RotinaDaLampada {
        var r = RotinaDaLampada()
        if tipo == .acordar { r.hora = 7 }
        guard let (m, dps) = dpsDe(id), let d = dpId(m, tipo.rawValue), let t = dps[d] as? String, t.count >= 28 else { return r }
        let b = stride(from: 0, to: t.count - 1, by: 2).compactMap { i -> Int? in
            let a = t.index(t.startIndex, offsetBy: i)
            return Int(t[a..<t.index(a, offsetBy: 2)], radix: 16)
        }
        guard b.count >= 8, b[1] >= 1 else { return r }
        r.ativa = b[2] == 1
        r.dias = b[3]
        r.passos = min(max(b[4], 1), 24)
        r.hora = min(b[5], 23)
        r.minuto = min(b[6], 59)
        return r
    }

    /// Grava uma rotina: versão, um nó de tarefa, ativação, dias, passos, hora, minuto, cor e tempo final.
    func definirRotina(_ id: String, _ tipo: TipoDeRotina, _ r: RotinaDaLampada) {
        guard let (m, _) = dpsDe(id), let d = dpId(m, tipo.rawValue) else { aviso = "Este aparelho não aceita essa rotina."; return }
        let brilho = tipo == .dormir ? 20 : 100
        let temperatura = tipo == .dormir ? 0 : 50
        let bytes: [Int] = [0, 1, r.ativa ? 1 : 0, r.dias, r.passos, r.hora, r.minuto, 0, 0, 0, 0, brilho, temperatura, 0]
        publicar(id, [d: bytes.map { String(format: "%02x", $0) }.joined()])
    }

    // MARK: Cenas (scene_data)

    /// Uma cor de cena: matiz 0 a 360, saturação, brilho, brilho do branco e temperatura (0 a 1000).
    struct UnidadeDeCena {
        var h: Int, s: Int, v: Int, b: Int = 0, t: Int = 0
    }

    struct CenaDaLampada: Identifiable {
        var id: Int
        var nome: String
        /// 0 estático, 1 salto, 2 gradual.
        var modo: Int
        var unidades: [UnidadeDeCena]
        var descricao = ""
    }

    static let cenas: [CenaDaLampada] = [
        CenaDaLampada(id: 1, nome: "Pôr do sol", modo: 2, unidades: [UnidadeDeCena(h: 20, s: 1000, v: 800), UnidadeDeCena(h: 340, s: 800, v: 600), UnidadeDeCena(h: 280, s: 700, v: 400)], descricao: "do laranja ao rosa e ao roxo, devagar"),
        CenaDaLampada(id: 2, nome: "Oceano", modo: 2, unidades: [UnidadeDeCena(h: 200, s: 1000, v: 700), UnidadeDeCena(h: 180, s: 900, v: 500), UnidadeDeCena(h: 230, s: 1000, v: 600)], descricao: "azuis e verdes-água que se misturam"),
        CenaDaLampada(id: 3, nome: "Respiração", modo: 2, unidades: [UnidadeDeCena(h: 0, s: 0, v: 0, b: 900, t: 100), UnidadeDeCena(h: 0, s: 0, v: 0, b: 150, t: 100)], descricao: "o branco sobe e desce, como quem respira"),
        CenaDaLampada(id: 4, nome: "Aurora", modo: 2, unidades: [UnidadeDeCena(h: 140, s: 900, v: 700), UnidadeDeCena(h: 180, s: 800, v: 700), UnidadeDeCena(h: 270, s: 800, v: 600)], descricao: "verdes, azuis e roxos suaves"),
        CenaDaLampada(id: 5, nome: "Festa", modo: 1, unidades: [UnidadeDeCena(h: 0, s: 1000, v: 1000), UnidadeDeCena(h: 120, s: 1000, v: 1000), UnidadeDeCena(h: 240, s: 1000, v: 1000), UnidadeDeCena(h: 300, s: 1000, v: 1000)], descricao: "vermelho, verde, azul e rosa trocando rápido")
    ]

    func aceitaCenas(_ id: String) -> Bool { dpsDe(id).map { dpId($0.m, "scene_data") != nil } ?? false }

    /// Texto do DP: número da cena e, para cada cor, intervalo, duração, modo e matiz, saturação, brilho, branco e temperatura.
    static func textoDaCena(_ c: CenaDaLampada) -> String {
        var t = String(format: "%02x", c.id)
        for u in c.unidades {
            t += String(format: "%02x%02x%02x%04x%04x%04x%04x%04x", 10, 10, c.modo, u.h, u.s, u.v, u.b, u.t)
        }
        return t
    }

    /// Sai do efeito e volta à luz branca normal.
    func pararEfeito(_ id: String) {
        guard let (m, _) = dpsDe(id), let dm = dpId(m, "work_mode") else { return }
        publicar(id, [dm: "white"])
    }

    func aplicarCena(_ id: String, _ c: CenaDaLampada) {
        guard let (m, _) = dpsDe(id), let ds = dpId(m, "scene_data") else { aviso = "Este aparelho não aceita cenas."; return }
        var dps: [String: Any] = [ds: Tuya.textoDaCena(c)]
        if let dm = dpId(m, "work_mode") { dps[dm] = "scene" }
        publicar(id, dps)
    }

    // MARK: Ritmo do dia e ciclo (programações da própria lâmpada)

    /// Um horário do ritmo: a luz branca passa a ter este brilho e esta temperatura (0 a 100 por cento).
    struct NoDeRitmo: Identifiable, Equatable {
        var id = UUID()
        var hora = 7
        var minuto = 0
        var brilho = 100
        var temperatura = 50
    }

    struct RitmoDaLampada: Equatable {
        var ativo = false
        var dias = 0x7f
        var nos: [NoDeRitmo] = []
    }

    struct CicloDaLampada: Equatable {
        var ativo = false
        var dias = 0
        var inicio = 18 * 60
        var fim = 22 * 60
        /// Minutos acesa e minutos apagada em cada volta.
        var acesaMin = 5
        var apagadaMin = 5
        var brilho = 60
        var temperatura = 50
    }

    func aceitaRitmo(_ id: String) -> Bool { aceitaComando(id, "rhythm_mode") }
    func aceitaCiclo(_ id: String) -> Bool { aceitaComando(id, "cycle_timing") }

    private func bytesDoDP(_ id: String, _ codigo: String) -> [Int]? {
        guard let (m, dps) = dpsDe(id), let d = dpId(m, codigo), let t = dps[d] as? String else { return nil }
        return stride(from: 0, to: t.count - 1, by: 2).compactMap { i -> Int? in
            let a = t.index(t.startIndex, offsetBy: i)
            return Int(t[a..<t.index(a, offsetBy: 2)], radix: 16)
        }
    }

    private static func texto(_ bytes: [Int]) -> String { bytes.map { String(format: "%02x", $0) }.joined() }

    private static func aproximar(_ valor: Int, _ passo: Int, _ minimo: Int, _ maximo: Int) -> Int {
        min(max(Int((Double(valor) / Double(passo)).rounded()) * passo, minimo), maximo)
    }

    func ritmo(_ id: String) -> RitmoDaLampada {
        var r = RitmoDaLampada()
        guard let b = bytesDoDP(id, "rhythm_mode"), b.count >= 5, b[0] == 0 else { return r }
        r.ativo = b[1] == 1
        r.dias = b[3]
        for i in 0..<min(b[4], 8) {
            let o = 5 + i * 9
            guard o + 9 <= b.count, b[o] == 1 else { break }
            r.nos.append(NoDeRitmo(hora: min(b[o + 1], 23), minuto: min(b[o + 2], 59),
                                   brilho: Tuya.aproximar(b[o + 7], 10, 10, 100), temperatura: Tuya.aproximar(b[o + 8], 25, 0, 100)))
        }
        return r
    }

    /// Cabeçalho (versão, ativo, modo, dias, quantidade) e, para cada horário, ligado, hora, minuto, matiz, saturação, brilho da cor, brilho do branco e temperatura.
    func definirRitmo(_ id: String, _ r: RitmoDaLampada) {
        guard let (m, _) = dpsDe(id), let d = dpId(m, "rhythm_mode") else { aviso = "Este aparelho não aceita o ritmo do dia."; return }
        let nos = Array(r.nos.prefix(8))
        guard !nos.isEmpty else { publicar(id, [d: Tuya.texto([0, 0, 0, 0, 0])]); return }
        var bytes = [0, r.ativo ? 1 : 0, 0, r.dias, nos.count]
        for n in nos { bytes += [1, n.hora, n.minuto, 0, 0, 0, 0, n.brilho, n.temperatura] }
        publicar(id, [d: Tuya.texto(bytes)])
    }

    func ciclo(_ id: String) -> CicloDaLampada {
        var c = CicloDaLampada()
        guard let b = bytesDoDP(id, "cycle_timing"), b.count >= 18, b[0] == 0, b[1] == 16 else { return c }
        c.ativo = b[2] & 1 == 1
        c.dias = b[3]
        c.inicio = min((b[4] << 8) | b[5], 1439)
        c.fim = min((b[6] << 8) | b[7], 1439)
        c.acesaMin = max((b[8] << 8) | b[9], 1)
        c.apagadaMin = max((b[10] << 8) | b[11], 1)
        c.brilho = Tuya.aproximar(b[16], 10, 10, 100)
        c.temperatura = Tuya.aproximar(b[17], 25, 0, 100)
        return c
    }

    /// Versão, tamanho do nó e o nó: chave, dias, início, fim, tempo acesa, tempo apagada, matiz, saturação, brilho da cor, brilho do branco e temperatura.
    func definirCiclo(_ id: String, _ c: CicloDaLampada) {
        guard let (m, _) = dpsDe(id), let d = dpId(m, "cycle_timing") else { aviso = "Este aparelho não aceita o ciclo."; return }
        func dois(_ n: Int) -> [Int] { [(n >> 8) & 0xff, n & 0xff] }
        let bytes = [0, 16, c.ativo ? 1 : 0, c.dias] + dois(c.inicio) + dois(c.fim) + dois(c.acesaMin) + dois(c.apagadaMin) + [0, 0, 0, 0, c.brilho, c.temperatura]
        publicar(id, [d: Tuya.texto(bytes)])
    }

    // MARK: Testes de modos sem formato confirmado

    /// Valores atuais por código de comando, para comparar antes e depois de um teste.

    /// Número, direção e tipo do comando, como a lâmpada informa.
    func descricaoDoComando(_ id: String, _ codigo: String) -> String {
        guard let (m, _) = dpsDe(id), let s = m.schemaArray?.first(where: { $0.code == codigo }) else { return "a lâmpada não informa esse comando" }
        var partes = ["número \(s.dpId ?? "?")", s.mode ?? "?"]
        let nome = NSSelectorFromString("type")
        if s.responds(to: nome), let t = s.value(forKey: "type") { partes.append("tipo \(t)") }
        if let p = s.property as? NSObject, p.responds(to: nome), let t = p.value(forKey: "type") { partes.append("propriedade \(t)") }
        return partes.joined(separator: ", ")
    }

    func aceitaComando(_ id: String, _ codigo: String) -> Bool { dpsDe(id).map { dpId($0.m, codigo) != nil } ?? false }

    func renomear(_ l: LampadaTuya, _ nome: String) {
        let novo = nome.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !novo.isEmpty else { aviso = "Digite um nome para a lâmpada."; return }
        ThingSmartDevice(deviceId: l.id)?.updateName(novo, success: { [weak self] in
            self?.home?.syncHomeDeviceList(success: { self?.atualizarLista() }, failure: { _ in self?.atualizarLista() })
        }, failure: { [weak self] e in
            DispatchQueue.main.async { self?.aviso = self?.erro(e) ?? "" }
        })
    }

    /// Envia um quadro do modo música: cor (matiz 0 a 360) e intensidade (0 a 100).
    func enviarMusica(_ id: String, matiz: Int, intensidade: Int) {
        guard let m = home?.deviceList.first(where: { $0.devId == id }), let dm = dpId(m, "music_data") else { return }
        let v = max(20, min(1000, intensidade * 10))
        let texto = String(format: "0%04x%04x%04x%04x%04x", matiz % 360, 1000, v, 0, 0)
        publicarComFallback(id, [dm: texto])
    }

    func modoMusica(_ l: LampadaTuya, _ ativo: Bool) {
        guard let m = home?.deviceList.first(where: { $0.devId == l.id }), let dw = dpId(m, "work_mode") else { return }
        comandarVarios(l, [dw: ativo ? "music" : ((l.modo == "colour" && l.aceitaCor) ? "colour" : "white")])
    }

    func ligarTodas(_ ligada: Bool) {
        for l in lampadas where l.online && l.ligada != nil && l.ligada != ligada { ligar(l, ligada) }
    }

    func remover(_ l: LampadaTuya) {
        ThingSmartDevice(deviceId: l.id)?.remove({ [weak self] in
            self?.home?.syncHomeDeviceList(success: { self?.atualizarLista() }, failure: { _ in })
        }, failure: { [weak self] e in
            DispatchQueue.main.async { self?.aviso = self?.erro(e) ?? "" }
        })
    }

    // MARK: Pareamento (Wi-Fi 2,4 GHz, modo EZ)

    /// Rede e senha usadas no pareamento em andamento: só vão para o Keychain depois que uma lâmpada é encontrada com elas.
    private var redePendente: (String, String)?
    private var vigia: Timer?

    private var bluetoothAtivo = false
    private var bluetoothEmPareamento = false

    private func encerrarPareamento() {
        vigia?.invalidate(); vigia = nil
        ativador?.stopConfigWiFi(); ativador = nil
        if bluetoothAtivo {
            ThingSmartBLEManager.sharedInstance().stopListening(true)
            ThingSmartBLEWifiActivator.sharedInstance().stopDiscover()
        }
        bluetoothAtivo = false; bluetoothEmPareamento = false
        pareando = false
    }

    private func reiniciarVigiaDoBluetooth(_ segundos: TimeInterval) {
        vigia?.invalidate()
        vigia = Timer.scheduledTimer(withTimeInterval: segundos, repeats: false) { [weak self] _ in
            DispatchQueue.main.async { self?.fimDoTempoDoBluetooth() }
        }
    }

    private func fimDoTempoDoBluetooth() {
        guard pareando else { return }
        do {
            let enviando = self.bluetoothEmPareamento
            let seg = Int(Date().timeIntervalSince(self.inicioDoBluetooth))
            let etapa = self.etapaDoBluetooth
            let lampada = self.descricaoDaLampadaBLE
            self.encerrarPareamento()
            self.home?.syncHomeDeviceList(success: { self.atualizarLista() }, failure: { _ in })
            if enviando {
                self.statusPareamento = "A lâmpada foi encontrada e a rede foi enviada, mas ela não confirmou a conexão em \(seg) segundos (\(etapa.isEmpty ? "sem etapa informada" : etapa); \(lampada)). Se a lâmpada parou de piscar, ela pode ter entrado na rede: confira a aba Lâmpadas. Se continua piscando, ela não conseguiu entrar no Wi-Fi: confira o nome e a senha da rede de 2,4 GHz e se o roteador aceita aparelhos novos (sem filtro de endereço e com WPA2)."
                UIAccessibility.post(notification: .announcement, argument: self.statusPareamento)
                return
            }
            let ativas = self.vistasPorBluetooth.values.filter { $0 }.count
            let vistas = self.vistasPorBluetooth.count
            let visto = vistas == 0 ? "Nenhum aparelho Tuya foi visto por Bluetooth." : "Foram vistos \(vistas) aparelhos Tuya por Bluetooth, \(ativas) já ativados (se a lâmpada já foi ativada, ela aparece na aba Lâmpadas ou precisa ser reiniciada: ligue e desligue três vezes até piscar)."
            self.statusPareamento = "A busca por Bluetooth terminou sem encontrar uma lâmpada para parear. \(visto) Confirme que o Bluetooth do iPhone está ligado e que o Jackbridge tem permissão, que a lâmpada pisca e que não está ligada a outro app; depois tente de novo."
            UIAccessibility.post(notification: .announcement, argument: self.statusPareamento)
        }
    }

    /// Pareamento por Bluetooth: o iPhone encontra a lâmpada que ainda não foi configurada e entrega a ela a rede Wi-Fi da casa.
    func parearPorBluetooth(rede: String, senha: String) {
        guard let casaId = home?.homeId else { statusPareamento = "A casa da conta ainda não carregou."; return }
        redePendente = (rede, senha)
        pareando = true; statusPareamento = "Procurando a lâmpada por Bluetooth. Mantenha-a acesa, piscando, perto do iPhone."
        reiniciarVigiaDoBluetooth(120)
        casaDoBluetooth = casaId
        vistasPorBluetooth = [:]
        bluetoothAtivo = true
        let g = ThingSmartBLEManager.sharedInstance()
        g.delegate = self
        g.startListening(true)
    }

    private var casaDoBluetooth: Int64 = 0
    /// Última etapa e erro informados pela lâmpada durante o pareamento por Bluetooth (para dizer onde falhou).
    private var etapaDoBluetooth = ""
    private var inicioDoBluetooth = Date()
    private var descricaoDaLampadaBLE = ""

    func bleWifiActivator(_ activator: ThingSmartBLEWifiActivator, didReceiveConfigMiddleStateModel configState: ThingBLEConfigStateModel) {
        DispatchQueue.main.async { self.etapaDoBluetooth = "etapa \(configState.configStage), situação \(configState.status)" }
    }

    func bleWifiActivator(_ activator: ThingSmartBLEWifiActivator, notConfigStateWithError error: Error) {
        DispatchQueue.main.async {
            self.etapaDoBluetooth = "a lâmpada não está em modo de pareamento (\((error as NSError).code))"
        }
    }

    /// Lâmpadas vistas por Bluetooth na busca (uuid -> já ativada?), para explicar o resultado quando nenhuma serve.
    private var vistasPorBluetooth: [String: Bool] = [:]

    func didDiscoveryDevice(withDeviceInfo deviceInfo: ThingBLEAdvModel) {
        DispatchQueue.main.async {
            if self.pareando, self.bluetoothAtivo, let u = deviceInfo.uuid { self.vistasPorBluetooth[u] = deviceInfo.isActive }
            guard self.pareando, self.bluetoothAtivo, !self.bluetoothEmPareamento, !deviceInfo.isActive,
                  let r = self.redePendente, let uuid = deviceInfo.uuid, let pid = deviceInfo.productId else { return }
            self.bluetoothEmPareamento = true
            self.etapaDoBluetooth = ""
            self.inicioDoBluetooth = Date()
            self.descricaoDaLampadaBLE = "tipo \(deviceInfo.bleType.rawValue), produto \(pid), 5 GHz \(deviceInfo.isSupport5G ? "sim" : "não")"
            self.statusPareamento = "Lâmpada encontrada por Bluetooth. Entregando a rede Wi-Fi a ela."
            UIAccessibility.post(notification: .announcement, argument: self.statusPareamento)
            // A escuta continua durante o envio da rede: parar e limpar o cache apagaria os anúncios de que o SDK precisa para falar com a lâmpada.
            self.reiniciarVigiaDoBluetooth(110)
            self.configurarPorBluetooth(uuid: uuid, productId: pid, rede: r, plugPlay: false)
        }
    }

    /// Entrega a rede à lâmpada. Lâmpadas do tipo "Wi-Fi com plug and play" podem recusar a chamada comum de imediato:
    /// nesse caso o app tenta uma vez a chamada de plug and play, antes de desistir.
    private func configurarPorBluetooth(uuid: String, productId: String, rede r: (String, String), plugPlay: Bool) {
        let a = ThingSmartBLEWifiActivator.sharedInstance()
        a.bleWifiDelegate = self
        let falhou: () -> Void = {
            DispatchQueue.main.async {
                guard self.pareando else { return }
                let seg = Int(Date().timeIntervalSince(self.inicioDoBluetooth))
                if !plugPlay && seg < 3 {
                    self.etapaDoBluetooth = ""
                    self.configurarPorBluetooth(uuid: uuid, productId: productId, rede: r, plugPlay: true)
                    return
                }
                self.encerrarPareamento()
                let motivo = (self.etapaDoBluetooth.isEmpty ? "A lâmpada não respondeu" : "Parou na \(self.etapaDoBluetooth)") + " após \(seg) segundos (\(self.descricaoDaLampadaBLE), modo \(plugPlay ? "plug and play" : "comum"))."
                self.statusPareamento = "Não foi possível entregar a rede à lâmpada por Bluetooth. \(motivo) Aproxime o iPhone da lâmpada, confirme a rede de 2,4 GHz e tente de novo."
                UIAccessibility.post(notification: .announcement, argument: self.statusPareamento)
            }
        }
        if plugPlay {
            a.startConfigBLEWifiDevice(withUUID: uuid, homeId: casaDoBluetooth, productId: productId, ssid: r.0, password: r.1, bleActive: true, timeout: 100, success: {}, failure: falhou)
        } else {
            a.startConfigBLEWifiDevice(withUUID: uuid, homeId: casaDoBluetooth, productId: productId, ssid: r.0, password: r.1, timeout: 100, success: {}, failure: falhou)
        }
    }

    func getBleWifiActivatorToken(_ success: @escaping ThingSuccessString, failure: @escaping ThingFailureError) {
        ThingSmartActivator.sharedInstance()?.getTokenWithHomeId(casaDoBluetooth, success: success, failure: failure)
    }

    func bleWifiActivator(_ activator: ThingSmartBLEWifiActivator, didReceiveBLEWifiPlugPlayDevice deviceModel: ThingSmartDeviceModel?, error: Error?) {
        DispatchQueue.main.async {
            if let m = deviceModel {
                self.etapaDoBluetooth = "plug and play ativado em \(m.name ?? "a lâmpada")"
                self.home?.syncHomeDeviceList(success: { self.atualizarLista() }, failure: { _ in })
            } else if let e = error {
                self.etapaDoBluetooth = "plug and play recusado (código \((e as NSError).code))"
            }
        }
    }

    func bleWifiActivator(_ activator: ThingSmartBLEWifiActivator, didReceiveBLEWifiConfigDevice deviceModel: ThingSmartDeviceModel?, error: Error?) {
        DispatchQueue.main.async {
            self.encerrarPareamento()
            if let m = deviceModel {
                if let r = self.redePendente { Cofre.gravar("wifi.rede", r.0); Cofre.gravar("wifi.senha", r.1) }
                self.statusPareamento = "Lâmpada \(m.name ?? "") adicionada."
                self.home?.syncHomeDeviceList(success: { self.atualizarLista() }, failure: { _ in })
                self.pareadas += 1
                self.acompanharLampadaNova()
            } else {
                let detalhe = error.map { "\(self.erro($0)) (código \(($0 as NSError).code))" } ?? "Confirme a rede de 2,4 GHz e a senha e tente de novo."
                self.statusPareamento = "Não foi possível concluir o pareamento. " + detalhe + (self.etapaDoBluetooth.isEmpty ? "" : " Última informação: \(self.etapaDoBluetooth).")
            }
            UIAccessibility.post(notification: .announcement, argument: self.statusPareamento)
        }
    }

    /// Modo EZ: a lâmpada pisca rápido e recebe a rede por difusão (o iOS exige uma autorização especial da Apple para isso).
    /// Modo AP: a lâmpada pisca devagar e cria uma rede própria, à qual o iPhone se junta só durante o pareamento.
    func parear(rede: String, senha: String, pontoDeAcesso: Bool = true) {
        guard let casaId = home?.homeId else { statusPareamento = "A casa da conta ainda não carregou."; return }
        redePendente = (rede, senha)
        pareando = true; statusPareamento = "Preparando o pareamento."
        vigia?.invalidate()
        // Se o SDK não responder, a busca termina sozinha depois de 2 minutos, com a explicação do que conferir.
        vigia = Timer.scheduledTimer(withTimeInterval: 120, repeats: false) { [weak self] _ in
            DispatchQueue.main.async {
                guard let self, self.pareando else { return }
                self.encerrarPareamento()
                self.statusPareamento = "A busca terminou sem encontrar a lâmpada. Confirme que ela pisca devagar, que não está ligada a outro app e que a rede é de 2,4 GHz; depois toque em Procurar lâmpada de novo."
                UIAccessibility.post(notification: .announcement, argument: self.statusPareamento)
            }
        }
        ThingSmartActivator.sharedInstance()?.getTokenWithHomeId(casaId, success: { [weak self] token in
            guard let self else { return }
            DispatchQueue.main.async {
                self.statusPareamento = "Procurando a lâmpada. Mantenha-a acesa piscando rápido e perto do roteador."
                let a = ThingSmartActivator()
                a.delegate = self
                self.ativador = a
                guard pontoDeAcesso else {
                    a.startConfigWiFi(.EZ, ssid: rede, password: senha, token: token ?? "", timeout: 100)
                    return
                }
                self.statusPareamento = "Conectando o iPhone à rede da lâmpada. Aceite o pedido do iPhone para entrar na rede SmartLife."
                let cfg = NEHotspotConfiguration(ssidPrefix: "SmartLife-")
                cfg.joinOnce = true
                NEHotspotConfigurationManager.shared.apply(cfg) { [weak self] erro in
                    DispatchQueue.main.async {
                        guard let self, self.pareando else { return }
                        if let e = erro as NSError?, e.code != NEHotspotConfigurationError.alreadyAssociated.rawValue {
                            self.encerrarPareamento()
                            self.statusPareamento = "Não foi possível entrar na rede da lâmpada. Confirme que ela pisca devagar (uma vez a cada 2 segundos) e tente de novo, ou entre na rede SmartLife nos Ajustes do iPhone e toque em Procurar lâmpada."
                            UIAccessibility.post(notification: .announcement, argument: self.statusPareamento)
                            return
                        }
                        self.statusPareamento = "Procurando a lâmpada. Mantenha-a acesa piscando devagar e perto do iPhone."
                        a.startConfigWiFi(.AP, ssid: rede, password: senha, token: token ?? "", timeout: 100)
                    }
                }
            }
        }, failure: { [weak self] e in
            DispatchQueue.main.async { self?.encerrarPareamento(); self?.statusPareamento = self?.erro(e) ?? "" }
        })
    }

    func cancelarPareamento() {
        encerrarPareamento()
        statusPareamento = "Pareamento cancelado."
    }

    func activator(_ activator: ThingSmartActivator, didReceiveDevice deviceModel: ThingSmartDeviceModel?, error: Error?) {
        DispatchQueue.main.async {
            self.encerrarPareamento()
            activator.stopConfigWiFi()
            if let m = deviceModel {
                if let r = self.redePendente { Cofre.gravar("wifi.rede", r.0); Cofre.gravar("wifi.senha", r.1) }
                self.statusPareamento = "Lâmpada \(m.name ?? "") adicionada."
                self.home?.syncHomeDeviceList(success: { self.atualizarLista() }, failure: { _ in })
                self.pareadas += 1
                self.acompanharLampadaNova()
            } else {
                self.statusPareamento = "Não encontramos a lâmpada. Confirme a rede de 2,4 GHz, a senha e se a lâmpada pisca devagar."
            }
        }
    }

    // MARK: Atualizações em tempo real

    func home(_ home: ThingSmartHome, device: ThingSmartDeviceModel, dpsUpdate dps: [AnyHashable: Any]) { atualizarLista() }
    func home(_ home: ThingSmartHome, deviceInfoUpdate device: ThingSmartDeviceModel) { atualizarLista() }
    func home(_ home: ThingSmartHome, didAddDeivice device: ThingSmartDeviceModel) { atualizarLista() }
    func home(_ home: ThingSmartHome, didRemoveDeivice devId: String) { atualizarLista() }
}

typealias Long = Int64

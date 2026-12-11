import SwiftUI
import CoreBluetooth
import Network

/// Aparelho percebido pelo iPhone ao redor, por Bluetooth ou pela rede Wi-Fi da casa.
struct AparelhoAchado: Identifiable, Equatable {
    enum Via: String { case rede = "Rede Wi-Fi", bluetooth = "Bluetooth", semNome = "Bluetooth sem nome" }
    let id: String
    var nome: String
    var tipo: String
    var via: Via
    var situacao: String
    var proximidade: String?
}

/// Procura, por 15 segundos, o que o iPhone consegue detectar na casa: serviços anunciados na rede Wi-Fi (Apple Casa, Matter,
/// Google Cast, AirPlay, televisões Samsung e outros), aparelhos que respondem por multicast (Tuya, Yeelight, pontes e outros), aparelhos Xiaomi que respondem na rede e anúncios de Bluetooth.
/// Só lê o que os aparelhos anunciam; nada é guardado nem enviado.
final class Descoberta: NSObject, ObservableObject, CBCentralManagerDelegate {
    @Published private(set) var achados: [AparelhoAchado] = []
    @Published private(set) var procurando = false
    @Published private(set) var concluiu = false
    @Published private(set) var bluetoothNegado = false
    @Published private(set) var semNome = 0

    static let tiposDeRede: [(servico: String, tipo: String, situacao: String)] = [
        ("_hap._tcp", "Acessório HomeKit", "Está na rede; o Jackbridge só o controla se ele estiver na sua Apple Casa."),
        ("_matter._tcp", "Aparelho Matter", "Está na rede; o Jackbridge só o controla se ele estiver na sua Apple Casa."),
        ("_matterc._udp", "Aparelho Matter para parear", "Pode ser pareado pelo botão Adicionar, na aba Outros."),
        ("_googlecast._tcp", "Aparelho Google Cast (televisão, caixa de som ou lâmpada)", "Está na rede; o Jackbridge só o controla se a conta do Google Home estiver conectada."),
        ("_samsungmsf._tcp", "Televisão Samsung", "TV_SAMSUNG"),
        ("_airplay._tcp", "Aparelho AirPlay (televisão ou caixa de som)", "O Jackbridge ainda não o controla."),
        ("_spotify-connect._tcp", "Caixa de som com Spotify Connect", "O Jackbridge ainda não a controla."),
        ("_hue._tcp", "Ponte Philips Hue", "O Jackbridge ainda não a controla; as lâmpadas dela aparecem pela Apple Casa."),
        ("_ipp._tcp", "Impressora", "Não é um aparelho de casa inteligente."),
    ]

    /// Só afirma que controla o que foi conferido: a TV Samsung conta como controlada apenas se o Jackbridge já estiver pareado com ela.
    static func situacaoVerificada(_ modelo: String) -> String {
        guard modelo == "TV_SAMSUNG" else { return modelo }
        return Cofre.ler("tv.token") != nil
            ? "O Jackbridge já está pareado com uma televisão Samsung (aba Televisão)."
            : "O Jackbridge ainda não está pareado com ela. Para controlar, pareie na aba Televisão; a TV pede uma permissão, que se aceita com o botão OK do controle remoto."
    }

    private static func fabricante(_ dados: Data?, _ servicos: [CBUUID]) -> String {
        let nomes: [UInt16: String] = [0x004C: "Apple", 0x0006: "Microsoft", 0x0075: "Samsung", 0x00E0: "Google", 0x038F: "Xiaomi",
                                       0x07D0: "Tuya", 0x02E5: "Espressif (módulos de aparelhos de casa)", 0x0087: "Garmin", 0x0157: "Huawei"]
        if let d = dados, d.count >= 2 {
            let id = UInt16(d[d.startIndex]) | (UInt16(d[d.startIndex + 1]) << 8)
            var t = nomes[id] ?? String(format: "fabricante código %04X", id)
            if id == 0x004C, d.count >= 3 {
                let sub: [UInt8: String] = [0x10: "iPhone, iPad ou Mac por perto", 0x0C: "Handoff de um aparelho Apple", 0x07: "AirPods ou fone Beats",
                                            0x12: "item localizável da Apple (Buscar)", 0x09: "televisão ou caixa AirPlay", 0x0F: "aparelho Apple por perto",
                                            0x05: "AirDrop", 0x06: "acessório HomeKit", 0x0B: "Apple Watch"]
                if let x = sub[d[d.startIndex + 2]] { t += ", \(x)" }
            }
            return t
        }
        if servicos.contains(CBUUID(string: "FE95")) { return "Xiaomi" }
        if servicos.contains(CBUUID(string: "FD6F")) { return "aviso de exposição (celular)" }
        if servicos.contains(CBUUID(string: "FEF3")) { return "Google" }
        return "fabricante não informado"
    }

    private var central: CBCentralManager?
    private var navegadores: [NWBrowser] = []
    private var ruidoVisto = Set<UUID>()
    private var tarefa: Task<Void, Never>?

    func procurar() {
        guard !procurando else { return }
        achados = []; semNome = 0; concluiu = false; bluetoothNegado = false; ruidoVisto = []
        procurando = true
        UIAccessibility.post(notification: .announcement, argument: "Procurando aparelhos da casa. Leva cerca de 15 segundos.")
        central = CBCentralManager(delegate: self, queue: .main)
        for t in Self.tiposDeRede {
            let b = NWBrowser(for: .bonjour(type: t.servico, domain: nil), using: NWParameters())
            b.browseResultsChangedHandler = { [weak self] resultados, _ in
                DispatchQueue.main.async {
                    for r in resultados {
                        if case let .service(nome, _, _, _) = r.endpoint {
                            self?.acrescentar(AparelhoAchado(id: "rede-\(t.servico)-\(nome)", nome: nome, tipo: t.tipo, via: .rede, situacao: Self.situacaoVerificada(t.situacao), proximidade: nil))
                        }
                    }
                }
            }
            b.start(queue: .main)
            navegadores.append(b)
        }
        Task.detached { [weak self] in
            let outros = Multicast.descobrir()
            await MainActor.run { outros.forEach { self?.acrescentar($0) } }
        }
        tarefa = Task { [weak self] in
            let xiaomi = await Miio.procurar()
            await MainActor.run {
                for a in xiaomi {
                    self?.acrescentar(AparelhoAchado(id: "xiaomi-\(a.ip)", nome: "Aparelho Xiaomi em \(a.ip)", tipo: "Aparelho Xiaomi (aspirador ou similar)", via: .rede, situacao: "Pode ser adicionado na aba Aspiradores, com a conta Xiaomi.", proximidade: nil))
                }
            }
            try? await Task.sleep(nanoseconds: 13_000_000_000)
            await MainActor.run { self?.encerrar() }
        }
    }

    func parar() {
        tarefa?.cancel(); tarefa = nil
        encerrar(anunciar: false)
    }

    private func encerrar(anunciar: Bool = true) {
        navegadores.forEach { $0.cancel() }; navegadores = []
        central?.stopScan(); central = nil
        guard procurando else { return }
        procurando = false; concluiu = true
        if anunciar {
            let n = achados.count
            UIAccessibility.post(notification: .announcement, argument: n == 0 ? "Busca concluída. Nenhum aparelho encontrado." : "Busca concluída. \(n) \(n == 1 ? "aparelho encontrado" : "aparelhos encontrados").")
        }
    }

    private func acrescentar(_ a: AparelhoAchado) {
        if let i = achados.firstIndex(where: { $0.id == a.id }) { achados[i] = a; return }
        achados.append(a)
        achados.sort { ($0.via.rawValue, $0.nome) < ($1.via.rawValue, $1.nome) }
    }

    // MARK: Bluetooth

    func centralManagerDidUpdateState(_ c: CBCentralManager) {
        switch c.state {
        case .poweredOn: c.scanForPeripherals(withServices: nil, options: [CBCentralManagerScanOptionAllowDuplicatesKey: false])
        case .unauthorized: bluetoothNegado = true
        default: break
        }
    }

    func centralManager(_ c: CBCentralManager, didDiscover p: CBPeripheral, advertisementData: [String: Any], rssi RSSI: NSNumber) {
        let nome = (advertisementData[CBAdvertisementDataLocalNameKey] as? String) ?? p.name ?? ""
        let r = RSSI.intValue
        let perto = r > -60 ? "muito perto" : (r > -75 ? "perto" : "longe")
        guard !nome.isEmpty else {
            if ruidoVisto.insert(p.identifier).inserted { semNome += 1 }
            let dados = advertisementData[CBAdvertisementDataManufacturerDataKey] as? Data
            let servicos = (advertisementData[CBAdvertisementDataServiceUUIDsKey] as? [CBUUID]) ?? []
            acrescentar(AparelhoAchado(id: "bt-\(p.identifier.uuidString)", nome: "Aparelho sem nome", tipo: Self.fabricante(dados, servicos), via: .semNome,
                                       situacao: "O Jackbridge não o controla.", proximidade: perto))
            return
        }
        let baixo = nome.lowercased()
        let tipo: String, situacao: String
        if baixo.hasPrefix("tuya") || baixo.contains("smartlife") {
            tipo = "Aparelho Tuya (lâmpada, tomada ou sensor)"
            situacao = "Se estiver piscando e ainda não pareada, pode ser pareada por Bluetooth, na aba Lâmpadas, em Adicionar."
        } else if baixo.contains("samsung") || baixo.hasPrefix("[tv]") {
            tipo = "Televisão Samsung"
            situacao = Self.situacaoVerificada("TV_SAMSUNG")
        } else if baixo.contains("yeelight") || baixo.contains("xiaomi") || baixo.hasPrefix("mi ") || baixo.hasPrefix("lywsd") {
            tipo = "Aparelho Xiaomi"
            situacao = "O Jackbridge ainda não o controla por Bluetooth."
        } else {
            tipo = "Aparelho Bluetooth"
            situacao = "O Jackbridge ainda não o controla."
        }
        acrescentar(AparelhoAchado(id: "bt-\(p.identifier.uuidString)", nome: nome, tipo: tipo, via: .bluetooth, situacao: situacao, proximidade: perto))
    }
}

/// Tela "Procurar aparelhos da casa": o que o iPhone detecta ao redor e o que o Jackbridge faz com cada um.
struct ProcurarAparelhosView: View {
    @StateObject private var d = Descoberta()

    private func secao(_ via: AparelhoAchado.Via) -> [AparelhoAchado] { d.achados.filter { $0.via == via } }

    var body: some View {
        List {
            Section("Procurar") {
                Text("O iPhone ouve, por cerca de 15 segundos, o que os aparelhos da casa anunciam pela rede Wi-Fi e por Bluetooth, e mostra o que o Jackbridge faz com cada um.")
                    .foregroundColor(Cor.suave)
                if d.procurando {
                    HStack { ProgressView(); Text("Procurando aparelhos.").foregroundColor(Cor.texto) }.accessibilityElement(children: .combine)
                } else {
                    Button(d.concluiu ? "Procurar de novo" : "Procurar aparelhos da casa") { d.procurar() }.botaoStudio(.principal)
                }
                if d.bluetoothNegado {
                    Text("Sem permissão de Bluetooth. Permita o acesso em Ajustes do iPhone, Jackbridge, Bluetooth, para ver os aparelhos por Bluetooth.").foregroundColor(Cor.suave)
                }
            }.grupoStudio()
            ForEach([AparelhoAchado.Via.rede, .bluetooth, .semNome], id: \.rawValue) { via in
                let lista = secao(via)
                if !lista.isEmpty {
                    Section(via.rawValue) {
                        ForEach(lista) { a in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(a.nome).foregroundColor(Cor.texto)
                                Text(a.tipo + (a.proximidade.map { ", \($0)" } ?? "")).font(.footnote).foregroundColor(Cor.suave)
                                Text(a.situacao).font(.footnote).foregroundColor(Cor.suave)
                            }.accessibilityElement(children: .combine)
                        }
                    }.grupoStudio()
                }
            }
            if d.concluiu {
                Section {
                    if d.achados.isEmpty { Text("Nenhum aparelho encontrado. Confirme o Wi-Fi e o Bluetooth e procure de novo.").foregroundColor(Cor.suave) }
                    if d.semNome > 0 { Text("Os aparelhos sem nome mostram só o fabricante, quando o anúncio o revela. Os marcados como muito perto costumam ser seus: relógio, fones, celular. Para identificar um, desligue-o e procure de novo.").foregroundColor(Cor.suave) }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Procurar aparelhos")
        .onDisappear { d.parar() }
    }
}

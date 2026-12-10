import SwiftUI

/// Entrada da conta dos aparelhos (criar conta ou entrar).
struct ContaTuyaView: View {
    @EnvironmentObject var tuya: Tuya
    @Environment(\.dismiss) private var fechar
    /// 0 = criar conta, 1 = entrar.
    let modo: Int
    @State private var nome = ""
    @State private var email = ""
    @State private var senha = ""
    @State private var confirmacao = ""
    @State private var codigo = ""

    private var senhaValida: Bool {
        senha.count >= 8 && senha.count <= 20 && senha.contains(where: \.isLetter) && senha.contains(where: \.isNumber)
    }
    private var emailValido: Bool { email.contains("@") && email.contains(".") }

    /// Diz por que o botão de criar conta ainda não está disponível.
    private var pendencia: String? {
        if nome.trimmingCharacters(in: .whitespaces).isEmpty { return "Informe o nome." }
        if !emailValido { return "Informe um e-mail válido." }
        if !tuya.codigoEnviado { return "Envie o código para o e-mail." }
        if codigo.isEmpty { return "Digite o código recebido." }
        if !senhaValida { return "A senha precisa ter de 8 a 20 caracteres, com letras e números." }
        if senha != confirmacao { return "A confirmação não é igual à senha." }
        return nil
    }

    var body: some View {
        List {
            if modo == 0 {
                Section("Seus dados") {
                    TextField("Nome", text: $nome).textContentType(.name)
                    TextField("E-mail", text: $email)
                        .textContentType(.emailAddress).keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button(tuya.codigoEnviado ? "Enviar código de novo" : "Enviar código") { tuya.enviarCodigo(email: email) }
                        .botaoStudio(.secundario).disabled(!emailValido || tuya.ocupado)
                }.grupoStudio()
                Section("Confirmação e senha") {
                    TextField("Código recebido por e-mail", text: $codigo).keyboardType(.numberPad).textContentType(.oneTimeCode)
                    SecureField("Senha", text: $senha).textContentType(.newPassword)
                    SecureField("Confirmar senha", text: $confirmacao).textContentType(.newPassword)
                    Button("Criar conta") { tuya.criarConta(nome: nome, email: email, senha: senha, codigo: codigo) }
                        .botaoStudio(.principal).disabled(pendencia != nil || tuya.ocupado)
                    if let p = pendencia { Text(p).font(.footnote).foregroundColor(Cor.suave) }
                }.grupoStudio()
            } else {
                Section("Entrar") {
                    TextField("E-mail", text: $email)
                        .textContentType(.emailAddress).keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Senha", text: $senha).textContentType(.password)
                    Button("Entrar") { tuya.entrar(email: email, senha: senha) }
                        .botaoStudio(.principal).disabled(!emailValido || senha.isEmpty || tuya.ocupado)
                }.grupoStudio()
            }
            if tuya.ocupado || !tuya.aviso.isEmpty {
                Section {
                    if tuya.ocupado { ProgressView().accessibilityLabel("Aguarde") }
                    if !tuya.aviso.isEmpty { Text(tuya.aviso).foregroundColor(Cor.texto) }
                }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle(modo == 0 ? "Criar conta" : "Entrar")
        .onAppear { tuya.aviso = ""; tuya.codigoEnviado = false }
        .onChange(of: tuya.logado) { entrou in if entrou { fechar() } }
    }
}

/// Escolha entre criar conta e entrar, sem formulário na mesma tela.
struct EscolhaDeContaTuya: View {
    var body: some View {
        NavigationLink("Criar conta") { ContaTuyaView(modo: 0) }
        NavigationLink("Entrar em conta existente") { ContaTuyaView(modo: 1) }
    }
}

/// Rede Wi-Fi usada no pareamento: já mostra a rede em que o iPhone está; só pede a senha. O iOS não permite conferir a senha sem trocar a rede do
/// aparelho, então o app a guarda no Keychain e o pareamento é que confirma se ela está certa.
struct RedeDoPareamentoView: View {
    @Environment(\.dismiss) private var fechar
    @StateObject private var wifi = RedeWifi()
    @State private var outra = false
    @State private var nomeDigitado = ""
    @State private var senha = ""
    @State private var mostrarSenha = false

    private var nome: String { outra ? nomeDigitado : wifi.nome }
    private var podeGuardar: Bool { !nome.trimmingCharacters(in: .whitespaces).isEmpty && !senha.isEmpty }

    var body: some View {
        List {
            Section("Rede") {
                if outra {
                    TextField("Nome da rede", text: $nomeDigitado).autocorrectionDisabled().textInputAutocapitalization(.never)
                    if !wifi.nome.isEmpty { Button("Usar a rede atual: \(wifi.nome)") { outra = false }.botaoStudio(.secundario) }
                } else if !wifi.nome.isEmpty {
                    Text("Rede atual: \(wifi.nome)").foregroundColor(Cor.texto)
                    Button("Usar outra rede") { outra = true }.botaoStudio(.secundario)
                } else {
                    Text(wifi.negada ? "Sem acesso à rede atual. Permita a localização ao Jackbridge nos Ajustes do iPhone ou informe a rede." : "Procurando a rede atual.")
                        .foregroundColor(Cor.suave)
                    Button("Informar outra rede") { outra = true }.botaoStudio(.secundario)
                }
            }.grupoStudio()
            Section("Senha") {
                if mostrarSenha { TextField("Senha da rede", text: $senha).textContentType(.password).textInputAutocapitalization(.never).autocorrectionDisabled() }
                else { SecureField("Senha da rede", text: $senha).textContentType(.password) }
                Toggle("Mostrar a senha", isOn: $mostrarSenha)
                Text("A rede precisa ser de 2,4 GHz. A senha fica guardada só neste iPhone. O iPhone não confirma a senha daqui; se ela estiver errada, o pareamento avisa.")
                    .font(.footnote).foregroundColor(Cor.suave)
                Button("Guardar rede") { guardar() }.botaoStudio(.principal).disabled(!podeGuardar)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Rede Wi-Fi")
        .onAppear {
            wifi.atualizar()
            let guardada = Cofre.ler("wifi.rede") ?? ""
            if !guardada.isEmpty { nomeDigitado = guardada; senha = Cofre.ler("wifi.senha") ?? "" }
        }
    }

    private func guardar() {
        let n = nome.trimmingCharacters(in: .whitespaces)
        Cofre.gravar("wifi.rede", n)
        Cofre.gravar("wifi.senha", senha)
        UIAccessibility.post(notification: .announcement, argument: "Rede \(n) guardada.")
        fechar()
    }
}

/// Parear uma lâmpada nova pela rede Wi-Fi de 2,4 GHz.
struct AdicionarLampadaTuyaView: View {
    @EnvironmentObject var tuya: Tuya
    @Environment(\.fecharAdicao) private var fechar
    @Environment(\.dismiss) private var voltarUm
    @State private var rede = Cofre.ler("wifi.rede") ?? ""
    @State private var senha = Cofre.ler("wifi.senha") ?? ""
    @State private var mostrarSenha = false
    @StateObject private var detector = DetectorDeLuz()

    /// Tom e voz não podem ficar desligados juntos: sem os dois, a câmera não diria nada.
    private func pedirTom() {
        if detector.tomLigado && !detector.vozLigada {
            UIAccessibility.post(notification: .announcement, argument: "Ligue a voz antes de desligar o tom. Os dois não podem ficar desligados ao mesmo tempo.")
            return
        }
        detector.alternarTom()
    }

    private func pedirVoz() {
        if detector.vozLigada && !detector.tomLigado {
            UIAccessibility.post(notification: .announcement, argument: "Ligue o tom antes de desligar a voz. Os dois não podem ficar desligados ao mesmo tempo.")
            return
        }
        detector.alternarVoz()
    }

    var body: some View {
        Group {
            if !tuya.logado {
                List {
                    Section("Conta do Jackbridge") {
                        Text("Para adicionar lâmpadas, crie uma conta ou entre na sua.").foregroundColor(Cor.suave)
                        EscolhaDeContaTuya()
                    }.grupoStudio()
                }
                .temaStudio()
                .navigationTitle("Adicionar lâmpada")
            } else {
                List {
                    Section {
                        Text("Acenda a lâmpada e ligue e desligue o interruptor três vezes seguidas até ela piscar. Para parear por Bluetooth, qualquer piscada serve. Para a rede da lâmpada, repita as três vezes até ela piscar devagar, uma vez a cada 2 segundos. Deixe-a perto do iPhone.")
                            .foregroundColor(Cor.suave)
                    }.grupoStudio()
                    Section {
                        if rede.isEmpty || senha.isEmpty {
                            Text("Defina a rede Wi-Fi de 2,4 GHz que a lâmpada vai usar.").foregroundColor(Cor.suave)
                            NavigationLink("Definir rede") { RedeDoPareamentoView() }
                        } else {
                            Text("Rede: \(rede)").foregroundColor(Cor.texto)
                            Toggle("Mostrar a senha guardada", isOn: $mostrarSenha)
                            if mostrarSenha { Text("Senha: \(senha)").foregroundColor(Cor.texto).textSelection(.enabled) }
                            NavigationLink("Alterar rede") { RedeDoPareamentoView() }
                        }
                    }.grupoStudio()
                    Section {
                        Button(detector.rodando ? "Desligar a câmera" : "Ligar a câmera para ouvir a luz") {
                            if detector.rodando { detector.parar() } else { Task { await detector.iniciar() } }
                        }.botaoStudio(.secundario)
                        if detector.rodando {
                            Text("Aponte a câmera de trás para a lâmpada, a uns 50 centímetros. O app diz: luz apagada, piscando rápido, piscando devagar ou luz acesa. O tom fica mais agudo quanto mais forte a luz.")
                                .foregroundColor(Cor.suave)
                            Text(detector.situacao.rawValue).font(.title3).foregroundColor(Cor.texto)
                                .accessibilityAddTraits(.updatesFrequently)
                            HStack(spacing: 12) {
                                Button(detector.tomLigado ? "Desligar o tom" : "Ligar o tom") { pedirTom() }.botaoStudio(.secundario)
                                Button(detector.vozLigada ? "Desligar a voz" : "Ligar a voz") { pedirVoz() }.botaoStudio(.secundario)
                            }
                        }
                        if detector.semPermissao {
                            Text("Sem permissão da câmera. Permita o acesso em Ajustes do iPhone, Privacidade e Segurança, Câmera.").foregroundColor(Cor.suave)
                        }
                    }.grupoStudio()
                    Section {
                        if tuya.pareando {
                            HStack { ProgressView(); Text("Procurando a lâmpada, até 2 minutos.").foregroundColor(Cor.texto) }
                                .accessibilityElement(children: .combine)
                            Button("Cancelar pareamento") { tuya.cancelarPareamento() }.botaoStudio(.secundario)
                        } else {
                            Button("Procurar lâmpada por Bluetooth") { tuya.parearPorBluetooth(rede: rede, senha: senha) }
                                .botaoStudio(.principal).disabled(rede.isEmpty || senha.isEmpty)
                            Button("Procurar lâmpada piscando devagar (rede da lâmpada)") { tuya.parear(rede: rede, senha: senha, pontoDeAcesso: true) }
                                .botaoStudio(.secundario).disabled(rede.isEmpty || senha.isEmpty)
                        }
                        if !tuya.statusPareamento.isEmpty && !tuya.pareando {
                            Text(tuya.statusPareamento).foregroundColor(Cor.texto).accessibilityAddTraits(.isStaticText)
                        }
                    }.grupoStudio()
                }
                .temaStudio()
                .navigationTitle("Adicionar lâmpada")
                .onAppear { rede = Cofre.ler("wifi.rede") ?? ""; senha = Cofre.ler("wifi.senha") ?? "" }
                .onDisappear { detector.parar() }
                .onChange(of: tuya.pareadas) { _ in
                    detector.parar()
                    UIAccessibility.post(notification: .announcement, argument: "Lâmpada adicionada. Voltando para as lâmpadas.")
                    if let f = fechar { f() } else { voltarUm() }
                }
            }
        }
    }
}

/// Lâmpadas pareadas pela conta do Jackbridge: lista compacta (uma linha por lâmpada) e, ao abrir uma, a tela dela. A conta em si fica só no menu Conta.
struct SecaoDeLampadasTuya: View {
    @EnvironmentObject var tuya: Tuya
    @EnvironmentObject var google: GoogleCasa
    @EnvironmentObject var casa: Casa

    var body: some View {
        if !tuya.logado {
            Section {
                Text("Para usar lâmpadas Wi-Fi, entre na conta dos aparelhos no menu Conta.").foregroundColor(Cor.suave)
            }.grupoStudio()
        } else if tuya.lampadas.isEmpty && google.lampadas.isEmpty && !casa.aparelhos.contains(where: { $0.tipo == .luz }) {
            Section { Text("Nenhuma lâmpada conectada.").foregroundColor(Cor.suave) }.grupoStudio()
        }
        if !tuya.aviso.isEmpty {
            Section("Aviso") { Text(tuya.aviso).foregroundColor(Cor.texto) }.grupoStudio()
        }
        if tuya.lampadas.count > 1 {
            Section {
                HStack(spacing: 12) {
                    Button("Ligar todas") { tuya.ligarTodas(true) }.botaoStudio(.secundario)
                    Button("Desligar todas") { tuya.ligarTodas(false) }.botaoStudio(.secundario)
                }
            }.grupoStudio()
        }
        if !tuya.lampadas.isEmpty {
            Section {
                ForEach(tuya.lampadasOrdenadas) { l in
                    NavigationLink {
                        DetalheDaLampadaTuya(id: l.id)
                    } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(l.nome).foregroundColor(Cor.texto)
                                Text(resumoCurto(l)).font(.footnote).foregroundColor(Cor.suave)
                            }
                            Spacer()
                            if let ligada = l.ligada {
                                Button { tuya.ligar(l, !ligada) } label: {
                                    Image(systemName: "power").foregroundColor(ligada ? Cor.acento : Cor.suave)
                                }.buttonStyle(.borderless)
                            }
                        }
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(l.resumo)
                    }
                    .swipeActions(edge: .leading) {
                        if let ligada = l.ligada {
                            Button(ligada ? "Desligar" : "Ligar") { tuya.ligar(l, !ligada) }.tint(Cor.acento)
                        }
                    }
                    .accessibilityAction(named: l.ligada == true ? "Desligar" : "Ligar") {
                        if let ligada = l.ligada { tuya.ligar(l, !ligada) }
                    }
                }
            }.grupoStudio()
        }
    }

    private func resumoCurto(_ l: LampadaTuya) -> String {
        if !l.online { return "Sem conexão" }
        guard let ligada = l.ligada else { return "Estado desconhecido" }
        let rede = (!l.nuvem && l.local) ? ", pela rede local" : ""
        if !ligada { return "Desligada" + rede }
        var partes = ["Ligada" + rede]
        if let b = l.brilho { partes.append("brilho \(b) por cento") }
        if let c = l.corTexto { partes.append(c) }
        return partes.joined(separator: ", ")
    }
}

/// Tela de uma lâmpada: ligar e desligar, brilho, cor por nome e remoção.
struct DetalheDaLampadaTuya: View {
    @EnvironmentObject var tuya: Tuya
    @Environment(\.dismiss) private var dismiss
    let id: String
    @State private var brilho: Double = 0
    @State private var matiz: Double = 0
    @State private var temperatura: Double = 50
    @EnvironmentObject var musica: MusicaDaLampada
    @State private var removendo = false
    @State private var novoNome = ""
    @State private var editandoNome = false
    @FocusState private var campoDoNome: Bool
    @State private var envioBrilho: Task<Void, Never>?
    @State private var envioMatiz: Task<Void, Never>?
    @State private var envioTemperatura: Task<Void, Never>?
    @State private var posLocal: Int?
    @State private var tempLocal: Int?
    @State private var satLocal: Int?

    private var lampada: LampadaTuya? { tuya.lampadas.first { $0.id == id } }

    var body: some View {
        List {
            if let l = lampada {
                if !tuya.aviso.isEmpty {
                    Section("Aviso") { Text(tuya.aviso).foregroundColor(Cor.texto) }.grupoStudio()
                }
                Section {
                    Text(l.nome).font(.title2.bold()).foregroundColor(Cor.texto).accessibilityAddTraits(.isHeader)
                    if editandoNome {
                        TextField("Nome da lâmpada, por exemplo Sala ou teto", text: $novoNome)
                            .textInputAutocapitalization(.sentences)
                            .submitLabel(.done)
                            .focused($campoDoNome)
                            .onSubmit { salvarNome(l) }
                        Button("Salvar nome") { salvarNome(l) }.botaoStudio(.principal)
                        Button("Cancelar") { editandoNome = false }.botaoStudio(.secundario)
                    } else {
                        Button("Alterar nome") {
                            novoNome = l.nome
                            editandoNome = true
                            campoDoNome = true
                        }.botaoStudio(.secundario)
                    }
                }.grupoStudio()
                Section {
                    if l.ligada != nil {
                        Toggle(isOn: Binding(get: { l.ligada ?? false }, set: { tuya.ligar(l, $0) })) {
                            Text(l.ligada == true ? "Ligada" : "Desligada").foregroundColor(Cor.texto)
                        }
                    }
                    if !l.online {
                        Text("A Tuya informa que a lâmpada está sem conexão. Você ainda pode tentar ligar: o app tenta pela nuvem e pela rede Wi-Fi da casa. Se o comando não chegar, o motivo aparece no aviso no alto da tela.")
                            .font(.footnote).foregroundColor(Cor.suave)
                    } else if !l.nuvem && l.local {
                        Text("Sem a nuvem da Tuya. A lâmpada está sendo controlada pela rede Wi-Fi da casa.")
                            .font(.footnote).foregroundColor(Cor.suave)
                    }
                }.grupoStudio()
                if l.online, l.brilho != nil || l.aceitaCor || l.aceitaTemperatura {
                    Section {
                        if l.aceitaCor || l.aceitaTemperatura {
                            AjusteDeslizante(titulo: "Cor", valor: nomeDaPosicao(posicao(l))) { passo in
                                let maximo = l.aceitaCor ? CoresDaLampada.coloridas.count : 0
                                let nova = min(max(posicao(l) + passo, 0), maximo)
                                posLocal = nova
                                if nova == 0 { enviarTemperatura(l, tempAtual(l)) }
                                else { enviarCor(l, CoresDaLampada.coloridas[nova - 1].matiz, intensidadeAtual(l)) }
                            }
                        }
                        if posicao(l) > 0, l.aceitaCor {
                            AjusteDeslizante(titulo: "Intensidade", valor: "\(nomeDaPosicao(posicao(l))) \(CoresDaLampada.nomeDaIntensidade(intensidadeAtual(l))), \(intensidadeAtual(l)) por cento") { passo in
                                let nova = min(max(intensidadeAtual(l) + passo * 10, 10), 100)
                                satLocal = nova
                                enviarCor(l, CoresDaLampada.coloridas[posicao(l) - 1].matiz, nova)
                            }
                        } else if l.aceitaTemperatura {
                            AjusteDeslizante(titulo: "Temperatura", valor: "\(CoresDaLampada.nomeDoBranco(tempAtual(l))), \(tempAtual(l)) por cento") { passo in
                                let nova = min(max(tempAtual(l) + passo * 10, 0), 100)
                                tempLocal = nova
                                enviarTemperatura(l, nova)
                            }
                        }
                        if l.brilho != nil {
                            AjusteDeslizante(titulo: "Brilho", valor: "\(Int(brilho)) por cento") { passo in
                                brilho = Double(min(max(Int(brilho) + passo * 10, 1), 100))
                                envioBrilho?.cancel()
                                let alvo = Int(brilho)
                                envioBrilho = Task { try? await Task.sleep(nanoseconds: 400_000_000); if !Task.isCancelled { tuya.definirBrilho(l, alvo); envioBrilho = nil } }
                            }
                        }
                    }.grupoStudio()
                }
                if l.online, l.aceitaMusica {
                    Section {
                        Toggle(isOn: Binding(get: { musica.ligada(l.id) }, set: { musica.alternar(l, tuya: tuya, ligar: $0) })) {
                            Text("Luz que acompanha a música").foregroundColor(Cor.texto)
                        }
                        .accessibilityHint(l.musicaNativa ? "A lâmpada escuta o som sozinha." : "O iPhone escuta o som enquanto o app está aberto. Nada é gravado.")
                        Text(l.musicaNativa
                             ? "Esta lâmpada escuta o som sozinha e reage à música, mesmo com o app fechado. Desligado por padrão."
                             : "O iPhone escuta o som do ambiente enquanto o app está aberto e a lâmpada muda de cor e de intensidade no ritmo. Nada é gravado. Desligado por padrão.")
                            .font(.footnote).foregroundColor(Cor.suave).accessibilityHidden(true)
                        if !musica.aviso.isEmpty { Text(musica.aviso).foregroundColor(Cor.suave).accessibilityAddTraits(.updatesFrequently) }
                    }.grupoStudio()
                }
                if l.online, tuya.aceitaTemporizador(l.id) || tuya.aceitaMemoria(l.id) || tuya.aceitaTransicao(l.id) || tuya.aceitaRotina(l.id, .dormir) || tuya.aceitaRotina(l.id, .acordar) || tuya.aceitaRitmo(l.id) || tuya.aceitaCiclo(l.id) {
                    Section {
                        if tuya.aceitaCenas(l.id) { NavigationLink("Animação") { CenasDaLampadaView(id: l.id) } }
                        if tuya.aceitaTemporizador(l.id) || tuya.aceitaRotina(l.id, .dormir) || tuya.aceitaRotina(l.id, .acordar) || tuya.aceitaRitmo(l.id) || tuya.aceitaCiclo(l.id) {
                            NavigationLink("Rotinas") { ListaDeRotinasView(id: l.id) }
                        }
                        if tuya.aceitaMemoria(l.id) || tuya.aceitaTransicao(l.id) {
                            NavigationLink("Comportamento") { ComportamentoDaLampadaView(id: l.id) }
                        }
                    }.grupoStudio()
                }
                Section {
                    NavigationLink("Informações técnicas") { DiagnosticoDaLampadaView(lampada: l) }
                }.grupoStudio()
                Section {
                    Button("Remover \(l.nome)") { removendo = true }.botaoStudio(.secundario)
                }.grupoStudio()
            } else {
                Section { Text("Esta lâmpada não está mais na conta.").foregroundColor(Cor.suave) }.grupoStudio()
            }
        }
        .temaStudio()
        .navigationTitle("Lâmpada")
        .onAppear { tuya.aviso = ""; carregar(); tuya.sincronizarEstados([id]) }
        .onChange(of: lampada?.brilho) { _ in if envioBrilho == nil { carregar() } }
        .onChange(of: lampada?.matiz) { _ in if envioMatiz == nil { carregar() } }
        .onChange(of: lampada?.temperatura) { _ in if envioTemperatura == nil { carregar() } }
        .confirmationDialog("Remover \(lampada?.nome ?? "lâmpada")?", isPresented: $removendo, titleVisibility: .visible) {
            Button("Remover lâmpada", role: .destructive) { if let l = lampada { tuya.remover(l) }; dismiss() }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("A lâmpada sai da conta e precisa ser pareada de novo para voltar.") }
    }

    /// Brilho e cor em uma linha, sem repetir o nome nem o estado.
    private func detalhe(_ l: LampadaTuya) -> String? {
        var partes: [String] = []
        if let b = l.brilho { partes.append("brilho \(b) por cento") }
        if let c = l.corTexto { partes.append(c.lowercased()) }
        guard !partes.isEmpty else { return nil }
        let texto = partes.joined(separator: ", ")
        return String(texto.prefix(1)).uppercased() + String(texto.dropFirst())
    }

    /// 0 é a luz branca; de 1 em diante, as cores da lista na ordem.
    private func posicao(_ l: LampadaTuya) -> Int {
        if let p = posLocal { return p }
        guard l.modo == "colour", let m = l.matiz,
              let i = CoresDaLampada.coloridas.firstIndex(where: { $0.nome == CoresDaLampada.nomeDoMatiz(m) }) else { return 0 }
        return i + 1
    }

    private func nomeDaPosicao(_ p: Int) -> String { p == 0 ? "Branco" : CoresDaLampada.coloridas[p - 1].nome }

    private func tempAtual(_ l: LampadaTuya) -> Int {
        if let t = tempLocal { return t }
        return min(max(((l.temperatura ?? 50) / 10) * 10, 0), 100)
    }

    private func intensidadeAtual(_ l: LampadaTuya) -> Int {
        if let s = satLocal { return s }
        return min(max(((l.saturacao ?? 100) / 10) * 10, 10), 100)
    }

    private func enviarCor(_ l: LampadaTuya, _ matiz: Int, _ saturacao: Int) {
        envioMatiz?.cancel()
        envioMatiz = Task { try? await Task.sleep(nanoseconds: 400_000_000); if !Task.isCancelled { tuya.definirCor(l, matiz: matiz, saturacao: saturacao); envioMatiz = nil } }
    }

    private func enviarTemperatura(_ l: LampadaTuya, _ t: Int) {
        envioTemperatura?.cancel()
        envioTemperatura = Task { try? await Task.sleep(nanoseconds: 400_000_000); if !Task.isCancelled { tuya.definirTemperatura(l, t); envioTemperatura = nil } }
    }

    private func salvarNome(_ l: LampadaTuya) {
        let novo = novoNome.trimmingCharacters(in: .whitespacesAndNewlines)
        if !novo.isEmpty, novo != l.nome { tuya.renomear(l, novo) }
        if !novo.isEmpty { editandoNome = false; campoDoNome = false }
    }

    private func carregar() {
        guard let l = lampada else { return }
        novoNome = l.nome
        if let b = l.brilho { brilho = Double(b) }
        if let m = l.matiz { matiz = Double(m) }
        if let t = l.temperatura { temperatura = Double(t) }
    }
}

/// Informações técnicas: o que a lâmpada informa ao app (modelo, conexão, comandos, faixas e valores) e o histórico de conexão.
struct DiagnosticoDaLampadaView: View {
    @EnvironmentObject var tuya: Tuya
    let lampada: LampadaTuya
    @State private var copiado = false

    var body: some View {
        let linhas = tuya.diagnostico(lampada)
        let historico = tuya.historicoConexao(de: lampada.id)
        List {
            Section {
                Button(copiado ? "Copiado" : "Copiar informações") {
                    UIPasteboard.general.string = (linhas + ["", "Histórico de conexão:"] + (historico.isEmpty ? ["sem mudanças registradas"] : historico)).joined(separator: "\n")
                    copiado = true
                }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }
            Section("Histórico de conexão") {
                if historico.isEmpty {
                    Text("Ainda não houve mudança de conexão. Quando esta lâmpada perder ou recuperar a nuvem ou a rede local, a hora fica registrada aqui.").foregroundColor(Cor.suave)
                } else {
                    ForEach(Array(historico.enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) }
                    Button("Apagar histórico", role: .destructive) { tuya.apagarHistoricoConexao(de: lampada.id) }.botaoStudio(.secundario)
                }
            }.grupoStudio()
            Section("O que a lâmpada informa") {
                ForEach(Array(linhas.enumerated()), id: \.offset) { _, l in Text(l).foregroundColor(Cor.texto) }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Informações técnicas")
        .navigationBarTitleDisplayMode(.inline)
    }
}


/// Temporizador, comportamento ao religar na tomada e tempo de acender e apagar.
struct ListaDeRotinasView: View {
    @EnvironmentObject var tuya: Tuya
    let id: String

    private let tempos: [(String, Int)] = [("Nunca", 0), ("15 minutos", 900), ("30 minutos", 1800), ("1 hora", 3600), ("2 horas", 7200)]

    private func temporizadorAtual() -> Int {
        let s = tuya.temporizador(id)
        guard s > 0 else { return 0 }
        return tempos.dropFirst().min { abs($0.1 - s) < abs($1.1 - s) }?.1 ?? 0
    }

    var body: some View {
        List {
            Section {
                if tuya.aceitaRotina(id, .dormir) { NavigationLink("Dormir") { RotinaDaLampadaView(id: id, tipo: .dormir) } }
                if tuya.aceitaRotina(id, .acordar) { NavigationLink("Acordar") { RotinaDaLampadaView(id: id, tipo: .acordar) } }
                if tuya.aceitaRitmo(id) { NavigationLink("Ritmo do dia") { RitmoDaLampadaView(id: id) } }
                if tuya.aceitaCiclo(id) { NavigationLink("Ciclo") { CicloDaLampadaView(id: id) } }
                if tuya.aceitaTemporizador(id) {
                    Picker("Desligar sozinha depois de", selection: Binding(get: { temporizadorAtual() }, set: { tuya.definirTemporizador(id, segundos: $0) })) {
                        ForEach(tempos, id: \.1) { Text($0.0).tag($0.1) }
                    }
                }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Rotinas")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Como a lâmpada se comporta quando a energia volta e ao acender e apagar.
struct ComportamentoDaLampadaView: View {
    @EnvironmentObject var tuya: Tuya
    let id: String

    private let transicoes: [(String, Int)] = [("De uma vez", 0), ("Curta, 0,8 segundo", 800), ("Média, 2 segundos", 2000), ("Longa, 5 segundos", 5000)]

    private func transicaoAtual() -> Int {
        let ms = tuya.transicaoMs(id) ?? 0
        return transicoes.min { abs($0.1 - ms) < abs($1.1 - ms) }?.1 ?? 0
    }

    var body: some View {
        List {
            Section {
                if tuya.aceitaMemoria(id) {
                    Picker("Quando a energia volta", selection: Binding(get: { min(tuya.memoriaAoReligar(id) ?? 0, 1) }, set: { tuya.definirMemoria(id, modo: $0) })) {
                        Text("Fica como estava").tag(1)
                        Text("Volta ao padrão de fábrica").tag(0)
                    }
                }
                if tuya.aceitaTransicao(id) {
                    Picker("Ao acender e apagar", selection: Binding(get: { transicaoAtual() }, set: { tuya.definirTransicao(id, ms: $0) })) {
                        ForEach(transicoes, id: \.1) { Text($0.0).tag($0.1) }
                    }
                }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Comportamento")
        .navigationBarTitleDisplayMode(.inline)
    }
}


/// Efeitos prontos feitos pela própria lâmpada: as cores mudam sozinhas.
struct CenasDaLampadaView: View {
    @EnvironmentObject var tuya: Tuya
    let id: String
    @State private var ativa: Int?

    var body: some View {
        List {
            Section {
                ForEach(Tuya.cenas) { c in
                    Button {
                        ativa = c.id
                        tuya.aplicarCena(id, c)
                    } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(c.nome).foregroundColor(Cor.texto)
                                Text(c.descricao).font(.footnote).foregroundColor(Cor.suave)
                            }
                            Spacer()
                            if ativa == c.id { Image(systemName: "checkmark").accessibilityHidden(true) }
                        }
                    }
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("\(c.nome), \(c.descricao)")
                    .accessibilityAddTraits(ativa == c.id ? [.isButton, .isSelected] : .isButton)
                }
            }.grupoStudio()
            Section {
                Button("Parar a animação e voltar à luz branca") {
                    ativa = nil
                    tuya.pararEfeito(id)
                }.botaoStudio(.secundario)
            }.listRowBackground(Color.clear)
        }
        .temaStudio()
        .navigationTitle("Animação")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Dormir (a luz diminui e apaga) ou acordar (a luz acende aos poucos), feitos pela própria lâmpada, mesmo com o app fechado.
struct RotinaDaLampadaView: View {
    @EnvironmentObject var tuya: Tuya
    let id: String
    let tipo: Tuya.TipoDeRotina
    @State private var rotina = Tuya.RotinaDaLampada()
    @State private var horario = Date()
    @State private var carregada = false
    @State private var salvo = false

    private let duracoes = [15, 30, 60, 90, 120]
    private let dias: [(String, Int)] = [("Todos os dias", 0x7f), ("De segunda a sexta", 0x3e), ("Sábado e domingo", 0x41), ("Uma vez só", 0)]
    private var titulo: String { tipo == .dormir ? "Dormir" : "Acordar" }

    var body: some View {
        List {
            Section {
                Toggle(isOn: $rotina.ativa) { Text("Ativar").foregroundColor(Cor.texto) }
                DatePicker(tipo == .dormir ? "Começar a diminuir às" : "Estar acesa às", selection: $horario, displayedComponents: .hourAndMinute)
                Picker("Dias", selection: $rotina.dias) {
                    ForEach(dias, id: \.1) { Text($0.0).tag($0.1) }
                    if !dias.contains(where: { $0.1 == rotina.dias }) { Text("Dias personalizados").tag(rotina.dias) }
                }
                Picker(tipo == .dormir ? "Diminuir durante" : "Acender durante", selection: $rotina.passos) {
                    ForEach(duracoes, id: \.self) { Text(rotulo($0)).tag($0 / 5) }
                }
                Text(tipo == .dormir ? "A luz diminui aos poucos no tempo escolhido e apaga ao final." : "A luz começa a acender antes do horário e chega ao brilho no horário escolhido.")
                    .font(.footnote).foregroundColor(Cor.suave)
            }.grupoStudio()
            Section {
                Button(salvo ? "Salvo" : "Salvar") { salvar() }.botaoStudio(.principal)
            }.listRowBackground(Color.clear)
        }
        .temaStudio()
        .navigationTitle(titulo)
        .navigationBarTitleDisplayMode(.inline)
        .onChange(of: rotina) { _ in salvo = false }
        .onChange(of: horario) { _ in salvo = false }
        .onAppear {
            guard !carregada else { return }
            carregada = true
            rotina = tuya.rotina(id, tipo)
            horario = Calendar.current.date(bySettingHour: rotina.hora, minute: rotina.minuto, second: 0, of: Date()) ?? Date()
        }
    }

    private func rotulo(_ minutos: Int) -> String { minutos >= 60 ? (minutos % 60 == 0 ? "\(minutos / 60) h" : "1h30min") : "\(minutos)min" }

    private func salvar() {
        let c = Calendar.current.dateComponents([.hour, .minute], from: horario)
        rotina.hora = c.hour ?? 0
        rotina.minuto = c.minute ?? 0
        tuya.definirRotina(id, tipo, rotina)
        salvo = true
    }
}


private let opcoesDeDias: [(String, Int)] = [("Todos os dias", 0x7f), ("De segunda a sexta", 0x3e), ("Sábado e domingo", 0x41), ("Uma vez só", 0)]
private let opcoesDeBrilho = Array(stride(from: 10, through: 100, by: 10))
private let opcoesDeTemperatura: [(String, Int)] = [("Quente", 0), ("Morna", 25), ("Neutra", 50), ("Fresca", 75), ("Fria", 100)]

private func data(_ hora: Int, _ minuto: Int) -> Date {
    Calendar.current.date(bySettingHour: hora, minute: minuto, second: 0, of: Date()) ?? Date()
}

private func hm(_ d: Date) -> (Int, Int) {
    let c = Calendar.current.dateComponents([.hour, .minute], from: d)
    return (c.hour ?? 0, c.minute ?? 0)
}

/// Horários do dia em que a própria lâmpada muda o brilho e a temperatura da luz branca, mesmo com o app fechado.
struct RitmoDaLampadaView: View {
    @EnvironmentObject var tuya: Tuya
    let id: String
    @State private var ritmo = Tuya.RitmoDaLampada()
    @State private var carregado = false
    @State private var salvo = false
    @State private var removendo: UUID?

    var body: some View {
        List {
            Section {
                Toggle(isOn: $ritmo.ativo) { Text("Ativar").foregroundColor(Cor.texto) }
                    .disabled(ritmo.nos.isEmpty)
                Picker("Dias", selection: $ritmo.dias) {
                    ForEach(opcoesDeDias, id: \.1) { Text($0.0).tag($0.1) }
                    if !opcoesDeDias.contains(where: { $0.1 == ritmo.dias }) { Text("Dias personalizados").tag(ritmo.dias) }
                }
                Text("Em cada horário, a lâmpada muda sozinha o brilho e a temperatura da luz branca.")
                    .font(.footnote).foregroundColor(Cor.suave)
            }.grupoStudio()
            ForEach($ritmo.nos) { $no in
                Section("Horário \((ritmo.nos.firstIndex(where: { $0.id == no.id }) ?? 0) + 1)") {
                    DatePicker("Horário", selection: Binding(get: { data(no.hora, no.minuto) }, set: { v in
                        let (h, m) = hm(v); no.hora = h; no.minuto = m
                    }), displayedComponents: .hourAndMinute)
                    Picker("Brilho", selection: $no.brilho) {
                        ForEach(opcoesDeBrilho, id: \.self) { Text("\($0) por cento").tag($0) }
                    }
                    Picker("Temperatura da luz", selection: $no.temperatura) {
                        ForEach(opcoesDeTemperatura, id: \.1) { Text($0.0).tag($0.1) }
                    }
                    Button("Remover este horário", role: .destructive) { removendo = no.id }
                }.grupoStudio()
            }
            Section {
                if ritmo.nos.count < 8 {
                    Button("Adicionar horário") {
                        let ultimo = ritmo.nos.last
                        ritmo.nos.append(Tuya.NoDeRitmo(hora: min((ultimo?.hora ?? 6) + 4, 23), minuto: 0, brilho: ultimo?.brilho ?? 100, temperatura: ultimo?.temperatura ?? 50))
                    }.botaoStudio(.secundario)
                }
                Button(salvo ? "Salvo" : "Salvar") {
                    if ritmo.nos.isEmpty { ritmo.ativo = false }
                    tuya.definirRitmo(id, ritmo)
                    salvo = true
                }.botaoStudio(.principal)
            }.listRowBackground(Color.clear)
        }
        .temaStudio()
        .navigationTitle("Ritmo do dia")
        .navigationBarTitleDisplayMode(.inline)
        .onChange(of: ritmo) { _ in salvo = false }
        .onAppear {
            guard !carregado else { return }
            carregado = true
            ritmo = tuya.ritmo(id)
            salvo = false
        }
        .confirmationDialog("Remover este horário?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
            Button("Remover horário", role: .destructive) {
                ritmo.nos.removeAll { $0.id == removendo }
                removendo = nil
            }
            Button("Cancelar", role: .cancel) { removendo = nil }
        } message: { Text("O horário sai da lista. Salve para a lâmpada passar a usar a nova lista.") }
    }
}

/// A lâmpada acende e apaga em voltas, dentro de uma janela de horário, sozinha e com o app fechado.
struct CicloDaLampadaView: View {
    @EnvironmentObject var tuya: Tuya
    let id: String
    @State private var ciclo = Tuya.CicloDaLampada()
    @State private var carregado = false
    @State private var salvo = false

    private let minutos = [1, 2, 5, 10, 15, 30, 60]

    private var janelaValida: Bool { ciclo.fim > ciclo.inicio }

    var body: some View {
        List {
            Section {
                Toggle(isOn: $ciclo.ativo) { Text("Ativar").foregroundColor(Cor.texto) }
                DatePicker("Começar às", selection: Binding(get: { data(ciclo.inicio / 60, ciclo.inicio % 60) }, set: { let (h, m) = hm($0); ciclo.inicio = h * 60 + m }), displayedComponents: .hourAndMinute)
                DatePicker("Terminar às", selection: Binding(get: { data(ciclo.fim / 60, ciclo.fim % 60) }, set: { let (h, m) = hm($0); ciclo.fim = h * 60 + m }), displayedComponents: .hourAndMinute)
                if !janelaValida {
                    Text("O horário de término precisa ser depois do início, no mesmo dia.").foregroundColor(Cor.suave)
                }
                Picker("Dias", selection: $ciclo.dias) {
                    ForEach(opcoesDeDias, id: \.1) { Text($0.0).tag($0.1) }
                    if !opcoesDeDias.contains(where: { $0.1 == ciclo.dias }) { Text("Dias personalizados").tag(ciclo.dias) }
                }
            }.grupoStudio()
            Section("Em cada volta") {
                Picker("Fica acesa por", selection: $ciclo.acesaMin) {
                    ForEach(minutos, id: \.self) { Text("\($0) min").tag($0) }
                    if !minutos.contains(ciclo.acesaMin) { Text("\(ciclo.acesaMin) min").tag(ciclo.acesaMin) }
                }
                Picker("Fica apagada por", selection: $ciclo.apagadaMin) {
                    ForEach(minutos, id: \.self) { Text("\($0) min").tag($0) }
                    if !minutos.contains(ciclo.apagadaMin) { Text("\(ciclo.apagadaMin) min").tag(ciclo.apagadaMin) }
                }
                Picker("Brilho", selection: $ciclo.brilho) {
                    ForEach(opcoesDeBrilho, id: \.self) { Text("\($0) por cento").tag($0) }
                }
                Picker("Temperatura da luz", selection: $ciclo.temperatura) {
                    ForEach(opcoesDeTemperatura, id: \.1) { Text($0.0).tag($0.1) }
                }
                Text("Dentro da janela, a lâmpada acende e apaga em voltas. Ao terminar a janela, ela fica acesa.")
                    .font(.footnote).foregroundColor(Cor.suave)
            }.grupoStudio()
            Section {
                Button(salvo ? "Salvo" : "Salvar") {
                    tuya.definirCiclo(id, ciclo)
                    salvo = true
                }.botaoStudio(.principal).disabled(!janelaValida)
            }.listRowBackground(Color.clear)
        }
        .temaStudio()
        .navigationTitle("Ciclo")
        .navigationBarTitleDisplayMode(.inline)
        .onChange(of: ciclo) { _ in salvo = false }
        .onAppear {
            guard !carregado else { return }
            carregado = true
            ciclo = tuya.ciclo(id)
            salvo = false
        }
    }
}


/// Controle que se ajusta deslizando o dedo para cima e para baixo com o VoiceOver, ou pelos botões na tela.
struct AjusteDeslizante: View {
    let titulo: String
    let valor: String
    let ajustar: (Int) -> Void

    var body: some View {
        HStack {
            Text(titulo).foregroundColor(Cor.texto)
            Spacer()
            Text(valor).foregroundColor(Cor.suave)
            Button { ajustar(-1) } label: { Image(systemName: "minus.circle") }.buttonStyle(.borderless)
            Button { ajustar(1) } label: { Image(systemName: "plus.circle") }.buttonStyle(.borderless)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(titulo)
        .accessibilityValue(valor)
        .accessibilityAdjustableAction { direcao in
            switch direcao {
            case .increment: ajustar(1)
            case .decrement: ajustar(-1)
            @unknown default: break
            }
        }
    }
}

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
    @State private var rede = Cofre.ler("wifi.rede") ?? ""
    @State private var senha = Cofre.ler("wifi.senha") ?? ""
    @State private var mostrarSenha = false
    @StateObject private var detector = DetectorDeLuz()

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
                    Section("Preparar a lâmpada") {
                        Text("Acenda a lâmpada e ligue e desligue o interruptor três vezes seguidas até ela piscar. Para parear por Bluetooth, qualquer piscada serve. Para a rede da lâmpada, repita as três vezes até ela piscar devagar, uma vez a cada 2 segundos. Deixe-a perto do iPhone.")
                            .foregroundColor(Cor.suave)
                    }.grupoStudio()
                    Section("Luz da lâmpada") {
                        Button(detector.rodando ? "Desligar a câmera" : "Ligar a câmera para ouvir a luz") {
                            if detector.rodando { detector.parar() } else { Task { await detector.iniciar() } }
                        }.botaoStudio(.secundario)
                        if detector.rodando {
                            Text("Aponte a câmera de trás para a lâmpada, a uns 50 centímetros. O app diz: luz apagada, piscando rápido, piscando devagar ou luz acesa. O tom fica mais agudo quanto mais forte a luz.")
                                .foregroundColor(Cor.suave)
                            Text(detector.situacao.rawValue).font(.title3).foregroundColor(Cor.texto)
                                .accessibilityAddTraits(.updatesFrequently)
                            Button(detector.tomLigado ? "Desligar o tom" : "Ligar o tom") { detector.alternarTom() }.botaoStudio(.secundario)
                        }
                        if detector.semPermissao {
                            Text("Sem permissão da câmera. Permita o acesso em Ajustes do iPhone, Privacidade e Segurança, Câmera.").foregroundColor(Cor.suave)
                        }
                    }.grupoStudio()
                    Section("Rede Wi-Fi") {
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
                    Section("Pareamento") {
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
            }
        }
    }
}

/// Lâmpadas pareadas pela conta do Jackbridge. A conta em si fica só no menu Conta.
struct SecaoDeLampadasTuya: View {
    @EnvironmentObject var tuya: Tuya
    @State private var removendo: LampadaTuya?

    var body: some View {
        if !tuya.logado || tuya.lampadas.isEmpty {
            Section {
                Text(tuya.logado ? "Nenhuma lâmpada Wi-Fi. Toque em Adicionar, Lâmpada Wi-Fi." : "Para usar lâmpadas Wi-Fi, entre na conta dos aparelhos no menu Conta.")
                    .foregroundColor(Cor.suave)
            }.grupoStudio()
        }
        if !tuya.lampadas.isEmpty {
            Section {
                ForEach(tuya.lampadas) { l in
                    LinhaLampadaTuya(lampada: l, remover: { removendo = l })
                }
            }
            .grupoStudio()
            .confirmationDialog("Remover \(removendo?.nome ?? "lâmpada")?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
                Button("Remover lâmpada", role: .destructive) { if let l = removendo { tuya.remover(l) }; removendo = nil }
                Button("Cancelar", role: .cancel) { removendo = nil }
            } message: { Text("A lâmpada sai da conta e precisa ser pareada de novo para voltar.") }
        }
    }
}

private struct LinhaLampadaTuya: View {
    @EnvironmentObject var tuya: Tuya
    let lampada: LampadaTuya
    let remover: () -> Void
    @State private var brilho: Double = 0

    private var estado: String {
        if !lampada.online { return "sem conexão" }
        guard let l = lampada.ligada else { return "estado desconhecido" }
        return l ? "ligada" : "desligada"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if lampada.ligada != nil {
                Toggle(isOn: Binding(get: { lampada.ligada ?? false }, set: { tuya.ligar(lampada, $0) })) {
                    VStack(alignment: .leading) {
                        Text(lampada.nome).foregroundColor(Cor.texto)
                        Text("Lâmpada, \(estado)").font(.footnote).foregroundColor(Cor.suave)
                    }
                }.disabled(!lampada.online)
            } else {
                VStack(alignment: .leading) {
                    Text(lampada.nome).foregroundColor(Cor.texto)
                    Text("Lâmpada, \(estado)").font(.footnote).foregroundColor(Cor.suave)
                }.accessibilityElement(children: .combine)
            }
            if let atual = lampada.brilho, lampada.online {
                HStack {
                    Text("Brilho").foregroundColor(Cor.suave)
                    Slider(value: $brilho, in: 0...100, step: 5) { editando in
                        if !editando { tuya.definirBrilho(lampada, Int(brilho)) }
                    }
                    .accessibilityLabel("Brilho de \(lampada.nome)")
                    .accessibilityValue("\(Int(brilho)) por cento")
                }.onAppear { brilho = Double(atual) }
            }
            Button("Remover \(lampada.nome)", action: remover).botaoStudio(.secundario)
        }
    }
}

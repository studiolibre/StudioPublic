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

/// Parear uma lâmpada nova pela rede Wi-Fi de 2,4 GHz.
struct AdicionarLampadaTuyaView: View {
    @EnvironmentObject var tuya: Tuya
    @StateObject private var wifi = RedeWifi()
    @State private var rede = Cofre.ler("wifi.rede") ?? ""
    @State private var senha = Cofre.ler("wifi.senha") ?? ""
    @State private var trocando = false

    /// Rede e senha já guardadas no aparelho: nas próximas vezes o app só mostra qual rede vai usar.
    private var redeGuardada: Bool { !rede.isEmpty && !senha.isEmpty && !trocando }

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
                        Text("Acenda a lâmpada e ligue e desligue o interruptor três vezes seguidas até ela piscar rápido. Deixe-a perto do roteador. O iPhone precisa estar na rede Wi-Fi de 2,4 GHz.")
                            .foregroundColor(Cor.suave)
                    }.grupoStudio()
                    Section("Rede Wi-Fi") {
                        if redeGuardada {
                            Text("Rede guardada: \(rede)").foregroundColor(Cor.texto)
                            Button("Usar outra rede") { trocando = true }.botaoStudio(.secundario).disabled(tuya.pareando)
                        } else {
                            if !wifi.nome.isEmpty {
                                Button("Usar a rede atual: \(wifi.nome)") { rede = wifi.nome }.botaoStudio(.secundario)
                            } else if wifi.negada {
                                Text("Sem acesso à rede atual. Para o app preencher o nome sozinho, permita a localização nos Ajustes do iPhone, ou digite o nome abaixo.").foregroundColor(Cor.suave)
                            }
                            TextField("Nome da rede", text: $rede).autocorrectionDisabled().textInputAutocapitalization(.never)
                            SecureField("Senha da rede", text: $senha)
                            Text("A rede precisa ser de 2,4 GHz. Depois do primeiro pareamento, o app guarda a rede e a senha neste iPhone.").font(.footnote).foregroundColor(Cor.suave)
                        }
                        if tuya.pareando {
                            HStack { ProgressView(); Text("Procurando a lâmpada, até 2 minutos.").foregroundColor(Cor.texto) }
                                .accessibilityElement(children: .combine)
                            Button("Cancelar pareamento") { tuya.cancelarPareamento() }.botaoStudio(.secundario)
                        } else {
                            Button("Procurar lâmpada") { trocando = false; tuya.parear(rede: rede, senha: senha) }
                                .botaoStudio(.principal).disabled(rede.isEmpty || senha.isEmpty)
                        }
                        if !tuya.statusPareamento.isEmpty && !tuya.pareando {
                            Text(tuya.statusPareamento).foregroundColor(Cor.texto).accessibilityAddTraits(.isStaticText)
                        }
                    }.grupoStudio()
                }
                .temaStudio()
                .navigationTitle("Adicionar lâmpada")
                .onAppear { wifi.atualizar() }
                .onChange(of: wifi.nome) { novo in if rede.isEmpty && !novo.isEmpty { rede = novo } }
            }
        }
    }
}

/// Seção da lista de aparelhos com as lâmpadas da conta.
struct SecaoDeLampadasTuya: View {
    @EnvironmentObject var tuya: Tuya
    @State private var removendo: LampadaTuya?

    var body: some View {
        Section("Lâmpadas") {
            if !tuya.logado {
                EscolhaDeContaTuya()
            } else if tuya.lampadas.isEmpty {
                Text("Nenhuma lâmpada na conta. Use a aba Adicionar, Lâmpada Wi-Fi.").foregroundColor(Cor.suave)
            }
            ForEach(tuya.lampadas) { l in
                LinhaLampadaTuya(lampada: l, remover: { removendo = l })
            }
            if tuya.logado {
                Text("Conta: \(tuya.email)").font(.footnote).foregroundColor(Cor.suave)
                Button("Sair da conta dos aparelhos") { tuya.sair() }.botaoStudio(.secundario)
            }
        }
        .grupoStudio()
        .confirmationDialog("Remover \(removendo?.nome ?? "lâmpada")?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
            Button("Remover lâmpada", role: .destructive) { if let l = removendo { tuya.remover(l) }; removendo = nil }
            Button("Cancelar", role: .cancel) { removendo = nil }
        } message: { Text("A lâmpada sai da conta e precisa ser pareada de novo para voltar.") }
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

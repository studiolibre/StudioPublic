import SwiftUI

/// Entrada da conta dos aparelhos (criar conta ou entrar).
struct ContaTuyaView: View {
    @EnvironmentObject var tuya: Tuya
    @State private var modo = 0
    @State private var email = ""
    @State private var senha = ""
    @State private var codigo = ""

    var body: some View {
        List {
            Section("Conta do Jackbridge") {
                Picker("Tenho conta?", selection: $modo) {
                    Text("Criar conta").tag(0)
                    Text("Entrar").tag(1)
                }.pickerStyle(.segmented)
                TextField("E-mail", text: $email)
                    .textContentType(.emailAddress).keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
                SecureField("Senha", text: $senha).textContentType(modo == 0 ? .newPassword : .password)
                if modo == 0 {
                    Button("Enviar código por e-mail") { tuya.enviarCodigo(email: email) }
                        .botaoStudio(.secundario).disabled(email.isEmpty || tuya.ocupado)
                    TextField("Código recebido", text: $codigo).keyboardType(.numberPad).textContentType(.oneTimeCode)
                    Button("Criar conta") { tuya.criarConta(email: email, senha: senha, codigo: codigo) }
                        .botaoStudio(.principal).disabled(email.isEmpty || senha.isEmpty || codigo.isEmpty || tuya.ocupado)
                } else {
                    Button("Entrar") { tuya.entrar(email: email, senha: senha) }
                        .botaoStudio(.principal).disabled(email.isEmpty || senha.isEmpty || tuya.ocupado)
                }
                if !tuya.aviso.isEmpty {
                    Text(tuya.aviso).foregroundColor(Cor.suave).accessibilityAddTraits(.isStaticText)
                }
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Conta dos aparelhos")
    }
}

/// Parear uma lâmpada nova pela rede Wi-Fi de 2,4 GHz.
struct AdicionarLampadaTuyaView: View {
    @EnvironmentObject var tuya: Tuya
    @State private var rede = ""
    @State private var senha = ""

    var body: some View {
        Group {
            if !tuya.logado {
                ContaTuyaView()
            } else {
                List {
                    Section("Preparar a lâmpada") {
                        Text("Acenda a lâmpada e ligue e desligue o interruptor três vezes seguidas até ela piscar rápido. Deixe-a perto do roteador. O iPhone precisa estar na rede Wi-Fi de 2,4 GHz.")
                            .foregroundColor(Cor.suave)
                    }.grupoStudio()
                    Section("Rede Wi-Fi") {
                        TextField("Nome da rede", text: $rede).autocorrectionDisabled().textInputAutocapitalization(.never)
                        SecureField("Senha da rede", text: $senha)
                        if tuya.pareando {
                            Button("Cancelar pareamento") { tuya.cancelarPareamento() }.botaoStudio(.secundario)
                        } else {
                            Button("Procurar lâmpada") { tuya.parear(rede: rede, senha: senha) }
                                .botaoStudio(.principal).disabled(rede.isEmpty)
                        }
                        if !tuya.statusPareamento.isEmpty {
                            Text(tuya.statusPareamento).foregroundColor(Cor.texto).accessibilityAddTraits(.isStaticText)
                        }
                    }.grupoStudio()
                }
                .temaStudio()
                .navigationTitle("Adicionar lâmpada")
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
                NavigationLink("Entrar na conta dos aparelhos") { ContaTuyaView() }
            } else if tuya.lampadas.isEmpty {
                Text("Nenhuma lâmpada na conta. Use a aba Adicionar, Lâmpada Wi-Fi.").foregroundColor(Cor.suave)
            }
            ForEach(tuya.lampadas) { l in
                LinhaLampadaTuya(lampada: l, remover: { removendo = l })
            }
            if tuya.logado {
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

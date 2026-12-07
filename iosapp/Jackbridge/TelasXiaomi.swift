import SwiftUI
import UIKit

/// Aspiradores Xiaomi da categoria Aspiradores: estado do cadastro e comandos.
struct SecaoDeAspiradoresXiaomi: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @State private var removendo: AspiradorXiaomi?

    var body: some View {
        if !xiaomi.aviso.isEmpty {
            Section { Text(xiaomi.aviso).foregroundColor(Cor.erro) }.grupoStudio()
        }
        if !xiaomi.aspiradores.isEmpty {
            ForEach(xiaomi.aspiradores) { a in
                Section(a.nome) {
                    Button("Iniciar limpeza") { Task { await xiaomi.executar(.iniciar, em: a) } }.botaoStudio(.principal).listRowBackground(Color.clear)
                    Button("Pausar") { Task { await xiaomi.executar(.pausar, em: a) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    Button("Voltar à base") { Task { await xiaomi.executar(.voltar, em: a) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    Button("Localizar") { Task { await xiaomi.executar(.localizar, em: a) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
                    Button("Remover aspirador", role: .destructive) { removendo = a }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
                .grupoStudio()
                .confirmationDialog("Remover \(removendo?.nome ?? "aspirador")?", isPresented: Binding(get: { removendo != nil }, set: { if !$0 { removendo = nil } }), titleVisibility: .visible) {
                    Button("Remover aspirador", role: .destructive) { if let r = removendo { xiaomi.remover(r) }; removendo = nil }
                    Button("Cancelar", role: .cancel) { removendo = nil }
                } message: { Text("O aspirador sai do Jackbridge e precisa ser adicionado de novo para voltar.") }
            }
        }
    }
}

/// Procura o aspirador na rede e pede o nome e o token.
struct AdicionarAspiradorXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @Environment(\.dismiss) private var voltar
    @State private var ip = ""
    @State private var nome = ""
    @State private var token = ""
    @State private var salvando = false

    var body: some View {
        List {
            if !xiaomi.aviso.isEmpty {
                Section { Text(xiaomi.aviso).foregroundColor(Cor.erro) }.grupoStudio()
            }
            Section("Pela conta Xiaomi") {
                NavigationLink(xiaomi.conta.isEmpty ? "Conectar conta Xiaomi" : "Buscar de novo pela conta") { ContaXiaomiView() }
            }.grupoStudio()
            Section("1. Encontrar o aspirador") {
                Button(xiaomi.procurando ? "Procurando aspiradores" : "Procurar na rede Wi-Fi") { Task { await xiaomi.procurar() } }
                    .botaoStudio(.principal).disabled(xiaomi.procurando).listRowBackground(Color.clear)
                ForEach(xiaomi.achados) { a in
                    Button("Aparelho Xiaomi em \(a.ip)") { ip = a.ip }.botaoStudio(.secundario).listRowBackground(Color.clear)
                }
                TextField("Endereço, como 192.168.0.30", text: $ip)
                    .keyboardType(.numbersAndPunctuation).textInputAutocapitalization(.never).autocorrectionDisabled()
            }.grupoStudio()
            Section("2. Token do aspirador") {
                SecureField("Token, 32 caracteres", text: $token)
                    .textInputAutocapitalization(.never).autocorrectionDisabled()
                Button("Colar token da área de transferência") {
                    if let t = UIPasteboard.general.string { token = t.trimmingCharacters(in: .whitespacesAndNewlines) }
                }.botaoStudio(.secundario).listRowBackground(Color.clear)
            }.grupoStudio()
            Section("3. Nome") {
                TextField("Nome, como Aspirador da sala", text: $nome)
            }.grupoStudio()
            Section {
                Button(salvando ? "Conferindo" : "Adicionar aspirador") {
                    salvando = true
                    Task {
                        let ok = await xiaomi.adicionar(ip: ip.trimmingCharacters(in: .whitespaces), nome: nome, tokenHex: token)
                        salvando = false
                        if ok { voltar() }
                    }
                }
                .botaoStudio(.principal).disabled(salvando || ip.trimmingCharacters(in: .whitespaces).isEmpty || token.isEmpty)
                .listRowBackground(Color.clear)
            }
        }
        .temaStudio()
        .navigationTitle("Adicionar aspirador")
    }
}

/// Entrada na conta Xiaomi: busca e guarda o token dos aspiradores sem mostrá-lo.
struct ContaXiaomiView: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @Environment(\.dismiss) private var voltar
    @State private var usuario = ""
    @State private var senha = ""

    var body: some View {
        List {
            if !xiaomi.aviso.isEmpty {
                Section {
                    Text(xiaomi.aviso).foregroundColor(Cor.erro)
                    if let u = xiaomi.verificacaoURL {
                        Link("Abrir verificação da Xiaomi", destination: u)
                    }
                }.grupoStudio()
            }
            Section("Conta Xiaomi") {
                TextField("E-mail ou número da conta", text: $usuario)
                    .keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
                SecureField("Senha", text: $senha)
                Button(xiaomi.entrando ? "Entrando" : "Conectar conta") {
                    Task {
                        let ok = await xiaomi.conectarConta(usuario: usuario.trimmingCharacters(in: .whitespaces), senha: senha)
                        senha = ""
                        if ok { voltar() }
                    }
                }
                .botaoStudio(.principal).disabled(xiaomi.entrando || usuario.isEmpty || senha.isEmpty)
                .listRowBackground(Color.clear)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Conta Xiaomi")
    }
}

/// Estado da conta Xiaomi no menu Conta.
struct SecaoXiaomiNaConta: View {
    @EnvironmentObject var xiaomi: Xiaomi
    @State private var confirmando = false

    var body: some View {
        Section("Aspiradores Xiaomi") {
            if xiaomi.conta.isEmpty {
                Text("Conta não conectada.").foregroundColor(Cor.suave)
                NavigationLink("Conectar conta Xiaomi") { ContaXiaomiView() }
            } else {
                Text("Conta conectada: \(xiaomi.conta)").foregroundColor(Cor.texto)
                Button("Desconectar conta Xiaomi", role: .destructive) { confirmando = true }.botaoStudio(.secundario)
            }
        }
        .grupoStudio()
        .confirmationDialog("Desconectar a conta Xiaomi?", isPresented: $confirmando, titleVisibility: .visible) {
            Button("Desconectar", role: .destructive) { xiaomi.sairDaConta() }
            Button("Cancelar", role: .cancel) {}
        } message: { Text("Os aspiradores já adicionados continuam funcionando.") }
    }
}

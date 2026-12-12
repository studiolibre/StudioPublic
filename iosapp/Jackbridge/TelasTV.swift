import SwiftUI

/// Adicionar a TV: procura na rede, ou lê o endereço da tela pela câmera.
struct AdicionarTVView: View {
    @EnvironmentObject var tv: Televisao
    @Environment(\.dismiss) private var voltarUm
    @Environment(\.fecharAdicao) private var fechar
    private func voltar() { if let f = fechar { f() } else { voltarUm() } }
    @State private var endereco = ""

    var body: some View {
        List {
            if !tv.aviso.isEmpty {
                Text(tv.aviso).foregroundColor(Cor.erro).grupoStudio()
            }
            Section {
                Button(tv.procurando ? "Procurando televisões" : "Procurar televisão na rede") { Task { await tv.procurar() } }
                    .botaoStudio(.principal).disabled(tv.procurando).listRowBackground(Color.clear)
                NavigationLink("Ler a tela da televisão pela câmera") { LerTelaDaTVView() }.grupoStudio()
            }
            Section("Informar o endereço") {
                TextField("Endereço da televisão, como 192.168.0.20", text: $endereco)
                    .keyboardType(.numbersAndPunctuation).textInputAutocapitalization(.never).autocorrectionDisabled()
                Button("Usar este endereço") { Task { await tv.usarEndereco(endereco.trimmingCharacters(in: .whitespaces)); if tv.dados != nil { await tv.parear(); if tv.pareada { voltar() } } } }
                    .botaoStudio(.secundario).disabled(endereco.trimmingCharacters(in: .whitespaces).isEmpty)
            }.grupoStudio()
            if !tv.encontradas.isEmpty {
                Section("Televisões encontradas") {
                    ForEach(tv.encontradas) { d in
                        Button("\(d.nome), \(d.modelo)") {
                            tv.escolher(d)
                            Task { await tv.parear(); if tv.pareada { voltar() } }
                        }.botaoStudio(.secundario)
                    }.grupoStudio()
                }
            }
            if tv.dados != nil && !tv.pareada {
                Section("Permissão na TV") {
                    Text(tv.antiga ? "Quando o Jackbridge se conectar, a TV mostra um pedido de permissão. Aperte a seta para a esquerda do controle remoto da TV e depois o botão OK, em até 40 segundos; não é preciso ver a tela." : "Quando o Jackbridge se conectar, a TV mostra um pedido de permissão com Permitir já selecionado. Aperte o botão central, o OK, do controle remoto da TV em até 40 segundos; não é preciso ver a tela.")
                        .foregroundColor(Cor.suave).grupoStudio()
                    Button("Conectar de novo") { Task { await tv.parear(); if tv.pareada { voltar() } } }.botaoStudio(.principal)
                        .listRowBackground(Color.clear)
                }
            }
        }
        .temaStudio()
        .navigationTitle("Adicionar televisão")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Controle remoto da televisão.
struct ControleTVView: View {
    @EnvironmentObject var tv: Televisao
    @ObservedObject private var apelidos = Apelidos.shared
    @State private var confirmaEsquecer = false

    private func tecla(_ rotulo: String, _ codigo: String) -> some View {
        Button(rotulo) { Task { await tv.enviar([codigo]) } }.botaoStudio(.secundario).listRowBackground(Color.clear)
    }

    var body: some View {
        List {
            if !tv.aviso.isEmpty {
                Text(tv.aviso).foregroundColor(Cor.erro).grupoStudio()
            }
            Section("Energia") {
                Button(tv.antiga ? "Ligar ou desligar a TV" : (tv.ligada == true ? "Desligar a TV" : "Ligar a TV")) { Task { await tv.alternarEnergia() } }
                    .botaoStudio(.principal).listRowBackground(Color.clear)
            }
            Section("Volume") {
                tecla("Aumentar o volume", "KEY_VOLUP")
                tecla("Diminuir o volume", "KEY_VOLDOWN")
                tecla("Silenciar ou reativar o som", "KEY_MUTE")
            }
            Section("Canal") {
                tecla("Próximo canal", "KEY_CHUP")
                tecla("Canal anterior", "KEY_CHDOWN")
            }
            Section("Navegação") {
                if !tv.antiga { tecla("Início", "KEY_HOME") }
                tecla("Voltar", "KEY_RETURN")
                tecla("Para cima", "KEY_UP")
                tecla("Para baixo", "KEY_DOWN")
                tecla("Para a esquerda", "KEY_LEFT")
                tecla("Para a direita", "KEY_RIGHT")
                tecla("Confirmar", "KEY_ENTER")
                tecla("Menu", "KEY_MENU")
                tecla("Fonte de entrada", "KEY_SOURCE")
            }
            Section {
                NavigationLink("Ler a tela da televisão pela câmera") { LerTelaDaTVView() }.grupoStudio()
            }
            Section {
                if let d = tv.dados { BotaoRenomear(id: "tv-" + d.ip, original: d.nome) }
                Button("Esquecer esta TV") { confirmaEsquecer = true }.botaoStudio(.destrutivo).listRowBackground(Color.clear)
            }
        }
        .temaStudio()
        .navigationTitle(tv.dados.map { apelidos.nome("tv-" + $0.ip, $0.nome) } ?? "Televisão")
        .navigationBarTitleDisplayMode(.inline)
        .task { await tv.atualizarEstado() }
        .confirmationDialog("Esquecer esta TV? O Jackbridge deixa de controlá-la até você adicioná-la de novo.", isPresented: $confirmaEsquecer, titleVisibility: .visible) {
            Button("Esquecer a TV", role: .destructive) { tv.esquecer() }
            Button("Cancelar", role: .cancel) {}
        }
    }
}

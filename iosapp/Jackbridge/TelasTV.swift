import SwiftUI

/// Adicionar a TV: procura na rede, ou lê o endereço da tela pela câmera.
struct AdicionarTVView: View {
    @EnvironmentObject var tv: Televisao
    @Environment(\.dismiss) private var voltar

    var body: some View {
        List {
            if !tv.aviso.isEmpty {
                Text(tv.aviso).foregroundColor(Cor.erro).grupoStudio()
            }
            Section {
                Button(tv.procurando ? "Procurando TVs" : "Procurar TV na rede") { Task { await tv.procurar() } }
                    .botaoStudio(.principal).disabled(tv.procurando).listRowBackground(Color.clear)
                NavigationLink("Ler a tela da TV pela câmera") { LerTelaDaTVView() }.grupoStudio()
            }
            if !tv.encontradas.isEmpty {
                Section("TVs encontradas") {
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
                    Text("Quando o Jackbridge se conectar, a TV mostra um pedido de permissão. Aceite em Permitir, com o controle remoto.")
                        .foregroundColor(Cor.suave).grupoStudio()
                    Button("Conectar de novo") { Task { await tv.parear(); if tv.pareada { voltar() } } }.botaoStudio(.principal)
                        .listRowBackground(Color.clear)
                }
            }
        }
        .temaStudio()
        .navigationTitle("Adicionar TV")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Controle remoto da TV Samsung.
struct ControleTVView: View {
    @EnvironmentObject var tv: Televisao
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
                Button(tv.ligada == true ? "Desligar a TV" : "Ligar a TV") { Task { await tv.alternarEnergia() } }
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
                tecla("Início", "KEY_HOME")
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
                NavigationLink("Ler a tela da TV pela câmera") { LerTelaDaTVView() }.grupoStudio()
            }
            Section {
                Button("Esquecer esta TV") { confirmaEsquecer = true }.botaoStudio(.destrutivo).listRowBackground(Color.clear)
            }
        }
        .temaStudio()
        .navigationTitle(tv.dados?.nome ?? "TV Samsung")
        .navigationBarTitleDisplayMode(.inline)
        .task { await tv.atualizarEstado() }
        .confirmationDialog("Esquecer esta TV? O Jackbridge deixa de controlá-la até você adicioná-la de novo.", isPresented: $confirmaEsquecer, titleVisibility: .visible) {
            Button("Esquecer a TV", role: .destructive) { tv.esquecer() }
            Button("Cancelar", role: .cancel) {}
        }
    }
}

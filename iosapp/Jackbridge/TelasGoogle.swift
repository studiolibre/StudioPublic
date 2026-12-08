import SwiftUI

/// Lâmpadas do Google Home, na aba Lâmpadas. Não aparece sem o SDK nem sem a conta conectada.
struct SecaoDeLampadasGoogle: View {
    @EnvironmentObject var google: GoogleCasa
    @ObservedObject private var apelidos = Apelidos.shared

    var body: some View {
        if GoogleCasa.disponivel && google.conectada {
            Section("Google Home") {
                if google.lampadas.isEmpty {
                    Text("Nenhuma lâmpada encontrada no Google Home.").foregroundColor(Cor.suave)
                }
                ForEach(google.lampadas) { l in
                    HStack {
                        VStack(alignment: .leading) {
                            Text(apelidos.nome("google-" + l.id, l.nome)).foregroundColor(Cor.texto)
                            Text(l.ligada == true ? "Ligada" : (l.ligada == false ? "Desligada" : "Estado desconhecido"))
                                .font(.footnote).foregroundColor(Cor.suave)
                        }
                        Spacer()
                        Button(l.ligada == true ? "Desligar" : "Ligar") { Task { await google.alternar(l) } }
                            .botaoStudio(.secundario).disabled(google.ocupado)
                            .accessibilityLabel("\(l.ligada == true ? "Desligar" : "Ligar") \(apelidos.nome("google-" + l.id, l.nome))")
                    }
                    .renomeavel(id: "google-" + l.id, original: l.nome)
                }
            }.grupoStudio()
        }
    }
}

/// Grupo da tela Conta com a situação do Google Home. Não aparece sem o SDK.
struct SecaoGoogleNaConta: View {
    @EnvironmentObject var google: GoogleCasa
    @State private var confirmando = false

    var body: some View {
        if GoogleCasa.disponivel {
            Section("Google Home") {
                if google.conectada {
                    Text(google.lampadas.count == 1 ? "Conectado. 1 lâmpada." : "Conectado. \(google.lampadas.count) lâmpadas.")
                        .foregroundColor(Cor.texto)
                    Button("Desconectar do Google Home") { confirmando = true }.botaoStudio(.secundario)
                        .confirmationDialog("Desconectar do Google Home? As lâmpadas do Google deixam de aparecer no Jackbridge. Nada é apagado na sua conta.",
                                            isPresented: $confirmando, titleVisibility: .visible) {
                            Button("Desconectar", role: .destructive) { Task { await google.sair() } }
                            Button("Cancelar", role: .cancel) {}
                        }
                } else {
                    Text("Não conectado.").foregroundColor(Cor.suave)
                    Button("Conectar ao Google Home") { Task { await google.conectar() } }
                        .botaoStudio(.principal).disabled(google.ocupado)
                }
                if let a = google.aviso { Text(a).foregroundColor(Cor.suave) }
            }.grupoStudio()
        }
    }
}

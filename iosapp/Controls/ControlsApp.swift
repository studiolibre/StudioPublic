import SwiftUI

@main
struct ControlsApp: App {
    @UIApplicationDelegateAdaptor(AppDelegateControls.self) private var delegate
    @StateObject private var sessao = Sessao()

    var body: some Scene {
        WindowGroup {
            RaizView().environmentObject(sessao).tint(Cor.acento)
        }
    }
}

/// Sem sessão: tela de entrada. Com sessão: as abas que o papel da pessoa permite (no máximo 4, mais o botão Conta no topo).
struct RaizView: View {
    @EnvironmentObject var sessao: Sessao

    var body: some View {
        Group {
            if let conta = sessao.conta {
                AbasView(conta: conta).novidadesAoAbrir()
            } else if sessao.temToken {
                CarregandoView()
            } else {
                EntradaView()
            }
        }
        .task {
            if sessao.temToken && sessao.conta == nil {
                do { try await sessao.carregarConta() } catch {
                    sessao.aviso = (error as? LocalizedError)?.errorDescription ?? ""
                }
            }
        }
        .task(id: sessao.conta != nil) {
            if sessao.conta != nil { await Avisos.ativar(sessao) }
        }
        .onReceive(NotificationCenter.default.publisher(for: .tokenDeAvisos)) { n in
            if let t = n.object as? String { Task { await sessao.registrarAparelho(t) } }
        }
    }
}

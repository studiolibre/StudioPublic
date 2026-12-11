import SwiftUI

@main
struct JackbridgeApp: App {
    @UIApplicationDelegateAdaptor(AppDelegateJackbridge.self) private var delegate
    @Environment(\.scenePhase) private var fase
    @StateObject private var casa = Casa()
    @StateObject private var tv = Televisao()
    @StateObject private var tuya = Tuya()
    @StateObject private var xiaomi = Xiaomi()
    @StateObject private var google = GoogleCasa()
    @StateObject private var musica = MusicaDaLampada()
    @StateObject private var sessao = SessaoStudio()

    var body: some Scene {
        WindowGroup {
            RaizStudioView().environmentObject(sessao).environmentObject(casa).environmentObject(tv)
                .environmentObject(tuya).environmentObject(xiaomi).environmentObject(google).environmentObject(musica).tint(Cor.acento)
                .novidadesAoAbrir()
                .task { await google.iniciar() }
                .task { xiaomi.iniciarVigia() }
                .task { await AvisosCasa.pedirPermissao() }
                .onChange(of: fase) { nova in
                    xiaomi.ativo = nova == .active
                    if nova == .background { AvisosCasa.agendar(); musica.pararTudo(tuya: tuya) }
                    if nova == .active { Task { await xiaomi.verificarPresenca(); await tv.atualizarEstado() } }
                }
        }
    }
}

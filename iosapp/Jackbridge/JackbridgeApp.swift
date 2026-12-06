import SwiftUI

@main
struct JackbridgeApp: App {
    @StateObject private var casa = Casa()
    @StateObject private var tv = Televisao()
    @StateObject private var atalhos = Atalhos()
    @StateObject private var tuya = Tuya()

    var body: some Scene {
        WindowGroup {
            CasaView().environmentObject(casa).environmentObject(tv).environmentObject(atalhos)
                .environmentObject(tuya).tint(Cor.acento)
                .onOpenURL { atalhos.retorno($0) }
        }
    }
}

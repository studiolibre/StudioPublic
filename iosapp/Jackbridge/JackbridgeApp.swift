import SwiftUI

@main
struct JackbridgeApp: App {
    @StateObject private var casa = Casa()
    @StateObject private var tv = Televisao()
    @StateObject private var atalhos = Atalhos()

    var body: some Scene {
        WindowGroup {
            CasaView().environmentObject(casa).environmentObject(tv).environmentObject(atalhos).tint(Cor.acento)
                .onOpenURL { atalhos.retorno($0) }
        }
    }
}

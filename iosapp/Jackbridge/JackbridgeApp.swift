import SwiftUI

@main
struct JackbridgeApp: App {
    @StateObject private var casa = Casa()
    @StateObject private var tv = Televisao()
    @StateObject private var tuya = Tuya()
    @StateObject private var xiaomi = Xiaomi()
    @StateObject private var google = GoogleCasa()

    var body: some Scene {
        WindowGroup {
            CasaView().environmentObject(casa).environmentObject(tv)
                .environmentObject(tuya).environmentObject(xiaomi).environmentObject(google).tint(Cor.acento)
                .task { await google.iniciar() }
        }
    }
}

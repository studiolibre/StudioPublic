import SwiftUI

@main
struct JackbridgeApp: App {
    @StateObject private var casa = Casa()
    @StateObject private var tv = Televisao()
    @StateObject private var tuya = Tuya()
    @StateObject private var xiaomi = Xiaomi()

    var body: some Scene {
        WindowGroup {
            CasaView().environmentObject(casa).environmentObject(tv)
                .environmentObject(tuya).environmentObject(xiaomi).tint(Cor.acento)
        }
    }
}

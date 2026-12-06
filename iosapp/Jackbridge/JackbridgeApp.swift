import SwiftUI

@main
struct JackbridgeApp: App {
    @StateObject private var casa = Casa()
    @StateObject private var tv = Televisao()

    var body: some Scene {
        WindowGroup {
            CasaView().environmentObject(casa).environmentObject(tv).tint(Cor.acento)
        }
    }
}

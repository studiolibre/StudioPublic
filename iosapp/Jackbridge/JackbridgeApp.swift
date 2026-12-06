import SwiftUI

@main
struct JackbridgeApp: App {
    @StateObject private var casa = Casa()

    var body: some Scene {
        WindowGroup {
            CasaView().environmentObject(casa).tint(Cor.acento)
        }
    }
}

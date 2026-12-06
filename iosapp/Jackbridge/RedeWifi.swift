import Foundation
import CoreLocation
import NetworkExtension

/// Descobre o nome da rede Wi-Fi em que o iPhone está conectado (o iOS não permite listar as redes próximas).
final class RedeWifi: NSObject, ObservableObject, CLLocationManagerDelegate {
    @Published var nome = ""
    @Published var negada = false
    private let gerente = CLLocationManager()

    override init() {
        super.init()
        gerente.delegate = self
    }

    func atualizar() {
        switch gerente.authorizationStatus {
        case .notDetermined: gerente.requestWhenInUseAuthorization()
        case .authorizedWhenInUse, .authorizedAlways: buscar()
        default: DispatchQueue.main.async { self.negada = true }
        }
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        switch manager.authorizationStatus {
        case .authorizedWhenInUse, .authorizedAlways: negada = false; buscar()
        case .denied, .restricted: negada = true
        default: break
        }
    }

    private func buscar() {
        NEHotspotNetwork.fetchCurrent { rede in
            DispatchQueue.main.async { self.nome = rede?.ssid ?? "" }
        }
    }
}

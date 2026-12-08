import Foundation

/// Cor de uma lâmpada em palavras, para falar e para escolher sem ver a tela.
struct CorNomeada: Identifiable, Equatable {
    let nome: String
    /// Matiz 0 a 360 e saturação 0 a 100; nos brancos, `branco` guarda a temperatura de 0 (quente) a 100 (fria).
    let matiz: Int
    let saturacao: Int
    let branco: Int?
    var id: String { nome }
}

enum CoresDaLampada {
    static let brancos: [CorNomeada] = [
        CorNomeada(nome: "Branco quente", matiz: 0, saturacao: 0, branco: 0),
        CorNomeada(nome: "Branco morno", matiz: 0, saturacao: 0, branco: 25),
        CorNomeada(nome: "Branco neutro", matiz: 0, saturacao: 0, branco: 50),
        CorNomeada(nome: "Branco fresco", matiz: 0, saturacao: 0, branco: 75),
        CorNomeada(nome: "Branco frio", matiz: 0, saturacao: 0, branco: 100),
    ]

    static let coloridas: [CorNomeada] = [
        CorNomeada(nome: "Vermelho", matiz: 0, saturacao: 100, branco: nil),
        CorNomeada(nome: "Laranja", matiz: 28, saturacao: 100, branco: nil),
        CorNomeada(nome: "Amarelo", matiz: 55, saturacao: 100, branco: nil),
        CorNomeada(nome: "Verde", matiz: 120, saturacao: 100, branco: nil),
        CorNomeada(nome: "Verde-água", matiz: 165, saturacao: 100, branco: nil),
        CorNomeada(nome: "Azul-claro", matiz: 195, saturacao: 100, branco: nil),
        CorNomeada(nome: "Azul", matiz: 230, saturacao: 100, branco: nil),
        CorNomeada(nome: "Roxo", matiz: 275, saturacao: 100, branco: nil),
        CorNomeada(nome: "Rosa", matiz: 320, saturacao: 100, branco: nil),
    ]

    static var todas: [CorNomeada] { brancos + coloridas }

    /// Nome do matiz (0 a 360), pelas faixas das cores da lista.
    static func nomeDoMatiz(_ matiz: Int) -> String {
        let m = ((matiz % 360) + 360) % 360
        switch m {
        case 0..<15, 345..<360: return "Vermelho"
        case 15..<42: return "Laranja"
        case 42..<75: return "Amarelo"
        case 75..<150: return "Verde"
        case 150..<180: return "Verde-água"
        case 180..<212: return "Azul-claro"
        case 212..<255: return "Azul"
        case 255..<300: return "Roxo"
        default: return "Rosa"
        }
    }

    static func nomeDoBranco(_ temperatura: Int) -> String {
        switch temperatura {
        case ..<13: return "Branco quente"
        case 13..<38: return "Branco morno"
        case 38..<63: return "Branco neutro"
        case 63..<88: return "Branco fresco"
        default: return "Branco frio"
        }
    }

    /// Força da cor (saturação de 0 a 100) em cinco palavras, como o branco tem a temperatura.
    static func nomeDaIntensidade(_ saturacao: Int) -> String {
        switch saturacao {
        case ..<13: return "suave"
        case 13..<38: return "leve"
        case 38..<63: return "média"
        case 63..<88: return "forte"
        default: return "intensa"
        }
    }

    /// Cor atual dita em palavras: branco por temperatura ou o nome do matiz, com "claro" quando a saturação é baixa.
    static func descricao(modo: String?, matiz: Int?, saturacao: Int?, temperatura: Int?) -> String? {
        if modo == "colour", let m = matiz {
            let s = saturacao ?? 100
            if s < 8 { return "Branco" }
            return "\(nomeDoMatiz(m)) \(nomeDaIntensidade(s))"
        }
        if let t = temperatura { return nomeDoBranco(t) }
        if let m = matiz { return nomeDoMatiz(m) }
        return nil
    }

    /// Nome da opção da lista que corresponde à cor atual, para marcar a escolha.
    static func escolhaAtual(modo: String?, matiz: Int?, saturacao: Int?, temperatura: Int?) -> String? {
        if modo == "colour", let m = matiz, (saturacao ?? 100) >= 8 { return nomeDoMatiz(m) }
        if let t = temperatura { return nomeDoBranco(t) }
        return nil
    }
}

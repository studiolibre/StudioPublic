import SwiftUI

/// Telas do menu Conta: Notificações (cada aviso enviado pelo app, com acesso de novo à tela de destino) e Ajuda (perguntas frequentes e mensagem ao suporte).
struct AvisoApp: Decodable, Identifiable {
    let id: Int
    let quando: String
    let titulo: String
    let texto: String
    let destino: String
}
struct RespostaAvisos: Decodable { let avisos: [AvisoApp] }
struct PerguntaFrequente: Decodable, Identifiable { let pergunta: String; let resposta: String; var id: String { pergunta } }
struct RespostaAjuda: Decodable { let perguntas: [PerguntaFrequente]; let assuntos: [OpcaoPerfil] }
struct RespostaMensagem: Decodable { let protocolo: String; let texto: String }

extension Painel {
    static func avisos() async throws -> [AvisoApp] {
        let dados = try await chamar("conta/avisos")
        guard let r = try? JSONDecoder().decode(RespostaAvisos.self, from: dados) else { throw ErroPainel.formato }
        return r.avisos
    }

    static func ajuda() async throws -> RespostaAjuda {
        // As perguntas frequentes vão dentro do app: a Ajuda abre mesmo sem rede.
        guard let url = Bundle.main.url(forResource: "AjudaSaude", withExtension: "json"), let dados = try? Data(contentsOf: url),
              let r = try? JSONDecoder().decode(RespostaAjuda.self, from: dados) else { throw ErroPainel.formato }
        return r
    }

    static func enviarMensagem(assunto: String, mensagem: String) async throws -> RespostaMensagem {
        let dados = try await chamar("conta/ajuda", corpo: ["assunto": assunto, "mensagem": mensagem])
        guard let r = try? JSONDecoder().decode(RespostaMensagem.self, from: dados) else { throw ErroPainel.formato }
        return r
    }
}

/// "7 de dezembro às 19h36", a partir do horário que o servidor registrou.
func quandoPorExtenso(_ iso: String) -> String {
    let lei = DateFormatter()
    lei.locale = Locale(identifier: "en_US_POSIX")
    lei.dateFormat = "yyyy-MM-dd'T'HH:mm:ssZ"
    guard let d = lei.date(from: iso) else { return iso }
    let f = DateFormatter()
    f.locale = Locale(identifier: "pt_BR")
    f.dateFormat = "d 'de' MMMM 'às' HH'h'mm"
    return f.string(from: d)
}

struct NotificacoesView: View {
    @EnvironmentObject private var estado: Estado
    @Environment(\.dismiss) private var voltar
    @State private var avisos: [AvisoApp]?
    @State private var erro: String?

    var body: some View {
        List {
            if let erro = erro {
                Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio()
            }
            if let avisos = avisos {
                if avisos.isEmpty {
                    Section { Text("Nenhuma notificação ainda. Os avisos que o app enviar aparecem aqui, e você pode abrir cada um de novo.").foregroundColor(Cor.suave) }.grupoStudio()
                } else {
                    Section("Mais recentes primeiro") {
                        ForEach(avisos) { a in
                            Button {
                                guard !a.destino.isEmpty else { return }
                                estado.destino = a.destino
                                voltar()
                            } label: {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(a.titulo).font(.headline).foregroundColor(Cor.texto)
                                    if !a.texto.isEmpty { Text(a.texto).foregroundColor(Cor.texto) }
                                    Text(quandoPorExtenso(a.quando)).font(.footnote).foregroundColor(Cor.suave)
                                }
                            }
                            .accessibilityElement(children: .combine)
                            .accessibilityHint(a.destino.isEmpty ? "" : "Abre a tela do aviso.")
                        }
                    }.grupoStudio()
                }
            } else if erro == nil {
                Text("Carregando.")
            }
        }
        .temaStudio()
        .navigationTitle("Notificações")
        .task {
            do { avisos = try await Painel.avisos(); erro = nil } catch {
                erro = (error as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Tente de novo."
            }
        }
    }
}

struct AjudaView: View {
    @State private var ajuda: RespostaAjuda?
    @State private var assunto = "duvida"
    @State private var mensagem = ""
    @State private var enviando = false
    @State private var resultado: String?
    @State private var erro: String?

    private var pronta: Bool { mensagem.trimmingCharacters(in: .whitespacesAndNewlines).count >= 10 && !enviando }

    var body: some View {
        Form {
            if let erro = erro {
                Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio()
            }
            if let resultado = resultado {
                Section("Mensagem enviada") { Text(resultado).foregroundColor(Cor.texto) }.grupoStudio()
            }
            if let a = ajuda {
                Section("Perguntas frequentes") {
                    ForEach(a.perguntas) { p in
                        DisclosureGroup(p.pergunta) { Text(p.resposta).foregroundColor(Cor.texto) }
                    }
                }.grupoStudio()
                Section("Enviar uma mensagem ao suporte") {
                    Picker("Assunto", selection: $assunto) { ForEach(a.assuntos) { Text($0.rotulo).tag($0.valor) } }
                    TextField("Mensagem, com pelo menos 10 caracteres", text: $mensagem, axis: .vertical).lineLimit(4...10)
                    Button(enviando ? "Enviando, aguarde" : "Enviar mensagem") { Task { await enviar() } }.botaoStudio(.principal).disabled(!pronta)
                }.grupoStudio()
            } else if erro == nil {
                Text("Carregando.")
            }
            Section("Sobre o app") {
                Text("O app lê os dados do app Saúde deste aparelho e os traz para o seu Studio Health. A leitura é só de consulta: nada é gravado no app Saúde.")
                Text("Os dados ficam na sua conta do Studio Health. Eles não são vendidos, não são compartilhados com anunciantes nem repassados a outras empresas.")
                Text("Para parar a coleta, saia da conta no menu Conta ou retire a permissão em Ajustes do iPhone, Saúde, Acesso a Dados e Aparelhos.")
                let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
                let c = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?"
                Text("Versão \(v), compilação \(c)")
                Text("© \(Calendar.current.component(.year, from: Date())) StudioLibre. Todos os direitos reservados.").font(.footnote)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Ajuda")
        .task {
            do { ajuda = try await Painel.ajuda(); erro = nil } catch {
                erro = (error as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Tente de novo."
            }
        }
    }

    private func enviar() async {
        enviando = true
        defer { enviando = false }
        do {
            let r = try await Painel.enviarMensagem(assunto: assunto, mensagem: mensagem)
            resultado = r.texto
            erro = nil
            mensagem = ""
            anunciar(r.texto)
        } catch {
            let t = (error as? LocalizedError)?.errorDescription ?? "Não foi possível enviar. Tente de novo."
            erro = t
            anunciar(t)
        }
    }
}

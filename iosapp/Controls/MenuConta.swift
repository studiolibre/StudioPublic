import SwiftUI

/// Menu Conta padronizado dos apps: Perfil (nome preferido, sexo biológico, identidade de gênero e nascimento), Notificações e Ajuda.
struct OpcaoLista: Decodable, Identifiable { let valor: String; let rotulo: String; var id: String { valor } }
struct OpcoesPerfilComum: Decodable { let sexos: [OpcaoLista]; let generos: [OpcaoLista] }
struct PerfilComum: Decodable {
    let nome: String
    let nome_exibido: String
    let nome_conta: String
    let sexo: String
    let genero: String
    let nascimento: String
    let opcoes: OpcoesPerfilComum
}
struct AvisoApp: Decodable, Identifiable { let id: Int; let quando: String; let titulo: String; let texto: String; let destino: String }
struct RespostaAvisos: Decodable { let avisos: [AvisoApp] }
struct PerguntaFrequente: Decodable, Identifiable { let pergunta: String; let resposta: String; var id: String { pergunta } }
struct RespostaAjuda: Decodable { let perguntas: [PerguntaFrequente]; let assuntos: [OpcaoLista] }
struct RespostaMensagem: Decodable { let protocolo: String; let texto: String }

extension Sessao {
    func perfilComum() async throws -> PerfilComum { try await buscar("conta/perfil") }

    func definirPerfil(_ campo: String, _ valor: String) async throws -> PerfilComum {
        let d = try await pedir("POST", "conta/perfil", corpo: ["campo": campo, "valor": valor])
        guard let r = try? JSONDecoder().decode(PerfilComum.self, from: d) else { throw ErroControls.formato }
        return r
    }

    func enviarMensagem(assunto: String, mensagem: String) async throws -> RespostaMensagem {
        let d = try await pedir("POST", "conta/ajuda", corpo: ["assunto": assunto, "mensagem": mensagem])
        guard let r = try? JSONDecoder().decode(RespostaMensagem.self, from: d) else { throw ErroControls.formato }
        return r
    }
}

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

private func textoDoErro(_ e: Error) -> String { (e as? LocalizedError)?.errorDescription ?? "Sem conexão com o servidor. Tente de novo." }

struct PerfilView: View {
    @EnvironmentObject var sessao: Sessao
    @State private var perfil: PerfilComum?
    @State private var nome = ""
    @State private var nascimento = Date()
    @State private var mostrandoData = false
    @State private var erro: String?
    @State private var aviso: String?
    @FocusState private var focoNome: Bool

    private static let iso: DateFormatter = {
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"; return f
    }()

    var body: some View {
        Form {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if let aviso = aviso { Section("Salvo") { Text(aviso) }.grupoStudio() }
            if let p = perfil {
                Section("Dados pessoais") {
                    TextField("Nome pelo qual prefere ser chamado", text: $nome).textContentType(.name).focused($focoNome).submitLabel(.done)
                        .onSubmit { Task { await gravar("nome", nome) } }
                        .onChange(of: focoNome) { foco in if !foco && nome != p.nome { Task { await gravar("nome", nome) } } }
                    if !p.nome_conta.isEmpty { Text("Nome da conta: \(p.nome_conta)").font(.footnote).foregroundColor(Cor.suave) }
                    Picker("Sexo biológico", selection: ligacao("sexo", p.sexo)) { ForEach(p.opcoes.sexos) { Text($0.rotulo).tag($0.valor) } }
                    Picker("Identidade de gênero", selection: ligacao("genero", p.genero)) { ForEach(p.opcoes.generos) { Text($0.rotulo).tag($0.valor) } }
                    if p.nascimento.isEmpty && !mostrandoData {
                        Button("Informar a data de nascimento") { mostrandoData = true }.botaoStudio(.secundario)
                    } else {
                        DatePicker("Data de nascimento", selection: $nascimento, in: ...Date(), displayedComponents: .date)
                            .environment(\.locale, Locale(identifier: "pt_BR"))
                            .onChange(of: nascimento) { nova in Task { await gravar("nascimento", Self.iso.string(from: nova)) } }
                    }
                }.grupoStudio()
            } else if erro == nil {
                Text("Carregando.")
            }
        }
        .temaStudio()
        .navigationTitle("Perfil")
        .task { await carregar() }
        .onDisappear { if let p = perfil, nome != p.nome { Task { await gravar("nome", nome) } } }
    }

    private func ligacao(_ campo: String, _ atual: String) -> Binding<String> {
        Binding(get: { atual }, set: { novo in Task { await gravar(campo, novo) } })
    }

    private func carregar() async {
        do {
            let p = try await sessao.perfilComum()
            aplicar(p, preservandoData: false)
            erro = nil
        } catch { erro = textoDoErro(error) }
    }

    private func aplicar(_ p: PerfilComum, preservandoData: Bool) {
        perfil = p
        nome = p.nome
        if !preservandoData, let d = Self.iso.date(from: p.nascimento) { nascimento = d }
    }

    private func gravar(_ campo: String, _ valor: String) async {
        do {
            let p = try await sessao.definirPerfil(campo, valor)
            aplicar(p, preservandoData: campo == "nascimento")
            erro = nil
            aviso = "Salvo."
            anunciar("Salvo.")
        } catch {
            let t = textoDoErro(error)
            erro = t
            anunciar(t)
        }
    }
}

struct NotificacoesView: View {
    @EnvironmentObject var sessao: Sessao
    @ObservedObject private var destino = DestinoAviso.compartilhado
    @Environment(\.dismiss) private var voltar
    @State private var avisos: [AvisoApp]?
    @State private var erro: String?

    var body: some View {
        List {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if let avisos = avisos {
                if avisos.isEmpty {
                    Section { Text("Nenhuma notificação ainda. Os avisos que o app enviar aparecem aqui, e você pode abrir cada um de novo.").foregroundColor(Cor.suave) }.grupoStudio()
                } else {
                    Section("Mais recentes primeiro") {
                        ForEach(avisos) { a in
                            Button {
                                guard !a.destino.isEmpty else { return }
                                destino.chave = a.destino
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
            do { let r: RespostaAvisos = try await sessao.buscar("conta/avisos"); avisos = r.avisos; erro = nil } catch { erro = textoDoErro(error) }
        }
    }
}

struct AjudaView: View {
    @EnvironmentObject var sessao: Sessao
    @State private var ajuda: RespostaAjuda?
    @State private var assunto = "duvida"
    @State private var mensagem = ""
    @State private var enviando = false
    @State private var resultado: String?
    @State private var erro: String?

    private var pronta: Bool { mensagem.trimmingCharacters(in: .whitespacesAndNewlines).count >= 10 && !enviando }

    var body: some View {
        Form {
            if let erro = erro { Section("Alerta") { Text(erro).foregroundColor(Cor.erro) }.grupoStudio() }
            if let resultado = resultado { Section("Mensagem enviada") { Text(resultado).foregroundColor(Cor.texto) }.grupoStudio() }
            if let a = ajuda {
                Section("Perguntas frequentes") {
                    ForEach(a.perguntas) { p in DisclosureGroup(p.pergunta) { Text(p.resposta).foregroundColor(Cor.texto) } }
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
                Text("O Controls mostra a situação dos serviços do StudioLibre e permite administrar o StudioLibre conforme o seu papel: serviços, usuários, suporte e, para o dono, terminal, variáveis, nuvem e manutenção.")
                let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
                let c = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?"
                Text("Versão \(v), compilação \(c)")
                Text("© \(Calendar.current.component(.year, from: Date())) StudioLibre. Todos os direitos reservados.").font(.footnote)
            }.grupoStudio()
        }
        .temaStudio()
        .navigationTitle("Ajuda")
        .task { do { ajuda = try await sessao.buscar("conta/ajuda"); erro = nil } catch { erro = textoDoErro(error) } }
    }

    private func enviar() async {
        enviando = true
        defer { enviando = false }
        do {
            let r = try await sessao.enviarMensagem(assunto: assunto, mensagem: mensagem)
            resultado = r.texto; erro = nil; mensagem = ""
            anunciar(r.texto)
        } catch {
            let t = textoDoErro(error)
            erro = t
            anunciar(t)
        }
    }
}

import SwiftUI
import UIKit

/// Ajustes: botão no topo, nunca aba. As subabas ficam no topo da tela: Dados, Avisos, Lembretes e Ajuda (Ajuda por último).
struct AjustesView: View {
    @State private var atual = 0
    private let titulos = ["Dados", "Avisos", "Lembretes", "Ajuda"]

    var body: some View {
        SubabasView(titulos: titulos, atual: $atual) { i in
            switch i {
            case 0: DadosView()
            case 1: AvisosView()
            case 2: LembretesView()
            default: AjudaView()
            }
        }
        .navigationTitle("Ajustes")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar(.hidden, for: .tabBar)
    }
}

/// Conexão, permissões do app Saúde, coleta automática e leitura de hoje neste aparelho.
struct DadosView: View {
    @EnvironmentObject private var estado: Estado
    @State private var linhas: [(String, String)] = []
    @State private var aviso: String?
    @AppStorage("redacaoIA") private var redacaoIA = false

    var body: some View {
        Form {
            Section("Conexão") {
                Text(estado.conectado ? "Conectado" : "Não conectado")
                if let data = estado.ultimoEnvio {
                    Text("Última coleta: \(data.formatted(date: .abbreviated, time: .shortened))")
                } else {
                    Text("Nenhuma coleta feita ainda.")
                }
                if !estado.conectado { Text("Entre na sua conta, pelo menu Conta, para começar a coletar.") }
            }.grupoStudio()
            if let erro = estado.erro {
                Section("Alerta") {
                    Text(Avisos.explicarPermissao(erro, notificacao: false) ?? erro).foregroundColor(Cor.erro)
                    if Avisos.explicarPermissao(erro) != nil {
                        Button("Abrir o app Saúde") {
                            if let u = URL(string: "x-apple-health://") { UIApplication.shared.open(u) }
                        }.botaoStudio(.secundario)
                    }
                }.grupoStudio()
            }
            if let mensagem = estado.mensagem { Section { Text(mensagem) }.grupoStudio() }
            if Redator.disponivel {
                Section("Resumos dos gráficos") {
                    Toggle("Redigir os resumos com o Apple Intelligence", isOn: $redacaoIA)
                    Text("A redação é feita no próprio iPhone e pode trocar o texto do resumo alguns segundos depois de abrir o gráfico. Os números continuam os mesmos.").font(.footnote)
                }.grupoStudio()
            }
            Section("Coleta") {
                Button(estado.enviando ? "Coletando, aguarde" : "Coletar agora") {
                    Task { await Envio.sincronizar(origem: .manual) }
                }.botaoStudio(.principal)
                .disabled(estado.enviando || !estado.conectado)
                Button(estado.permissaoPedida ? "Rever permissões do app Saúde" : "Permitir leitura dos dados") {
                    Task {
                        do {
                            try await Saude.compartilhado.pedirPermissao()
                            estado.permissaoPedida = true
                            aviso = nil
                            await recarregar()
                        } catch {
                            aviso = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
                        }
                    }
                }.botaoStudio(.secundario)
                Toggle("Coletar automaticamente em segundo plano", isOn: Binding(
                    get: { estado.envioAutomatico },
                    set: { ligar in
                        estado.envioAutomatico = ligar
                        if ligar { Saude.compartilhado.iniciarObservadores() } else { Saude.compartilhado.pararObservadores() }
                    }))
                    .disabled(!estado.conectado || !estado.permissaoPedida)
            }.grupoStudio()
            SecaoPermissoes()
            if let aviso = aviso { Section("Alerta") { Text(aviso).foregroundColor(Cor.erro) }.grupoStudio() }
            Section("Hoje neste aparelho") {
                if linhas.isEmpty {
                    Text("Sem dados para mostrar. Permita a leitura do app Saúde e use o relógio ou o iPhone por algumas horas.")
                } else {
                    ForEach(linhas, id: \.0) { rotulo, valor in LabeledContent(rotulo, value: valor) }
                }
            }.grupoStudio()
            Text("O Studio Health não substitui um profissional de saúde.").font(.footnote)
        }.temaStudio()
        // O aviso de resultado some sozinho depois de alguns segundos.
        .task(id: estado.mensagem) {
            guard estado.mensagem != nil else { return }
            try? await Task.sleep(nanoseconds: 5_000_000_000)
            estado.mensagem = nil
        }
        .task {
            // Tipos de dado acrescentados em versões novas: o iOS só mostra a folha de permissão para o que ainda não foi pedido.
            if estado.permissaoPedida { try? await Saude.compartilhado.pedirPermissao() }
            await recarregar()
        }
        .refreshable { await recarregar() }
        .onDisappear { estado.mensagem = nil }
    }

    private func recarregar() async {
        guard estado.permissaoPedida else { return }
        linhas = await Saude.compartilhado.resumoDeHoje()
    }
}

struct AvisosView: View {
    @EnvironmentObject private var estado: Estado
    @State private var aviso: String?

    var body: some View {
        Form {
            Section("Avisos do Studio Health") {
                Toggle("Receber os avisos do Studio Health neste aparelho", isOn: Binding(
                    get: { estado.notificacoes },
                    set: { ligar in
                        Task {
                            if ligar {
                                if await Avisos.ativarNotificacoes() {
                                    estado.notificacoes = true
                                    if let t = Avisos.tokenAparelho { try? await Painel.registrarAparelho(t) }
                                    dizer("Avisos do Studio Health ligados neste aparelho.")
                                } else {
                                    estado.notificacoes = false
                                    dizer("O iPhone não permitiu notificações. Libere em Ajustes do iPhone, Notificações, Studio Health.")
                                }
                            } else {
                                estado.notificacoes = false
                                await Avisos.desativarNotificacoes()
                                dizer("Avisos do Studio Health desligados neste aparelho.")
                            }
                        }
                    }))
            }.grupoStudio()
            Section("Coleta") {
                Toggle("Avisar se a coleta falhar ou parar", isOn: Binding(
                    get: { estado.avisos },
                    set: { ligar in
                        if ligar {
                            Task {
                                if await Avisos.pedirPermissao() {
                                    estado.avisos = true
                                    await Avisos.agendarParado()
                                    dizer("Avisos ligados.")
                                } else {
                                    estado.avisos = false
                                    dizer("O iPhone não permitiu notificações. Libere em Ajustes do iPhone, Notificações, Studio Health.")
                                }
                            }
                        } else {
                            estado.avisos = false
                            Avisos.cancelarTodos()
                            dizer("Avisos desligados.")
                        }
                    }))
                if let aviso = aviso { Text(aviso) }
            }.grupoStudio()
        }.temaStudio()
    }

    private func dizer(_ texto: String) { aviso = texto; anunciar(texto) }
}

struct AjudaView: View {
    var body: some View {
        Form {
            Section("Ajuda") {
                Text("O app lê os dados do app Saúde deste aparelho e os traz para o seu Studio Health. A leitura é só de consulta: nada é gravado no app Saúde.")
                Text("Os dados ficam na sua conta do Studio Health. Eles não são vendidos, não são compartilhados com anunciantes nem repassados a outras empresas.")
                Text("Para parar a coleta, saia da conta no menu Conta ou retire a permissão em Ajustes do iPhone, Saúde, Acesso a Dados e Aparelhos.")
            }.grupoStudio()
            Section("Versão") {
                let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
                let c = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "?"
                Text("Versão \(v), compilação \(c)")
            }.grupoStudio()
            Section {
                Text("© \(Calendar.current.component(.year, from: Date())) StudioLibre. Todos os direitos reservados.").font(.footnote)
            }.grupoStudio()
        }.temaStudio()
    }
}

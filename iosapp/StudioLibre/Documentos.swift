import SwiftUI
import UIKit
import UniformTypeIdentifiers
import VisionKit

/// Prontuário: exames, consultas, receitas e documentos. Os documentos entram pela câmera (digitalização) ou por um arquivo do aparelho.
struct ProntuarioView: View {
    @Binding var atual: Int
    private let secoes: [Painel.Secao] = Painel.prontuario

    var body: some View {
        SubabasView(titulos: secoes.map { $0.titulo } + ["Documentos"], atual: $atual) { i in
            if i < secoes.count && secoes[i].chave == "exames" {
                ExamesView()
            } else if i < secoes.count {
                RelatorioView(chave: secoes[i].chave, titulo: secoes[i].titulo).id(secoes[i].chave)
            } else {
                DocumentosView()
            }
        }
        .navigationTitle("Prontuário")
        .navigationBarTitleDisplayMode(.inline)
        .topoPadrao()
    }
}

/// Adicionar um documento e ver os já recebidos.
struct DocumentosView: View {
    @State private var camera = false
    @State private var arquivo = false
    @State private var enviando = false
    @State private var aviso: String?
    @State private var erro: String?
    @State private var confirmados: [DocumentoConfirmado] = []
    @State private var verConfirmados = false
    @State private var aConferir: [DocumentoAConferir] = []
    @State private var aguardando: [DocumentoAguardando] = []
    @State private var acompanhando = false
    /// Documentos cuja decisão (guardar ou descartar) já foi pedida e ainda está sendo processada: id -> ação.
    @State private var processando: [Int: String] = [:]
    @State private var descartados: [DocumentoDescartado] = []
    @State private var idConferir: Int?
    @State private var abrirConferir = false

    var body: some View {
        List {
            Section("Adicionar documento") {
                if VNDocumentCameraViewController.isSupported {
                    Button("Digitalizar com a câmera") { camera = true }.botaoStudio(.principal).disabled(enviando)
                }
                Button("Escolher um arquivo") { arquivo = true }.botaoStudio(.secundario).disabled(enviando)
                if enviando { Text("Adicionando, aguarde.") }
                if let aviso = aviso { Text(aviso) }
                if let erro = erro { Text(erro).foregroundColor(Cor.erro) }
            }.grupoStudio()
            Section("Recebidos") {
                if confirmados.isEmpty && aConferir.isEmpty && descartados.isEmpty && aguardando.isEmpty {
                    Text("Nenhum documento recebido ainda. Adicione um exame, uma receita ou um encaminhamento; o Studio Health lê o documento e avisa quando houver o que conferir.")
                } else {
                    // Arquivo recebido que ainda não foi lido: só a linha de situação (o botão Conferir aparece quando a leitura termina).
                    ForEach(aguardando) { a in
                        Text("\(a.nome), aguardando processamento")
                    }
                    // Documento que aguarda conferência: uma linha de texto e, logo abaixo, o botão Conferir.
                    ForEach(aConferir) { d in
                        VStack(alignment: .leading, spacing: 8) {
                            if let acao = processando[d.id] {
                                // Decisão já pedida: só a situação, sem botões, até o servidor terminar.
                                Text("\(Self.rotulo(d.tipo, d.dia, d.detalhe)), aguardando processamento\(acao == "descartar" ? " (descarte)" : "")")
                            } else {
                                Text("\(Self.rotulo(d.tipo, d.dia, d.detalhe)), pendente")
                                Button("Conferir") { idConferir = d.id; abrirConferir = true }
                                    .botaoStudio(.principal)
                                BotaoOriginal(id: d.id, arquivo: d.arquivo ?? "", rotulo: Self.rotulo(d.tipo, d.dia, d.detalhe))
                            }
                        }
                    }
                    ForEach(descartados) { d in
                        VStack(alignment: .leading, spacing: 8) {
                            Text("\(Self.rotulo(d.tipo, d.dia, d.detalhe)), descartado")
                            Button("Reabrir") { Task { await reabrir(d.id) } }.botaoStudio(.secundario)
                            BotaoOriginal(id: d.id, arquivo: d.arquivo, rotulo: Self.rotulo(d.tipo, d.dia, d.detalhe))
                        }
                    }
                    // Só os mais recentes ficam na lista; os demais abrem numa janela com filtro de mês e ano.
                    ForEach(confirmados.prefix(Self.recentes)) { d in
                        VStack(alignment: .leading, spacing: 8) {
                            Text("\(Self.rotulo(d.tipo, d.dia, d.detalhe)), confirmado")
                            BotaoOriginal(id: d.id, arquivo: d.arquivo ?? "", rotulo: Self.rotulo(d.tipo, d.dia, d.detalhe))
                        }
                    }
                    if confirmados.count > Self.recentes {
                        Button("Ver todos os confirmados (\(confirmados.count))") { verConfirmados = true }.botaoStudio(.secundario)
                    }
                }
            }.grupoStudio()
            Text("O Studio Health não substitui um profissional de saúde.").font(.footnote)
        }.temaStudio()
        .avisoTemporario($aviso)
        .sheet(isPresented: $verConfirmados) { ConfirmadosView(documentos: confirmados) }
        .navigationDestination(isPresented: $abrirConferir) { ConferirView(soId: idConferir, delegar: delegar) }
        .onChange(of: abrirConferir) { aberta in
            if !aberta { Task { await recarregar() } }   // ao voltar da conferência a lista já mostra o que mudou
        }
        .task { await recarregar(); await acompanhar() }
        .refreshable { await recarregar() }
        .fullScreenCover(isPresented: $camera) {
            CameraDocumento { pdf in
                camera = false
                if let pdf = pdf {
                    let f = DateFormatter(); f.locale = Locale(identifier: "pt_BR"); f.dateFormat = "dd-MM-yyyy 'às' HH.mm"
                    Task { await adicionar([(pdf, "Digitalização de \(f.string(from: Date())).pdf")]) }
                }
            }
            .ignoresSafeArea()
        }
        .fileImporter(isPresented: $arquivo, allowedContentTypes: [.pdf, .image], allowsMultipleSelection: true) { resultado in
            guard case .success(let urls) = resultado, !urls.isEmpty else { return }
            var lidos: [(Data, String)] = []
            var naoAbriu: [String] = []
            for url in urls {
                let acesso = url.startAccessingSecurityScopedResource()
                defer { if acesso { url.stopAccessingSecurityScopedResource() } }
                if let dados = try? Data(contentsOf: url) { lidos.append((dados, url.lastPathComponent)) } else { naoAbriu.append(url.lastPathComponent) }
            }
            if lidos.isEmpty {
                let t = naoAbriu.count == 1 ? "Não consegui abrir o arquivo \(naoAbriu[0])." : "Não consegui abrir os arquivos escolhidos."
                erro = t
                anunciar(t)
                return
            }
            Task { await adicionar(lidos, naoAbriu: naoAbriu) }
        }
    }

    /// Envia um ou mais documentos, um de cada vez, e diz quais foram recebidos e quais falharam.
    private func adicionar(_ docs: [(Data, String)], naoAbriu: [String] = []) async {
        enviando = true; aviso = nil; erro = nil
        defer { enviando = false }
        var recebidos: [String] = []
        var falhas: [String] = naoAbriu
        var motivo: String?
        for (dados, nome) in docs {
            do {
                try await Painel.adicionarDocumento(dados, nome: nome)
                recebidos.append(nome)
            } catch {
                falhas.append(nome)
                motivo = (error as? LocalizedError)?.errorDescription
            }
        }
        if !recebidos.isEmpty {
            let lista = recebidos.joined(separator: "; ")
            let quando = "O Studio Health vai ler e avisar quando houver o que conferir."
            aviso = recebidos.count == 1 ? "Recebido: \(lista). \(quando)" : "Recebidos \(recebidos.count) documentos: \(lista). \(quando)"
            anunciar(aviso ?? "")
            await recarregar()
            await acompanhar()
        }
        if !falhas.isEmpty {
            let lista = falhas.joined(separator: "; ")
            let t = (falhas.count == 1 ? "Não consegui adicionar \(lista)." : "Não consegui adicionar \(falhas.count) documentos: \(lista).") + " " + (motivo ?? "Tente de novo.")
            erro = t
            anunciar(t)
        }
    }

    private func recarregar() async {
        do {
            let c = try await Painel.conferencia()
            aConferir = c.documentos
            aguardando = c.aguardando ?? []
            descartados = c.descartados ?? []
            confirmados = c.confirmados ?? []
            erro = nil
        } catch {
            erro = (error as? LocalizedError)?.errorDescription ?? "Não consegui carregar os documentos. Puxe a tela para baixo para tentar de novo."
        }
    }

    /// Pedido da conferência: a tela de conferência fecha na hora e a lista mostra "aguardando processamento" até o servidor responder.
    private func delegar(_ id: Int, _ acao: String, _ dia: String, _ sem: [Int]) {
        processando[id] = acao
        aviso = acao == "confirmar" ? "Documento enviado para processamento." : "Descarte enviado para processamento."
        erro = nil
        anunciar(aviso ?? "")
        Task {
            var falhou: String?
            do {
                try await Painel.decidir(id, acao: acao, dia: dia, sem: sem)
            } catch {
                falhou = (error as? LocalizedError)?.errorDescription ?? "Tente de novo."
            }
            await recarregar()
            processando[id] = nil
            if let f = falhou, aConferir.contains(where: { $0.id == id }) {
                // O servidor pode ter concluído mesmo sem resposta: só avisa se o documento ainda aguarda conferência.
                let t = "Não consegui concluir o documento \(id). " + f + " Toque em Conferir para tentar de novo."
                erro = t; aviso = nil
                anunciar(t)
            } else {
                aviso = acao == "confirmar" ? "Documento guardado nos seus registros." : "Documento descartado."
                anunciar(aviso ?? "")
            }
        }
    }

    /// Enquanto houver arquivo esperando a leitura, atualiza a lista a cada poucos segundos (no máximo cerca de 4 minutos).
    private func acompanhar() async {
        guard !acompanhando else { return }
        acompanhando = true
        defer { acompanhando = false }
        var voltas = 0
        while !aguardando.isEmpty && voltas < 30 && !Task.isCancelled {
            try? await Task.sleep(nanoseconds: 8_000_000_000)
            await recarregar()
            voltas += 1
        }
    }

    /// Quantos documentos confirmados ficam na lista; o restante abre em "Ver todos os confirmados".
    static let recentes = 3

    /// "Receita, 20/11/2026, Donaren" a partir do tipo, do dia (AAAA-MM-DD) e do detalhe que o servidor devolve; o detalhe distingue documentos do mesmo tipo e dia.
    static func rotulo(_ tipo: String, _ dia: String, _ detalhe: String? = nil) -> String {
        let t = tipo.prefix(1).uppercased() + tipo.dropFirst()
        let p = dia.split(separator: "-")
        let base = p.count == 3 ? "\(t), \(p[2])/\(p[1])/\(p[0])" : t
        if let d = detalhe, !d.isEmpty { return base + ", " + d }
        return base
    }

    private func reabrir(_ id: Int) async {
        do {
            try await Painel.decidir(id, acao: "reabrir")
            aviso = "Documento devolvido à conferência."
            anunciar("Documento devolvido à conferência.")
            await recarregar()
        } catch {
            erro = (error as? LocalizedError)?.errorDescription ?? "Não consegui reabrir o documento. Tente de novo."
            anunciar(erro ?? "")
        }
    }
}

/// Digitalização de documento do iOS (detecta as bordas e corrige a perspectiva); as páginas viram um PDF.
struct CameraDocumento: UIViewControllerRepresentable {
    let aoTerminar: (Data?) -> Void

    func makeUIViewController(context: Context) -> VNDocumentCameraViewController {
        let v = VNDocumentCameraViewController()
        v.delegate = context.coordinator
        return v
    }

    func updateUIViewController(_ v: VNDocumentCameraViewController, context: Context) {}
    func makeCoordinator() -> Coordinator { Coordinator(aoTerminar) }

    final class Coordinator: NSObject, VNDocumentCameraViewControllerDelegate {
        let aoTerminar: (Data?) -> Void
        init(_ f: @escaping (Data?) -> Void) { aoTerminar = f }

        func documentCameraViewController(_ c: VNDocumentCameraViewController, didFinishWith scan: VNDocumentCameraScan) {
            aoTerminar(scan.pageCount > 0 ? Coordinator.pdf(scan) : nil)
        }
        func documentCameraViewControllerDidCancel(_ c: VNDocumentCameraViewController) { aoTerminar(nil) }
        func documentCameraViewController(_ c: VNDocumentCameraViewController, didFailWithError error: Error) { aoTerminar(nil) }

        static func pdf(_ scan: VNDocumentCameraScan) -> Data {
            let primeira = scan.imageOfPage(at: 0).size
            let r = UIGraphicsPDFRenderer(bounds: CGRect(origin: .zero, size: primeira))
            return r.pdfData { ctx in
                for i in 0..<scan.pageCount {
                    let img = scan.imageOfPage(at: i)
                    let caixa = CGRect(origin: .zero, size: img.size)
                    ctx.beginPage(withBounds: caixa, pageInfo: [:])
                    img.draw(in: caixa)
                }
            }
        }
    }
}


/// Conferência: o Studio Health leu o documento; a pessoa confere o que foi lido antes de ele entrar nos registros.
struct ConferirView: View {
    /// Quando informado, mostra só esse documento (vindo do botão Conferir da lista).
    var soId: Int? = nil
    /// Quando informado (vindo da lista), guardar ou descartar fecha esta tela na hora e a lista cuida do pedido.
    var delegar: ((Int, String, String, [Int]) -> Void)? = nil
    @State private var docs: [DocumentoAConferir] = []
    @State private var carregou = false
    @State private var erro: String?
    @State private var aviso: String?
    @State private var edicao: EdicaoPendente?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        List {
            if let aviso = aviso { Text(aviso) }
            if let erro = erro { Text(erro).foregroundColor(Cor.erro) }
            let visiveis = docs.filter { soId == nil || $0.id == soId }
            if carregou && visiveis.isEmpty {
                Text(soId == nil
                     ? "Nenhum documento aguarda conferência. Quando um documento for lido, ele aparece aqui para você conferir antes de entrar nos seus registros."
                     : "Este documento já foi conferido e está nos seus registros. Volte para a lista de documentos.")
            }
            ForEach(visiveis) { d in
                ConferirDocumento(doc: d) { texto in
                    aviso = texto
                    anunciar(texto)
                    // Vindo da lista, depois de guardar ou descartar volta para ela (o aviso é anunciado pelo leitor de tela).
                    if soId != nil { dismiss() } else { Task { await recarregar() } }
                } falha: { texto in
                    erro = texto
                    anunciar(texto)
                } editar: { item in
                    edicao = EdicaoPendente(docId: d.id, item: item)
                } comecou: {
                    aviso = nil; erro = nil
                } delegar: { acao, dia, sem in
                    delegar?(d.id, acao, dia, sem)
                    dismiss()
                }
            }
            Text("O Studio Health não substitui um profissional de saúde.").font(.footnote)
        }.temaStudio()
        .avisoTemporario($aviso)
        .navigationTitle("Conferir")
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $edicao) { e in
            EditarItemView(docId: e.docId, item: e.item) { edicao = nil; Task { await recarregar() } }
        }
        .task { await recarregar() }
        .refreshable { await recarregar() }
    }

    private func recarregar() async {
        do {
            let r = try await Painel.conferencia()
            docs = r.documentos
            erro = nil
        } catch {
            erro = (error as? LocalizedError)?.errorDescription ?? "Não consegui carregar os documentos."
        }
        carregou = true
    }
}

struct ConferirDocumento: View {
    let doc: DocumentoAConferir
    let pronto: (String) -> Void
    let falha: (String) -> Void
    let editar: (ItemConferencia) -> Void
    var comecou: () -> Void = {}
    var delegar: ((String, String, [Int]) -> Void)? = nil
    @State private var fora: Set<Int> = []
    @State private var data = Date()
    @State private var confirmarDescarte = false
    @State private var ocupado = false

    private var linhas: [String] { doc.resumo.components(separatedBy: "\n") }
    private var itens: [ItemConferencia] { doc.itens ?? [] }
    /// Cabeçalho do documento, sem a situação (todo documento desta tela está pendente).
    private var cabecalho: String { (linhas.first ?? "").replacingOccurrences(of: " Situação: pendente.", with: "") }
    /// Avisos que vêm depois dos itens (o que não foi incluído, atenção de leitura).
    private var rodape: [String] {
        guard let i = linhas.firstIndex(where: { $0.hasPrefix("Não incluí") || $0.hasPrefix("Atenção") || $0.hasPrefix("Ao confirmar") }) else { return [] }
        return Array(linhas[i...])
    }

    var body: some View {
        Section(doc.tipo) {
            if itens.isEmpty {
                ForEach(Array(linhas.enumerated()), id: \.offset) { _, l in Text(l) }
            } else {
                Text(cabecalho)
                ForEach(Array(itens.enumerated()), id: \.element.id) { k, it in
                    if it.grupo != "" && (k == 0 || itens[k - 1].grupo != it.grupo) { Text(it.grupo).font(.headline) }
                    VStack(alignment: .leading, spacing: 8) {
                        Text(it.texto)
                        if !it.aviso.isEmpty { Text(it.aviso).font(.footnote) }
                        if fora.contains(it.numero) { Text("Este item não será guardado.").font(.footnote) }
                        Button("Editar") { editar(it) }
                            .botaoStudio(.secundario).disabled(ocupado)
                            
                        Button(fora.contains(it.numero) ? "Incluir de novo" : "Deixar de fora") {
                            if fora.contains(it.numero) { fora.remove(it.numero) } else { fora.insert(it.numero) }
                        }
                        .botaoStudio(.secundario).disabled(ocupado)
                        .accessibilityLabel((fora.contains(it.numero) ? "Incluir de novo: " : "Deixar de fora: ") + String(it.texto.prefix(60)))
                    }
                }
                ForEach(Array(rodape.enumerated()), id: \.offset) { _, l in Text(l) }
            }
            if doc.dia.isEmpty {
                DatePicker("Data do documento", selection: $data, displayedComponents: .date)
            }
            Button(ocupado ? "Aguarde, processando." : "Guardar nos meus registros") { Task { await decidir("confirmar") } }.botaoStudio(.principal).disabled(ocupado)
            Button("Descartar o documento", role: .destructive) { confirmarDescarte = true }.botaoStudio(.destrutivo).disabled(ocupado)
                .confirmationDialog("Descartar este documento? Os dados lidos dele não serão guardados, mas você pode reabri-lo depois em Descartados.", isPresented: $confirmarDescarte, titleVisibility: .visible) {
                    Button("Descartar", role: .destructive) { Task { await decidir("descartar") } }
                    Button("Cancelar", role: .cancel) {}
                }
        }.grupoStudio()
    }

    private func decidir(_ acao: String) async {
        guard !ocupado else { return }
        ocupado = true
        defer { ocupado = false }
        comecou()
        if delegar == nil { anunciar(acao == "confirmar" ? "Guardando, aguarde." : "Descartando, aguarde.") }
        var dia = ""
        if doc.dia.isEmpty {
            let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd"; f.locale = Locale(identifier: "en_US_POSIX")
            dia = f.string(from: data)
        }
        if let delegar = delegar {
            delegar(acao, dia, fora.sorted())
            return
        }
        do {
            try await Painel.decidir(doc.id, acao: acao, dia: dia, sem: fora.sorted())
            pronto(acao == "confirmar" ? "Documento guardado nos seus registros." : "Documento descartado.")
        } catch {
            // A resposta pode ter se perdido depois de o servidor concluir: se o documento já não aguarda conferência, deu certo.
            if let r = try? await Painel.conferencia(), !r.documentos.contains(where: { $0.id == doc.id }) {
                pronto(acao == "confirmar" ? "Documento guardado nos seus registros." : "Documento descartado.")
                return
            }
            falha((error as? LocalizedError)?.errorDescription ?? "Não consegui concluir. Tente de novo.")
        }
    }
}

struct EdicaoPendente: Identifiable { let id = UUID(); let docId: Int; let item: ItemConferencia }

/// Correção à mão de um item lido: um campo com rótulo para cada informação. Nada é guardado nos registros antes de a pessoa confirmar o documento.
struct EditarItemView: View {
    let docId: Int
    let item: ItemConferencia
    let salvo: () -> Void
    @State private var valores: [String: String] = [:]
    @State private var ocupado = false
    @State private var erro: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section("Item lido") { Text(item.texto) }.grupoStudio()
                Section("Corrigir") {
                    ForEach(item.campos) { c in
                        TextField(c.rotulo, text: Binding(get: { valores[c.chave] ?? c.valor }, set: { valores[c.chave] = $0 }), axis: .vertical)
                            .keyboardType(c.rotulo.contains("AAAA") || c.rotulo.contains("HH:MM") ? .numbersAndPunctuation : .default)
                            .accessibilityLabel(c.rotulo)
                    }
                    if let erro = erro { Text(erro).foregroundColor(Cor.erro) }
                    Button(ocupado ? "Salvando, aguarde." : "Salvar correção") { Task { await salvar() } }.botaoStudio(.principal).disabled(ocupado)
                }.grupoStudio()
            }.temaStudio()
            .navigationTitle("Editar item")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancelar") { dismiss() } } }
        }
    }

    private func salvar() async {
        ocupado = true; erro = nil
        defer { ocupado = false }
        var envio: [String: String] = [:]
        for c in item.campos { envio[c.chave] = valores[c.chave] ?? c.valor }
        do {
            try await Painel.decidir(docId, acao: "editar", item: item.numero, campos: envio)
            anunciar("Correção salva.")
            salvo()
        } catch {
            let t = (error as? LocalizedError)?.errorDescription ?? "Não consegui salvar a correção. Tente de novo."
            erro = t
            anunciar(t)
        }
    }
}


/// Todos os documentos já confirmados, com filtro de mês e ano.
struct ConfirmadosView: View {
    let documentos: [DocumentoConfirmado]
    @State private var mes = 0   // 0 = todos
    @State private var ano = 0   // 0 = todos
    @Environment(\.dismiss) private var dismiss

    private static let meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]

    private func partes(_ dia: String) -> (ano: Int, mes: Int)? {
        let p = dia.split(separator: "-")
        guard p.count == 3, let a = Int(p[0]), let m = Int(p[1]) else { return nil }
        return (a, m)
    }

    private var anos: [Int] { Array(Set(documentos.compactMap { partes($0.dia)?.ano })).sorted(by: >) }

    private var filtrados: [DocumentoConfirmado] {
        documentos.filter { d in
            if mes == 0 && ano == 0 { return true }
            guard let p = partes(d.dia) else { return false }
            return (mes == 0 || p.mes == mes) && (ano == 0 || p.ano == ano)
        }
    }

    var body: some View {
        NavigationStack {
            List {
                Section("Filtro") {
                    Picker("Mês", selection: $mes) {
                        Text("Todos").tag(0)
                        ForEach(1...12, id: \.self) { Text(Self.meses[$0 - 1].capitalized).tag($0) }
                    }.pickerStyle(.menu)
                    Picker("Ano", selection: $ano) {
                        Text("Todos").tag(0)
                        ForEach(anos, id: \.self) { Text(String($0)).tag($0) }
                    }.pickerStyle(.menu)
                }.grupoStudio()
                Section("\(filtrados.count) documento(s)") {
                    if filtrados.isEmpty {
                        Text("Nenhum documento confirmado neste período. Escolha outro mês ou ano.")
                    } else {
                        ForEach(filtrados) { d in
                            VStack(alignment: .leading, spacing: 8) {
                                Text(DocumentosView.rotulo(d.tipo, d.dia, d.detalhe))
                                BotaoOriginal(id: d.id, arquivo: d.arquivo ?? "", rotulo: DocumentosView.rotulo(d.tipo, d.dia, d.detalhe))
                            }
                        }
                    }
                }.grupoStudio()
            }.temaStudio()
            .navigationTitle("Documentos confirmados")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Fechar") { dismiss() } } }
        }
    }
}


/// Baixa o arquivo original que o servidor guardou e abre a folha de compartilhamento do iOS (Salvar em Arquivos, AirDrop, Mensagens e outros).
struct BotaoOriginal: View {
    let id: Int
    let arquivo: String
    let rotulo: String
    @State private var baixando = false
    @State private var pronto: ArquivoBaixado?
    @State private var erro: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button(baixando ? "Baixando, aguarde." : "Baixar original") { Task { await baixar() } }
                .botaoStudio(.secundario).disabled(baixando)
                .accessibilityLabel("Baixar original de \(rotulo)")
            if let erro = erro { Text(erro).foregroundColor(Cor.erro) }
        }
        .sheet(item: $pronto) { a in CompartilharView(url: a.url).ignoresSafeArea() }
    }

    private func baixar() async {
        baixando = true; erro = nil
        defer { baixando = false }
        do {
            let dados = try await Painel.original(id)
            let pasta = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
            try FileManager.default.createDirectory(at: pasta, withIntermediateDirectories: true)
            let url = pasta.appendingPathComponent(Self.nome(arquivo, dados))
            try dados.write(to: url)
            pronto = ArquivoBaixado(url: url)
        } catch {
            let t = "Não consegui baixar o original. Ele pode não estar mais guardado; tente de novo."
            erro = t
            anunciar(t)
        }
    }

    /// Nome do arquivo com a extensão certa, descoberta pelo conteúdo quando o nome não a traz.
    static func nome(_ arquivo: String, _ dados: Data) -> String {
        let base = arquivo.isEmpty ? "Documento" : arquivo.replacingOccurrences(of: "/", with: "-")
        if !(base as NSString).pathExtension.isEmpty { return base }
        let ext: String
        if dados.starts(with: [0x25, 0x50, 0x44, 0x46]) { ext = "pdf" }
        else if dados.starts(with: [0xFF, 0xD8, 0xFF]) { ext = "jpg" }
        else if dados.starts(with: [0x89, 0x50, 0x4E, 0x47]) { ext = "png" }
        else { ext = "bin" }
        return base + "." + ext
    }
}

struct ArquivoBaixado: Identifiable { let id = UUID(); let url: URL }

/// Folha de compartilhamento do iOS para um arquivo.
struct CompartilharView: UIViewControllerRepresentable {
    let url: URL
    func makeUIViewController(context: Context) -> UIActivityViewController { UIActivityViewController(activityItems: [url], applicationActivities: nil) }
    func updateUIViewController(_ v: UIActivityViewController, context: Context) {}
}

extension Painel {
    static func original(_ id: Int) async throws -> Data {
        if let d = LeitorDocumento.original(id: id) { return d }
        return try await chamar("original?id=\(id)")   // só os documentos que vieram do servidor na importação
    }
}

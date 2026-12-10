package io.studiolibre.app

import android.app.Activity
import android.content.Context
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.dp
import com.google.mlkit.vision.documentscanner.GmsDocumentScannerOptions
import com.google.mlkit.vision.documentscanner.GmsDocumentScanning
import com.google.mlkit.vision.documentscanner.GmsDocumentScanningResult
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.LocalDate
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private val SECOES_PRONTUARIO = listOf("exames" to "Exames", "consultas" to "Consultas", "receitas" to "Receitas", "atestados" to "Atestados")

/** Prontuário: exames, consultas, receitas, atestados e documentos. Os documentos entram pela digitalização ou por um arquivo do aparelho. */
@Composable
fun ProntuarioTela() {
    var i by remember { mutableStateOf(0) }
    val nomes = SECOES_PRONTUARIO.map { it.second } + "Documentos"
    LaunchedEffect(Destino.subaba) { Destino.subaba?.let { s -> nomes.indexOf(s).takeIf { it >= 0 }?.let { i = it }; Destino.subaba = null } }
    Pagina {
        Titulo("Prontuário")
        Subabas(nomes, i) { i = it }
        when {
            i < SECOES_PRONTUARIO.size && SECOES_PRONTUARIO[i].first == "exames" -> ExamesConteudo()
            i < SECOES_PRONTUARIO.size -> RelatorioSecao(SECOES_PRONTUARIO[i].first, SECOES_PRONTUARIO[i].second)
            else -> DocumentosConteudo()
        }
    }
}

fun dataBR(d: String): String { val p = d.split("-"); return if (p.size == 3) "${p[2]}/${p[1]}/${p[0]}" else d }

private fun rotulo(tipo: String, dia: String, detalhe: String?): String {
    val t = tipo.replaceFirstChar { it.uppercase() }
    val base = if (dia.isNotEmpty()) "$t, ${dataBR(dia)}" else t
    return if (!detalhe.isNullOrEmpty()) "$base, $detalhe" else base
}

// ---------------------------------------------------------------- Exames

@Composable
fun ExamesConteudo() {
    val c = contexto(); val carga = rememberCarga()
    var categoria by remember { mutableStateOf<JSONObject?>(null) }
    var item by remember { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(Unit) { carga.carregar { Painel.categoriasExames(c) } }
    androidx.activity.compose.BackHandler(enabled = categoria != null) { if (item != null) item = null else categoria = null }
    val cat = categoria; val it = item
    if (cat != null && it != null) { ExameDetalhe(it); Botao("Voltar para ${cat.optString("grupo")}", secundario = true) { item = null }; return }
    if (cat != null) { CategoriaExames(cat) { item = it }; Botao("Voltar para Exames", secundario = true) { categoria = null }; return }
    Mensagens(carga)
    val lista = carga.dados?.optJSONArray("categorias")?.objetos().orEmpty()
    if (carga.dados != null && lista.isEmpty()) Text("Ainda não há resultados de exames conferidos. Adicione um exame em Documentos e confira os valores; os resultados aparecem aqui, agrupados por categoria.")
    if (lista.isNotEmpty()) Grupo("Categorias") {
        lista.forEach { g ->
            val total = g.optInt("total"); val fora = g.optInt("fora")
            val t = "${g.optString("grupo")}, $total ${if (total == 1) "exame" else "exames"}" + if (fora > 0) ", $fora fora da referência" else ""
            Botao(t, secundario = true) { categoria = g }
        }
    }
}

private fun linhaExame(i: JSONObject): String {
    var t = "${i.optString("nome")}: ${i.optString("valor")}"
    if (i.optString("unidade").isNotEmpty()) t += " ${i.optString("unidade")}"
    t += ", ${i.optString("situacao")}, em ${dataBR(i.optString("dia"))}"
    if (i.optString("referencia").isNotEmpty()) t += ". Referência: ${i.optString("referencia")}"
    if (i.optString("anterior").isNotEmpty()) t += ". Antes: ${i.optString("anterior")}"
    return "$t."
}

@Composable
private fun CategoriaExames(g: JSONObject, aoAbrir: (JSONObject) -> Unit) {
    Titulo(g.optString("grupo"))
    g.optJSONArray("notas")?.let { a -> if (a.length() > 0) Grupo("Resumo") { (0 until a.length()).forEach { Text(a.optString(it)) } } }
    val itens = g.optJSONArray("itens")?.objetos().orEmpty()
    val blocos = itens.groupBy { it.optString("subgrupo", "") }
    val total = g.optInt("total")
    blocos.forEach { (sub, lista) ->
        Grupo(if (sub.isEmpty() || blocos.size == 1) "$total ${if (total == 1) "exame" else "exames"}" else sub) {
            lista.forEach { i ->
                val pontos = i.optJSONArray("pontos")?.length() ?: 0
                if (pontos >= 2) Botao(linhaExame(i), secundario = true) { aoAbrir(i) } else Text(linhaExame(i))
            }
        }
    }
}

/** Evolução de um exame: resumo em texto e gráfico dos resultados, com a faixa de referência quando o laboratório informou uma só. */
@Composable
private fun ExameDetalhe(i: JSONObject) {
    Titulo(i.optString("nome"))
    val pts = i.optJSONArray("pontos")?.let { a -> (0 until a.length()).mapNotNull { k -> a.optJSONArray(k)?.optDouble(1) } }.orEmpty()
    val refMin = if (i.isNull("ref_min")) null else i.optDouble("ref_min")
    val refMax = if (i.isNull("ref_max")) null else i.optDouble("ref_max")
    val cor = MaterialTheme.colorScheme.primary
    Grupo("Evolução") {
        TextoResumo(i.optString("resumo"))
        Canvas(Modifier.fillMaxWidth().height(180.dp).clearAndSetSemantics { contentDescription = "" }) {
            val todos = pts + listOfNotNull(refMin, refMax)
            val mn = todos.min(); val mx = todos.max(); val faixa = (mx - mn).takeIf { it > 0 } ?: 1.0
            fun y(v: Double) = (size.height * (1 - (v - mn) / faixa)).toFloat()
            val caminho = Path()
            pts.forEachIndexed { k, v ->
                val x = size.width * k / (pts.size - 1).coerceAtLeast(1)
                if (k == 0) caminho.moveTo(x, y(v)) else caminho.lineTo(x, y(v))
                drawCircle(cor, 6f, Offset(x, y(v)))
            }
            drawPath(caminho, cor, style = Stroke(width = 4f))
            listOfNotNull(refMin, refMax).forEach { r ->
                drawLine(cor.copy(alpha = 0.5f), Offset(0f, y(r)), Offset(size.width, y(r)), strokeWidth = 2f, pathEffect = PathEffect.dashPathEffect(floatArrayOf(10f, 8f)))
            }
        }
        Text(i.optString("unidade").ifEmpty { i.optString("nome") } + (if (refMin != null || refMax != null) ". As linhas tracejadas marcam a referência." else ""), color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

// ---------------------------------------------------------------- Documentos

private fun nomeDoArquivo(c: Context, u: Uri): String {
    try {
        c.contentResolver.query(u, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { q -> if (q.moveToFirst()) return q.getString(0) }
    } catch (_: Exception) { }
    return "documento"
}

@Composable
fun DocumentosConteudo() {
    val c = contexto(); val escopo = rememberCoroutineScope()
    var aviso by remember { mutableStateOf<String?>(null) }
    var erro by remember { mutableStateOf<String?>(null) }
    var enviando by remember { mutableStateOf(false) }
    var dados by remember { mutableStateOf<JSONObject?>(null) }
    var processando by remember { mutableStateOf<Map<Int, String>>(emptyMap()) }
    var conferindo by remember { mutableStateOf<JSONObject?>(null) }
    var verTodos by remember { mutableStateOf(false) }
    var baixando by remember { mutableStateOf<Int?>(null) }
    var pendenteSalvar by remember { mutableStateOf<ByteArray?>(null) }

    suspend fun recarregar() { try { dados = Painel.conferencia(c); erro = null } catch (e: Exception) { erro = e.message ?: "Não consegui carregar os documentos. Tente de novo." } }
    LaunchedEffect(Unit) { recarregar() }
    // Enquanto houver arquivo esperando a leitura, atualiza a lista a cada poucos segundos (no máximo cerca de 4 minutos).
    LaunchedEffect(dados?.optJSONArray("aguardando")?.length()) {
        var voltas = 0
        while ((dados?.optJSONArray("aguardando")?.length() ?: 0) > 0 && voltas < 30) { delay(8000); recarregar(); voltas++ }
    }

    fun enviar(lidos: List<Pair<ByteArray, String>>) {
        enviando = true; aviso = null; erro = null
        escopo.launch {
            val falhas = mutableListOf<String>(); var motivo: String? = null
            for ((b, n) in lidos) { try { Painel.adicionarDocumento(c, b, n) } catch (e: Exception) { falhas += n; motivo = e.message } }
            enviando = false
            if (falhas.isEmpty()) aviso = if (lidos.size == 1) "Documento adicionado. O Studio Health lê o arquivo e avisa quando houver o que conferir." else "${lidos.size} documentos adicionados. O Studio Health lê os arquivos e avisa quando houver o que conferir."
            else erro = "Não consegui adicionar ${falhas.joinToString("; ")}. " + (motivo ?: "Tente de novo.")
            recarregar()
        }
    }

    val escolher = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        val lidos = mutableListOf<Pair<ByteArray, String>>(); val nao = mutableListOf<String>()
        uris.forEach { u -> val n = nomeDoArquivo(c, u); try { c.contentResolver.openInputStream(u)?.use { lidos += it.readBytes() to n } ?: run { nao += n } } catch (_: Exception) { nao += n } }
        if (lidos.isEmpty()) erro = if (nao.size == 1) "Não consegui abrir o arquivo ${nao[0]}." else "Não consegui abrir os arquivos escolhidos." else enviar(lidos)
    }
    val digitalizar = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { r ->
        if (r.resultCode != Activity.RESULT_OK) return@rememberLauncherForActivityResult
        val uri = GmsDocumentScanningResult.fromActivityResultIntent(r.data)?.pdf?.uri ?: return@rememberLauncherForActivityResult
        try {
            val b = c.contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: return@rememberLauncherForActivityResult
            val f = SimpleDateFormat("dd-MM-yyyy 'às' HH.mm", Locale("pt", "BR")).format(Date())
            enviar(listOf(b to "Digitalização de $f.pdf"))
        } catch (_: Exception) { erro = "Não consegui ler a digitalização. Tente de novo." }
    }
    val salvar = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("*/*")) { uri ->
        val b = pendenteSalvar; pendenteSalvar = null
        if (uri != null && b != null) {
            try { c.contentResolver.openOutputStream(uri)?.use { it.write(b) }; aviso = "Original salvo." } catch (_: Exception) { erro = "Não consegui salvar o arquivo." }
        }
    }
    fun baixar(id: Int, arquivo: String) {
        baixando = id; erro = null
        escopo.launch {
            try {
                val b = Painel.original(c, id); pendenteSalvar = b
                val base = arquivo.ifEmpty { "Documento" }.replace("/", "-")
                val ext = when { b.size > 4 && b[0] == 0x25.toByte() && b[1] == 0x50.toByte() -> "pdf"; b.size > 3 && b[0] == 0xFF.toByte() && b[1] == 0xD8.toByte() -> "jpg"; b.size > 3 && b[0] == 0x89.toByte() && b[1] == 0x50.toByte() -> "png"; else -> "bin" }
                salvar.launch(if (base.contains('.')) base else "$base.$ext")
            } catch (e: Exception) { erro = e.message ?: "Não consegui baixar o original." }
            baixando = null
        }
    }

    val conf = conferindo
    if (conf != null) {
        androidx.activity.compose.BackHandler { conferindo = null }
        ConferirTela(conf, aoDecidir = { acao, dia, sem ->
            val id = conf.optInt("id"); conferindo = null
            processando = processando + (id to acao)
            aviso = if (acao == "confirmar") "Documento enviado para processamento." else "Descarte enviado para processamento."; erro = null
            escopo.launch {
                var falhou: String? = null
                try { Painel.decidir(c, id, acao, dia, sem) } catch (e: Exception) { falhou = e.message ?: "Tente de novo." }
                recarregar(); processando = processando - id
                val ainda = dados?.optJSONArray("documentos")?.objetos()?.any { it.optInt("id") == id } == true
                if (falhou != null && ainda) { erro = "Não consegui concluir o documento $id. $falhou Toque em Conferir para tentar de novo."; aviso = null }
                else aviso = if (acao == "confirmar") "Documento guardado nos seus registros." else "Documento descartado."
            }
        }, aoVoltar = { conferindo = null; escopo.launch { recarregar() } })
        return
    }

    Grupo("Adicionar documento") {
        Botao("Digitalizar com a câmera", ativo = !enviando) {
            try {
                val o = GmsDocumentScannerOptions.Builder().setGalleryImportAllowed(false).setPageLimit(10)
                    .setResultFormats(GmsDocumentScannerOptions.RESULT_FORMAT_PDF).setScannerMode(GmsDocumentScannerOptions.SCANNER_MODE_FULL).build()
                GmsDocumentScanning.getClient(o).getStartScanIntent(c as Activity)
                    .addOnSuccessListener { digitalizar.launch(IntentSenderRequest.Builder(it).build()) }
                    .addOnFailureListener { erro = "A digitalização não está disponível neste aparelho. Use Escolher um arquivo." }
            } catch (_: Exception) { erro = "A digitalização não está disponível neste aparelho. Use Escolher um arquivo." }
        }
        Botao("Escolher um arquivo", ativo = !enviando, secundario = true) { escolher.launch(arrayOf("application/pdf", "image/*")) }
        if (enviando) Text("Adicionando, aguarde.")
        aviso?.let { Text(it) }
        erro?.let { Text(it, color = MaterialTheme.colorScheme.error) }
    }
    val aguardando = dados?.optJSONArray("aguardando")?.objetos().orEmpty()
    val aConferir = dados?.optJSONArray("documentos")?.objetos().orEmpty()
    val descartados = dados?.optJSONArray("descartados")?.objetos().orEmpty()
    val confirmados = dados?.optJSONArray("confirmados")?.objetos().orEmpty()
    Grupo("Recebidos") {
        if (dados != null && aguardando.isEmpty() && aConferir.isEmpty() && descartados.isEmpty() && confirmados.isEmpty())
            Text("Nenhum documento recebido ainda. Adicione um exame, uma receita ou um encaminhamento; o Studio Health lê o documento e avisa quando houver o que conferir.")
        aguardando.forEach { Text("${it.optString("nome")}, aguardando processamento") }
        aConferir.forEach { d ->
            val r = rotulo(d.optString("tipo"), d.optString("dia"), d.optString("detalhe"))
            val acao = processando[d.optInt("id")]
            if (acao != null) Text("$r, aguardando processamento" + if (acao == "descartar") " (descarte)" else "")
            else {
                Text("$r, pendente")
                Botao("Conferir") { conferindo = d }
                Botao(if (baixando == d.optInt("id")) "Baixando, aguarde." else "Baixar original de $r", secundario = true, ativo = baixando == null) { baixar(d.optInt("id"), d.optString("arquivo")) }
            }
        }
        descartados.forEach { d ->
            val r = rotulo(d.optString("tipo"), d.optString("dia"), d.optString("detalhe"))
            Text("$r, descartado")
            Botao("Reabrir", secundario = true) {
                escopo.launch { try { Painel.decidir(c, d.optInt("id"), "reabrir"); aviso = "Documento devolvido à conferência." } catch (e: Exception) { erro = e.message ?: "Não consegui reabrir o documento. Tente de novo." }; recarregar() }
            }
            Botao("Baixar original de $r", secundario = true, ativo = baixando == null) { baixar(d.optInt("id"), d.optString("arquivo")) }
        }
        confirmados.take(3).forEach { d ->
            val r = rotulo(d.optString("tipo"), d.optString("dia"), d.optString("detalhe"))
            Text("$r, confirmado")
            Botao("Baixar original de $r", secundario = true, ativo = baixando == null) { baixar(d.optInt("id"), d.optString("arquivo")) }
        }
        if (confirmados.size > 3) Botao(if (verTodos) "Mostrar só os mais recentes" else "Ver todos os confirmados (${confirmados.size})", secundario = true) { verTodos = !verTodos }
    }
    if (verTodos) ConfirmadosGrupo(confirmados) { id, arq -> baixar(id, arq) }
    Text("O Studio Health não substitui um profissional de saúde.", color = MaterialTheme.colorScheme.onSurfaceVariant)
}

/** Todos os documentos confirmados, com filtro de mês e ano. */
@Composable
private fun ConfirmadosGrupo(lista: List<JSONObject>, baixar: (Int, String) -> Unit) {
    var mes by remember { mutableStateOf("") }
    var ano by remember { mutableStateOf("") }
    val anos = lista.mapNotNull { it.optString("dia").take(4).takeIf { a -> a.length == 4 } }.distinct().sortedDescending()
    val meses = listOf("01" to "janeiro", "02" to "fevereiro", "03" to "março", "04" to "abril", "05" to "maio", "06" to "junho", "07" to "julho", "08" to "agosto", "09" to "setembro", "10" to "outubro", "11" to "novembro", "12" to "dezembro")
    val filtrados = lista.filter { d -> val p = d.optString("dia").split("-"); (ano.isEmpty() || p.getOrNull(0) == ano) && (mes.isEmpty() || p.getOrNull(1) == mes) }
    Grupo("Documentos confirmados") {
        Text("Ano")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = ano.isEmpty(), onClick = { ano = "" }, label = { Text("Todos") })
            anos.forEach { a -> FilterChip(selected = ano == a, onClick = { ano = a }, label = { Text(a) }) }
        }
        Text("Mês")
        meses.chunked(4).forEach { l -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { l.forEach { (v, n) -> FilterChip(selected = mes == v, onClick = { mes = if (mes == v) "" else v }, label = { Text(n) }) } } }
        Text("${filtrados.size} documento(s)")
        filtrados.forEach { d ->
            val r = rotulo(d.optString("tipo"), d.optString("dia"), d.optString("detalhe"))
            Text("$r, confirmado")
            Botao("Baixar original de $r", secundario = true) { baixar(d.optInt("id"), d.optString("arquivo")) }
        }
    }
}

/** Conferência de um documento lido: corrigir, deixar de fora, guardar ou descartar. */
@Composable
private fun ConferirTela(d: JSONObject, aoDecidir: (String, String, List<Int>) -> Unit, aoVoltar: () -> Unit) {
    val c = contexto(); val escopo = rememberCoroutineScope()
    var fora by remember { mutableStateOf(setOf<Int>()) }
    var dia by remember { mutableStateOf(LocalDate.now().toString()) }
    var confirmarDescarte by remember { mutableStateOf(false) }
    var editando by remember { mutableStateOf<JSONObject?>(null) }
    var texto by remember { mutableStateOf(d) }
    var erro by remember { mutableStateOf<String?>(null) }
    val itens = texto.optJSONArray("itens")?.objetos().orEmpty()
    val linhas = texto.optString("resumo").split("\n")
    val cabecalho = (linhas.firstOrNull() ?: "").replace(" Situação: pendente.", "")
    val iRodape = linhas.indexOfFirst { it.startsWith("Não incluí") || it.startsWith("Atenção") || it.startsWith("Ao confirmar") }
    val rodape = if (iRodape >= 0) linhas.drop(iRodape) else emptyList()
    Pagina {
        Titulo("Conferir")
        erro?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        Grupo(texto.optString("tipo").replaceFirstChar { it.uppercase() }) {
            if (itens.isEmpty()) linhas.forEach { Text(it) }
            else {
                Text(cabecalho)
                var grupoAnterior = ""
                itens.forEach { it2 ->
                    val g = it2.optString("grupo")
                    if (g.isNotEmpty() && g != grupoAnterior) Text(g, style = MaterialTheme.typography.titleSmall)
                    grupoAnterior = g
                    val n = it2.optInt("numero")
                    Text(it2.optString("texto"))
                    it2.optString("aviso").takeIf { a -> a.isNotEmpty() }?.let { a -> Text(a, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                    if (n in fora) Text("Este item não será guardado.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Botao("Editar item: " + it2.optString("texto").take(60), secundario = true) { editando = it2 }
                    Botao((if (n in fora) "Incluir de novo: " else "Deixar de fora: ") + it2.optString("texto").take(60), secundario = true) { fora = if (n in fora) fora - n else fora + n }
                }
                rodape.forEach { Text(it) }
            }
            if (texto.optString("dia").isEmpty()) OutlinedTextField(dia, { dia = it }, label = { Text("Data do documento (AAAA-MM-DD)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Botao("Guardar nos meus registros") { aoDecidir("confirmar", if (texto.optString("dia").isEmpty()) dia else "", fora.sorted()) }
            Botao("Descartar o documento", secundario = true) { confirmarDescarte = true }
        }
        Text("O Studio Health não substitui um profissional de saúde.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Botao("Voltar para Documentos", secundario = true, aoClicar = aoVoltar)
    }
    if (confirmarDescarte) AlertDialog(
        onDismissRequest = { confirmarDescarte = false },
        title = { Text("Descartar este documento?") },
        text = { Text("Os dados lidos dele não serão guardados, mas você pode reabri-lo depois em Descartados.") },
        confirmButton = { TextButton(onClick = { confirmarDescarte = false; aoDecidir("descartar", "", emptyList()) }) { Text("Descartar") } },
        dismissButton = { TextButton(onClick = { confirmarDescarte = false }) { Text("Cancelar") } },
    )
    editando?.let { it2 ->
        var valores by remember(it2) { mutableStateOf(it2.optJSONArray("campos")?.objetos().orEmpty().associate { c2 -> c2.optString("chave") to c2.optString("valor") }) }
        var ocupado by remember(it2) { mutableStateOf(false) }
        AlertDialog(
            onDismissRequest = { editando = null },
            title = { Text("Editar item") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(it2.optString("texto"))
                    it2.optJSONArray("campos")?.objetos()?.forEach { c2 ->
                        OutlinedTextField(valores[c2.optString("chave")] ?: "", { v -> valores = valores + (c2.optString("chave") to v) }, label = { Text(c2.optString("rotulo")) }, modifier = Modifier.fillMaxWidth())
                    }
                }
            },
            confirmButton = {
                TextButton(enabled = !ocupado, onClick = {
                    ocupado = true
                    escopo.launch {
                        try {
                            Painel.decidir(c, d.optInt("id"), "editar", item = it2.optInt("numero"), campos = valores)
                            val r = Painel.conferencia(c).optJSONArray("documentos")?.objetos()?.firstOrNull { x -> x.optInt("id") == d.optInt("id") }
                            if (r != null) texto = r
                            editando = null; erro = null
                        } catch (e: Exception) { erro = e.message ?: "Não consegui salvar a correção."; editando = null }
                    }
                }) { Text(if (ocupado) "Salvando, aguarde." else "Salvar correção") }
            },
            dismissButton = { TextButton(onClick = { editando = null }) { Text("Cancelar") } },
        )
    }
}

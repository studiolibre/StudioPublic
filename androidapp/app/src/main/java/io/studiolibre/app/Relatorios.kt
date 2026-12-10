package io.studiolibre.app

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.dp
import org.json.JSONObject

class Serie(val metrica: String, val titulo: String, val resumo: String, val pontos: List<Pair<String, Double>>)

/** Medidas com gráfico em cada subaba (a chave é a da API do painel). */
fun metricasDaSecao(chave: String): List<String> = when (chave) {
    "tendencias" -> listOf("sono_total", "fc_repouso", "passos")
    "sono" -> listOf("sono_total")
    "recuperacao" -> listOf("hrv", "fc_repouso", "resp")
    "atividade" -> listOf("passos", "energia")
    "coracao" -> listOf("fc_repouso")
    "oxigenio" -> listOf("spo2", "resp")
    else -> emptyList()
}

/** Busca as séries da subaba; medida sem pelo menos dois pontos ou com erro fica de fora (o gráfico é um complemento do texto). */
suspend fun carregarSeries(c: android.content.Context, chave: String): List<Serie> = metricasDaSecao(chave).mapNotNull { m ->
    try {
        val o = Painel.serie(c, m)
        val arr = o.optJSONArray("pontos") ?: return@mapNotNull null
        val pts = (0 until arr.length()).mapNotNull { i -> arr.optJSONArray(i)?.let { it.optString(0) to it.optDouble(1) } }
        if (pts.size >= 2) Serie(m, o.optString("titulo"), o.optString("resumo"), pts) else null
    } catch (_: Exception) { null }
}

/** Texto do resumo: aparece na hora como veio do servidor e, se a IA do aparelho estiver ligada e disponível, é trocado pela versão redigida. */
@Composable
fun TextoResumo(base: String) {
    val c = contexto()
    var redigido by remember(base) { mutableStateOf<String?>(null) }
    LaunchedEffect(base) { redigido = Redator.redigir(c, base) }
    Text(redigido ?: base)
}

@Composable
fun GraficoSerie(s: Serie) {
    val horas = s.metrica == "sono_total"
    val valores = s.pontos.map { if (horas) it.second / 60 else it.second }
    val cor = MaterialTheme.colorScheme.primary
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        TextoResumo(s.resumo)
        // O resumo em texto já diz o que o gráfico mostra; o desenho fica fora da leitura do TalkBack.
        Canvas(Modifier.fillMaxWidth().height(160.dp).clearAndSetSemantics { contentDescription = "" }) {
            val mn = valores.min(); val mx = valores.max(); val faixa = (mx - mn).takeIf { it > 0 } ?: 1.0
            val caminho = Path()
            valores.forEachIndexed { i, v ->
                val x = size.width * i / (valores.size - 1).coerceAtLeast(1)
                val y = (size.height * (1 - ((v - mn) / faixa))).toFloat()
                if (i == 0) caminho.moveTo(x, y) else caminho.lineTo(x, y)
            }
            drawPath(caminho, cor, style = Stroke(width = 4f))
        }
        Text("${s.titulo}${if (horas) " (horas)" else ""}, últimos ${s.pontos.size} dias com dado", color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Um relatório do painel: noite de sono, gráficos e o texto, que o leitor de tela percorre parágrafo a parágrafo. */
@Composable
fun RelatorioSecao(chave: String, titulo: String) {
    val c = contexto(); val carga = rememberCarga()
    var series by remember(chave) { mutableStateOf<List<Serie>>(emptyList()) }
    var noite by remember(chave) { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(chave) {
        carga.dados = null
        carga.carregar { Painel.relatorioPrimeiro(c, chave) }
        series = carregarSeries(c, chave)
        if (chave == "sono") noite = try { Painel.noite(c).takeIf { (it.optJSONArray("linhas")?.length() ?: 0) > 0 } } catch (_: Exception) { null }
    }
    Mensagens(carga)
    noite?.let { n ->
        Grupo("Última noite") {
            n.optJSONArray("linhas")?.objetos()?.forEach { l -> Text("${l.optString("rotulo")}: ${l.optString("valor")}") }
            val motivos = n.optJSONArray("motivos")?.let { a -> (0 until a.length()).map { a.optString(it) } }.orEmpty()
            if (motivos.isNotEmpty()) Text("O que pesou: " + motivos.joinToString("; ") + ".")
        }
    }
    series.forEach { s -> Grupo(s.titulo) { GraficoSerie(s) } }
    carga.dados?.let { d ->
        Grupo(d.optString("titulo", titulo)) {
            d.optString("texto").split("\n").map { it.trim() }.filter { it.isNotEmpty() }.forEach { Text(it) }
        }
        Text("O Studio Health não substitui um profissional de saúde.", color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Uma aba principal: subabas no topo e o relatório da subaba escolhida. */
@Composable
fun GrupoTela(titulo: String, secoes: List<Pair<String, String>>) {
    var i by remember { mutableStateOf(0) }
    Pagina {
        Titulo(titulo)
        Subabas(secoes.map { it.second }, i) { i = it }
        RelatorioSecao(secoes[i].first, secoes[i].second)
    }
}

val SECOES_RESUMO = listOf("hoje" to "Hoje", "semana" to "Semana", "tendencias" to "Tendências")
val SECOES_MEDIDAS = listOf("sono" to "Sono", "recuperacao" to "Recuperação", "atividade" to "Atividade", "treinos" to "Treinos", "coracao" to "Coração", "oxigenio" to "Oxigênio")

package io.studiolibre.app

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import org.json.JSONObject

/** Estado de uma carga do servidor: carregando, erro com texto ou dados. */
class Carga(private val escopo: CoroutineScope) {
    var dados by mutableStateOf<JSONObject?>(null)
    var erro by mutableStateOf<String?>(null)
    var carregando by mutableStateOf(false)
    var aviso by mutableStateOf<String?>(null)

    fun carregar(busca: suspend () -> JSONObject) {
        carregando = true
        escopo.launch {
            try { dados = busca(); erro = null } catch (e: Exception) { erro = e.message ?: "Não foi possível carregar. Tente de novo." }
            carregando = false
        }
    }

    /** Executa uma ação, mostra o aviso e recarrega. */
    fun agir(texto: String, acao: suspend () -> Unit, recarregar: suspend () -> JSONObject) {
        escopo.launch {
            try { acao(); aviso = texto; erro = null; dados = recarregar() } catch (e: Exception) { erro = e.message ?: "Não foi possível concluir. Tente de novo." }
        }
    }
}

@Composable
fun rememberCarga(): Carga { val e = rememberCoroutineScope(); return remember { Carga(e) } }

@Composable
fun Pagina(conteudo: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = conteudo)
}

@Composable
fun Titulo(texto: String) {
    Text(texto, style = MaterialTheme.typography.titleLarge, modifier = Modifier.semantics { heading() })
}

@Composable
fun Grupo(titulo: String, conteudo: @Composable ColumnScope.() -> Unit) {
    Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(titulo, style = MaterialTheme.typography.titleMedium, modifier = Modifier.semantics { heading() })
            conteudo()
        }
    }
}

@Composable
fun Mensagens(c: Carga) {
    c.erro?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Assertive }) }
    c.aviso?.let { Text(it, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }) }
    if (c.carregando && c.dados == null) Text("Carregando...", color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
fun Botao(texto: String, ativo: Boolean = true, secundario: Boolean = false, aoClicar: () -> Unit) {
    if (secundario) OutlinedButton(onClick = aoClicar, enabled = ativo) { Text(texto) } else Button(onClick = aoClicar, enabled = ativo) { Text(texto) }
}

@Composable
fun Subabas(itens: List<String>, selecionada: Int, aoEscolher: (Int) -> Unit) {
    ScrollableTabRow(selectedTabIndex = selecionada, edgePadding = 0.dp) {
        itens.forEachIndexed { i, t -> Tab(selected = i == selecionada, onClick = { aoEscolher(i) }, text = { Text(t) }) }
    }
}

@Composable
fun contexto() = LocalContext.current

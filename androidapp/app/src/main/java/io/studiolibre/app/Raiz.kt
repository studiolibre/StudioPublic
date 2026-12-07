package io.studiolibre.app

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import android.content.Intent
import android.net.Uri
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

/** Abas de baixo, no máximo 5 posições, como no iPhone: Resumo, Acompanhamento, Documentos, Avisos e Conta. */
private val ABAS = listOf("Resumo", "Acompanhar", "Agenda", "Perguntar", "Conta")

@Composable
fun Raiz() {
    val c = contexto()
    var logado by remember { mutableStateOf(Sessao.token(c) != null) }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        if (!logado) Entrar { logado = true } else Principal { logado = false }
    }
}

/** Código de uso único que o navegador devolve ao app (studiolibre://entrada?codigo=...) depois da aprovação no autenticador. */
object Entrada { var codigo by mutableStateOf<String?>(null) }

@Composable
fun Entrar(aoEntrar: () -> Unit) {
    val c = contexto()
    var erro by remember { mutableStateOf<String?>(null) }; var ocupado by remember { mutableStateOf(false) }
    val codigo = Entrada.codigo
    LaunchedEffect(codigo) {
        if (codigo != null) {
            ocupado = true; Entrada.codigo = null
            try { Painel.trocar(c, codigo); aoEntrar() } catch (e: Exception) { erro = e.message }
            ocupado = false
        }
    }
    Pagina {
        Titulo("Studio Health")
        Text("Entre com a sua conta Microsoft, a mesma dos outros apps do StudioLibre. A confirmação é feita no autenticador, no navegador.")
        Grupo("Entrar") {
            erro?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Assertive }) }
            if (ocupado) Text("Entrando, aguarde.", modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            Botao("Entrar", ativo = !ocupado) {
                erro = null
                c.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(Painel.ENDERECO + "/app/entrar")))
            }
        }
    }
}

@Composable
fun Principal(aoSair: () -> Unit) {
    var aba by remember { mutableStateOf(0) }
    Scaffold(bottomBar = {
        NavigationBar {
            ABAS.forEachIndexed { i, t -> NavigationBarItem(selected = aba == i, onClick = { aba = i }, icon = {}, label = { Text(t) }, alwaysShowLabel = true) }
        }
    }) { p ->
        Box(Modifier.padding(p)) {
            when (aba) {
                0 -> ResumoTela()
                1 -> AcompanhamentoTela()
                2 -> AgendaTela()
                3 -> PerguntarTela()
                else -> ContaTela(aoSair) { aba = it }
            }
        }
    }
}

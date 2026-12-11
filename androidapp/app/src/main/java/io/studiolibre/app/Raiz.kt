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
private val ABAS = listOf("Resumo", "Medidas", "Acompanhamento", "Prontuário")

@Composable
fun Raiz() {
    val c = contexto()
    var logado by remember { mutableStateOf(Sessao.token(c) != null) }
    LaunchedEffect(logado) { if (logado) { try { BancoLocal.importarDoServidor(c); BancoLocal.importarOriginais(c) } catch (_: Exception) { } } }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        if (!logado) Entrar { logado = true } else Primeiros { Principal { logado = false } }
    }
}

/** Para onde abrir o app ao tocar numa notificação (aba de baixo e subaba). */
object Destino {
    var aba by mutableStateOf<Int?>(null)
    var subaba by mutableStateOf<String?>(null)
    var tela by mutableStateOf<String?>(null)
    var sugestoes by mutableStateOf(false)
    var sugestaoId by mutableStateOf<Int?>(null)
    var pergunta by mutableStateOf<String?>(null)   // pergunta ditada pelo Google Assistente: o Perguntar a envia sozinho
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

@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
fun Principal(aoSair: () -> Unit) {
    var aba by remember { mutableStateOf(0) }
    var tela by remember { mutableStateOf("principal") }
    val c = contexto()
    LaunchedEffect(Destino.aba) { Destino.aba?.let { aba = it; tela = "principal"; Destino.aba = null } }
    LaunchedEffect(Destino.tela) { Destino.tela?.let { tela = it; Destino.tela = null } }
    // Aparelho novo: se o Android devolveu a cópia de segurança e o banco está vazio, restaura sozinho.
    LaunchedEffect(Unit) { try { Copia.restaurarSeAparelhoNovo(c) } catch (_: Exception) { } }
    LaunchedEffect(Unit) { try { Lembretes.reagendar(c) } catch (_: Exception) { } }
    androidx.activity.compose.BackHandler(enabled = tela != "principal") { tela = if (tela == "ajustes") "conta" else "principal" }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(if (tela == "principal") ABAS[aba] else "") },
                navigationIcon = { TextButton(onClick = { tela = if (tela == "conta") "principal" else "conta" }) { Text(if (tela == "conta") "Voltar" else "Conta") } },
                actions = { TextButton(onClick = { tela = if (tela == "perguntar") "principal" else "perguntar" }) { Text(if (tela == "perguntar") "Voltar" else "Perguntar") } },
            )
        },
        bottomBar = {
            if (tela == "principal") NavigationBar {
                ABAS.forEachIndexed { i, t -> NavigationBarItem(selected = aba == i, onClick = { aba = i }, icon = {}, label = { Text(t) }, alwaysShowLabel = true) }
            }
        },
    ) { p ->
        Box(Modifier.padding(p)) {
            when (tela) {
                "conta" -> ContaTela(aoSair, aoAbrirAjustes = { tela = "ajustes" }) { aba = it; tela = "principal" }
                "ajustes" -> AjustesTela { tela = "conta" }
                "perguntar" -> PerguntarTela()
                else -> when (aba) {
                    0 -> GrupoTela("Resumo", SECOES_RESUMO)
                    1 -> GrupoTela("Medidas", SECOES_MEDIDAS)
                    2 -> AcompanhamentoTela()
                    else -> ProntuarioTela()
                }
            }
        }
    }
}

/** Primeira abertura: dois passos, permissões de saúde e perfil (as permissões vêm antes porque o perfil usa a ficha de saúde do aparelho). */
@Composable
fun Primeiros(conteudo: @Composable () -> Unit) {
    val c = contexto()
    val prefs = c.getSharedPreferences("primeiros", android.content.Context.MODE_PRIVATE)
    var passo by remember { mutableStateOf(if (prefs.getBoolean("feito", false)) 0 else 1) }
    fun concluir() { prefs.edit().putBoolean("feito", true).apply(); passo = 0 }
    when (passo) {
        1 -> Pagina {
            Titulo("Primeiros passos, 1 de 2: permissões")
            Text("Autorize a leitura dos dados de saúde do aparelho. Você pode mudar isso depois, em Ajustes.")
            ColetaGrupo()
            Botao("Continuar") { passo = 2 }
            Botao("Agora não", secundario = true) { concluir() }
        }
        2 -> Column {
            Box(Modifier.weight(1f)) { PerfilTela(aoVoltar = { concluir() }) }
            Text("Primeiros passos, 2 de 2: perfil. Use Voltar ao terminar.", Modifier.padding(16.dp))
        }
        else -> conteudo()
    }
}

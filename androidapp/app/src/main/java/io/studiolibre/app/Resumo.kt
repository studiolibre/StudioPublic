package io.studiolibre.app

import androidx.compose.material3.*
import androidx.compose.runtime.*
import kotlinx.coroutines.launch

private val SECOES = listOf("hoje" to "Hoje", "semana" to "Semana", "tendencias" to "Tendências", "sono" to "Sono", "recuperacao" to "Recuperação",
    "atividade" to "Atividade", "treinos" to "Treinos", "coracao" to "Coração", "exames" to "Exames", "consultas" to "Consultas", "receitas" to "Receitas")

@Composable
fun ResumoTela() {
    val c = contexto(); val carga = rememberCarga()
    var i by remember { mutableStateOf(0) }
    LaunchedEffect(i) { carga.dados = null; carga.carregar { Painel.relatorioPrimeiro(c, SECOES[i].first) } }
    Pagina {
        Titulo("Resumo")
        Subabas(SECOES.map { it.second }, i) { i = it }
        Mensagens(carga)
        carga.dados?.let { d ->
            Grupo(d.optString("titulo", SECOES[i].second)) { Text(d.optString("texto")) }
            val gerado = d.optString("gerado")
            if (gerado.isNotEmpty()) Text("Gerado em $gerado", color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        ColetaGrupo()
        CopiaGrupo()
    }
}

/** Pede a permissão do Health Connect e coleta. Mostra o guia Xiaomi quando não há dados. */
@Composable
fun ColetaGrupo() {
    val c = contexto(); val escopo = rememberCoroutineScope()
    var texto by remember { mutableStateOf<String?>(null) }
    val pedirExtras = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.health.connect.client.PermissionController.createRequestPermissionResultContract()
    ) { _ -> escopo.launch { texto = try { Coleta.sincronizar(c) } catch (e: Exception) { e.message ?: "Não foi possível coletar." } } }
    val pedir = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.health.connect.client.PermissionController.createRequestPermissionResultContract()
    ) { concedidas ->
        if (concedidas.isNotEmpty()) {
            // Segundo pedido: histórico e segundo plano. Se esta versão do Health Connect não oferecer, coleta com o que há.
            try { pedirExtras.launch(Coleta.extras) } catch (_: Exception) { escopo.launch { texto = try { Coleta.sincronizar(c) } catch (e: Exception) { e.message ?: "Não foi possível coletar." } } }
        } else texto = "Sem autorização, não há o que coletar. Você pode autorizar de novo quando quiser."
    }
    Grupo("Dados do aparelho") {
        Text("O Studio Health lê as medidas do Health Connect, onde o app da sua pulseira ou do seu relógio grava os dados.")
        Botao("Coletar agora") {
            if (!Coleta.disponivel(c)) texto = "O Health Connect não está disponível neste aparelho. Instale ou atualize o Health Connect na Google Play."
            else pedir.launch(Coleta.permissoes)
        }
        texto?.let { Text(it) }
        GuiaDispositivos()
    }
}

@Composable
fun GuiaDispositivos() {
    Text("Xiaomi, Redmi e Mi Band: no app Mi Fitness (Xiaomi Wear), abra Perfil, depois Dados de terceiros ou Conexões, e ative o Health Connect. Mantenha a sincronização na nuvem ligada e abra o Mi Fitness uma vez por dia.")
    Text("Zepp Life (antigo Mi Fit) e Amazfit: no Zepp, abra Perfil, Contas ou Dados de terceiros, e ative o Health Connect.")
    Text("Outras marcas (Samsung, Fitbit, Garmin, Huawei, Oura, Withings): ative o Health Connect no app da marca. Glicosímetros e balanças com app próprio também funcionam quando gravam no Health Connect.")
}

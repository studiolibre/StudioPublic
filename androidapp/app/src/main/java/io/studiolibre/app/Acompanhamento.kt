package io.studiolibre.app

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.LocalDate

@Composable
fun AcompanhamentoTela() {
    val c = contexto()
    var ciclo by remember { mutableStateOf(false) }
    var abertas by remember { mutableStateOf<Int?>(null) }
    LaunchedEffect(Unit) {
        try { ciclo = Painel.perfil(c).optBoolean("ciclo_ativo") } catch (_: Exception) { }
        try { abertas = Painel.sugestoes(c).optJSONArray("sugestoes")?.length() } catch (_: Exception) { }
    }
    val abas = listOf("Alertas", "Agenda", "Hábitos", "Medicamentos") + if (ciclo) listOf("Ciclo") else emptyList()
    var i by remember { mutableStateOf(0) }
    LaunchedEffect(Destino.subaba) { Destino.subaba?.let { s -> abas.indexOf(s).takeIf { it >= 0 }?.let { i = it }; Destino.subaba = null } }
    if (Destino.sugestoes) {
        androidx.activity.compose.BackHandler { Destino.sugestoes = false }
        Pagina {
            Titulo("Sugestões")
            Sugestoes()
            Botao("Voltar para Acompanhamento", secundario = true) { Destino.sugestoes = false }
        }
        return
    }
    Pagina {
        Titulo("Acompanhamento")
        Botao(when (abertas) { null -> "Ver sugestões"; 0 -> "Nenhuma sugestão de acompanhamento aguarda você. Ver sugestões"; 1 -> "1 sugestão de acompanhamento aguarda você. Ver sugestões"
            else -> "$abertas sugestões de acompanhamento aguardam você. Ver sugestões" }, secundario = true) { Destino.sugestoes = true }
        Subabas(abas, i) { i = it }
        when (abas.getOrNull(i)) {
            "Alertas" -> RelatorioSecao("alertas", "Alertas")
            "Agenda" -> AgendaConteudo()
            "Hábitos" -> Habitos()
            "Medicamentos" -> Medicamentos()
            "Ciclo" -> Ciclo()
        }
    }
}

@Composable
fun Sugestoes() {
    val c = contexto(); val escopo = rememberCoroutineScope(); val carga = rememberCarga()
    var aberta by remember { mutableStateOf<Int?>(null) }
    LaunchedEffect(Unit) { carga.carregar { Painel.sugestoes(c) } }
    Mensagens(carga)
    val lista = carga.dados?.optJSONArray("sugestoes")?.objetos().orEmpty()
    if (carga.dados != null && lista.isEmpty()) Text("Sem sugestões agora. Elas aparecem quando o Studio Health encontra algo a acompanhar nos seus documentos e medidas.")
    lista.forEach { s ->
        val id = s.optInt("id")
        Grupo(s.optString("titulo")) {
            Text("Sugerido em ${s.optString("sugerido")}", color = MaterialTheme.colorScheme.onSurfaceVariant)
            TextButton(onClick = { aberta = if (aberta == id) null else id }) { Text(if (aberta == id) "Fechar detalhes" else "Abrir detalhes") }
            if (aberta == id) {
                Text(s.optString("motivo"))
                s.optString("contexto").takeIf { it.isNotEmpty() }?.let { Text("Nasceu de: $it") }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Botao("Aceitar") {
                        escopo.launch {
                            try {
                                val r = Painel.agirSugestao(c, id, "aceitar", LocalDate.now().toString())
                                r.optJSONObject("criar")?.let { Agendador.criar(c, it); Painel.agirSugestao(c, id, "concluir") }
                                carga.aviso = "Sugestão aceita."; carga.dados = Painel.sugestoes(c)
                            } catch (e: Exception) { carga.erro = e.message }
                        }
                    }
                    Botao("Adiar 14 dias", secundario = true) { carga.agir("Sugestão adiada por 14 dias.", { Painel.agirSugestao(c, id, "adiar") }) { Painel.sugestoes(c) } }
                    Botao("Recusar", secundario = true) { carga.agir("Sugestão recusada.", { Painel.agirSugestao(c, id, "recusar") }) { Painel.sugestoes(c) } }
                }
            }
        }
    }
}

@Composable
fun Habitos() {
    val c = contexto(); val carga = rememberCarga(); val escopo = rememberCoroutineScope()
    var humor by remember { mutableStateOf<JSONObject?>(null) }
    var alimentos by remember { mutableStateOf<JSONObject?>(null) }
    var sintomas by remember { mutableStateOf<JSONObject?>(null) }
    var alerta by remember { mutableStateOf<String?>(null) }
    var sintomaOutro by remember { mutableStateOf("") }
    var intensidade by remember { mutableStateOf(2) }
    suspend fun tudo() {
        carga.dados = Painel.habitos(c); humor = Painel.humor(c); alimentos = Painel.alimentacao(c); sintomas = Painel.sintomas(c)
    }
    LaunchedEffect(Unit) { try { tudo() } catch (e: Exception) { carga.erro = e.message } }
    fun acao(texto: String, f: suspend () -> Unit) = escopo.launch { try { f(); carga.aviso = texto; carga.erro = null; tudo() } catch (e: Exception) { carga.erro = e.message } }
    Mensagens(carga)
    carga.dados?.optJSONArray("andamento")?.objetos()?.takeIf { it.isNotEmpty() }?.let { l ->
        Grupo("Em andamento") { l.forEach { a -> Text("${a.optString("titulo")}: ${a.optString("situacao")}. ${a.optString("texto")}") } }
    }
    sintomas?.let { s ->
        Grupo("Registrar sintoma") {
            val catalogo = s.optJSONArray("catalogo")?.let { a -> (0 until a.length()).map { a.optString(it) } }.orEmpty()
            val intens = s.optJSONArray("intensidades")?.objetos().orEmpty()
            var escolhido by remember { mutableStateOf("") }
            catalogo.chunked(2).forEach { par -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                par.forEach { n -> FilterChip(selected = escolhido == n, onClick = { escolhido = n }, label = { Text(n) }) } } }
            OutlinedTextField(sintomaOutro, { sintomaOutro = it }, label = { Text("Outro sintoma") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                intens.forEach { n -> FilterChip(selected = intensidade == n.optInt("nivel"), onClick = { intensidade = n.optInt("nivel") }, label = { Text(n.optString("rotulo")) }) }
            }
            val nome = sintomaOutro.ifBlank { escolhido }
            Botao("Registrar sintoma", ativo = nome.isNotBlank()) {
                escopo.launch {
                    try {
                        val r = Painel.registrarSintoma(c, nome.trim(), intensidade)
                        alerta = r.optString("alerta").ifEmpty { null }; carga.aviso = "Sintoma registrado."; sintomaOutro = ""; escolhido = ""; tudo()
                    } catch (e: Exception) { carga.erro = e.message }
                }
            }
            alerta?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            s.optJSONArray("semana")?.objetos()?.forEach { x ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Text("${x.optString("dia")}: ${x.optString("sintoma")}, ${x.optString("rotulo")}", Modifier.weight(1f))
                    TextButton(onClick = { acao("Sintoma removido.") { Painel.removerSintoma(c, x.optInt("id")) } }) { Text("Remover") }
                }
            }
        }
    }
    humor?.let { h ->
        Grupo("Humor de hoje") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                h.optJSONArray("niveis")?.objetos()?.forEach { n ->
                    FilterChip(selected = h.optInt("nivel") == n.optInt("nivel"), onClick = { acao("Humor registrado.") { Painel.registrarHumor(c, n.optInt("nivel")) } }, label = { Text(n.optString("rotulo")) })
                }
            }
        }
    }
    alimentos?.let { a ->
        Grupo("Alimentação e água de hoje") {
            a.optJSONArray("grupos")?.objetos()?.forEach { g ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Text("${g.optString("rotulo")}: ${g.optInt("porcoes")}", Modifier.weight(1f))
                    TextButton(onClick = { acao("Registrado.") { Painel.registrarAlimentacao(c, g.optString("chave"), (g.optInt("porcoes") - 1).coerceAtLeast(0)) } }) { Text("Menos") }
                    TextButton(onClick = { acao("Registrado.") { Painel.registrarAlimentacao(c, g.optString("chave"), g.optInt("porcoes") + 1) } }) { Text("Mais") }
                }
            }
        }
    }
}

@Composable
fun Ciclo() {
    val c = contexto(); val carga = rememberCarga(); val escopo = rememberCoroutineScope()
    var fluxo by remember { mutableStateOf(2) }
    LaunchedEffect(Unit) { carga.carregar { Painel.ciclo(c) } }
    Mensagens(carga)
    carga.dados?.let { d ->
        val r = d.optJSONObject("resumo")
        Grupo("Resumo do ciclo") {
            if (r == null || r.optString("ultimo_inicio").isEmpty()) Text("Registre o fluxo dos últimos ciclos para ver a duração média e a previsão do próximo.")
            else { Text("Último início: ${r.optString("ultimo_inicio")}"); Text("Duração média: ${r.optInt("media")} dias"); Text("Próximo previsto: ${r.optString("proximo_previsto")}") }
        }
        Grupo("Registrar fluxo de hoje") {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                d.optJSONArray("fluxos")?.objetos()?.forEach { f -> FilterChip(selected = fluxo == f.optInt("nivel"), onClick = { fluxo = f.optInt("nivel") }, label = { Text(f.optString("rotulo")) }) }
            }
            Botao("Registrar fluxo") { carga.agir("Fluxo registrado.", { Painel.registrarFluxo(c, LocalDate.now().toString(), fluxo) }) { Painel.ciclo(c) } }
        }
        d.optJSONArray("dias")?.objetos()?.takeIf { it.isNotEmpty() }?.let { l ->
            Grupo("Dias registrados") {
                l.forEach { x -> Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Text("${x.optString("dia")}: fluxo ${x.optInt("fluxo")}", Modifier.weight(1f))
                    TextButton(onClick = { carga.agir("Registro removido.", { Painel.removerFluxo(c, x.optString("dia")) }) { Painel.ciclo(c) } }) { Text("Remover") }
                } }
            }
        }
    }
}

@Composable
fun Medicamentos() {
    val c = contexto(); val carga = rememberCarga(); val escopo = rememberCoroutineScope()
    var remedios by remember { mutableStateOf<JSONObject?>(null) }
    var novoRemedio by remember { mutableStateOf("") }
    suspend fun tudo() { remedios = Painel.remedios(c) }
    LaunchedEffect(Unit) { try { tudo() } catch (e: Exception) { carga.erro = e.message } }
    fun acao(texto: String, f: suspend () -> Unit) = escopo.launch { try { f(); carga.aviso = texto; carga.erro = null; tudo() } catch (e: Exception) { carga.erro = e.message } }
    Mensagens(carga)
    remedios?.let { r ->
        Grupo("Remédios de hoje") {
            val lista = r.optJSONArray("remedios")?.objetos().orEmpty()
            if (lista.isEmpty()) Text("Nenhum remédio cadastrado. Receitas lidas e remédios adicionados por você aparecem aqui.")
            lista.forEach { m ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Checkbox(m.optBoolean("tomado"), { v -> acao(if (v) "Remédio marcado como tomado." else "Marca removida.") { Painel.marcarRemedio(c, m.optString("chave"), v) } })
                    Text(m.optString("nome") + m.optString("detalhe").let { if (it.isEmpty()) "" else ", $it" } + m.optString("tomado_texto").let { if (it.isEmpty()) "" else ", $it" }, Modifier.weight(1f))
                    if (m.optBoolean("tomado")) TextButton(onClick = { acao("Remédio registrado de novo.") { Painel.marcarRemedio(c, m.optString("chave"), true) } }) { Text("Tomei de novo") }
                    if (m.optString("origem") == "manual") TextButton(onClick = { acao("Remédio removido.") { Painel.removerRemedio(c, m.optInt("id")) } }) { Text("Remover") }
                }
            }
            OutlinedTextField(novoRemedio, { novoRemedio = it }, label = { Text("Adicionar remédio sem receita") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Botao("Adicionar remédio", ativo = novoRemedio.isNotBlank()) { acao("Remédio adicionado.") { Painel.adicionarRemedio(c, novoRemedio.trim()); novoRemedio = "" } }
        }
    }
}

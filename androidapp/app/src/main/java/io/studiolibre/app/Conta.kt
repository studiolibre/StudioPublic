package io.studiolibre.app

import androidx.compose.ui.focus.focusRequester
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

@Composable
fun AgendaConteudo() {
    val c = contexto(); val carga = rememberCarga()
    LaunchedEffect(Unit) { carga.carregar { Painel.agenda(c) } }
    run {
        Mensagens(carga)
        val itens = carga.dados?.optJSONArray("itens")?.objetos().orEmpty()
        if (carga.dados != null && itens.isEmpty()) Text("Nada agendado. Consultas e exames aceitos nas sugestões aparecem aqui.")
        itens.forEach { x ->
            Grupo(x.optString("titulo")) {
                Text("${x.optString("dia")} ${x.optString("hora")} ${x.optString("local")}".trim())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Botao("Adicionar ao calendário", secundario = true) {
                        try { Agendador.criar(c, x); carga.aviso = "Adicionado ao calendário." } catch (e: Exception) { carga.erro = e.message }
                    }
                    Botao("Concluir") { carga.agir("Item concluído.", { Painel.concluirAgenda(c, x.optString("chave")) }) { Painel.agenda(c) } }
                }
            }
        }
    }
}

@Composable
fun PerguntarTela() {
    val c = contexto(); val carga = rememberCarga(); val escopo = rememberCoroutineScope()
    var texto by remember { mutableStateOf("") }
    var locais by remember { mutableStateOf(PerguntarLocal.historico(c)) }
    val foco = remember { androidx.compose.ui.focus.FocusRequester() }
    val teclado = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    LaunchedEffect(Unit) { carga.carregar { Painel.historicoPerguntas(c) } }
    LaunchedEffect(Unit) { kotlinx.coroutines.delay(300); try { foco.requestFocus(); teclado?.show() } catch (_: Exception) { } }
    Pagina {
        Titulo("Perguntar")
        Mensagens(carga)
        Column(verticalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(texto, { texto = it }, label = { Text("Faça sua pergunta") }, modifier = Modifier.fillMaxWidth().focusRequester(foco), minLines = 3)
            Botao("Enviar pergunta", ativo = texto.isNotBlank()) {
                escopo.launch {
                    val pergunta = texto.trim()
                    try { Painel.perguntar(c, pergunta); texto = ""; carga.aviso = "Pergunta enviada. A resposta aparece abaixo."; carga.dados = Painel.historicoPerguntas(c) }
                    catch (e: Exception) {
                        // Servidor fora do ar (ou sem resposta): o aparelho monta o contexto e a nuvem só redige. Aparelho não reconhecido (401) não cai aqui.
                        if (e is ErroPainel && e.codigo == 401) { carga.erro = e.message; return@launch }
                        try { PerguntarLocal.responder(c, pergunta); texto = ""; locais = PerguntarLocal.historico(c); carga.erro = null; carga.aviso = "Resposta pronta, abaixo." }
                        catch (e2: Exception) { carga.erro = e2.message ?: e.message }
                    }
                }
            }
        }
        locais.forEach { r -> Grupo(r.optString("pergunta")) { Text("Resposta: ${r.optString("texto")}"); Text(r.optString("avisos")); Text(r.optString("quando"), color = MaterialTheme.colorScheme.onSurfaceVariant) } }
        carga.dados?.optJSONArray("pensando")?.objetos()?.forEach { Text("Pensando: ${it.optString("pergunta")}") }
        carga.dados?.optString("erro")?.takeIf { it.isNotEmpty() }?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        carga.dados?.optJSONArray("respostas")?.objetos()?.forEach { r ->
            Grupo(r.optString("pergunta")) { Text("Resposta: ${r.optString("texto")}"); r.optString("avisos").takeIf { it.isNotEmpty() }?.let { Text(it) } }
        }
    }
}

/** Conta: quem é a pessoa e o papel; Notificações, Perfil, Novidades e Ajuda. Sair do aparelho pede confirmação. */
@Composable
fun ContaTela(aoSair: () -> Unit, aoAbrirAjustes: () -> Unit = {}, aoAbrirAba: (Int) -> Unit = {}) {
    val c = contexto(); val escopo = rememberCoroutineScope(); val carga = rememberCarga()
    var tela by remember { mutableStateOf("menu") }
    var confirmarSaida by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { carga.carregar { Painel.conta(c) } }
    val voltar = { tela = "menu" }
    when (tela) {
        "notificacoes" -> { NotificacoesTela(voltar, aoAbrirAba); return }
        "perfil" -> { PerfilTela(voltar); return }
        "novidades" -> { NovidadesTela(voltar); return }
        "ajuda" -> { AjudaTela(voltar); return }
    }
    Pagina {
        Titulo("Conta")
        Mensagens(carga)
        carga.dados?.let { d ->
            Grupo("Conectado como") {
                d.optString("nome").takeIf { it.isNotEmpty() }?.let { Text(it) }
                d.optString("email").takeIf { it.isNotEmpty() }?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                Text("Papel: " + if (d.optString("papel") == "dono") "Dono" else "Convidado", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Botao("Ajustes", secundario = true, aoClicar = aoAbrirAjustes)
        Botao("Notificações", secundario = true) { tela = "notificacoes" }
        Botao("Perfil", secundario = true) { tela = "perfil" }
        Botao("Novidades", secundario = true) { tela = "novidades" }
        Botao("Ajuda", secundario = true) { tela = "ajuda" }
        Botao("Sair deste aparelho", secundario = true) { confirmarSaida = true }
    }
    if (confirmarSaida) AlertDialog(
        onDismissRequest = { confirmarSaida = false },
        title = { Text("Sair deste aparelho?") },
        text = { Text("Este aparelho deixa de receber os dados da sua conta até você entrar de novo.") },
        confirmButton = { TextButton(onClick = { escopo.launch { Painel.sair(c); aoSair() } }) { Text("Sair") } },
        dismissButton = { TextButton(onClick = { confirmarSaida = false }) { Text("Cancelar") } },
    )
}

private fun quandoPorExtenso(iso: String): String = try {
    OffsetDateTime.parse(iso).format(DateTimeFormatter.ofPattern("d 'de' MMMM 'às' HH'h'mm", Locale("pt", "BR")))
} catch (_: Exception) { iso }

/** Os avisos que o app já enviou, do mais recente ao mais antigo; tocar abre de novo a tela do aviso. */
@Composable
fun NotificacoesTela(aoVoltar: () -> Unit, aoAbrirAba: (Int) -> Unit) {
    val c = contexto(); val carga = rememberCarga()
    LaunchedEffect(Unit) { carga.carregar { Painel.avisos(c) } }
    Pagina {
        Titulo("Notificações")
        Mensagens(carga)
        val avisos = carga.dados?.optJSONArray("avisos")?.objetos().orEmpty()
        if (carga.dados != null && avisos.isEmpty()) Text("Nenhuma notificação ainda. Os avisos que o app enviar aparecem aqui, e você pode abrir cada um de novo.")
        avisos.forEach { a ->
            Grupo(a.optString("titulo")) {
                a.optString("texto").takeIf { it.isNotEmpty() }?.let { Text(it) }
                Text(quandoPorExtenso(a.optString("quando")), color = MaterialTheme.colorScheme.onSurfaceVariant)
                val destino = a.optString("destino")
                val aba = when (destino) { "resumo" -> 0; "alertas", "sugestoes", "agenda", "habitos" -> 2; "documentos" -> 3; else -> -1 }
                if (aba >= 0) Botao("Abrir", secundario = true) {
                    when (destino) { "alertas" -> Destino.subaba = "Alertas"; "agenda" -> Destino.subaba = "Agenda"; "habitos" -> Destino.subaba = "Hábitos"; "sugestoes" -> Destino.sugestoes = true }
                    aoAbrirAba(aba)
                }
            }
        }
        Botao("Voltar para Conta", secundario = true, aoClicar = aoVoltar)
    }
}

/** Perfil: a base comum a todos os apps (nome preferido, sexo biológico, identidade de gênero, nascimento) e, depois, o que é próprio da saúde. */
@Composable
fun PerfilTela(aoVoltar: () -> Unit) {
    val c = contexto(); val carga = rememberCarga(); val escopo = rememberCoroutineScope()
    var comum by remember { mutableStateOf<JSONObject?>(null) }
    var nome by remember { mutableStateOf("") }
    suspend fun recarregarComum() { val p = Painel.perfilComum(c); comum = p; nome = p.optString("nome") }
    LaunchedEffect(Unit) {
        try { recarregarComum() } catch (e: Exception) { carga.erro = e.message }
        carga.carregar { Painel.perfil(c) }
    }
    fun gravaComum(campo: String, valor: String) {
        escopo.launch {
            try { comum = Painel.definirPerfilComum(c, campo, valor); nome = comum?.optString("nome") ?: nome; carga.aviso = "Perfil atualizado."; carga.erro = null; carga.dados = Painel.perfil(c) }
            catch (e: Exception) { carga.erro = e.message }
        }
    }
    Pagina {
        Titulo("Perfil")
        Mensagens(carga)
        comum?.let { p ->
            val o = p.getJSONObject("opcoes")
            fun pares(k: String) = o.optJSONArray(k)?.objetos().orEmpty().map { it.optString("valor") to it.optString("rotulo") }
            Grupo("Dados pessoais") {
                OutlinedTextField(nome, { nome = it }, label = { Text("Nome pelo qual prefere ser chamado") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                p.optString("nome_conta").takeIf { it.isNotEmpty() }?.let { Text("Nome da conta: $it", color = MaterialTheme.colorScheme.onSurfaceVariant) }
                Botao("Salvar nome", ativo = nome.trim() != p.optString("nome"), secundario = true) { gravaComum("nome", nome.trim()) }
            }
            Grupo("Sexo biológico") {
                pares("sexos").forEach { (v, r) -> Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    RadioButton(selected = p.optString("sexo") == v, onClick = { gravaComum("sexo", v) }); Text(r) } }
            }
            Grupo("Identidade de gênero") {
                pares("generos").forEach { (v, r) -> Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    RadioButton(selected = p.optString("genero") == v, onClick = { gravaComum("genero", v) }); Text(r) } }
            }
            Grupo("Data de nascimento") {
                Text(p.optString("nascimento").ifEmpty { "Não informada" })
                Botao(if (p.optString("nascimento").isEmpty()) "Informar a data de nascimento" else "Alterar a data de nascimento", secundario = true) {
                    val hoje = java.util.Calendar.getInstance()
                    val partes = p.optString("nascimento").split("-").mapNotNull { it.toIntOrNull() }
                    val (a, m, d) = if (partes.size == 3) Triple(partes[0], partes[1] - 1, partes[2]) else Triple(hoje.get(java.util.Calendar.YEAR) - 30, 0, 1)
                    val dialogo = android.app.DatePickerDialog(c, { _, ano, mes, dia -> gravaComum("nascimento", "%04d-%02d-%02d".format(ano, mes + 1, dia)) }, a, m, d)
                    dialogo.datePicker.maxDate = System.currentTimeMillis()
                    dialogo.show()
                }
            }
        }
        carga.dados?.let { d ->
            val p = d.getJSONObject("perfil"); val o = d.getJSONObject("opcoes")
            fun grava(campo: String, valor: String) = carga.agir("Perfil atualizado.", { Painel.definirPerfil(c, campo, valor) }) { Painel.perfil(c) }
            fun opcoes(titulo: String, campo: String, lista: List<Pair<String, String>>) = @Composable {
                Grupo(titulo) { lista.forEach { (v, r) -> Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    RadioButton(selected = p.optString(campo) == v, onClick = { grava(campo, v) }); Text(r) } } }
            }
            fun pares(k: String) = o.optJSONArray(k)?.objetos().orEmpty().map { it.optString("valor") to it.optString("rotulo") }
            if (o.optBoolean("mostrar_caixa_ciclo")) Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Checkbox(p.optString("ciclo") == "1", { v -> grava("ciclo", if (v) "1" else "0") }); Text("Registrar ciclo menstrual")
            }
            opcoes("Atividade sexual", "atividade", pares("atividade"))()
            opcoes("Fase da vida", "fase", pares("fases"))()
            if (o.optBoolean("mostrar_gestacao")) opcoes("Gestação", "gestacao", pares("gestacao"))()
            Grupo("Tipo sanguíneo") { Text(p.optString("sangue").ifEmpty { "Não informado" }) }
        }
        Botao("Voltar para Conta", secundario = true, aoClicar = aoVoltar)
    }
}

/** Histórico de mudanças do app (Novidades.json, dentro do pacote). A versão de cada entrada segue a regra do envio: grande, recurso e correção. */
@Composable
fun NovidadesTela(aoVoltar: () -> Unit) {
    val c = contexto()
    val entradas = remember {
        try {
            val lista = org.json.JSONArray(c.assets.open("Novidades.json").bufferedReader().use { it.readText() }).objetos().sortedBy { it.optInt("id") }
            var maior = 1; var menor = 0; var ajuste = 0
            lista.map { e ->
                when (e.optString("tipo")) { "grande" -> { maior++; menor = 0; ajuste = 0 }; "recurso" -> { menor++; ajuste = 0 }; else -> ajuste++ }
                Pair("$maior.$menor.$ajuste", e)
            }.reversed()
        } catch (_: Exception) { emptyList() }
    }
    Pagina {
        Titulo("Novidades")
        if (entradas.isEmpty()) Text("O histórico de mudanças não está disponível neste aparelho.")
        entradas.forEach { (versao, e) ->
            Grupo("${e.optString("titulo")} (versão $versao)") {
                Text(e.optString("data"), color = MaterialTheme.colorScheme.onSurfaceVariant)
                e.optJSONArray("itens")?.let { a -> (0 until a.length()).forEach { Text(a.optString(it)) } }
            }
        }
        Botao("Voltar para Conta", secundario = true, aoClicar = aoVoltar)
    }
}

/** Ajuda: perguntas frequentes, formulário de mensagem ao suporte (com protocolo), dispositivos compatíveis e a versão do app. */
@Composable
fun AjudaTela(aoVoltar: () -> Unit) {
    val c = contexto(); val carga = rememberCarga(); val escopo = rememberCoroutineScope()
    var assunto by remember { mutableStateOf("duvida") }
    var mensagem by remember { mutableStateOf("") }
    var aberta by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) { carga.carregar { Painel.ajuda(c) } }
    Pagina {
        Titulo("Ajuda")
        Mensagens(carga)
        carga.dados?.let { d ->
            Grupo("Perguntas frequentes") {
                d.optJSONArray("perguntas")?.objetos().orEmpty().forEach { p ->
                    val q = p.optString("pergunta")
                    Botao(q, secundario = true) { aberta = if (aberta == q) null else q }
                    if (aberta == q) Text(p.optString("resposta"))
                }
            }
            Grupo("Enviar uma mensagem ao suporte") {
                Text("Assunto")
                d.optJSONArray("assuntos")?.objetos().orEmpty().forEach { a ->
                    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        RadioButton(selected = assunto == a.optString("valor"), onClick = { assunto = a.optString("valor") }); Text(a.optString("rotulo"))
                    }
                }
                OutlinedTextField(mensagem, { mensagem = it }, label = { Text("Mensagem, com pelo menos 10 caracteres") }, modifier = Modifier.fillMaxWidth(), minLines = 4)
                Botao("Enviar mensagem", ativo = mensagem.trim().length >= 10) {
                    escopo.launch {
                        try { val r = Painel.enviarMensagem(c, assunto, mensagem.trim()); carga.aviso = r.optString("texto"); carga.erro = null; mensagem = "" }
                        catch (e: Exception) { carga.erro = e.message }
                    }
                }
            }
        }
        Grupo("Dispositivos compatíveis") { GuiaDispositivos() }
        Grupo("Sobre o app") {
            val v = try { c.packageManager.getPackageInfo(c.packageName, 0).versionName } catch (_: Exception) { "?" }
            Text("Versão $v")
            Text("© ${java.util.Calendar.getInstance().get(java.util.Calendar.YEAR)} StudioLibre. Todos os direitos reservados.")
        }
        Botao("Voltar para Conta", secundario = true, aoClicar = aoVoltar)
    }
}

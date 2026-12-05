package io.studiolibre.app

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@Composable
fun AgendaTela() {
    val c = contexto(); val carga = rememberCarga()
    LaunchedEffect(Unit) { carga.carregar { Painel.agenda(c) } }
    Pagina {
        Titulo("Agenda")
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
    LaunchedEffect(Unit) { carga.carregar { Painel.historicoPerguntas(c) } }
    Pagina {
        Titulo("Perguntar")
        Mensagens(carga)
        Grupo("Faça sua pergunta") {
            OutlinedTextField(texto, { texto = it }, label = { Text("Faça sua pergunta:") }, modifier = Modifier.fillMaxWidth(), minLines = 3)
            Botao("Enviar pergunta", ativo = texto.isNotBlank()) {
                escopo.launch {
                    try { Painel.perguntar(c, texto.trim()); texto = ""; carga.aviso = "Pergunta enviada. A resposta aparece abaixo."; carga.dados = Painel.historicoPerguntas(c) } catch (e: Exception) { carga.erro = e.message }
                }
            }
        }
        carga.dados?.optJSONArray("pensando")?.objetos()?.forEach { Text("Pensando: ${it.optString("pergunta")}") }
        carga.dados?.optString("erro")?.takeIf { it.isNotEmpty() }?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        carga.dados?.optJSONArray("respostas")?.objetos()?.forEach { r ->
            Grupo(r.optString("pergunta")) { Text("Resposta: ${r.optString("texto")}"); r.optString("avisos").takeIf { it.isNotEmpty() }?.let { Text(it) } }
        }
    }
}

@Composable
fun ContaTela(aoSair: () -> Unit) {
    val c = contexto(); val escopo = rememberCoroutineScope(); val carga = rememberCarga()
    var perfil by remember { mutableStateOf(false) }
    var confirmarSaida by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { carga.carregar { Painel.conta(c) } }
    if (perfil) { PerfilTela { perfil = false }; return }
    Pagina {
        Titulo("Conta")
        Mensagens(carga)
        carga.dados?.let { d -> Grupo(d.optString("nome")) { Text(d.optString("email")) } }
        Botao("Perfil de saúde") { perfil = true }
        Grupo("Dispositivos compatíveis") { GuiaDispositivos() }
        Botao("Sair da conta", secundario = true) { confirmarSaida = true }
    }
    if (confirmarSaida) AlertDialog(
        onDismissRequest = { confirmarSaida = false },
        title = { Text("Sair da conta?") },
        text = { Text("Este aparelho deixa de receber os dados da sua conta até você entrar de novo.") },
        confirmButton = { TextButton(onClick = { escopo.launch { Painel.sair(c); aoSair() } }) { Text("Sair") } },
        dismissButton = { TextButton(onClick = { confirmarSaida = false }) { Text("Cancelar") } },
    )
}

@Composable
fun PerfilTela(aoVoltar: () -> Unit) {
    val c = contexto(); val carga = rememberCarga(); val escopo = rememberCoroutineScope()
    LaunchedEffect(Unit) { carga.carregar { Painel.perfil(c) } }
    Pagina {
        Titulo("Perfil de saúde")
        Mensagens(carga)
        carga.dados?.let { d ->
            val p = d.getJSONObject("perfil"); val o = d.getJSONObject("opcoes")
            fun grava(campo: String, valor: String) = carga.agir("Perfil atualizado.", { Painel.definirPerfil(c, campo, valor) }) { Painel.perfil(c) }
            fun opcoes(titulo: String, campo: String, lista: List<Pair<String, String>>) = @Composable {
                Grupo(titulo) { lista.forEach { (v, r) -> Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    RadioButton(selected = p.optString(campo) == v, onClick = { grava(campo, v) }); Text(r) } } }
            }
            fun pares(k: String) = o.optJSONArray(k)?.objetos().orEmpty().map { it.optString("valor") to it.optString("rotulo") }
            opcoes("Sexo", "sexo", pares("sexos"))()
            if (o.optBoolean("mostrar_caixa_ciclo")) Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Checkbox(p.optString("ciclo") == "1", { v -> grava("ciclo", if (v) "1" else "0") }); Text("Registrar ciclo menstrual")
            }
            opcoes("Atividade sexual", "atividade", pares("atividade"))()
            opcoes("Fase da vida", "fase", pares("fases"))()
            if (o.optBoolean("mostrar_gestacao")) opcoes("Gestação", "gestacao", pares("gestacao"))()
            Grupo("Tipo sanguíneo") { Text(p.optString("sangue").ifEmpty { "Não informado" }) }
            Grupo("Nascimento") { Text(p.optString("nascimento").ifEmpty { "Não informado" }) }
        }
        Botao("Voltar para Conta", secundario = true, aoClicar = aoVoltar)
    }
}

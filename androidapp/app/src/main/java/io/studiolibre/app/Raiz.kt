package io.studiolibre.app

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.foundation.text.KeyboardOptions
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

@Composable
fun Entrar(aoEntrar: () -> Unit) {
    val c = contexto(); val escopo = rememberCoroutineScope()
    var senha by remember { mutableStateOf("") }; var codigo by remember { mutableStateOf("") }
    var erro by remember { mutableStateOf<String?>(null) }; var ocupado by remember { mutableStateOf(false) }
    Pagina {
        Titulo("Studio Health")
        Text("Entre com a mesma senha e o código do autenticador que você usa na web.")
        Grupo("Entrar") {
            OutlinedTextField(senha, { senha = it }, label = { Text("Senha") }, visualTransformation = PasswordVisualTransformation(), singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(codigo, { codigo = it.filter(Char::isDigit).take(6) }, label = { Text("Código de seis dígitos") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword), modifier = Modifier.fillMaxWidth())
            erro?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            Botao("Entrar", ativo = !ocupado && senha.isNotEmpty() && codigo.length == 6) {
                ocupado = true
                escopo.launch {
                    try { Painel.entrar(c, senha, codigo); aoEntrar() } catch (e: Exception) { erro = e.message }
                    ocupado = false
                }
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
                else -> ContaTela(aoSair)
            }
        }
    }
}

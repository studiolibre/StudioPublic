package io.studiolibre.app

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role

@Composable
fun LinhaChave(texto: String, valor: Boolean, aoMudar: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().toggleable(value = valor, role = Role.Switch, onValueChange = aoMudar)) {
        Text(texto, Modifier.weight(1f))
        Switch(checked = valor, onCheckedChange = null)
    }
}

/** Ajustes do Studio Health: coleta, avisos, cópia de segurança e, onde o aparelho oferece, a redação dos resumos pela IA do aparelho. */
@Composable
fun AjustesTela(aoVoltar: () -> Unit) {
    val c = contexto()
    var lembretes by remember { mutableStateOf(false) }
    if (lembretes) { LembretesTela { lembretes = false }; return }
    var dias by remember { mutableStateOf<Int?>(null) }
    var avisos by remember { mutableStateOf(Avisos.ligados(c)) }
    var falha by remember { mutableStateOf(Avisos.avisarFalha(c)) }
    var ia by remember { mutableStateOf(Redator.ligado(c)) }
    var iaDisponivel by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        iaDisponivel = Redator.disponivel()
        dias = try { BancoLocal.iniciar(c); BancoLocal.totalDiario() } catch (_: Exception) { null }
    }
    Pagina {
        Titulo("Ajustes")
        ColetaGrupo()
        Grupo("Lembretes") { Text("Lembretes de remédio e de humor, com horários e dias da semana."); Botao("Abrir lembretes", secundario = true) { lembretes = true } }
        Grupo("Avisos do Studio Health") {
            LinhaChave("Receber os avisos do Studio Health neste aparelho", avisos) { avisos = it; Avisos.ligar(c, it) }
            LinhaChave("Avisar se a coleta falhar ou parar", falha) { falha = it; Avisos.avisarFalha(c, it) }
            Text("Para desligar todas as notificações, use também as configurações do aparelho.")
        }
        if (iaDisponivel) Grupo("Resumos dos gráficos") {
            LinhaChave("Usar a IA do aparelho nos resumos e no Perguntar", ia) { ia = it; Redator.ligar(c, it) }
            Text("A redação e as respostas do Perguntar sem o servidor são feitas no próprio aparelho, e nada sai dele. Os números continuam sendo os do resumo original.")
        }
        CopiaGrupo()
        Grupo("Neste aparelho") {
            Text(dias?.let { if (it == 0) "Ainda não há dias de saúde guardados neste aparelho." else "$it dias de saúde guardados neste aparelho." } ?: "Carregando.")
        }
        Text("O Studio Health não substitui um profissional de saúde.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Botao("Voltar para Conta", secundario = true, aoClicar = aoVoltar)
    }
}

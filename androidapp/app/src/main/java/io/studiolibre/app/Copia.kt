package io.studiolibre.app

import android.content.Context
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.selection.toggleable
import kotlinx.coroutines.launch
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Cópia de segurança do banco do aparelho. O app grava um arquivo consistente em files/copia e o Android o envia sozinho
 * ao Google Drive da pessoa (cópia automática do sistema, quando o aparelho está ocioso, carregando e em Wi-Fi).
 * Em aparelho novo, o Android devolve o arquivo e o app restaura o banco na primeira abertura.
 */
object Copia {
    private const val PREFS = "copia"
    private const val UM_DIA = 20L * 60 * 60 * 1000

    fun arquivo(c: Context) = File(File(c.filesDir, "copia"), "StudioHealth.sqlite")
    fun ligada(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("ligada", true)
    fun ligar(c: Context, v: Boolean) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("ligada", v).apply() }

    fun dataDaCopia(c: Context): String? {
        val f = arquivo(c)
        if (!f.exists()) return null
        return SimpleDateFormat("dd/MM/yyyy 'às' HH'h'mm", Locale("pt", "BR")).format(Date(f.lastModified()))
    }

    suspend fun fazer(c: Context) {
        val f = arquivo(c)
        f.parentFile?.mkdirs()
        BancoLocal.exportar(f)
    }

    /** Faz a cópia se estiver ligada e a última tiver mais de cerca de um dia. */
    suspend fun fazerSeDevida(c: Context) {
        if (!ligada(c)) return
        val f = arquivo(c)
        if (f.exists() && System.currentTimeMillis() - f.lastModified() < UM_DIA) return
        if (BancoLocal.totalDiario() == 0) return
        fazer(c)
    }

    suspend fun restaurar(c: Context) {
        val f = arquivo(c)
        if (!f.exists()) throw IllegalStateException("Não há cópia neste aparelho para restaurar.")
        BancoLocal.restaurar(f)
    }

    /** Aparelho novo: o banco está vazio e o Android devolveu a cópia. */
    suspend fun restaurarSeAparelhoNovo(c: Context) {
        BancoLocal.iniciar(c)
        if (arquivo(c).exists() && BancoLocal.totalDiario() == 0) BancoLocal.restaurar(arquivo(c))
    }
}

@Composable
fun CopiaGrupo() {
    val c = contexto(); val escopo = rememberCoroutineScope()
    var ligada by remember { mutableStateOf(Copia.ligada(c)) }
    var data by remember { mutableStateOf(Copia.dataDaCopia(c)) }
    var texto by remember { mutableStateOf<String?>(null) }
    var confirmar by remember { mutableStateOf(false) }
    Grupo("Cópia de segurança") {
        Row(androidx.compose.ui.Modifier.toggleable(value = ligada, role = Role.Switch, onValueChange = {
            ligada = it; Copia.ligar(c, it)
            if (it) escopo.launch { try { Copia.fazerSeDevida(c); data = Copia.dataDaCopia(c) } catch (_: Exception) { } }
        })) {
            Text("Cópia diária no Google Drive", modifier = androidx.compose.ui.Modifier.weight(1f))
            Switch(checked = ligada, onCheckedChange = null)
        }
        Text("O Android envia a cópia ao seu Google Drive sozinho, quando o aparelho está parado, carregando e no Wi-Fi. Em um aparelho novo, a cópia volta na instalação.")
        Text(if (data != null) "Última cópia feita neste aparelho: $data." else "Ainda não há cópia feita neste aparelho.")
        Botao("Fazer cópia agora", secundario = true) {
            escopo.launch { texto = try { Copia.fazer(c); data = Copia.dataDaCopia(c); "Cópia feita." } catch (e: Exception) { e.message ?: "Não foi possível fazer a cópia." } }
        }
        if (!confirmar) Botao("Restaurar da cópia", secundario = true, ativo = data != null) { confirmar = true }
        else {
            Text("Restaurar substitui os dados deste aparelho pelos da última cópia. Deseja continuar?")
            Botao("Confirmar restauração") {
                confirmar = false
                escopo.launch { texto = try { Copia.restaurar(c); "Dados restaurados da cópia." } catch (e: Exception) { e.message ?: "Não foi possível restaurar." } }
            }
            Botao("Cancelar", secundario = true) { confirmar = false }
        }
        texto?.let { Text(it) }
    }
}

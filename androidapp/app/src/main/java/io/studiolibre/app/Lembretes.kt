package io.studiolibre.app

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Lembretes de remédio e de humor: a configuração e o texto vêm do servidor; o app agenda os alarmes no aparelho,
 * por isso os avisos funcionam sem internet. Tomei registra o remédio; Adiar repete o aviso em 30 minutos.
 * Os alarmes são "inexatos" (podem atrasar alguns minutos com o aparelho em economia de bateria), o que dispensa a permissão de alarme exato.
 */
object Lembretes {
    private const val PREFS = "lembretes"
    private const val CANAL = "lembretes"
    private const val LIMITE = 56

    /** Reforço de lembrete, por lembrete (cada remédio, o humor), desligado por padrão: uma janela exige resposta e o aviso só volta, 5 minutos depois, se a pessoa pedir. */
    private fun chavesReforco(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getStringSet("reforco_chaves", emptySet()).orEmpty()
    fun reforcoLigado(c: Context, tipo: String, alvo: String) = chavesReforco(c).contains("$tipo:$alvo")
    fun definirReforco(c: Context, tipo: String, alvo: String, ligado: Boolean) {
        val n = chavesReforco(c).toMutableSet(); if (ligado) n.add("$tipo:$alvo") else n.remove("$tipo:$alvo")
        c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putStringSet("reforco_chaves", n).apply()
    }
    fun podeSobrepor(c: Context) = Settings.canDrawOverlays(c)
    fun pedirSobreposicao(c: Context) {
        try { c.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + c.packageName)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: Exception) { }
    }
    private const val REPETICAO_MS = 5 * 60_000L
    private const val VALIDADE_MS = 12 * 3600_000L

    private fun feitos(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getStringSet("feitos", emptySet()).orEmpty()
    private fun codigoRepeticao(id: String) = ("reforco:" + id).hashCode() and 0x7fffffff

    /** Já tomei (ou Já registrei): encerra as repetições. */
    fun concluir(c: Context, i: Intent) {
        val id = i.getStringExtra("id") ?: return
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val agora = System.currentTimeMillis()
        // Guarda só os últimos itens: id|momento.
        val novos = feitos(c).filter { (it.substringAfterLast("|").toLongOrNull() ?: 0L) > agora - VALIDADE_MS * 2 }.toMutableSet()
        novos.add("$id|$agora"); p.edit().putStringSet("feitos", novos).apply()
        c.getSystemService(AlarmManager::class.java).cancel(intentoAlarme(c, Intent(c, LembreteReceiver::class.java).setAction("io.studiolibre.app.LEMBRETE"), codigoRepeticao(id)))
        c.getSystemService(NotificationManager::class.java).cancel(("n:" + id).hashCode() and 0x7fffffff)
    }

    /** Lembrar em 5 minutos: um único novo aviso, que só se repete se a pessoa pedir de novo. */
    fun lembrarEm5(c: Context, i: Intent) {
        val id = i.getStringExtra("id") ?: return
        c.getSystemService(NotificationManager::class.java).cancel(i.getIntExtra("notificacao", 0))
        alarme(c, System.currentTimeMillis() + REPETICAO_MS, Intent(c, LembreteReceiver::class.java).setAction("io.studiolibre.app.LEMBRETE")
            .putExtras(i.extras ?: android.os.Bundle()).putExtra("inicio", i.getLongExtra("inicio", System.currentTimeMillis())), codigoRepeticao(id))
    }

    private fun jaConcluido(c: Context, id: String) = feitos(c).any { it.substringBeforeLast("|") == id }

    private fun canal(c: Context) {
        if (Build.VERSION.SDK_INT >= 26) {
            val m = c.getSystemService(NotificationManager::class.java)
            if (m.getNotificationChannel(CANAL) == null) m.createNotificationChannel(NotificationChannel(CANAL, "Lembretes", NotificationManager.IMPORTANCE_HIGH))
        }
    }

    private fun intentoAlarme(c: Context, extras: Intent, codigo: Int): PendingIntent =
        PendingIntent.getBroadcast(c, codigo, extras, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    private fun alarme(c: Context, quandoMs: Long, extras: Intent, codigo: Int) {
        val am = c.getSystemService(AlarmManager::class.java)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, quandoMs, intentoAlarme(c, extras, codigo))
    }

    private fun extras(c: Context, p: JSONObject) = Intent(c, LembreteReceiver::class.java).setAction("io.studiolibre.app.LEMBRETE")
        .putExtra("id", p.optString("id")).putExtra("tipo", p.optString("tipo")).putExtra("alvo", p.optString("alvo"))
        .putExtra("titulo", p.optString("titulo")).putExtra("corpo", p.optString("corpo")).putExtra("destino", p.optString("destino"))

    /** Lê o que o servidor calculou para os próximos dias e agenda no aparelho. */
    suspend fun reagendar(c: Context) {
        val r = try { Painel.lembretes(c) } catch (_: Exception) { return }
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val am = c.getSystemService(AlarmManager::class.java)
        p.getStringSet("codigos", emptySet())?.forEach { cod ->
            am.cancel(intentoAlarme(c, Intent(c, LembreteReceiver::class.java).setAction("io.studiolibre.app.LEMBRETE"), cod.toInt()))
        }
        val usados = mutableSetOf<String>()
        if (r.optJSONArray("lembretes")?.objetos().orEmpty().none { it.optBoolean("ativo") }) { p.edit().putStringSet("codigos", usados).apply(); return }
        val agora = System.currentTimeMillis()
        r.optJSONArray("proximos")?.objetos().orEmpty().take(LIMITE).forEach { x ->
            val dia = x.optString("dia").split("-").mapNotNull { it.toIntOrNull() }; val hm = x.optString("hora").split(":").mapNotNull { it.toIntOrNull() }
            if (dia.size != 3 || hm.size != 2) return@forEach
            val quando = LocalDateTime.of(dia[0], dia[1], dia[2], hm[0], hm[1]).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
            if (quando <= agora) return@forEach
            val cod = ("lembrete:" + x.optString("id")).hashCode() and 0x7fffffff
            alarme(c, quando, extras(c, x), cod); usados.add(cod.toString())
        }
        p.edit().putStringSet("codigos", usados).apply()
    }

    fun mostrar(c: Context, i: Intent) {
        canal(c)
        val id = i.getStringExtra("id") ?: return
        val reforco = reforcoLigado(c, i.getStringExtra("tipo") ?: "", i.getStringExtra("alvo") ?: "")
        val inicio = i.getLongExtra("inicio", System.currentTimeMillis())
        if (reforco && (jaConcluido(c, id) || System.currentTimeMillis() - inicio > VALIDADE_MS)) return
        val cod = ("n:" + id).hashCode() and 0x7fffffff
        val abrir = PendingIntent.getActivity(c, cod, Intent(c, MainActivity::class.java).putExtra("destino", i.getStringExtra("destino") ?: "")
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val b = NotificationCompat.Builder(c, CANAL).setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(i.getStringExtra("titulo"))
            .setContentText(i.getStringExtra("corpo")).setContentIntent(abrir).setAutoCancel(true).setPriority(NotificationCompat.PRIORITY_HIGH)
        if (reforco) {
            val tela = Intent(c, ReforcoActivity::class.java).putExtras(i.extras ?: android.os.Bundle()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            b.setFullScreenIntent(PendingIntent.getActivity(c, cod + 3, tela, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE), true)
                .setCategory(NotificationCompat.CATEGORY_ALARM).setAutoCancel(false).setOngoing(true)
            fun acaoR(nome: String, rotulo: String, k: Int) = NotificationCompat.Action(0, rotulo, PendingIntent.getBroadcast(c, cod + k,
                Intent(c, LembreteReceiver::class.java).setAction("io.studiolibre.app.$nome").putExtras(i.extras ?: android.os.Bundle()).putExtra("notificacao", cod),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
            b.addAction(acaoR("TOMEI", when (i.getStringExtra("tipo")) { "remedio" -> "Já tomei"; "humor", "ciclo" -> "Já registrei"; else -> "Já fiz" }, 1)).addAction(acaoR("EM5", "Lembrar em 5 minutos", 2))
            // Com a permissão "Sobrepor a outros apps", a janela abre por cima do que estiver na tela.
            if (podeSobrepor(c)) try { c.startActivity(tela) } catch (_: Exception) { }
        } else if (i.getStringExtra("tipo") == "remedio") {
            fun acao(nome: String, rotulo: String, k: Int) = NotificationCompat.Action(0, rotulo, PendingIntent.getBroadcast(c, cod + k,
                Intent(c, LembreteReceiver::class.java).setAction("io.studiolibre.app.$nome").putExtras(i.extras ?: android.os.Bundle()).putExtra("notificacao", cod),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
            b.addAction(acao("TOMEI", "Tomei", 1)).addAction(acao("ADIAR", "Adiar 30 minutos", 2))
        }
        try { c.getSystemService(NotificationManager::class.java).notify(cod, b.build()) } catch (_: SecurityException) { }
    }

    fun adiar(c: Context, i: Intent) {
        val extras = Intent(c, LembreteReceiver::class.java).setAction("io.studiolibre.app.LEMBRETE").putExtras(i.extras ?: android.os.Bundle())
        alarme(c, System.currentTimeMillis() + 30 * 60_000L, extras, ("adiado:" + System.nanoTime()).hashCode() and 0x7fffffff)
    }
}

class LembreteReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        val acao = i.action ?: return
        val pendente = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                when {
                    acao == Intent.ACTION_BOOT_COMPLETED -> Lembretes.reagendar(c)
                    acao.endsWith("LEMBRETE") -> Lembretes.mostrar(c, i)
                    acao.endsWith("EM5") -> Lembretes.lembrarEm5(c, i)
                    acao.endsWith("TOMEI") -> {
                        c.getSystemService(NotificationManager::class.java).cancel(i.getIntExtra("notificacao", 0))
                        Lembretes.concluir(c, i)
                        i.getStringExtra("alvo")?.takeIf { it.isNotEmpty() }?.let { try { Painel.marcarRemedio(c, it, true) } catch (_: Exception) { } }
                        Lembretes.reagendar(c)
                    }
                    acao.endsWith("ADIAR") -> { c.getSystemService(NotificationManager::class.java).cancel(i.getIntExtra("notificacao", 0)); Lembretes.adiar(c, i) }
                }
            } finally { pendente.finish() }
        }
    }
}

/** Ajustes, Lembretes: lista e, para cada um, ligar, horários, dias da semana e (remédios) mostrar o nome. */
@Composable
fun LembretesTela(aoVoltar: () -> Unit) {
    val c = contexto(); val escopo = rememberCoroutineScope(); val carga = rememberCarga()
    var editando by remember { mutableStateOf<JSONObject?>(null) }
    LaunchedEffect(Unit) { carga.carregar { Painel.lembretes(c) } }
    editando?.let { l -> LembreteEditor(l, aoCancelar = { editando = null }) { novo ->
        escopo.launch {
            try {
                Painel.salvarLembrete(c, novo); Lembretes.reagendar(c)
                carga.aviso = if (novo.optBoolean("ativo")) "Lembrete salvo." else "Lembrete salvo e desligado."; carga.erro = null
                carga.dados = Painel.lembretes(c); editando = null
            } catch (e: Exception) { carga.erro = e.message }
        }
    }; return }
    Pagina {
        Titulo("Lembretes")
        Mensagens(carga)
        val lista = carga.dados?.optJSONArray("lembretes")?.objetos().orEmpty()
        if (carga.dados != null && lista.none { it.optString("tipo") == "remedio" })
            Text("Os lembretes de remédio aparecem aqui quando há remédios nas suas receitas ou cadastrados em Acompanhamento, Hábitos.")
        Grupo("Lembretes") {
            lista.forEach { l ->
                val resumo = if (l.optBoolean("ativo")) "Ligado: " + (l.optJSONArray("horarios")?.let { a -> (0 until a.length()).joinToString(", ") { a.optString(it) } } ?: "") else "Desligado"
                TextButton(onClick = { editando = l }) { Text((if (l.optString("tipo") == "humor") "Humor" else l.optString("rotulo")) + ". " + resumo) }
            }
        }
        Botao("Voltar para Ajustes", secundario = true, aoClicar = aoVoltar)
    }
}

@Composable
private fun LembreteEditor(original: JSONObject, aoCancelar: () -> Unit, aoSalvar: (JSONObject) -> Unit) {
    val c = contexto()
    var ativo by remember { mutableStateOf(original.optBoolean("ativo")) }
    var mostrar by remember { mutableStateOf(original.optBoolean("mostrar_nome")) }
    var dias by remember { mutableStateOf(original.optString("dias")) }
    val tipoL = original.optString("tipo"); val alvoL = original.optString("alvo")
    var reforco by remember { mutableStateOf(Lembretes.reforcoLigado(c, tipoL, alvoL)) }
    var confirmar by remember { mutableStateOf(false) }
    val horas = remember { mutableStateListOf<String>().also { l -> original.optJSONArray("horarios")?.let { a -> for (k in 0 until a.length()) l.add(a.optString(k)) } } }
    val maximo = original.optInt("maximo", 6)
    val nomes = listOf("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")
    val permissao = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    Pagina {
        Titulo(if (original.optString("tipo") == "humor") "Humor" else original.optString("rotulo"))
        Grupo(if (original.optString("tipo") == "humor") "Humor, com a contagem de cada registro do dia" else original.optString("rotulo")) {
            LinhaChave("Lembrar", ativo) { ativo = it; if (it && Build.VERSION.SDK_INT >= 33) permissao.launch(android.Manifest.permission.POST_NOTIFICATIONS) }
            if (original.optString("tipo") == "remedio") LinhaChave("Mostrar o nome do remédio na notificação", mostrar) { mostrar = it }
        }
        Grupo("Reforço de lembrete") {
            LinhaChave("Reforçar este lembrete", reforco) { novo -> if (novo) confirmar = true else reforco = false }
            Text("Desligado por padrão. Ligado, uma janela exige a resposta Já tomei (ou Já registrei) ou Lembrar em 5 minutos. O aviso só volta depois de 5 minutos se você tocar em Lembrar em 5 minutos, até responder Já tomei.")
        }
        if (confirmar) AlertDialog(
            onDismissRequest = { confirmar = false },
            title = { Text("Ligar o reforço deste lembrete?") },
            text = { Text("Este recurso é invasivo: uma janela aparece por cima do que você estiver fazendo e só fecha com uma resposta. O Android pede a permissão Sobrepor a outros apps; vou abrir essa tela agora.") },
            confirmButton = { TextButton(onClick = {
                confirmar = false; reforco = true
                if (!Lembretes.podeSobrepor(c)) Lembretes.pedirSobreposicao(c)
            }) { Text("Ligar") } },
            dismissButton = { TextButton(onClick = { confirmar = false }) { Text("Cancelar") } })
        Grupo("Horários") {
            horas.forEachIndexed { k, h ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    TextButton(onClick = {
                        val p = h.split(":").map { it.toIntOrNull() ?: 8 }
                        android.app.TimePickerDialog(c, { _, hh, mm -> horas[k] = "%02d:%02d".format(hh, mm) }, p.getOrElse(0) { 8 }, p.getOrElse(1) { 0 }, true).show()
                    }, modifier = Modifier.weight(1f)) { Text("Horário ${k + 1}: $h") }
                    TextButton(onClick = { horas.removeAt(k) }) { Text("Remover") }
                }
            }
            Botao("Adicionar horário", ativo = horas.size < maximo, secundario = true) { horas.add("08:00") }
        }
        Grupo("Dias da semana") {
            original.optString("dias_sugeridos").takeIf { it.isNotEmpty() }?.let { s ->
                Text("A receita indica: " + s.mapNotNull { it.digitToIntOrNull() }.joinToString(", ") { nomes[it] } + ". Ajuste se precisar.")
            }
            nomes.forEachIndexed { n, nome ->
                LinhaChave(nome, dias.contains(n.toString())) { liga ->
                    val s = dias.toSortedSet(); if (liga) s.add(n.toString()[0]) else s.remove(n.toString()[0]); dias = s.joinToString("")
                }
            }
        }
        Botao("Salvar lembrete") {
            Lembretes.definirReforco(c, tipoL, alvoL, reforco)
            aoSalvar(JSONObject(original.toString()).put("ativo", ativo).put("mostrar_nome", mostrar).put("dias", dias)
                .put("horarios", JSONArray(horas.toSortedSet().toList())))
        }
        Botao("Cancelar", secundario = true, aoClicar = aoCancelar)
    }
}

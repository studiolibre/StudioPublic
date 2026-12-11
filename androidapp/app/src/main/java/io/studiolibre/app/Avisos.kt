package io.studiolibre.app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.work.*
import java.time.LocalDateTime
import java.util.concurrent.TimeUnit

/** Avisos de saúde calculados no aparelho: resumo do dia e sinal fora do normal, no máximo um de cada por dia, em horário diurno. */
object Avisos {
    private const val CANAL = "saude"
    private const val PREFS = "avisos"

    fun ligados(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("ligados", true)
    fun ligar(c: Context, v: Boolean) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("ligados", v).apply() }
    fun avisarFalha(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("falha", true)
    fun avisarFalha(c: Context, v: Boolean) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("falha", v).apply() }

    private fun canal(c: Context) {
        if (Build.VERSION.SDK_INT >= 26) {
            val m = c.getSystemService(NotificationManager::class.java)
            if (m.getNotificationChannel(CANAL) == null) m.createNotificationChannel(NotificationChannel(CANAL, "Saúde", NotificationManager.IMPORTANCE_DEFAULT))
        }
    }

    internal fun notificar(c: Context, id: Int, titulo: String, texto: String, destino: String) {
        canal(c)
        val i = Intent(c, MainActivity::class.java).putExtra("destino", destino).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        val p = PendingIntent.getActivity(c, id, i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(c, CANAL).setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(titulo)
            .setContentText(texto).setStyle(NotificationCompat.BigTextStyle().bigText(texto)).setContentIntent(p).setAutoCancel(true).build()
        try { c.getSystemService(NotificationManager::class.java).notify(id, n) } catch (_: SecurityException) { }
    }

    /** Avisa o que ainda não foi avisado hoje. Sem a permissão de notificações do sistema, nada aparece. */
    suspend fun avisosDoDia(c: Context) {
        if (!ligados(c)) return
        val h = LocalDateTime.now().hour
        if (h < 7 || h >= 21) return
        val a = BancoLocal.avisoDoDia(c) ?: return
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (a.dados && a.resumo.isNotBlank() && p.getString("resumo", "") != a.hoje) {
            notificar(c, 1, "Saúde: resumo do dia", Redator.redigir(c, a.resumo) ?: a.resumo, "resumo"); p.edit().putString("resumo", a.hoje).apply()
        }
        if (!a.alerta.isNullOrBlank() && p.getString("alerta", "") != a.hoje) {
            notificar(c, 2, "Saúde: sinal fora do seu normal", a.alerta, "alertas"); p.edit().putString("alerta", a.hoje).apply()
        }
    }

    fun registrarSucesso(c: Context) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putLong("sucesso", System.currentTimeMillis()).apply() }

    /** Falha na coleta em segundo plano: no máximo um aviso a cada 6 horas. */
    fun avisarFalhaDeColeta(c: Context, motivo: String) {
        if (!ligados(c) || !avisarFalha(c)) return
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (System.currentTimeMillis() - p.getLong("falhaEm", 0) < 6L * 3600_000) return
        p.edit().putLong("falhaEm", System.currentTimeMillis()).apply()
        notificar(c, 3, "Saúde: a coleta falhou", motivo, "ajustes")
    }

    /** Coleta parada: nenhuma coleta bem-sucedida nas últimas 24 horas (no máximo um aviso por dia). */
    fun verificarParada(c: Context) {
        if (!ligados(c) || !avisarFalha(c)) return
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val ultimo = p.getLong("sucesso", 0)
        if (ultimo == 0L || System.currentTimeMillis() - ultimo < 24L * 3600_000) return
        if (System.currentTimeMillis() - p.getLong("paradaEm", 0) < 24L * 3600_000) return
        p.edit().putLong("paradaEm", System.currentTimeMillis()).apply()
        notificar(c, 4, "Saúde: coleta parada", "Nenhum dado de saúde foi coletado nas últimas 24 horas. Abra o Studio Health para conferir.", "ajustes")
    }

    /** Ao sair do app: calcula os números do momento e agenda os avisos de retorno às 10h (documentos em 2 dias; tempo sem abrir em 3 e em 7 dias). */
    fun pedirRetorno(c: Context) {
        WorkManager.getInstance(c).enqueueUniqueWork("retorno-calculo", ExistingWorkPolicy.REPLACE, OneTimeWorkRequestBuilder<RetornoWorker>().build())
    }

    internal suspend fun agendarRetorno(c: Context) {
        val wm = WorkManager.getInstance(c)
        listOf("retorno-docs", "retorno-ausente3", "retorno-ausente7").forEach { wm.cancelUniqueWork(it) }
        if (!ligados(c)) return
        val r = BancoLocal.rotaSimples(c, "presenca") ?: return
        val pend = r.optInt("pendentes"); val abertas = r.optInt("abertas")
        if (pend > 0) agendarEm(c, 2, "retorno-docs", 11,
            if (pend == 1) "Studio Health: documento aguardando conferência" else "Studio Health: $pend documentos aguardando conferência",
            if (pend == 1) "Toque para conferir o documento lido e guardá-lo no prontuário." else "$pend documentos lidos aguardam a sua conferência. Toque para conferir.", "documentos")
        val partes = mutableListOf<String>()
        if (abertas > 0) partes.add(if (abertas == 1) "1 sugestão de acompanhamento aguarda você" else "$abertas sugestões de acompanhamento aguardam você")
        if (pend > 0) partes.add("$pend documento(s) para conferir")
        partes.add("veja o resumo e as tendências dos últimos dias")
        val corpo = (if (partes.size > 1) partes.dropLast(1).joinToString(", ") + " e " + partes.last() else partes[0]).replaceFirstChar { it.uppercase() } + "."
        for ((dias, id) in listOf(3 to 12, 7 to 13)) agendarEm(c, dias, "retorno-ausente$dias", id, "Studio Health: faz $dias dias que você não abre o app", corpo, "resumo")
    }

    private fun agendarEm(c: Context, dias: Int, nome: String, id: Int, titulo: String, corpo: String, destino: String) {
        val alvo = java.time.LocalDate.now().plusDays(dias.toLong()).atTime(10, 0)
        val espera = java.time.Duration.between(LocalDateTime.now(), alvo).toMillis().coerceAtLeast(60_000)
        val dados = workDataOf("id" to id, "titulo" to titulo, "corpo" to corpo, "destino" to destino)
        WorkManager.getInstance(c).enqueueUniqueWork(nome, ExistingWorkPolicy.REPLACE,
            OneTimeWorkRequestBuilder<AvisoRetornoWorker>().setInitialDelay(espera, TimeUnit.MILLISECONDS).setInputData(dados).build())
    }

    fun agendar(c: Context) {
        val pedido = PeriodicWorkRequestBuilder<ColetaWorker>(6, TimeUnit.HOURS).build()
        WorkManager.getInstance(c).enqueueUniquePeriodicWork("saude-periodico", ExistingPeriodicWorkPolicy.KEEP, pedido)
        val nuvem = PeriodicWorkRequestBuilder<AvisosNuvemWorker>(15, TimeUnit.MINUTES).setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build()
        WorkManager.getInstance(c).enqueueUniquePeriodicWork("saude-avisos-nuvem", ExistingPeriodicWorkPolicy.KEEP, nuvem)
    }

    // O app calcula sozinho o resumo do dia e o alerta (avisosDoDia); o resto da lista de avisos da nuvem é mostrado aqui.
    private val TITULOS_LOCAIS = setOf("Saúde: resumo do dia", "Saúde: sinal fora do seu normal")

    /** Busca na nuvem os avisos novos da pessoa e os mostra como notificação (o Android não recebe o aviso da Apple). Na primeira vez só marca o que já existe, sem avisar. */
    suspend fun avisosDaNuvem(c: Context) {
        if (!ligados(c)) return
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val lista = Painel.avisos(c).optJSONArray("avisos") ?: return
        val itens = (0 until lista.length()).mapNotNull { lista.optJSONObject(it) }
        val maior = itens.maxOfOrNull { it.optLong("id") } ?: return
        val visto = p.getLong("nuvem_id", -1L)
        if (visto >= 0) {
            itens.filter { it.optLong("id") > visto && it.optString("titulo") !in TITULOS_LOCAIS }.sortedBy { it.optLong("id") }.forEach {
                notificar(c, 1000 + (it.optLong("id") % 1000).toInt(), it.optString("titulo"), it.optString("texto"), it.optString("destino"))
            }
        }
        if (maior > visto) p.edit().putLong("nuvem_id", maior).apply()
    }
}

/** Trabalho periódico: coleta do Health Connect (se a permissão de segundo plano foi dada), cópia diária e avisos. */
class ColetaWorker(c: Context, p: WorkerParameters) : CoroutineWorker(c, p) {
    override suspend fun doWork(): Result {
        val c = applicationContext
        BancoLocal.iniciar(c)
        try {
            val r = Coleta.sincronizar(c, silencioso = true)
            if (r == "Dados coletados.") Avisos.registrarSucesso(c)
        } catch (e: Exception) { Avisos.avisarFalhaDeColeta(c, "A coleta em segundo plano falhou. Abra o Studio Health e use Coletar agora.") }
        try { Avisos.verificarParada(c) } catch (_: Exception) { }
        try { Copia.fazerSeDevida(c) } catch (_: Exception) { }
        try { Avisos.avisosDoDia(c) } catch (_: Exception) { }
        try { Lembretes.reagendar(c) } catch (_: Exception) { }
        return Result.success()
    }
}

/** A cada 15 minutos (o mínimo do sistema), com rede: avisos novos da nuvem. */
class AvisosNuvemWorker(c: Context, p: WorkerParameters) : CoroutineWorker(c, p) {
    override suspend fun doWork(): Result { try { Avisos.avisosDaNuvem(applicationContext) } catch (_: Exception) { }; return Result.success() }
}

/** Calcula e agenda os avisos de retorno (rodado ao sair do app). */
class RetornoWorker(c: Context, p: WorkerParameters) : CoroutineWorker(c, p) {
    override suspend fun doWork(): Result { try { Avisos.agendarRetorno(applicationContext) } catch (_: Exception) { }; return Result.success() }
}

/** Mostra um aviso de retorno agendado. */
class AvisoRetornoWorker(c: Context, p: WorkerParameters) : CoroutineWorker(c, p) {
    override suspend fun doWork(): Result {
        val d = inputData
        if (Avisos.ligados(applicationContext)) Avisos.notificar(applicationContext, d.getInt("id", 11), d.getString("titulo").orEmpty(), d.getString("corpo").orEmpty(), d.getString("destino").orEmpty())
        return Result.success()
    }
}

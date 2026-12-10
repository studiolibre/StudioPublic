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

    private fun canal(c: Context) {
        if (Build.VERSION.SDK_INT >= 26) {
            val m = c.getSystemService(NotificationManager::class.java)
            if (m.getNotificationChannel(CANAL) == null) m.createNotificationChannel(NotificationChannel(CANAL, "Saúde", NotificationManager.IMPORTANCE_DEFAULT))
        }
    }

    private fun notificar(c: Context, id: Int, titulo: String, texto: String, destino: String) {
        canal(c)
        val i = Intent(c, MainActivity::class.java).putExtra("destino", destino).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        val p = PendingIntent.getActivity(c, id, i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val n = NotificationCompat.Builder(c, CANAL).setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(titulo)
            .setContentText(texto).setStyle(NotificationCompat.BigTextStyle().bigText(texto)).setContentIntent(p).setAutoCancel(true).build()
        try { c.getSystemService(NotificationManager::class.java).notify(id, n) } catch (_: SecurityException) { }
    }

    /** Avisa o que ainda não foi avisado hoje. Sem a permissão de notificações do sistema, nada aparece. */
    suspend fun avisosDoDia(c: Context) {
        val h = LocalDateTime.now().hour
        if (h < 7 || h >= 21) return
        val a = BancoLocal.avisoDoDia(c) ?: return
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        if (a.dados && a.resumo.isNotBlank() && p.getString("resumo", "") != a.hoje) {
            notificar(c, 1, "Saúde: resumo do dia", a.resumo, "resumo"); p.edit().putString("resumo", a.hoje).apply()
        }
        if (!a.alerta.isNullOrBlank() && p.getString("alerta", "") != a.hoje) {
            notificar(c, 2, "Saúde: sinal fora do seu normal", a.alerta, "alertas"); p.edit().putString("alerta", a.hoje).apply()
        }
    }

    fun agendar(c: Context) {
        val pedido = PeriodicWorkRequestBuilder<ColetaWorker>(6, TimeUnit.HOURS).build()
        WorkManager.getInstance(c).enqueueUniquePeriodicWork("saude-periodico", ExistingPeriodicWorkPolicy.KEEP, pedido)
    }
}

/** Trabalho periódico: coleta do Health Connect (se a permissão de segundo plano foi dada), cópia diária e avisos. */
class ColetaWorker(c: Context, p: WorkerParameters) : CoroutineWorker(c, p) {
    override suspend fun doWork(): Result {
        val c = applicationContext
        BancoLocal.iniciar(c)
        try { Coleta.sincronizar(c, silencioso = true) } catch (_: Exception) { }
        try { Copia.fazerSeDevida(c) } catch (_: Exception) { }
        try { Avisos.avisosDoDia(c) } catch (_: Exception) { }
        return Result.success()
    }
}

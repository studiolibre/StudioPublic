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

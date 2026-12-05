package io.studiolibre.app

import android.content.ContentValues
import android.content.Context
import android.provider.CalendarContract
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.TimeZone

/**
 * Cria no calendário do aparelho o item que o servidor indicou, só depois de a pessoa aceitar a sugestão.
 * O Android não tem um app de lembretes comum a todos os aparelhos: lembretes entram como evento com alerta.
 */
object Agendador {
    private fun calendarioId(c: Context): Long? {
        val cur = c.contentResolver.query(
            CalendarContract.Calendars.CONTENT_URI, arrayOf(CalendarContract.Calendars._ID),
            "${CalendarContract.Calendars.CALENDAR_ACCESS_LEVEL} >= ? AND ${CalendarContract.Calendars.VISIBLE} = 1",
            arrayOf(CalendarContract.Calendars.CAL_ACCESS_CONTRIBUTOR.toString()), "${CalendarContract.Calendars.IS_PRIMARY} DESC",
        ) ?: return null
        cur.use { return if (it.moveToFirst()) it.getLong(0) else null }
    }

    /** Cria o evento (e os alertas). Falha com texto claro se não houver permissão ou calendário. */
    fun criar(c: Context, item: JSONObject) {
        val cal = calendarioId(c) ?: throw ErroPainel(0, "Não foi possível achar um calendário neste aparelho. Autorize o acesso ao calendário e tente de novo.")
        val dia = item.optString("dia"); val hora = item.optString("hora").ifEmpty { "09:00" }
        val f = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US).apply { timeZone = TimeZone.getDefault() }
        val inicio = f.parse("$dia $hora")?.time ?: throw ErroPainel(0, "A data do item não pôde ser lida.")
        val duracao = item.optInt("duracao_min", 30).coerceAtLeast(5)
        val v = ContentValues().apply {
            put(CalendarContract.Events.CALENDAR_ID, cal)
            put(CalendarContract.Events.TITLE, item.optString("titulo"))
            put(CalendarContract.Events.DESCRIPTION, item.optString("notas"))
            put(CalendarContract.Events.DTSTART, inicio)
            put(CalendarContract.Events.DTEND, inicio + duracao * 60_000L)
            put(CalendarContract.Events.EVENT_TIMEZONE, TimeZone.getDefault().id)
        }
        val uri = c.contentResolver.insert(CalendarContract.Events.CONTENT_URI, v) ?: throw ErroPainel(0, "O calendário recusou o item.")
        val id = uri.lastPathSegment?.toLongOrNull() ?: return
        val alertas = item.optJSONArray("alertas_min_antes")
        for (i in 0 until (alertas?.length() ?: 0)) {
            val r = ContentValues().apply {
                put(CalendarContract.Reminders.EVENT_ID, id)
                put(CalendarContract.Reminders.MINUTES, alertas!!.optInt(i))
                put(CalendarContract.Reminders.METHOD, CalendarContract.Reminders.METHOD_ALERT)
            }
            c.contentResolver.insert(CalendarContract.Reminders.CONTENT_URI, r)
        }
    }
}

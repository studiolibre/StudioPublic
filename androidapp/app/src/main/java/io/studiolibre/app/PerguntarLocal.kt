package io.studiolibre.app

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/**
 * Perguntar sem o servidor: quando o servidor não responde, o aparelho monta o contexto com os relatórios que ele mesmo calculou
 * (Hoje, Semana, Sono, Atividade, Recuperação, Coração, Oxigênio, Alertas) e a nuvem só redige a resposta.
 */
object PerguntarLocal {
    private const val PREFS = "perguntar_local"
    private val CHAVES = listOf("hoje", "semana", "sono", "atividade", "recuperacao", "coracao", "oxigenio", "alertas")

    suspend fun contexto(c: Context): String {
        val partes = mutableListOf<String>()
        for (k in CHAVES) {
            val t = try { Painel.relatorioPrimeiro(c, k).optString("texto").trim() } catch (_: Exception) { "" }
            if (t.isNotEmpty()) partes.add("## ${k.uppercase()}\n$t")
        }
        // Documentos e exames já conferidos, lidos do banco do aparelho (sem servidor).
        val docs = try { BancoLocal.rota(c, "perguntar_documentos", null).optString("texto").trim() } catch (_: Exception) { "" }
        if (docs.isNotEmpty()) partes.add("# DOCUMENTOS E EXAMES CONFERIDOS\n" + docs.take(9000))
        return partes.joinToString("\n\n").take(23000)
    }

    /** Responde pela nuvem com os dados do aparelho e guarda no histórico local. Levanta ErroPainel com texto próprio se não der. */
    suspend fun responder(c: Context, pergunta: String): JSONObject {
        val dados = contexto(c)
        if (dados.isBlank()) throw ErroPainel(0, "Ainda não há dados de saúde neste aparelho para responder. Use Coletar agora e tente de novo.")
        val anteriores = historico(c).take(4).reversed()   // dá sentido a perguntas de continuação
        val conversa = if (anteriores.isEmpty()) "" else "\n\n## Conversa recente\n" + anteriores.joinToString("\n") { "Pergunta: ${it.optString("pergunta")}\nResposta: ${it.optString("texto").take(500)}" }
        val ctx = dados.take(22000) + conversa
        // Primeiro o modelo do aparelho (nada sai dele); se não houver ou não responder, o modelo leve da nuvem.
        var texto = Redator.responder(c, pergunta, dados, conversa.takeLast(1200)).orEmpty()
        var onde = "pelo modelo do aparelho"
        if (texto.isEmpty()) { texto = Painel.modelo(c, pergunta, ctx).optString("texto"); onde = "pela nuvem" }
        if (texto.isEmpty()) throw ErroPainel(502, "O modelo não devolveu resposta. Tente de novo.")
        val aviso = if (Redator.numerosConferem(texto, ctx + " " + pergunta)) "" else "Confira os valores desta resposta: alguns números não estão nos seus dados e podem ser conta ou erro do modelo."
        val item = JSONObject().put("pergunta", pergunta).put("texto", texto)
            .put("avisos", aviso.ifEmpty { "Respondido $onde, com os dados deste aparelho; inclui os documentos e exames já conferidos." })
            .put("quando", LocalDateTime.now().format(DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm")))
        val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val lista = JSONArray().put(item)
        val antigas = try { JSONArray(p.getString("lista", "[]")) } catch (_: Exception) { JSONArray() }
        for (i in 0 until minOf(antigas.length(), 9)) lista.put(antigas.get(i))
        p.edit().putString("lista", lista.toString()).apply()
        return item
    }

    fun historico(c: Context): List<JSONObject> =
        try { JSONArray(c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("lista", "[]")).objetos() } catch (_: Exception) { emptyList() }
}

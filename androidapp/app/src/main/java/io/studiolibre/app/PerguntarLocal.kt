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

    /** Os relatórios do assunto da pergunta vêm primeiro: a janela do modelo do aparelho é pequena e só o começo do contexto cabe. */
    fun ordenar(pergunta: String): List<String> {
        val p = java.text.Normalizer.normalize(pergunta.lowercase(), java.text.Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "")
        val temas = listOf(
            "recuperacao" to listOf("hrv", "variabilidade", "recuper", "estresse", "readiness", "descans"),
            "coracao" to listOf("hrv", "variabilidade", "coracao", "batiment", "frequencia", "fc ", "pulso", "arritm"),
            "sono" to listOf("sono", "dormi", "acord", "inson", "cama"),
            "atividade" to listOf("passo", "treino", "atividade", "caminh", "corrida", "exercic", "calorias"),
            "oxigenio" to listOf("oxigen", "spo2", "saturac"),
            "alertas" to listOf("alerta", "anormal", "fora do normal"))
        val primeiros = temas.filter { (_, ks) -> ks.any { p.contains(it) } }.map { it.first }
        return primeiros + CHAVES.filter { it !in primeiros }
    }

    suspend fun contexto(c: Context, pergunta: String = ""): String {
        val partes = mutableListOf<String>()
        for (k in ordenar(pergunta)) {
            val t = try { Painel.relatorioPrimeiro(c, k).optString("texto").trim() } catch (_: Exception) { "" }
            if (t.isNotEmpty()) partes.add("## ${k.uppercase()}\n$t")
        }
        // Documentos e exames já conferidos, lidos do banco do aparelho (sem servidor).
        val docs = try { BancoLocal.rota(c, "perguntar_documentos", null).optString("texto").trim() } catch (_: Exception) { "" }
        if (docs.isNotEmpty()) partes.add("# DOCUMENTOS E EXAMES CONFERIDOS\n" + docs.take(9000))
        return partes.joinToString("\n\n").take(23000)
    }

    /** Pedido para explicar um laudo, exame ou documento: a interpretação sai só da nuvem, com o modelo grande, e sempre com o aviso de que não é oficial nem diagnóstico. */
    fun pedeInterpretacao(pergunta: String): Boolean {
        val t = java.text.Normalizer.normalize(pergunta.lowercase(), java.text.Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "")
        return listOf("laudo", "interpret", "o que significa", "o que quer dizer", "o que diz", "explique", "explica", "entender meu", "entender o meu", "resultado do meu", "resultados do meu", "interacao", "interacoes", "tomar junto", "tomar com", "misturar", "combinar remedio", "combinar os remedio").any { t.contains(it) }
    }

    /** Responde pela nuvem com os dados do aparelho e guarda no histórico local. Levanta ErroPainel com texto próprio se não der. */
    suspend fun responder(c: Context, pergunta: String): JSONObject {
        val dados = contexto(c, pergunta)
        if (dados.isBlank()) throw ErroPainel(0, "Ainda não há dados de saúde neste aparelho para responder. Use Coletar agora e tente de novo.")
        val anteriores = historico(c).take(4).reversed()   // dá sentido a perguntas de continuação
        val conversa = if (anteriores.isEmpty()) "" else "\n\n## Conversa recente\n" + anteriores.joinToString("\n") { "Pergunta: ${it.optString("pergunta")}\nResposta: ${it.optString("texto").take(500)}" }
        val ctx = dados.take(22000) + conversa
        // Primeiro o modelo do aparelho (nada sai dele); se não houver ou não responder, o modelo leve da nuvem.
        val interpretar = pedeInterpretacao(pergunta)
        var texto = if (interpretar) "" else Redator.responder(c, pergunta, dados, conversa.takeLast(1200)).orEmpty()
        var onde = "pelo modelo do aparelho"
        if (texto.isEmpty()) { texto = Painel.modelo(c, pergunta, ctx, interpretar).optString("texto"); onde = if (interpretar) "pela nuvem, com o modelo grande" else "pela nuvem" }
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

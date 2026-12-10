package io.studiolibre.app

import android.content.Context
import com.google.mlkit.genai.common.FeatureStatus
import com.google.mlkit.genai.prompt.Generation
import com.google.mlkit.genai.prompt.GenerativeModel
import com.google.mlkit.genai.prompt.TextPart
import com.google.mlkit.genai.prompt.generateContentRequest
import com.google.mlkit.genai.prompt.SystemInstruction

/**
 * Redação opcional dos resumos de gráficos pela IA do próprio aparelho (Gemini Nano, pelo ML Kit GenAI). Os recursos de IA de Xiaomi
 * e Samsung não são abertos a apps de terceiros; onde o Gemini Nano não existe, vale o resumo em texto feito por regra no servidor.
 * Os números nunca vêm do modelo: se o texto redigido trouxer qualquer número que não esteja no resumo original, ele é descartado.
 */
object Redator {
    private const val PREFS = "redator"
    private var modelo: GenerativeModel? = null
    private val guardados = HashMap<String, String>()

    private fun modeloOuNulo(): GenerativeModel? = try { modelo ?: Generation.getClient().also { modelo = it } } catch (_: Throwable) { null }

    /** O aparelho tem o Gemini Nano pronto para uso. */
    suspend fun disponivel(): Boolean = try { modeloOuNulo()?.checkStatus() == FeatureStatus.AVAILABLE } catch (_: Throwable) { false }

    fun ligado(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("ligado", false)
    fun ligar(c: Context, v: Boolean) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("ligado", v).apply() }

    private const val INSTRUCOES = "Reescreva o resumo em português do Brasil, em até três frases curtas, em linguagem simples, para ser ouvido por um leitor de tela. " +
        "Use somente os números e as datas que estão no texto, sem acrescentar, converter, arredondar nem calcular nada. Não faça diagnóstico nem dê conselho médico."

    suspend fun redigir(c: Context, resumo: String): String? {
        if (!ligado(c)) return null
        guardados[resumo]?.let { return it }
        val m = modeloOuNulo() ?: return null
        return try {
            if (m.checkStatus() != FeatureStatus.AVAILABLE) return null
            val r = m.generateContent(generateContentRequest(SystemInstruction(INSTRUCOES), TextPart(resumo)) { temperature = 0.2f })
            val texto = r.candidates.firstOrNull()?.text?.trim().orEmpty()
            if (texto.isEmpty() || !numerosConferem(texto, resumo)) null else { guardados[resumo] = texto; texto }
        } catch (_: Throwable) { null }
    }

    /** Todo número do texto redigido precisa existir no resumo original ("7,5" e "7.5" contam como o mesmo, "03" e "3" também). */
    fun numerosConferem(saida: String, origem: String) = numeros(saida).all { it in numeros(origem) }

    fun numeros(texto: String): Set<String> =
        Regex("\\d+(?:[.,]\\d+)?").findAll(texto).map { m ->
            val b = m.value.replace(',', '.')
            b.toDoubleOrNull()?.let { d -> if (d == Math.rint(d) && Math.abs(d) < 1e15) d.toLong().toString() else d.toString() } ?: b
        }.toSet()
}

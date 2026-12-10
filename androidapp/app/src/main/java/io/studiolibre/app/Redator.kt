package io.studiolibre.app

import android.content.Context

/**
 * Redação opcional dos resumos de gráficos pela IA do próprio aparelho (Gemini Nano, pelo ML Kit GenAI). Os recursos de IA de Xiaomi
 * e Samsung não são abertos a apps de terceiros; onde o Gemini Nano não existe, vale o resumo em texto feito por regra no servidor.
 * Os números nunca vêm do modelo: se o texto redigido trouxer qualquer número que não esteja no resumo original, ele é descartado.
 */
object Redator {
    private const val PREFS = "redator"
    private val guardados = HashMap<String, String>()

    /** O aparelho tem uma IA própria pronta para uso (ainda não habilitada nesta versão do app). */
    suspend fun disponivel(): Boolean = false

    fun ligado(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("ligado", false)
    fun ligar(c: Context, v: Boolean) { c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("ligado", v).apply() }

    private const val INSTRUCOES = "Reescreva o resumo em português do Brasil, em até três frases curtas, em linguagem simples, para ser ouvido por um leitor de tela. " +
        "Use somente os números e as datas que estão no texto, sem acrescentar, converter, arredondar nem calcular nada. Não faça diagnóstico nem dê conselho médico."

    suspend fun redigir(c: Context, resumo: String): String? {
        if (!ligado(c)) return null
        return guardados[resumo]
    }

    /** Todo número do texto redigido precisa existir no resumo original ("7,5" e "7.5" contam como o mesmo, "03" e "3" também). */
    fun numerosConferem(saida: String, origem: String) = numeros(saida).all { it in numeros(origem) }

    fun numeros(texto: String): Set<String> =
        Regex("\\d+(?:[.,]\\d+)?").findAll(texto).map { m ->
            val b = m.value.replace(',', '.')
            b.toDoubleOrNull()?.let { d -> if (d == Math.rint(d) && Math.abs(d) < 1e15) d.toLong().toString() else d.toString() } ?: b
        }.toSet()
}

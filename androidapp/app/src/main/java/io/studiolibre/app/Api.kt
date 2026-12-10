package io.studiolibre.app

import android.content.Context
import android.os.Build
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Erro de chamada ao servidor, com texto próprio para a pessoa. */
class ErroPainel(val codigo: Int, mensagem: String) : Exception(mensagem)

/** Token de app guardado criptografado no aparelho (nunca o token digitado: a entrada é por senha e código). */
object Sessao {
    private fun prefs(c: Context) = EncryptedSharedPreferences.create(
        c, "studio_sessao",
        MasterKey.Builder(c).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )
    fun token(c: Context): String? = prefs(c).getString("token", null)
    fun salvar(c: Context, t: String) { prefs(c).edit().putString("token", t).apply() }
    fun limpar(c: Context) { prefs(c).edit().remove("token").apply() }
}

/** Cliente da API de app do Studio Health (a mesma do iPhone): /api/app/v1. */
object Painel {
    const val ENDERECO = "https://health.studiolibre.io"

    private fun aparelho(): String = (Build.MANUFACTURER + " " + Build.MODEL).trim()

    private suspend fun requisitar(
        caminho: String, token: String?, corpo: JSONObject?, tempo: Int = 30_000,
    ): JSONObject = withContext(Dispatchers.IO) {
        val con = URL("$ENDERECO/api/app/v1/$caminho").openConnection() as HttpURLConnection
        try {
            con.connectTimeout = tempo; con.readTimeout = tempo
            con.setRequestProperty("Accept", "application/json")
            if (token != null) con.setRequestProperty("Authorization", "Bearer $token")
            if (corpo != null) {
                con.requestMethod = "POST"
                con.doOutput = true
                con.setRequestProperty("Content-Type", "application/json")
                con.outputStream.use { it.write(corpo.toString().toByteArray()) }
            }
            val codigo = con.responseCode
            val texto = (if (codigo in 200..299) con.inputStream else con.errorStream)?.bufferedReader()?.use { it.readText() } ?: ""
            val json = try { JSONObject(texto) } catch (_: Exception) { JSONObject() }
            when {
                codigo == 401 && token == null -> throw ErroPainel(codigo, "A entrada não foi aceita ou venceu. Toque em Entrar e confirme de novo no autenticador.")
                codigo == 401 -> throw ErroPainel(codigo, "O servidor não reconheceu este aparelho. Entre de novo com a senha e o código do autenticador.")
                codigo == 429 -> throw ErroPainel(codigo, "Tentativas demais. Aguarde 15 minutos e tente de novo.")
                (codigo == 400 || codigo == 502) && (json.has("motivo") || json.has("texto")) ->
                    throw ErroPainel(codigo, json.optString("motivo", json.optString("texto")))
                codigo !in 200..299 -> throw ErroPainel(codigo, "O servidor não respondeu como esperado (código $codigo). Tente de novo mais tarde.")
            }
            json
        } finally { con.disconnect() }
    }

    /** Troca o código de uso único, entregue ao app depois da aprovação no autenticador (Cloudflare Access, conta Microsoft), por um token de app. */
    suspend fun trocar(c: Context, codigo: String) {
        val r = requisitar("trocar", null, JSONObject().put("codigo", codigo).put("aparelho", aparelho()))
        val t = r.optString("token")
        if (t.isEmpty()) throw ErroPainel(0, "A resposta do servidor não pôde ser lida. Tente de novo mais tarde.")
        Sessao.salvar(c, t)
    }

    private fun exigir(c: Context): String = Sessao.token(c) ?: throw ErroPainel(401, "Entre com a sua senha e o código do autenticador para ver os relatórios.")

    private suspend fun chamar(c: Context, caminho: String, corpo: JSONObject? = null, tempo: Int = 30_000): JSONObject {
        try {
            return requisitar(caminho, exigir(c), corpo, tempo)
        } catch (e: ErroPainel) {
            if (e.codigo == 401) Sessao.limpar(c)
            throw e
        }
    }

    suspend fun sair(c: Context) {
        try { chamar(c, "sair", JSONObject()) } catch (_: Exception) { }
        Sessao.limpar(c)
    }

    suspend fun conta(c: Context) = chamar(c, "conta")
    suspend fun perfilComum(c: Context) = chamar(c, "conta/perfil")
    suspend fun definirPerfilComum(c: Context, campo: String, valor: String) = chamar(c, "conta/perfil", JSONObject().put("campo", campo).put("valor", valor))
    suspend fun avisos(c: Context) = chamar(c, "conta/avisos")
    suspend fun ajuda(c: Context) = chamar(c, "conta/ajuda")
    suspend fun enviarMensagem(c: Context, assunto: String, mensagem: String) = chamar(c, "conta/ajuda", JSONObject().put("assunto", assunto).put("mensagem", mensagem))
    suspend fun relatorio(c: Context, chave: String, dias: Int = 30) = chamar(c, "$chave?dias=$dias")

    /** Relatórios que o aparelho calcula sozinho, com o mesmo texto do servidor. Os demais (documentos) só vêm do servidor. */
    private val LOCAIS = setOf("hoje", "semana", "tendencias", "sono", "recuperacao", "atividade", "treinos", "coracao", "oxigenio", "alertas")

    /** Lê primeiro do banco do aparelho; só pergunta ao servidor se faltar dado local ou se o cálculo local falhar. */
    suspend fun relatorioPrimeiro(c: Context, chave: String, dias: Int = 30): JSONObject {
        if (chave in LOCAIS) {
            try { BancoLocal.relatorio(c, chave, dias)?.let { return it } } catch (_: Exception) { }
        }
        return relatorio(c, chave, dias)
    }
    suspend fun sugestoes(c: Context) = chamar(c, "sugestoes")
    suspend fun agirSugestao(c: Context, id: Int, acao: String, data: String = "", hora: String = "") =
        chamar(c, "sugestoes", JSONObject().put("id", id).put("acao", acao).put("data", data).put("hora", hora))
    suspend fun habitos(c: Context) = chamar(c, "habitos")
    suspend fun definirMeta(c: Context, metrica: String, valor: Double?) =
        chamar(c, "metas", JSONObject().put("metrica", metrica).put("valor", valor ?: ""))
    suspend fun alimentacao(c: Context) = chamar(c, "alimentacao")
    suspend fun registrarAlimentacao(c: Context, grupo: String, porcoes: Int) =
        chamar(c, "alimentacao", JSONObject().put("grupo", grupo).put("porcoes", porcoes))
    suspend fun humor(c: Context) = chamar(c, "humor")
    suspend fun registrarHumor(c: Context, nivel: Int) = chamar(c, "humor", JSONObject().put("nivel", nivel))
    suspend fun sintomas(c: Context) = chamar(c, "sintomas")
    suspend fun registrarSintoma(c: Context, nome: String, intensidade: Int) =
        chamar(c, "sintomas", JSONObject().put("acao", "registrar").put("sintoma", nome).put("intensidade", intensidade))
    suspend fun removerSintoma(c: Context, id: Int) = chamar(c, "sintomas", JSONObject().put("acao", "remover").put("id", id))
    suspend fun remedios(c: Context) = chamar(c, "remedios")
    suspend fun marcarRemedio(c: Context, chave: String, tomado: Boolean) =
        chamar(c, "remedios", JSONObject().put("acao", "marcar").put("chave", chave).put("tomado", tomado))
    suspend fun adicionarRemedio(c: Context, nome: String) = chamar(c, "remedios", JSONObject().put("acao", "adicionar").put("nome", nome))
    suspend fun removerRemedio(c: Context, id: Int) = chamar(c, "remedios", JSONObject().put("acao", "remover").put("id", id))
    suspend fun perfil(c: Context) = chamar(c, "perfil")
    suspend fun definirPerfil(c: Context, campo: String, valor: String) = chamar(c, "perfil", JSONObject().put("campo", campo).put("valor", valor))
    suspend fun ciclo(c: Context) = chamar(c, "ciclo")
    suspend fun registrarFluxo(c: Context, dia: String, fluxo: Int) =
        chamar(c, "ciclo", JSONObject().put("acao", "registrar").put("dia", dia).put("fluxo", fluxo))
    suspend fun removerFluxo(c: Context, dia: String) = chamar(c, "ciclo", JSONObject().put("acao", "remover").put("dia", dia))
    suspend fun agenda(c: Context) = chamar(c, "agenda")
    suspend fun concluirAgenda(c: Context, chave: String) = chamar(c, "agenda", JSONObject().put("acao", "concluir").put("chave", chave))
    suspend fun historicoPerguntas(c: Context) = chamar(c, "perguntar")
    suspend fun perguntar(c: Context, texto: String) = chamar(c, "perguntar", JSONObject().put("pergunta", texto))
    suspend fun coletar(c: Context, dados: JSONObject) = chamar(c, "coletar", JSONObject().put("data", dados), 60_000)
}

/** Itera um JSONArray como lista de objetos. */
fun JSONArray.objetos(): List<JSONObject> = (0 until length()).mapNotNull { optJSONObject(it) }

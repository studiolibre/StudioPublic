package io.studiolibre.app

import android.content.Context
import android.database.sqlite.SQLiteCursor
import android.database.sqlite.SQLiteCursorDriver
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteProgram
import android.database.sqlite.SQLiteQuery
import android.util.Base64
import app.cash.quickjs.QuickJs
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.concurrent.Executors
import java.util.zip.Deflater

/** Pontes que o JavaScript (SaudeLocal.js) chama para falar com o SQLite do aparelho. Só tipos simples cruzam a fronteira. */
interface Nativo {
    fun consultar(sql: String, parametros: String): String
    fun executar(sql: String, parametros: String)
    fun lote(json: String)
    fun zlib(b64: String): String
}

/**
 * Banco de saúde que mora no aparelho (SQLite) e os mesmos relatórios do servidor, calculados aqui pelo QuickJS.
 * O código de coleta e de relatório é o do Worker (SaudeLocal.js, gerado por scripts/empacotar_saude_js.mjs), com resultado idêntico ao dele.
 * Tudo roda numa thread própria: nem o SQLite nem o QuickJS podem ser usados de duas threads ao mesmo tempo.
 */
object BancoLocal {
    /** Chave da pessoa neste banco: o aparelho guarda só os dados de quem o usa. */
    const val PESSOA = "local"
    private const val ARQUIVO = "saude.sqlite"
    private const val MARCA_HISTORICO = "bancoLocalHistorico400"

    class ErroBanco(mensagem: String) : Exception(mensagem)

    private val fila = Executors.newSingleThreadExecutor { Thread(it, "banco-local") }.asCoroutineDispatcher()
    private var banco: SQLiteDatabase? = null
    private var js: QuickJs? = null
    private var contextoApp: Context? = null

    /** Guarda o contexto do aplicativo (nunca de uma tela). Chamado cedo, na abertura do app e nas tarefas de fundo. */
    fun iniciar(c: Context) { if (contextoApp == null) contextoApp = c.applicationContext }

    private fun ctx(): Context = contextoApp ?: throw ErroBanco("O banco local ainda não foi iniciado.")

    // ---------- API ----------

    /** Grava no banco local o mesmo corpo que o app envia ao servidor (formato do Health Auto Export). */
    suspend fun ingerir(c: Context, corpo: JSONObject) {
        iniciar(c)
        rodar("ingerir", JSONArray().put(PESSOA).put(corpo.toString()).put(agoraISO()))
    }

    /** Primeira carga: traz do Health Connect o histórico recente só para o banco do aparelho. Sem a permissão de histórico, o Health Connect só devolve 30 dias. */
    suspend fun carregarHistorico(c: Context) {
        iniciar(c)
        val prefs = c.getSharedPreferences("banco_local", Context.MODE_PRIVATE)
        if (prefs.getBoolean(MARCA_HISTORICO, false)) return
        val dados = try { Coleta.ler(c, 400) } catch (_: Exception) { try { Coleta.ler(c, 30) } catch (_: Exception) { return } }
        if (dados.getJSONArray("metrics").length() == 0) return
        try { ingerir(c, JSONObject().put("data", dados)); prefs.edit().putBoolean(MARCA_HISTORICO, true).apply() } catch (_: Exception) { }
    }

    /** Relatório de leitura, com o mesmo texto do servidor. `null` quando ainda não há dados locais suficientes ou o relatório é só do servidor. */
    suspend fun relatorio(c: Context, chave: String, dias: Int = 30): JSONObject? {
        iniciar(c)
        if (totalDiario() == 0) carregarHistorico(c)
        val agora = agoraISO()
        return when (chave) {
            "alertas", "semana" -> {
                val texto = rodar(if (chave == "alertas") "anomalias" else "semana", JSONArray().put(PESSOA).put(agora)) as? String
                if (texto.isNullOrBlank()) null
                else JSONObject().put("titulo", if (chave == "alertas") "Alertas" else "Semana").put("texto", texto)
            }
            else -> {
                val r = rodar("relatorio", JSONArray().put(PESSOA).put(if (chave == "coracao") "fc" else chave).put(dias).put(agora)) as? JSONObject ?: return null
                val titulo = r.optString("titulo"); val texto = r.optString("texto")
                if (titulo.isEmpty() || texto.isEmpty() || texto.startsWith("Ainda não há dados suficientes")) null
                else JSONObject().put("titulo", titulo).put("texto", texto).put("gerado", r.optString("gerado"))
            }
        }
    }

    class AvisoDoDia(val resumo: String, val alerta: String?, val hoje: String, val dados: Boolean)

    /** O que o aparelho avisa hoje, calculado aqui: o início do resumo do dia e, se houver sinal forte, o motivo do alerta. */
    suspend fun avisoDoDia(c: Context): AvisoDoDia? {
        iniciar(c)
        val r = rodar("avisoDia", JSONArray().put(PESSOA).put(agoraISO())) as? JSONObject ?: return null
        val resumo = r.optString("resumo"); val hoje = r.optString("hoje")
        if (hoje.isEmpty()) return null
        return AvisoDoDia(resumo, if (r.isNull("alerta")) null else r.optString("alerta"), hoje, r.optBoolean("dados"))
    }

    /** Rotas do painel que o aparelho atende sozinho (registros da própria pessoa): o mesmo JSON do servidor, calculado e gravado no banco local. */
    val ROTAS_LOCAIS = setOf("sugestoes", "agenda", "habitos", "humor", "perfil", "ciclo", "sintomas", "lembretes", "remedios", "alimentacao", "metas", "conferir", "categorias", "perguntar_documentos", "serie", "noite", "presenca")

    /** Rota local sem corpo; null se o motor falhar (usado pelos avisos agendados). */
    suspend fun rotaSimples(c: Context, caminho: String): JSONObject? = try { rota(c, caminho, null) } catch (_: Exception) { null }

    suspend fun rota(c: Context, caminho: String, corpo: JSONObject?): JSONObject {
        iniciar(c)
        val minutos = java.util.TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 60000
        try {
            return rodar("rota", JSONArray().put(PESSOA).put(caminho).put(corpo?.toString() ?: JSONObject.NULL).put(agoraISO()).put(minutos)) as? JSONObject
                ?: throw ErroBanco("Sem resposta ao calcular no aparelho.")
        } catch (e: ErroBanco) {
            throw ErroPainel(400, e.message.orEmpty().removePrefix("Erro ao calcular no aparelho: "))
        }
    }


    /** Guarda como pendente um documento já lido (texto do PDF ou reconhecimento de imagem); o mesmo arquivo não entra duas vezes. Devolve o id e se era repetido. */
    suspend fun registrarDocumento(c: Context, hash: String, nome: String, texto: String, ocr: Boolean): Pair<Int, Boolean> {
        iniciar(c)
        val minutos = java.util.TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 60000
        try {
            val r = rodar("documento", JSONArray().put(PESSOA).put(hash).put(nome).put(texto).put(ocr).put("android").put(agoraISO()).put(minutos)) as? JSONObject
                ?: throw ErroBanco("Sem resposta ao ler o documento no aparelho.")
            return Pair(r.optInt("id"), r.optBoolean("duplicado"))
        } catch (e: ErroBanco) {
            throw ErroPainel(400, e.message.orEmpty().removePrefix("Erro ao calcular no aparelho: "))
        }
    }

    /** Tabelas que a importação única traz do servidor (as linhas da própria pessoa) para o banco do aparelho. */
    private val IMPORTAVEIS = listOf("humor_diario", "humor_leituras", "sintomas_registro", "alimentacao_diaria", "ciclo_menstrual", "remedios_manuais", "remedios_tomados", "remedios_doses", "lembretes",
        "perfil_ajustes", "perfil_clinico", "receitas", "documentos_saude", "exames_resultados", "encaminhamentos", "consultas", "atestados", "laudos", "pedidos_exame", "sugestoes_saude", "agenda_saude", "perguntas_saude")

    /** Importação única (transição): copia para o aparelho o que já estava no servidor, em páginas, sem sobrescrever nada. Guarda o ponto de cada tabela e refaz do ponto onde parou. */
    suspend fun importarDoServidor(c: Context) {
        val prefs = c.getSharedPreferences("banco_local", Context.MODE_PRIVATE)
        if (prefs.getBoolean("importacao_unica_v1", false) || Sessao.token(c) == null) return
        iniciar(c)
        for (t in IMPORTAVEIS) {
            var depois = prefs.getLong("importacao_$t", 0L)
            if (depois < 0) continue
            while (true) {
                val j = try { Painel.exportar(c, t, depois) } catch (_: Exception) { return }
                if (!j.optBoolean("ok", false)) return
                val linhas = j.optJSONArray("linhas") ?: JSONArray()
                if (linhas.length() > 0) { try { rodar("importar", JSONArray().put(PESSOA).put(t).put(linhas.toString())) } catch (_: Exception) { return } }
                val prox = j.optLong("proximo", 0L)
                if (prox == 0L) { prefs.edit().putLong("importacao_$t", -1L).apply(); break }
                depois = prox
                prefs.edit().putLong("importacao_$t", depois).apply()
            }
        }
        prefs.edit().putBoolean("importacao_unica_v1", true).apply()
    }

    /** Traz do servidor, uma só vez, o arquivo original dos documentos importados. Sem original no servidor, o documento é pulado; falha de rede tenta de novo na próxima abertura. */
    suspend fun importarOriginais(c: Context) {
        val prefs = c.getSharedPreferences("banco_local", Context.MODE_PRIVATE)
        if (!prefs.getBoolean("importacao_unica_v1", false) || prefs.getBoolean("originais_v1", false) || Sessao.token(c) == null) return
        iniciar(c)
        val docs = withContext(fila) { try { abrirSePreciso(); consultar("SELECT id, arquivo FROM documentos_saude WHERE pessoa = ? ORDER BY id", JSONArray().put(PESSOA)) } catch (_: Exception) { JSONArray() } }
        for (i in 0 until docs.length()) {
            val d = docs.getJSONObject(i); val id = d.optInt("id")
            if (LeitorDocumento.original(c, id) != null) continue
            try {
                val b = Painel.original(c, id)
                if (b.isNotEmpty()) LeitorDocumento.guardarOriginal(c, b, id, d.optString("arquivo"))
            } catch (e: ErroPainel) { if (e.codigo == 404 || e.codigo == 400) continue else return }
            catch (_: Exception) { return }
        }
        prefs.edit().putBoolean("originais_v1", true).apply()
    }

    /** Quantos registros diários o aparelho já tem. */
    suspend fun totalDiario(): Int = withContext(fila) {
        try {
            abrirSePreciso()
            val l = consultar("SELECT COUNT(*) AS n FROM saude_diaria WHERE pessoa = ?", JSONArray().put(PESSOA))
            l.optJSONObject(0)?.optInt("n") ?: 0
        } catch (_: Exception) { 0 }
    }

    // ---------- cópia de segurança ----------

    /** Grava um retrato consistente do banco num arquivo SQLite (VACUUM INTO). */
    suspend fun exportar(destino: File) = withContext(fila) {
        abrirSePreciso()
        destino.parentFile?.mkdirs()
        if (destino.exists()) destino.delete()
        banco!!.execSQL("VACUUM INTO '" + destino.absolutePath.replace("'", "''") + "'")
    }

    /** Troca o banco do aparelho pelo de uma cópia. Confere que é um banco do Studio Health antes de trocar. */
    suspend fun restaurar(origem: File) = withContext(fila) {
        val teste = try { SQLiteDatabase.openDatabase(origem.absolutePath, null, SQLiteDatabase.OPEN_READONLY) } catch (e: Exception) { throw ErroBanco("A cópia não abre.") }
        try { teste.rawQuery("SELECT COUNT(*) FROM saude_diaria", null).use { it.moveToFirst() } }
        catch (e: Exception) { teste.close(); throw ErroBanco("A cópia não é do Studio Health.") }
        teste.close()
        banco?.close(); banco = null
        val destino = ctx().getDatabasePath(ARQUIVO)
        for (ext in listOf("", "-wal", "-shm", "-journal")) File(destino.path + ext).delete()
        destino.parentFile?.mkdirs()
        origem.copyTo(destino, overwrite = true)
        abrirSePreciso()
    }

    // ---------- motor ----------

    private suspend fun rodar(acao: String, args: JSONArray): Any? = withContext(fila) { rodarAgora(acao, args) }

    private fun rodarAgora(acao: String, args: JSONArray): Any? {
        abrirSePreciso()
        val motor = prepararMotor()
        motor.evaluate("globalThis.__resultado = undefined;", "limpar.js")
        val chamada = JSONArray().put(acao).also { for (i in 0 until args.length()) it.put(args.get(i)) }
        motor.evaluate("studioRodar.apply(null, $chamada);", "chamada.js")
        // As promessas resolvem ao fim de cada evaluate; as voltas extras são só garantia.
        var texto: String? = null
        for (i in 0 until 4) {
            val v = motor.evaluate("typeof globalThis.__resultado === 'string' ? globalThis.__resultado : null;", "ler.js")
            if (v is String) { texto = v; break }
        }
        val obj = JSONObject(texto ?: throw ErroBanco("Sem resultado ao calcular no aparelho."))
        if (obj.has("erro")) throw ErroBanco("Erro ao calcular no aparelho: " + obj.optString("erro"))
        val ok = obj.opt("ok")
        return if (ok == null || ok == JSONObject.NULL) null else ok
    }

    private fun prepararMotor(): QuickJs {
        js?.let { return it }
        val codigo = ctx().assets.open("SaudeLocal.js").bufferedReader().use { it.readText() }
        val motor = QuickJs.create()
        motor.set("__nativo", Nativo::class.java, object : Nativo {
            override fun consultar(sql: String, parametros: String) = consultarJSON(sql, parametros)
            override fun executar(sql: String, parametros: String) { executarAgora(sql, parse(parametros)) }
            override fun lote(json: String) { loteAgora(json) }
            override fun zlib(b64: String) = zlibB64(b64)
        })
        // O QuickJS não traz atob e btoa; o pacote usa atob para ler as ondas do ECG.
        motor.evaluate(
            """
            if (typeof atob === 'undefined') {
              const L = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
              globalThis.atob = function (s) {
                s = String(s).replace(/[\s=]+/g, ''); let o = '', b = 0, n = 0;
                for (let i = 0; i < s.length; i++) { b = (b << 6) | L.indexOf(s[i]); n += 6; if (n >= 8) { n -= 8; o += String.fromCharCode((b >> n) & 255); } }
                return o;
              };
              globalThis.btoa = function (s) {
                s = String(s); let o = '';
                for (let i = 0; i < s.length; i += 3) {
                  const a = s.charCodeAt(i), b = s.charCodeAt(i + 1), c = s.charCodeAt(i + 2);
                  o += L[a >> 2] + L[((a & 3) << 4) | ((b || 0) >> 4)] + (isNaN(b) ? '=' : L[((b & 15) << 2) | ((c || 0) >> 6)]) + (isNaN(c) ? '=' : L[c & 63]);
                }
                return o;
              };
            }
            """.trimIndent(), "polyfill.js")
        motor.evaluate(codigo, "SaudeLocal.js")
        js = motor
        return motor
    }

    // ---------- SQLite ----------

    private fun abrirSePreciso() {
        if (banco?.isOpen == true) return
        val arquivo = ctx().getDatabasePath(ARQUIVO)
        arquivo.parentFile?.mkdirs()
        val db = SQLiteDatabase.openOrCreateDatabase(arquivo, null)
        db.enableWriteAheadLogging()
        val sql = ctx().assets.open("SaudeLocal.sql").bufferedReader().use { it.readText() }
        sql.lines().joinToString("\n") { it.substringBefore("--") }.split(";").map { it.trim() }.filter { it.isNotEmpty() }.forEach { db.execSQL(it) }
        banco = db
    }

    private fun parse(json: String): JSONArray = try { JSONArray(json) } catch (_: Exception) { JSONArray() }

    private fun amarrar(p: SQLiteProgram, params: JSONArray) {
        for (i in 0 until params.length()) {
            val n = i + 1; val v = params.get(i)
            when {
                v == JSONObject.NULL -> p.bindNull(n)
                v is String -> p.bindString(n, v)
                v is Boolean -> p.bindLong(n, if (v) 1 else 0)
                v is Int -> p.bindLong(n, v.toLong())
                v is Long -> p.bindLong(n, v)
                v is Number -> p.bindDouble(n, v.toDouble())
                v is JSONObject -> { val b = v.optString("b64"); if (b.isNotEmpty()) p.bindBlob(n, Base64.decode(b, Base64.DEFAULT)) else p.bindNull(n) }
                else -> p.bindNull(n)
            }
        }
    }

    private fun executarAgora(sql: String, params: JSONArray) {
        val st = banco!!.compileStatement(sql)
        try { amarrar(st, params); st.executeUpdateDelete() } finally { st.close() }
    }

    private fun loteAgora(json: String) {
        val db = banco!!
        val cmds = try { JSONArray(json) } catch (_: Exception) { return }
        db.beginTransaction()
        try {
            for (i in 0 until cmds.length()) {
                val c = cmds.optJSONArray(i) ?: continue
                val sql = c.optString(0); if (sql.isEmpty()) continue
                executarAgora(sql, c.optJSONArray(1) ?: JSONArray())
            }
            db.setTransactionSuccessful()
        } finally { db.endTransaction() }
    }

    private fun consultar(sql: String, params: JSONArray): JSONArray {
        val fabrica = SQLiteDatabase.CursorFactory { _, driver: SQLiteCursorDriver, tabela: String?, consulta: SQLiteQuery ->
            amarrar(consulta, params)
            SQLiteCursor(driver, tabela, consulta)
        }
        val saida = JSONArray()
        banco!!.rawQueryWithFactory(fabrica, sql, null, null).use { cur ->
            val colunas = cur.columnNames
            while (cur.moveToNext()) {
                val linha = JSONObject()
                for (i in colunas.indices) {
                    when (cur.getType(i)) {
                        android.database.Cursor.FIELD_TYPE_INTEGER -> linha.put(colunas[i], cur.getLong(i))
                        android.database.Cursor.FIELD_TYPE_FLOAT -> linha.put(colunas[i], cur.getDouble(i))
                        android.database.Cursor.FIELD_TYPE_STRING -> linha.put(colunas[i], cur.getString(i))
                        else -> linha.put(colunas[i], JSONObject.NULL)   // BLOB (ondas do ECG) não é lido pelos relatórios
                    }
                }
                saida.put(linha)
            }
        }
        return saida
    }

    private fun consultarJSON(sql: String, params: String): String = consultar(sql, parse(params)).toString()

    // ---------- utilidades ----------

    fun agoraISO(): String = OffsetDateTime.now(ZoneOffset.UTC).format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'"))

    /** zlib (cabeçalho, deflate e soma de verificação), o formato das ondas do ECG no Mac e no Worker. */
    private fun zlibB64(b64: String): String {
        val entrada = try { Base64.decode(b64, Base64.DEFAULT) } catch (_: Exception) { return "" }
        val d = Deflater()
        d.setInput(entrada); d.finish()
        val saida = java.io.ByteArrayOutputStream()
        val buf = ByteArray(8192)
        while (!d.finished()) { val n = d.deflate(buf); saida.write(buf, 0, n) }
        d.end()
        return Base64.encodeToString(saida.toByteArray(), Base64.NO_WRAP)
    }
}

package io.studiolibre.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import java.io.File
import java.security.MessageDigest
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** Lê o texto de um documento no próprio aparelho: PDF com texto pelo PDFBox e, quando o PDF é imagem ou o arquivo é uma foto, pelo reconhecimento de texto do ML Kit (offline).
 *  Nada sai do aparelho; o texto segue para o leitor por regras do motor local (o mesmo do iPhone). */
object LeitorDocumento {
    class Texto(val texto: String, val ocr: Boolean)

    fun hash(dados: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(dados).joinToString("") { "%02x".format(it) }

    suspend fun texto(c: Context, dados: ByteArray, nome: String): Texto = withContext(Dispatchers.Default) {
        val ehPdf = dados.size > 4 && String(dados, 0, 4, Charsets.ISO_8859_1) == "%PDF"
        if (ehPdf) {
            val direto = try {
                PDFBoxResourceLoader.init(c.applicationContext)
                PDDocument.load(dados).use { d -> PDFTextStripper().getText(d) }
            } catch (_: Throwable) { "" }
            val palavras = direto.split(Regex("\\s+")).count { it.isNotEmpty() }
            if (palavras >= 15 || (palavras >= 6 && direto.length >= 80)) return@withContext Texto(direto, false)
            val linhas = mutableListOf<String>()
            val arq = File.createTempFile("doc", ".pdf", c.cacheDir)
            try {
                arq.writeBytes(dados)
                ParcelFileDescriptor.open(arq, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
                    PdfRenderer(pfd).use { r ->
                        for (i in 0 until minOf(r.pageCount, 20)) {
                            r.openPage(i).use { p ->
                                val escala = minOf(3.0, 2400.0 / maxOf(p.width, p.height))
                                val bmp = Bitmap.createBitmap((p.width * escala).toInt(), (p.height * escala).toInt(), Bitmap.Config.ARGB_8888)
                                bmp.eraseColor(Color.WHITE)
                                p.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                                linhas += reconhecer(bmp)
                            }
                        }
                    }
                }
            } catch (e: Exception) {
                throw ErroPainel(400, "Não consegui abrir o PDF. Tente de novo com outro arquivo.")
            } finally { arq.delete() }
            return@withContext validar(linhas.joinToString("\n"))
        }
        val bmp = BitmapFactory.decodeByteArray(dados, 0, dados.size) ?: throw ErroPainel(400, "Não consegui abrir o arquivo. Envie um PDF ou uma foto do documento.")
        validar(reconhecer(bmp).joinToString("\n"))
    }

    private fun validar(t: String): Texto {
        if (t.split(Regex("\\s+")).count { it.isNotEmpty() } < 3) throw ErroPainel(400, "Não consegui ler texto neste documento. Tente de novo com uma foto mais nítida e com boa luz.")
        return Texto(t, true)
    }

    /** Linhas do reconhecimento; o que está na mesma altura (colunas de uma tabela) fica na mesma linha, separado por espaços. */
    private suspend fun reconhecer(bmp: Bitmap): List<String> = suspendCancellableCoroutine { k ->
        val reconhecedor = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        reconhecedor.process(InputImage.fromBitmap(bmp, 0))
            .addOnSuccessListener { r ->
                val itens = r.textBlocks.flatMap { b -> b.lines }.mapNotNull { l -> l.boundingBox?.let { Triple(it.centerY().toDouble(), it.left, l.text) to it.height() } }
                k.resume(agrupar(itens))
                reconhecedor.close()
            }
            .addOnFailureListener { e -> reconhecedor.close(); k.resumeWithException(e) }
    }

    private fun agrupar(itens: List<Pair<Triple<Double, Int, String>, Int>>): List<String> {
        val restantes = itens.sortedBy { it.first.first }.toMutableList()
        val linhas = mutableListOf<List<Pair<Triple<Double, Int, String>, Int>>>()
        while (restantes.isNotEmpty()) {
            val primeiro = restantes.removeAt(0)
            val tol = maxOf(primeiro.second * 0.6, 4.0)
            val linha = mutableListOf(primeiro)
            val it = restantes.iterator()
            while (it.hasNext()) { val x = it.next(); if (kotlin.math.abs(x.first.first - primeiro.first.first) <= tol) { linha += x; it.remove() } }
            linhas += linha.sortedBy { it.first.second }
        }
        return linhas.map { l -> l.joinToString("   ") { it.first.third } }
    }

    // Arquivo original, para rever o documento no aparelho.
    private fun pasta(c: Context): File = File(c.filesDir, "documentos").also { it.mkdirs() }

    fun guardarOriginal(c: Context, dados: ByteArray, id: Int, nome: String) {
        val ext = nome.substringAfterLast('.', "pdf").lowercase().filter { it.isLetterOrDigit() }.ifEmpty { "pdf" }
        try { File(pasta(c), "%05d.%s".format(id, ext)).writeBytes(dados) } catch (_: Exception) { }
    }

    fun original(c: Context, id: Int): ByteArray? =
        pasta(c).listFiles()?.firstOrNull { it.name.startsWith("%05d.".format(id)) }?.let { try { it.readBytes() } catch (_: Exception) { null } }
}

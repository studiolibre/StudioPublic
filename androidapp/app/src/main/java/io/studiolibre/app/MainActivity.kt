package io.studiolibre.app

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        receber(intent)
        BancoLocal.iniciar(this)
        Avisos.agendar(this)
        setContent {
            MaterialTheme(colorScheme = if (isSystemInDarkTheme()) esquemaEscuro() else esquemaClaro()) {
                Raiz()
            }
        }
    }

    override fun onStop() {
        super.onStop()
        Avisos.pedirRetorno(this)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receber(intent)
    }

    /** O navegador devolve studiolibre://entrada?codigo=... depois da aprovação no autenticador. */
    private fun receber(i: Intent?) {
        when (i?.getStringExtra("destino")) {
            "resumo" -> Destino.aba = 0
            "alertas" -> { Destino.subaba = "Alertas"; Destino.aba = 2 }
            "agenda" -> { Destino.subaba = "Agenda"; Destino.aba = 2 }
            "habitos" -> { Destino.subaba = "Hábitos"; Destino.aba = 2 }
            "sugestoes" -> { Destino.sugestoes = true; Destino.aba = 2 }
            "documentos" -> Destino.aba = 3
            "ajustes" -> Destino.tela = "ajustes"
            "perguntar" -> Destino.tela = "perguntar"
        }
        i?.getStringExtra("pergunta")?.trim()?.takeIf { it.isNotEmpty() }?.let { Destino.pergunta = it; Destino.tela = "perguntar" }
        val d = i?.data ?: return
        if (d.scheme == "studiolibre" && d.host == "perguntar") {
            Destino.tela = "perguntar"
            d.getQueryParameter("pergunta")?.trim()?.takeIf { it.isNotEmpty() }?.let { Destino.pergunta = it }
            return
        }
        if (d.scheme == "studiolibre" && d.host == "entrada") d.getQueryParameter("codigo")?.takeIf { it.isNotEmpty() }?.let { Entrada.codigo = it }
    }
}

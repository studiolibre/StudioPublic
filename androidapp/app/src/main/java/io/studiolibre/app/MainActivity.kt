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
        setContent {
            MaterialTheme(colorScheme = if (isSystemInDarkTheme()) esquemaEscuro() else esquemaClaro()) {
                Raiz()
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receber(intent)
    }

    /** O navegador devolve studiolibre://entrada?codigo=... depois da aprovação no autenticador. */
    private fun receber(i: Intent?) {
        val d = i?.data ?: return
        if (d.scheme == "studiolibre" && d.host == "entrada") d.getQueryParameter("codigo")?.takeIf { it.isNotEmpty() }?.let { Entrada.codigo = it }
    }
}

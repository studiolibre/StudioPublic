package io.studiolibre.app

import android.app.NotificationManager
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/** Janela do Reforço de lembrete: abre por cima de outros apps e da tela bloqueada e só fecha com uma resposta. */
class ReforcoActivity : ComponentActivity() {
    private var dados by mutableStateOf<Intent?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        else @Suppress("DEPRECATION") window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        dados = intent
        setContent {
            val i = dados
            if (i != null) {
                AlertDialog(
                    onDismissRequest = { },
                    title = { Text(i.getStringExtra("titulo") ?: "Lembrete") },
                    text = { Text(i.getStringExtra("corpo") ?: "") },
                    confirmButton = { TextButton(onClick = { responder(i, "TOMEI") }) { Text(when (i.getStringExtra("tipo")) { "remedio" -> "Já tomei"; "humor", "ciclo" -> "Já registrei"; else -> "Já fiz" }) } },
                    dismissButton = { TextButton(onClick = { responder(i, "EM5") }) { Text("Lembrar em 5 minutos") } })
            }
        }
    }

    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); dados = intent }

    private fun responder(i: Intent, acao: String) {
        val cod = ("n:" + (i.getStringExtra("id") ?: "")).hashCode() and 0x7fffffff
        sendBroadcast(Intent(this, LembreteReceiver::class.java).setAction("io.studiolibre.app.$acao").putExtras(i.extras ?: Bundle()).putExtra("notificacao", cod))
        dados = null
        finish()
    }
}

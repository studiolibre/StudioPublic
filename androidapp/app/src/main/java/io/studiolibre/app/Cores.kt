package io.studiolibre.app

import androidx.compose.material3.ColorScheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.Color

/** Cores do StudioLibre: as mesmas da web e do app do iPhone, nos temas claro e escuro. Nenhuma tela define cor própria. */
object Cor {
    val acentoClaro = Color(0xFF2F5FB3); val acentoEscuro = Color(0xFF93B8FF)
    val maeClara = Color(0xFF3949AB); val maeEscura = Color(0xFF9FA8F5)
    val sobreAcentoClaro = Color(0xFFFFFFFF); val sobreAcentoEscuro = Color(0xFF080D1F)
    val fundoClaro = Color(0xFFF3F6FC); val fundoEscuro = Color(0xFF080D1F)
    val superficieClara = Color(0xFFFFFFFF); val superficieEscura = Color(0xFF111A38)
    val textoClaro = Color(0xFF0C1530); val textoEscuro = Color(0xFFE9EFFC)
    val suaveClaro = Color(0xFF46557A); val suaveEscuro = Color(0xFFA6B4D6)
    val linhaClara = Color(0xFF7A87A6); val linhaEscura = Color(0xFF6877A0)
    val erroClaro = Color(0xFFA30000); val erroEscuro = Color(0xFFFF9B9B)
}

fun esquemaClaro(): ColorScheme = lightColorScheme(
    primary = Cor.maeClara, onPrimary = Cor.sobreAcentoClaro, secondary = Cor.acentoClaro,
    background = Cor.fundoClaro, onBackground = Cor.textoClaro, surface = Cor.superficieClara, onSurface = Cor.textoClaro,
    onSurfaceVariant = Cor.suaveClaro, outline = Cor.linhaClara, error = Cor.erroClaro,
)

fun esquemaEscuro(): ColorScheme = darkColorScheme(
    primary = Cor.maeEscura, onPrimary = Cor.sobreAcentoEscuro, secondary = Cor.acentoEscuro,
    background = Cor.fundoEscuro, onBackground = Cor.textoEscuro, surface = Cor.superficieEscura, onSurface = Cor.textoEscuro,
    onSurfaceVariant = Cor.suaveEscuro, outline = Cor.linhaEscura, error = Cor.erroEscuro,
)

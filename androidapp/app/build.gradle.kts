plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "io.studiolibre.app"
    compileSdk = 34
    defaultConfig {
        applicationId = "io.studiolibre.health"
        minSdk = 28
        targetSdk = 34
        // Versão e compilação vêm do fluxo de build (-PversaoNome e -PversaoCodigo): a versão sai do histórico de novidades e a compilação é o contador de execuções.
        versionCode = (project.findProperty("versaoCodigo") as String?)?.toIntOrNull() ?: 1
        versionName = (project.findProperty("versaoNome") as String?) ?: "1.0"
    }
    buildTypes {
        release { isMinifyEnabled = false }
        // Versão beta: assinada com a chave local de testes, instalável nos aparelhos de quem testa.
        create("beta") {
            initWith(getByName("debug"))
            versionNameSuffix = "-beta"
            matchingFallbacks += listOf("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true }
    composeOptions { kotlinCompilerExtensionVersion = "1.5.14" }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.06.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.9.0")
    implementation("androidx.health.connect:connect-client:1.1.0-alpha07")
    implementation("androidx.security:security-crypto:1.1.0-alpha06")
    implementation("androidx.work:work-runtime-ktx:2.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
}

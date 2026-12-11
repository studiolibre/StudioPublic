plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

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
    // Chave fixa de assinatura da versão beta: caminho e senha vêm do fluxo de build (-PchaveArquivo e -PchaveSenha), nunca do repositório.
    // Sem elas (compilação local), usa a chave de testes padrão.
    val chaveArquivo = project.findProperty("chaveArquivo") as String?
    val chaveSenha = project.findProperty("chaveSenha") as String?
    signingConfigs {
        if (chaveArquivo != null && chaveSenha != null) {
            create("beta") {
                storeFile = file(chaveArquivo)
                storePassword = chaveSenha
                keyAlias = "studiolibre-beta"
                keyPassword = chaveSenha
            }
        }
    }
    buildTypes {
        release { isMinifyEnabled = false }
        // Versão beta: assinada com a chave fixa quando informada, para cada compilação poder atualizar a anterior no aparelho.
        create("beta") {
            initWith(getByName("debug"))
            signingConfigs.findByName("beta")?.let { signingConfig = it }
            versionNameSuffix = "-beta"
            matchingFallbacks += listOf("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures { compose = true }
    // O histórico de novidades (Novidades.json, na raiz do projeto Android) vai dentro do pacote, para o app mostrá-lo em Conta.
    sourceSets.getByName("main").assets.srcDir(layout.buildDirectory.dir("generated/novidades"))
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.06.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.9.0")
    implementation("androidx.health.connect:connect-client:1.1.0-alpha07")
    implementation("androidx.security:security-crypto:1.1.0-alpha06")
    implementation("androidx.work:work-runtime-ktx:2.9.0")
    implementation("app.cash.quickjs:quickjs-android:0.9.2")
    implementation("com.google.android.gms:play-services-mlkit-document-scanner:16.0.0-beta1")
    implementation("com.google.mlkit:text-recognition:16.0.0")
    implementation("com.tom-roush:pdfbox-android:2.0.27.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    implementation("com.google.mlkit:genai-prompt:1.0.0-beta5")
}

val copiarNovidades by tasks.registering(Copy::class) {
    from(rootProject.file("Novidades.json"))
    into(layout.buildDirectory.dir("generated/novidades"))
}
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("Assets") }.configureEach { dependsOn(copiarNovidades) }

#!/bin/bash
# Gera o arquivo do app do iPhone e o envia ao TestFlight (App Store Connect), para instalar e atualizar sem cabo.
# Uso: bash scripts/enviar_testflight_iphone.sh [esquema]   (esquema: StudioLibre, o padrão, ou Jackbridge)
# Precisa de: STUDIO_APPLE_TEAM_ID no .env e o app criado no App Store Connect com o identificador io.studiolibre.studio.
# Autenticação: com STUDIO_ASC_KEY_ID, STUDIO_ASC_ISSUER_ID e STUDIO_ASC_KEY_PATH no .env (chave de API com função Administrador,
# necessária para o certificado de distribuição na nuvem) o envio funciona com a tela do Mac bloqueada. Sem elas, usa a conta
# Apple logada no Xcode (Configurações, Contas), que exige a tela desbloqueada.
cd "$(dirname "$0")/.." || exit 1
ESQUEMA="${1:-StudioLibre}"
if [ "$(uname)" != "Darwin" ]; then echo "Este envio só funciona no Mac."; exit 1; fi
if ! xcodebuild -version >/dev/null 2>&1; then echo "Falta o Xcode completo."; exit 1; fi
lerenv() { local v; v="$(printenv "$1")"; [ -z "$v" ] && v="$(grep -E "^$1=" .env 2>/dev/null | cut -d= -f2- | tr -d "'\"")"; printf '%s' "$v"; }
TEAM="$(lerenv STUDIO_APPLE_TEAM_ID)"
if [ -z "$TEAM" ]; then echo "Falta STUDIO_APPLE_TEAM_ID no .env."; exit 1; fi
if ! command -v xcodegen >/dev/null 2>&1; then brew install xcodegen || exit 1; fi
KEY_ID="$(lerenv STUDIO_ASC_KEY_ID)"; ISSUER="$(lerenv STUDIO_ASC_ISSUER_ID)"; KEY_PATH="$(lerenv STUDIO_ASC_KEY_PATH)"
KEY_PATH="${KEY_PATH/\$HOME/$HOME}"
AUTH=()
if [ -n "$KEY_ID" ] && [ -n "$ISSUER" ] && [ -f "$KEY_PATH" ]; then
  AUTH=(-authenticationKeyPath "$KEY_PATH" -authenticationKeyID "$KEY_ID" -authenticationKeyIssuerID "$ISSUER")
fi
cd iosapp || exit 1
# Google Home (opcional, só no Jackbridge): entra quando o SDK está em iosapp/ThirdParty e o ID do cliente está no arquivo privado do Mac.
export INCLUDE_GOOGLE_HOME=false; GOOGLE=()
if [ "$ESQUEMA" = "Jackbridge" ] && [ -f ThirdParty/GoogleHomeSDK/GoogleHomeSDK/Package.swift ] && [ -f "$HOME/.studio/jackbridge-google.env" ]; then
  GCLIENTE="$(grep -E '^STUDIO_JACKBRIDGE_GOOGLE_CLIENT_ID=' "$HOME/.studio/jackbridge-google.env" | cut -d= -f2- | tr -d "'\"")"
  if [ -n "$GCLIENTE" ]; then
    export INCLUDE_GOOGLE_HOME=true
    GOOGLE=(GOOGLE_HOME_CLIENT_ID="$GCLIENTE" GOOGLE_HOME_CLIENT_REVERSED="${GCLIENTE%.apps.googleusercontent.com}")
  fi
fi
xcodegen generate --quiet || exit 1
# Jackbridge usa o SDK de aparelhos (CocoaPods) e lê as chaves de um arquivo privado do Mac, nunca do repositório.
PROJ=(-project StudioLibre.xcodeproj); CHAVES=()
if [ "$ESQUEMA" = "Jackbridge" ]; then
  command -v pod >/dev/null 2>&1 || { echo "Falta o CocoaPods (brew install cocoapods)."; exit 1; }
  ARQ_CHAVES="$HOME/.studio/jackbridge-tuya.env"
  [ -f "$ARQ_CHAVES" ] || { echo "Faltam as chaves de aparelhos em $ARQ_CHAVES."; exit 1; }
  pod install >/dev/null 2>&1 || { echo "Falha ao instalar as dependências (pod install)."; exit 1; }
  CHAVE="$(grep -E '^STUDIO_JACKBRIDGE_TUYA_APPKEY=' "$ARQ_CHAVES" | cut -d= -f2-)"
  SEGREDO="$(grep -E '^STUDIO_JACKBRIDGE_TUYA_APPSECRET=' "$ARQ_CHAVES" | cut -d= -f2-)"
  PROJ=(-workspace StudioLibre.xcworkspace); CHAVES=(TUYA_APPKEY="$CHAVE" TUYA_APPSECRET="$SEGREDO")
fi
# Versão do app (MAJOR.MINOR.PATCH): calculada do histórico do app em Novidades.json pela regra de scripts/versao_do_app.py (nunca digitada à mão).
# A compilação é um contador curto de envios do app (marcas ios-<app>-* no git, mais um): sobe a cada envio, mesmo repetindo a versão.
NOME="$(echo "$ESQUEMA" | tr '[:upper:]' '[:lower:]')"; [ "$NOME" = "studiolibre" ] && NOME="health"
git fetch -q --tags origin >/dev/null 2>&1
VERSAO="$(python3 ../scripts/versao_do_app.py "$ESQUEMA")" || { echo "Falha ao calcular a versão (confira o tipo de cada entrada em Novidades.json)."; exit 1; }
BUILD=$(( $(git tag -l "ios-$NOME-*" | wc -l | tr -d ' ') + 1 ))
rm -rf build/$ESQUEMA.xcarchive build/export
xcodebuild "${PROJ[@]}" -scheme "$ESQUEMA" -configuration Release -destination 'generic/platform=iOS' \
  -archivePath build/$ESQUEMA.xcarchive DEVELOPMENT_TEAM="$TEAM" CURRENT_PROJECT_VERSION="$BUILD" MARKETING_VERSION="$VERSAO" "${CHAVES[@]}" "${GOOGLE[@]}" \
  -allowProvisioningUpdates "${AUTH[@]}" archive 2>&1 | tail -25
[ "${PIPESTATUS[0]}" = 0 ] || { echo "Falha ao gerar o arquivo."; exit 1; }
cat > build/ExportOptions.plist <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>method</key><string>app-store-connect</string>
<key>destination</key><string>upload</string>
<key>teamID</key><string>$TEAM</string>
<key>signingStyle</key><string>automatic</string>
<key>uploadSymbols</key><true/>
</dict></plist>
PL
xcodebuild -exportArchive -archivePath build/$ESQUEMA.xcarchive -exportPath build/export \
  -exportOptionsPlist build/ExportOptions.plist -allowProvisioningUpdates "${AUTH[@]}" 2>&1 | tail -25
[ "${PIPESTATUS[0]}" = 0 ] || { echo "Falha no envio ao TestFlight."; exit 1; }
echo "Enviado ao TestFlight (versão $VERSAO, compilação $BUILD). A Apple leva alguns minutos para processar; depois a versão aparece no app TestFlight do iPhone."
# Marca de versão: cada envio fica ligado ao commit (git tag -l 'ios-*'), para achar o que mudou e quando.
if git tag "ios-$NOME-$VERSAO-b$BUILD" >/dev/null 2>&1; then
  git push -q origin "ios-$NOME-$VERSAO-b$BUILD" >/dev/null 2>&1 && echo "Marca de versão ios-$NOME-$VERSAO-b$BUILD criada." || echo "Marca ios-$NOME-$VERSAO-b$BUILD criada só neste Mac (envie com git push --tags)."
fi
# Android beta (só no esquema principal): dispara a compilação no StudioPrivate (o APK fica só lá, substituindo o anterior).
if [ "$ESQUEMA" = "StudioLibre" ] && command -v gh >/dev/null 2>&1; then
  gh workflow run android-beta.yml -R studiolibre/StudioPrivate -f ref=develop >/dev/null 2>&1 \
    && echo "Compilação beta do Android iniciada no StudioPrivate." \
    || echo "Não consegui iniciar a compilação do Android (confira o login do gh)."
fi

#!/usr/bin/env bash
set -o errexit

# Construit l'APK Android d'Ocabif sans Gradle.
# Prérequis : JDK 17, SDK Android avec build-tools;34.0.0 et platforms;android-34.
#   JAVA_HOME=… ANDROID_HOME=… bash build-apk.sh
#
# Sortie : build/Ocabif-1.0.0.apk (signé avec build/ocabif.keystore, créé au besoin).

cd "$(dirname "$0")"

: "${JAVA_HOME:?Définissez JAVA_HOME (JDK 17)}"
: "${ANDROID_HOME:?Définissez ANDROID_HOME (SDK Android)}"

BT="$ANDROID_HOME/build-tools/34.0.0"
PLATF="$ANDROID_HOME/platforms/android-34/android.jar"
CODE=1
NOM=1.0.0

mkdir -p build/gen build/dex build/classes

"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -o build/ocabif-non-signe.apk \
  -I "$PLATF" --manifest AndroidManifest.xml -A assets \
  --min-sdk-version 24 --target-sdk-version 34 \
  --version-code "$CODE" --version-name "$NOM" \
  --java build/gen build/res.zip

"$JAVA_HOME/bin/javac" -source 1.8 -target 1.8 \
  -bootclasspath "$PLATF" -d build/classes \
  build/gen/fr/ocabif/app/R.java src/fr/ocabif/app/MainActivity.java

find build/classes -name '*.class' > build/classes.txt
"$BT/d8" --release --lib "$PLATF" --output build/dex @build/classes.txt
(cd build/dex && zip -q -u ../ocabif-non-signe.apk classes.dex)

"$BT/zipalign" -f 4 build/ocabif-non-signe.apk build/ocabif-aligne.apk

if [ ! -f build/ocabif.keystore ]; then
  "$JAVA_HOME/bin/keytool" -genkeypair -keystore build/ocabif.keystore \
    -alias ocabif -keyalg RSA -keysize 2048 -validity 10000 \
    -storepass ocabif-keystore -keypass ocabif-keystore \
    -dname "CN=Ocabif, O=Ocabif, C=ML"
fi

"$BT/apksigner" sign --ks build/ocabif.keystore \
  --ks-key-alias ocabif --ks-pass pass:ocabif-keystore \
  --out "build/Ocabif-$NOM.apk" build/ocabif-aligne.apk

"$BT/apksigner" verify "build/Ocabif-$NOM.apk"
echo "APK prêt : build/Ocabif-$NOM.apk"
